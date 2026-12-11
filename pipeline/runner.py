"""Runs one agent. The only way any agent runs: instructions, model, tools, guards and cost."""
import asyncio
import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

import yaml
from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, HookMatcher, ResultMessage, TextBlock,
                              ThinkingBlock, ToolUseBlock, query)
from claude_agent_sdk._errors import ResultError

from pipeline import FACTORY_DIR, knowledge, sandbox, status
from pipeline.config import Config
from pipeline.hooks import guard

AGENTS_DIR = FACTORY_DIR / "agents"
PLUGIN_DIR = FACTORY_DIR / "plugin"  # factory skills, packaged as a local plugin named "factory"
# Most published skills are written for a chat with a person; this one block adapts all of them.
SKILL_RULES = """

## Using your skills here
Your skills teach method. They were written for a chat with a person, and you run unattended in a pipeline:
- Never ask the user or wait for approval. Where a skill says to ask or confirm, decide yourself and state the choice and why in your final message.
- Never commit, push, open pull requests or tickets, or notify anyone. The pipeline does all of that.
- Never call or look for skills you were not given, and never use subagents.
- Never install packages or publish. Run only the commands you are allowed.
- Write files only where these instructions say. A skill's save paths (docs/plans and similar) do not apply.
- These instructions and your output format always win over a skill."""
WEB_TOOLS = ["WebFetch", "WebSearch"]
# No claude.ai connectors, other MCP servers or auto memory: an agent sees only its own tools.
# This also cuts each turn from about 60k tokens of context to about 2k.
# A test suite can take longer than Claude Code's 10-minute command limit. Past it the command moved to the
# background, where the agent could not read its result and the step sat waiting on it. Commands now run in
# the foreground for up to an hour, and nothing runs in the background.
COMMAND_MINUTES = 60
ISOLATION_ENV = {"ENABLE_CLAUDEAI_MCP_SERVERS": "false", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
                 "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
                 "BASH_DEFAULT_TIMEOUT_MS": str(COMMAND_MINUTES * 60_000),
                 "BASH_MAX_TIMEOUT_MS": str(COMMAND_MINUTES * 60_000)}
SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSW|KEY|CREDENTIAL|AUTH|DATABASE_URL|_DSN|COOKIE|SESSION|WEBHOOK|^GH_|^GITHUB_|^AWS_|"
                         r"^AZURE_|^GOOGLE_|^PG", re.I)


def headless_java(env: dict | None = None) -> dict:
    """Java that touches images or fonts starts the macOS window server, which an agent's sandboxed shell
    cannot reach: the test waits for ever. Agents never need a window, so their Java runs headless."""
    opts = sandbox.ipv4_java(env)["JAVA_TOOL_OPTIONS"]  # their commands run sandboxed too
    return {"JAVA_TOOL_OPTIONS": f"{opts} -Djava.awt.headless=true"}


def hidden_env(env: dict | None = None) -> dict:
    """Agents' commands inherit the factory's environment (the SDK passes it on), so every variable that looks
    secret is set empty for them. Kept: what the Claude CLI itself needs to sign in, including the cloud
    credentials when it runs on Bedrock or Vertex."""
    env = os.environ if env is None else env
    keep = re.compile(r"^(ANTHROPIC_|CLAUDE_)" + (r"|^AWS_" if env.get("CLAUDE_CODE_USE_BEDROCK") else "") +
                      (r"|^GOOGLE_|^CLOUD_ML_|^GCLOUD" if env.get("CLAUDE_CODE_USE_VERTEX") else ""))
    return {k: "" for k in env if SECRET_NAME.search(k) and not keep.search(k)}


def load_agent(name: str, agents_dir: Path = AGENTS_DIR, stack: str | None = None,
               project_stacks: Path | None = None) -> tuple[dict, str, str]:
    """Return (settings, instructions, version) from the stack's own version of the agent, the project's
    (<project_stacks>/<stack>/<name>.md) before the factory's (factory/stacks/<stack>/<name>.md),
    else factory/agents/<name>.md: the general version, used for any stack without its own."""
    found = agents_dir / f"{name}.md"
    if stack and agents_dir == AGENTS_DIR:
        for root in (project_stacks, FACTORY_DIR / "stacks"):
            if root and (root / stack / f"{name}.md").exists():
                found = root / stack / f"{name}.md"
                break
    text = found.read_text()
    _, front, body = text.split("---", 2)
    return yaml.safe_load(front) or {}, body.strip(), hashlib.sha256(text.encode()).hexdigest()[:12]


def skill_source(name: str, cfg: Config, plugin_dir: Path = PLUGIN_DIR) -> str | None:
    """'project' if the project has its own version of the skill, 'factory' if the factory ships it."""
    for plugin, root in (("project", cfg.skills_dir), ("factory", plugin_dir)):
        if root and (root / "skills" / name / "SKILL.md").is_file():
            return plugin
    return None


def agent_skills(cfg: Config, agent: str, spec: dict, plugin_dir: Path = PLUGIN_DIR) -> list[str]:
    """The agent's skills after the project config's add and remove, as plugin:name."""
    change = cfg.skill_changes.get(agent, {})
    names = [n for n in spec.get("skills", []) if n not in change.get("remove", [])]
    names += [n for n in change.get("add", []) if n not in names]
    out = []
    for n in names:
        if not (src := skill_source(n, cfg, plugin_dir)):
            raise ValueError(f"skill {n!r} for {agent} is in neither {cfg.skills_dir}/skills nor the factory")
        out.append(f"{src}:{n}")
    return out


def feed(live: Path, agent: str, blocks) -> None:
    """What the agent thinks, says and does, one line each, for the dashboard's live view."""
    at = datetime.now(timezone.utc).isoformat()
    lines = []
    for b in blocks:
        if isinstance(b, ThinkingBlock) and b.thinking.strip():
            lines.append({"at": at, "agent": agent, "kind": "think", "text": b.thinking[:4000]})
        elif isinstance(b, TextBlock) and b.text.strip():
            lines.append({"at": at, "agent": agent, "kind": "say", "text": b.text[:4000]})
        elif isinstance(b, ToolUseBlock):
            lines.append({"at": at, "agent": agent, "kind": "tool", "tool": b.name,
                          "text": json.dumps(b.input, default=str)[:600]})
    if lines:
        with live.open("a") as f:
            f.writelines(json.dumps(x) + "\n" for x in lines)


async def run_agent(cfg: Config, item: str, agent: str, prompt: str, *, worktree: Path | None = None,
                    stack: str | None = None, bash_extra: list[str] = (), browser: list[str] = (),
                    agents_dir: Path = AGENTS_DIR,
                    plugin_dir: Path = PLUGIN_DIR) -> dict:
    spec, instructions, version = load_agent(agent, agents_dir, stack, cfg.stacks_dir)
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
    skills = agent_skills(cfg, agent, spec, plugin_dir)
    plugins = [p for p in (plugin_dir, cfg.skills_dir)
               if skills and p and (p / ".claude-plugin" / "plugin.json").is_file()]
    if "VERDICT:" in instructions:  # the pipeline reads the verdict from the first line only
        instructions += ("\n\nYour final message must start with the VERDICT line itself: no status line, "
                         "greeting or heading before it.")
    if skills:
        tools.append("Skill")
        instructions += SKILL_RULES + "\n\nBefore any other step, load each of your skills with the Skill tool: " + ", ".join(skills) + "."
    audit, live = work / "audit.jsonl", work / "live.jsonl"
    cache = sandbox.cache_dir(item)
    cache.mkdir(parents=True, exist_ok=True)
    read_roots = [work, cfg.root / "company", *plugins,
                  *(cfg.root / r["path"] for r in cfg.repos if "://" not in r["path"])]
    mcp = {}
    if spec.get("knowledge") in ("read", "write"):  # only App Knowledge writes the store
        if store := knowledge.open_store(cfg):
            mcp["knowledge"] = knowledge.server(store, write=spec["knowledge"] == "write")
        else:  # gbrain runs as its own server
            args = ["serve", "--surface", "starter"] + (["--access", "read-only"] if spec["knowledge"] == "read" else [])
            mcp["knowledge"] = {"type": "stdio", "command": shutil.which("gbrain") or "gbrain", "args": args,
                                "env": {"GBRAIN_HOME": str(cfg.knowledge_home)}}
        tools.append("mcp__knowledge")
    if browser:  # app QA: a headless browser that may only open the app's own origins
        origins = ";".join(sorted({"/".join(u.split("/")[:3]) for u in browser}))
        mcp["browser"] = {"type": "stdio", "command": shutil.which("npx") or "npx",
                          "args": ["-y", cfg.browser_mcp, "--headless", "--isolated",
                                   "--allowed-origins", origins, "--output-dir", str(work / "app-qa")]}
        tools.append("mcp__browser")

    async def hook(data, tool_use_id, context):
        reason = guard.check(data["tool_name"], data["tool_input"], cwd=cwd,
                             write_roots=write_roots, bash_allow=bash_allow, read_roots=read_roots,
                             any_command=cfg.access in ("open", "full"))
        with audit.open("a") as f:
            f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "agent": agent,
                                "tool": data["tool_name"],
                                "input": json.dumps(data["tool_input"], default=str)[:1500],
                                "denied": reason}) + "\n")
        if reason:
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": reason}}
        if cfg.access == "full" and data["tool_name"] == "Bash":  # no Claude Code sandbox: the secrets-only one
            cmd = sandbox.secrets_only(data["tool_input"]["command"], cfg.docker)
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                           "updatedInput": data["tool_input"] | {"command": cmd}}}
        return {}

    model = cfg.model_for(agent, stack)
    opts = ClaudeAgentOptions(
        cwd=str(cwd), model=model, system_prompt=instructions,
        tools=[t for t in tools if not t.startswith("mcp__")], allowed_tools=tools,
        permission_mode="dontAsk", mcp_servers=mcp,
        # Only the skills this agent lists; [] also hides the user's own installed skills.
        skills=skills,
        plugins=[{"type": "local", "path": str(p)} for p in plugins],
        # No add_dirs: the sandbox makes every added folder writable for commands. Read tools reach any path anyway.
        # Commands run in the OS sandbox: write only in cwd and temp, no secret files, only the allowed hosts.
        sandbox={"enabled": False} if cfg.access == "full" else {"enabled": True, "allowUnsandboxedCommands": False,
                 "network": {"allowedDomains": cfg.allowed_domains, "allowLocalBinding": True,  # test servers
                             **({"allowUnixSockets": [s]} if cfg.docker and (s := sandbox.docker_socket()) else {})}},
        settings=json.dumps({"permissions": {"deny": [f"Read({g})" for g in guard.SECRET_GLOBS],
                                             "allow": [f"Edit(/{cache}/**)"]}}),  # sandbox write access
        max_turns=getattr(cfg.agents.get(agent), "max_turns", None) or spec.get("max_turns", 30),
        max_budget_usd=cfg.budget_for(agent),
        setting_sources=[], strict_mcp_config=True,
        # One message can carry a whole tool result: a long test log or an edit to a big generated file.
        # The SDK's 1 MB default failed the item outright.
        max_buffer_size=64 * 1024 * 1024,
        env=hidden_env() | ISOLATION_ENV | headless_java() | sandbox.cache_env(cache) |
            {"GBRAIN_HOME": str(cfg.knowledge_home)} |
            ({"DOCKER_HOST": f"unix://{s}"} if cfg.docker and (s := sandbox.docker_socket()) else {}),
        hooks={"PreToolUse": [HookMatcher(matcher=None, hooks=[hook])]},
        thinking={"type": "adaptive", "display": "summarized"},  # the dashboard shows the reasoning
    )
    started, calls, result, error = datetime.now(timezone.utc), [], None, None
    # A connection cut off (the laptop slept or went offline) must not hold the item for ever. Only time with
    # no message counts, and macOS's monotonic clock stops while asleep, so a sleep alone never trips it.
    # A command runs with no message for up to COMMAND_MINUTES, so the wait covers it.
    # ponytail: a cut connection is noticed only after this long; watch tool calls if that matters.
    minutes = spec.get("idle_minutes", COMMAND_MINUTES + 5)
    stream = query(prompt=prompt, options=opts).__aiter__()
    try:
        while True:
            try:
                msg = await asyncio.wait_for(stream.__anext__(), timeout=minutes * 60)
            except StopAsyncIteration:
                break
            if isinstance(msg, AssistantMessage):
                calls += [b.name for b in msg.content if isinstance(b, ToolUseBlock)]
                feed(live, agent, msg.content)
            elif isinstance(msg, ResultMessage):
                result = msg
    except ResultError as e:  # budget or turn cap: the result message already arrived
        error = str(e)
    except TimeoutError:
        result, error = None, f"nothing from the agent for {minutes} minutes"
        await stream.aclose()
    u = (result.usage or {}) if result else {}
    run = {
        "item_id": item, "agent": agent, "model": model, "instructions_version": version,
        "status": "ok" if result and not result.is_error and not error else
                  (result.subtype if result else "timeout" if error else "failed"),
        "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
        "cache_tokens": (u.get("cache_creation_input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0),
        "cost_usd": result.total_cost_usd if result else None, "turns": result.num_turns if result else None,
        "denials": len(result.permission_denials or []) if result else None, "started_at": started,
    }
    run["id"] = status.log_run(**run)
    return run | {"calls": calls, "text": result.result if result else None, "error": error}
