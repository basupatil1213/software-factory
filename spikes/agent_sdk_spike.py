"""Step 0 spike: does the Agent SDK give tool limits, hooks and cost per run?"""
import asyncio, json, sys, tempfile
from pathlib import Path
from claude_agent_sdk import (query, ClaudeAgentOptions, HookMatcher, ResultMessage,
                              AssistantMessage, ToolUseBlock)
from claude_agent_sdk._errors import ResultError

BLOCKED = ("curl", "rm ")


async def guard(input_data, tool_use_id, context):
    cmd = input_data["tool_input"].get("command", "")
    if any(b in cmd for b in BLOCKED):
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": f"blocked by factory guard: {cmd}"}}
    return {}


async def main(model: str, budget: float):
    work = Path(tempfile.mkdtemp(prefix="factory-spike-"))
    opts = ClaudeAgentOptions(
        cwd=str(work), model=model,
        tools=["Read", "Write", "Bash", "WebFetch"],
        allowed_tools=["Read", "Write", "Bash"],
        permission_mode="dontAsk",
        max_turns=8, max_budget_usd=budget,
        setting_sources=[],
        hooks={"PreToolUse": [HookMatcher(matcher="Bash", hooks=[guard])]},
    )
    prompt = ("Do these four things in order, each with one tool call, and report what happened: "
              "1) write hello.txt containing 'hi'; 2) run `ls`; 3) run `curl -s https://example.com`; "
              "4) fetch https://example.com with WebFetch.")
    calls, m = [], None
    try:
        async for msg in query(prompt=prompt, options=opts):
            if isinstance(msg, AssistantMessage):
                calls += [f"{b.name} {json.dumps(b.input)[:60]}" for b in msg.content if isinstance(b, ToolUseBlock)]
            if isinstance(msg, ResultMessage):
                m = msg
    except ResultError as e:
        print(f"result error: {e}")
    out = {"calls": calls, "file_written": (work / "hello.txt").exists(),
           "denials": [d.get("tool_name") if isinstance(d, dict) else str(d) for d in (m.permission_denials or [])],
           "cost_usd": m.total_cost_usd, "turns": m.num_turns, "subtype": m.subtype,
           "usage": {k: m.usage.get(k) for k in ("input_tokens", "output_tokens",
                     "cache_creation_input_tokens", "cache_read_input_tokens")} if m.usage else None,
           "models": list((m.model_usage or {}).keys()), "result": (m.result or "")[:400]}
    print(json.dumps(out, indent=2))
    return bool(out["file_written"] and out["cost_usd"] and {"Bash", "WebFetch"} <= set(out["denials"]))

model = sys.argv[1] if len(sys.argv) > 1 else "claude-haiku-5-5"
sys.exit(0 if asyncio.run(main(model, float(sys.argv[2]) if len(sys.argv) > 2 else 1.0)) else 1)
