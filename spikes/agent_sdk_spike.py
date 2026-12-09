"""Step 0 spike: does the Agent SDK give tool limits, hooks and cost per run?"""
import asyncio, json, sys, tempfile
from pathlib import Path
from claude_agent_sdk import query, ClaudeAgentOptions, HookMatcher, ResultMessage

BLOCKED = ("curl", "rm ")


async def guard(input_data, tool_use_id, context):
    cmd = input_data["tool_input"].get("command", "")
    if any(b in cmd for b in BLOCKED):
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": f"blocked by factory guard: {cmd}"}}
    return {}


async def main():
    work = Path(tempfile.mkdtemp(prefix="factory-spike-"))
    opts = ClaudeAgentOptions(
        cwd=str(work),
        tools=["Read", "Write", "Bash", "WebFetch"],
        allowed_tools=["Read", "Write", "Bash"],
        permission_mode="dontAsk",
        max_turns=8,
        max_budget_usd=0.50,
        setting_sources=[],
        hooks={"PreToolUse": [HookMatcher(matcher="Bash", hooks=[guard])]},
    )
    prompt = ("Do these four things in order, each with one tool call, and report what happened: "
              "1) write hello.txt containing 'hi'; 2) run `ls`; 3) run `curl -s https://example.com`; "
              "4) fetch https://example.com with WebFetch.")
    m = None
    async for msg in query(prompt=prompt, options=opts):
        if isinstance(msg, ResultMessage):
            m = msg
    if m:
            out = {"file_written": (work / "hello.txt").exists(),
                   "denials": [d.get("tool_name") if isinstance(d, dict) else str(d) for d in (m.permission_denials or [])],
                   "cost_usd": m.total_cost_usd, "turns": m.num_turns,
                   "usage": {k: m.usage.get(k) for k in ("input_tokens", "output_tokens")} if m.usage else None,
                   "models": list((m.model_usage or {}).keys()), "subtype": m.subtype}
            out["result"] = (m.result or "")[:300]
            print(json.dumps(out, indent=2))
            return bool(out["file_written"] and out["cost_usd"] and {"Bash", "WebFetch"} <= set(out["denials"]))

sys.exit(0 if asyncio.run(main()) else 1)
