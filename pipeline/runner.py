"""Runs one agent. The only way any agent runs: instructions, model, tools, guards and cost."""
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import yaml
from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, HookMatcher, ResultMessage,
                              ToolUseBlock, query)
from claude_agent_sdk._errors import ResultError

from pipeline import status
from pipeline.config import Config
from pipeline.hooks import guard

FACTORY_DIR = Path(__file__).resolve().parent.parent / "factory"
AGENTS_DIR = FACTORY_DIR / "agents"
WEB_TOOLS = ["WebFetch", "WebSearch"]
# No claude.ai connectors, other MCP servers or auto memory: an agent sees only its own tools.
# This also cuts each turn from about 60k tokens of context to about 2k.
ISOLATION_ENV = {"ENABLE_CLAUDEAI_MCP_SERVERS": "false", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}


def load_agent(name: str, agents_dir: Path = AGENTS_DIR, stack: str | None = None) -> tuple[dict, str, str]:
    """Return (settings, instructions, version) from factory/agents/<name>.md,
    or factory/stacks/<stack>/<name>.md when the stack has its own version."""
    stacked = FACTORY_DIR / "stacks" / (stack or "") / f"{name}.md"
    text = (stacked if stack and agents_dir == AGENTS_DIR and stacked.exists() else agents_dir / f"{name}.md").read_text()
    _, front, body = text.split("---", 2)
    return yaml.safe_load(front) or {}, body.strip(), hashlib.sha256(text.encode()).hexdigest()[:12]


async def run_agent(cfg: Config, item: str, agent: str, prompt: str, *, worktree: Path | None = None,
                    stack: str | None = None, bash_extra: list[str] = (), agents_dir: Path = AGENTS_DIR) -> dict:
    spec, instructions, version = load_agent(agent, agents_dir, stack)
    work = cfg.root / "work" / item
    work.mkdir(parents=True, exist_ok=True)
    cwd = worktree or work
    places = {"work": work, "worktree": worktree or work, "agent": agent}
    write_roots = [Path(str(w).format(**places)) for w in spec.get("writes", [])]
    bash_allow = [*spec.get("bash", []), *bash_extra]
    tools = list(spec.get("tools", ["Read", "Grep", "Glob"]))
    if write_roots:
        tools += [t for t in ("Write", "Edit") if t not in tools]
    if bash_allow:
        tools.append("Bash")
    if spec.get("web"):
        tools += WEB_TOOLS
    audit = work / "audit.jsonl"
    mcp = {}
    if spec.get("knowledge") in ("read", "write"):  # only App Knowledge writes the store
        args = ["serve", "--surface", "starter"] + (["--access", "read-only"] if spec["knowledge"] == "read" else [])
        mcp["knowledge"] = {"type": "stdio", "command": shutil.which("gbrain") or "gbrain", "args": args,
                            "env": {"GBRAIN_HOME": str(cfg.knowledge_home)}}
        tools.append("mcp__knowledge")

    async def hook(data, tool_use_id, context):
        reason = guard.check(data["tool_name"], data["tool_input"], cwd=cwd,
                             write_roots=write_roots, bash_allow=bash_allow)
        with audit.open("a") as f:
            f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "agent": agent,
                                "tool": data["tool_name"],
                                "input": json.dumps(data["tool_input"], default=str)[:1500],
                                "denied": reason}) + "\n")
        if reason:
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": reason}}
        return {}

    model = cfg.model_for(agent, stack)
    reads = [work, cfg.root / "company", *(cfg.root / r["path"] for r in cfg.repos if "://" not in r["path"])]
    opts = ClaudeAgentOptions(
        cwd=str(cwd), model=model, system_prompt=instructions,
        tools=[t for t in tools if not t.startswith("mcp__")], allowed_tools=tools,
        permission_mode="dontAsk", mcp_servers=mcp,
        add_dirs=[str(p) for p in reads if p.exists() and p != cwd],
        max_turns=spec.get("max_turns", 30), max_budget_usd=cfg.budget_for(agent),
        setting_sources=[], strict_mcp_config=True, env=ISOLATION_ENV | {"GBRAIN_HOME": str(cfg.knowledge_home)},
        hooks={"PreToolUse": [HookMatcher(matcher=None, hooks=[hook])]},
    )
    started, calls, result, error = datetime.now(timezone.utc), [], None, None
    try:
        async for msg in query(prompt=prompt, options=opts):
            if isinstance(msg, AssistantMessage):
                calls += [b.name for b in msg.content if isinstance(b, ToolUseBlock)]
            elif isinstance(msg, ResultMessage):
                result = msg
    except ResultError as e:  # budget or turn cap: the result message already arrived
        error = str(e)
    u = (result.usage or {}) if result else {}
    run = {
        "item_id": item, "agent": agent, "model": model, "instructions_version": version,
        "status": "ok" if result and not result.is_error and not error else (result.subtype if result else "failed"),
        "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
        "cache_tokens": (u.get("cache_creation_input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0),
        "cost_usd": result.total_cost_usd if result else None, "turns": result.num_turns if result else None,
        "denials": len(result.permission_denials or []) if result else None, "started_at": started,
    }
    run["id"] = status.log_run(**run)
    return run | {"calls": calls, "text": result.result if result else None, "error": error}
