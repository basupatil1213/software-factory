"""Command and file guards every agent runs under, whatever its allowlist says."""
import re
from pathlib import Path

ALWAYS_BLOCKED = [
    (re.compile(r"\brm\s+(-\w*r\w*f|-\w*f\w*r|-r\s+-f|-f\s+-r|--recursive)"), "rm -rf"),
    (re.compile(r"\bpush\b.*(--force|\s-f\b|\s\+\S+)"), "force push"),
    (re.compile(r"\b(drop|truncate)\s+(database|schema|table)\b", re.I), "dropping data"),
]
_SECRET_NAMES = [r"\.env(\.[\w.]+)?", r"[^/\s]*\.pem", r"id_[rd]sa\w*", r"\.npmrc", r"\.netrc",
                 r"[^/\s]*credentials?[^/\s]*", r"[^/\s]*secrets?[^/\s]*", r"[^/\s]*api[-_]?keys?[^/\s]*"]
SECRET = re.compile(r"(^|/|\s)(" + "|".join(_SECRET_NAMES) + r")(/|$|\s)", re.I)
# The same files as sandbox deny rules, so commands an agent runs (and the tests they start) can't read them either.
SECRET_GLOBS = ["//**/.env", "//**/.env.*", "//**/*.pem", "//**/id_rsa*", "//**/id_dsa*", "//**/.npmrc",
                "//**/.netrc", "//**/*credential*", "//**/*secret*", "//**/*secret*/**",
                "//**/*api-key*", "//**/*API-KEY*", "//**/*api_key*",
                "~/.ssh/**", "~/.aws/**", "~/.config/gh/**", "~/.docker/config.json"]
GIT_DIR = re.compile(r"^git\s+-C\s+\S+\s+")
SHELL_META = re.compile(r"[;&|`<>\n]|\$\(")
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
READ_TOOLS = {"Read", "Grep", "Glob"}


GLOB_CHARS = re.compile(r"[*?\[\]{}$]|(^|\s)~")  # the shell expands these after the guard has read the text


def _secret(text: str) -> bool:
    # git show HEAD:.env and --opt=.env name a file after ':' or '='
    return any(SECRET.search(part) for part in re.split(r"[\s:=*?\[\]{}]", text) if part)


def check(tool: str, args: dict, *, cwd: Path, write_roots: list[Path], bash_allow: list[str],
          read_roots: list[Path] | None = None) -> str | None:
    """Return a reason to deny, or None to let the call through."""
    if tool == "Bash":
        cmd = args.get("command", "").strip()
        for pattern, name in ALWAYS_BLOCKED:
            if pattern.search(cmd):
                return f"blocked: {name}"
        if _secret(cmd):
            return "blocked: secret files"
        if SHELL_META.search(cmd):
            return "blocked: one plain command per call, no chaining or redirects"
        if GLOB_CHARS.search(cmd):
            return "blocked: no wildcards or variables; name each file"
        bare = GIT_DIR.sub("git ", cmd)  # `git -C <repo> log` is `git log` on another repo
        if not any(bare == p or bare.startswith(p + " ") for p in bash_allow):
            return f"blocked: not an allowed command for this agent ({', '.join(bash_allow) or 'none'})"
    elif tool in WRITE_TOOLS:
        target = (cwd / (args.get("file_path") or args.get("notebook_path") or "")).resolve()
        if not any(target.is_relative_to(r.resolve()) for r in write_roots):
            return f"blocked: {target} is outside this agent's folder"
        if ".git" in target.parts:  # a planted .git can make the pipeline's own git run commands
            return "blocked: .git is the pipeline's"
        if _secret(str(target)):
            return "blocked: secret files"
    elif tool in READ_TOOLS:
        paths = [args.get(k) for k in ("file_path", "path", "pattern", "glob") if args.get(k)]
        if any(_secret(p) for p in paths):
            return "blocked: secret files"
        where = args.get("file_path") or args.get("path")
        if read_roots is not None and where:
            target = (cwd / where).resolve()
            if not any(target.is_relative_to(r.resolve()) for r in [cwd, *read_roots]):
                return f"blocked: {target} is outside the folders this agent may read"
    return None
