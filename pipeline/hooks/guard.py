"""Command and file guards every agent runs under, whatever its allowlist says."""
import re
from pathlib import Path

ALWAYS_BLOCKED = [
    (re.compile(r"\brm\s+(-\w*r\w*f|-\w*f\w*r|-r\s+-f|-f\s+-r|--recursive)"), "rm -rf"),
    (re.compile(r"\bpush\b.*(--force|\s-f\b|\s\+\S+)"), "force push"),
    (re.compile(r"\b(drop|truncate)\s+(database|schema|table)\b", re.I), "dropping data"),
]
# A secret-named file is a data file (no extension, or one of these): credentials.json, API-KEYS.txt, .secrets.
# Code that only has the word in its name (credentials.py, SecretsConfig.java, langsmith/secret.py) is not.
DATA_EXT = ("json", "yaml", "yml", "txt", "env", "key", "pem", "p12", "pfx", "toml", "ini", "cfg", "conf",
            "properties", "csv", "xml")
_WORD = r"(credentials?|secrets?|api[-_]?keys?)"
# A .env template (.env.example) is committed on purpose; a CA bundle (cacert.pem) is public. Neither is secret.
_SECRET_NAMES = [r"\.env(?!\.(example|sample|template|dist)\b)(\.[\w.]+)?", r"[^/\s]*(key|priv)[^/\s]*\.pem",
                 r"[^/\s]*\.(key|p12|pfx)", r"id_[rd]sa\w*", r"\.npmrc", r"\.netrc"]
_SECRET_FILE = r"[^/\s]*" + _WORD + r"[^/\s.]*(\.(" + "|".join(DATA_EXT) + r"))?"
# A folder whose name ends in secret or secrets (secrets/, my-secrets/) is secret as a whole; secretstorage/ is not.
SECRET = re.compile(r"(^|/|\s)((" + "|".join(_SECRET_NAMES) + r")(/|$|\s)|" + _SECRET_FILE + r"($|\s)|"
                    r"[^/\s]*secrets?/)", re.I)
# The same files as sandbox deny rules, so commands an agent runs (and the tests they start) can't read them either.
_WORDS = ["credential", "credentials", "secret", "secrets", "api-key", "api-keys", "api_key", "api_keys",
          "API-KEY", "API-KEYS", "API_KEY", "API_KEYS"]
# ponytail: a glob has no "not", so real .env variants are listed; an odd name (.env.mine) slips past this
# sandbox rule, but the Read hook above still blocks it. Denying .env.* also hid .env.example, and git status broke.
SECRET_GLOBS = (["//**/.env", "//**/.env.local", "//**/.env.*.local", "//**/.env.dev*", "//**/.env.prod*",
                 "//**/.env.test*", "//**/.env.stag*", "//**/.env.uat*", "//**/.env.qa*", "//**/.env.ci",
                 "//**/.env.secret*", "//**/.env.vault", "//**/.env.keys",
                 "//**/*key*.pem", "//**/*Key*.pem", "//**/*KEY*.pem", "//**/*priv*.pem", "//**/*Priv*.pem",
                 "//**/*PRIV*.pem", "//**/*.key", "//**/*.p12", "//**/*.pfx",
                 "//**/id_rsa*", "//**/id_dsa*", "//**/.npmrc", "//**/.netrc",
                 "//**/*secret/**", "//**/*secrets/**",
                 "~/.ssh/**", "~/.aws/**", "~/.config/gh/**", "~/.docker/config.json"]
                + [f"//**/*{w}" for w in _WORDS]
                + [f"//**/*{w}*.{ext}" for w in ("credential", "secret", "api-key", "api_key", "API-KEY", "API_KEY")
                   for ext in DATA_EXT])
# Pushing, pull requests and merges are the pipeline's, after its gate: never an agent's, whatever its access.
PIPELINE_ONLY = re.compile(r"(^|[\s;&|(`])(git\b[^;&|]*\spush\b|gh\s)")
GIT_DIR = re.compile(r"^git\s+-C\s+\S+\s+")
SHELL_META = re.compile(r"[;&|`<>\n]|\$\(")
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
READ_TOOLS = {"Read", "Grep", "Glob"}


GLOB_CHARS = re.compile(r"[*?\[\]{}$]|(^|\s)~")  # the shell expands these after the guard has read the text


def _secret(text: str) -> bool:
    # git show HEAD:.env and --opt=.env name a file after ':' or '='
    return any(SECRET.search(part) for part in re.split(r"[\s:=*?\[\]{}]", text) if part)


def check(tool: str, args: dict, *, cwd: Path, write_roots: list[Path], bash_allow: list[str],
          read_roots: list[Path] | None = None, any_command: bool = False) -> str | None:
    """Return a reason to deny, or None to let the call through."""
    if tool == "Bash":
        cmd = args.get("command", "").strip()
        for pattern, name in ALWAYS_BLOCKED:
            if pattern.search(cmd):
                return f"blocked: {name}"
        if _secret(cmd):
            return "blocked: secret files"
        if PIPELINE_ONLY.search(cmd):
            return "blocked: pushing and pull requests are the pipeline's, after its gate"
        if any_command:  # sandbox.access open: the OS sandbox still keeps secret files and writes outside in check
            return None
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
