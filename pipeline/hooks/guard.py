"""Command and file guards every agent runs under, whatever its allowlist says."""
import re
from pathlib import Path

ALWAYS_BLOCKED = [
    (re.compile(r"\brm\s+(-\w*r\w*f|-\w*f\w*r|-r\s+-f|-f\s+-r|--recursive)"), "rm -rf"),
    (re.compile(r"\bpush\b.*(--force|\s-f\b|\s\+\S+)"), "force push"),
    (re.compile(r"\b(drop|truncate)\s+(database|schema|table)\b", re.I), "dropping data"),
]
_SECRET_NAMES = [r"\.env(\.\w+)?", r"[^/]*\.pem", r"id_[rd]sa\w*", r"\.npmrc", r"\.netrc", r"credentials\w*", r"secrets?"]
SECRET = re.compile(r"(^|/|\s)(" + "|".join(_SECRET_NAMES) + r")(/|$|\s)", re.I)
GIT_DIR = re.compile(r"^git\s+-C\s+\S+\s+")
SHELL_META = re.compile(r"[;&|`<>\n]|\$\(")
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
READ_TOOLS = {"Read", "Grep", "Glob"}


def check(tool: str, args: dict, *, cwd: Path, write_roots: list[Path], bash_allow: list[str]) -> str | None:
    """Return a reason to deny, or None to let the call through."""
    if tool == "Bash":
        cmd = args.get("command", "").strip()
        for pattern, name in ALWAYS_BLOCKED:
            if pattern.search(cmd):
                return f"blocked: {name}"
        if SECRET.search(cmd):
            return "blocked: secret files"
        if SHELL_META.search(cmd):
            return "blocked: one plain command per call, no chaining or redirects"
        bare = GIT_DIR.sub("git ", cmd)  # `git -C <repo> log` is `git log` on another repo
        if not any(bare == p or bare.startswith(p + " ") for p in bash_allow):
            return f"blocked: not an allowed command for this agent ({', '.join(bash_allow) or 'none'})"
    elif tool in WRITE_TOOLS:
        target = (cwd / (args.get("file_path") or args.get("notebook_path") or "")).resolve()
        if not any(target.is_relative_to(r.resolve()) for r in write_roots):
            return f"blocked: {target} is outside this agent's folder"
        if SECRET.search(str(target)):
            return "blocked: secret files"
    elif tool in READ_TOOLS:
        if SECRET.search(args.get("file_path") or args.get("path") or args.get("pattern") or ""):
            return "blocked: secret files"
    return None
