"""factory doctor: checks this machine and a project's config before anything runs, and says how to fix each gap."""
import os
import platform
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from pipeline import config, knowledge, sandbox, status

# What each stack's tools are called, so a missing one is named before a build fails on it.
STACK_TOOLS = {"python": ["uv"], "web": ["node", "npm"], "ios": ["xcodebuild", "xcrun"],
               "android": ["java"], "infrastructure": ["terraform"], "ai-evals": []}
CHROME = ["/Applications/Google Chrome.app", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser"]


class Report:
    def __init__(self):
        self.errors = 0

    def ok(self, msg, fix=""):
        print(f"ok   {msg}")

    def warn(self, msg, fix=""):
        print(f"warn {msg}" + (f"\n     fix: {fix}" if fix else ""))

    def err(self, msg, fix=""):
        self.errors += 1
        print(f"err  {msg}" + (f"\n     fix: {fix}" if fix else ""))


def _run(*cmd: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None


def machine(r: Report) -> None:
    wsl = "microsoft" in platform.release().lower()
    name = "WSL2" if wsl else {"darwin": "macOS", "linux": "Linux"}.get(sys.platform, sys.platform)
    r.ok(f"system: {name}, Python {platform.python_version()}")
    if sys.version_info < (3, 12):
        r.err("Python 3.12 or newer is needed", "install it with uv: uv python install 3.12")
    if kind := sandbox.available():
        r.ok(f"OS sandbox: {kind}")
    else:
        r.err("no OS sandbox for agent-written code",
              "Linux and WSL2: install bubblewrap (apt install bubblewrap, dnf install bubblewrap)")
    for tool, fix in (("git", "install git"), ("uv", "https://docs.astral.sh/uv/getting-started/installation/")):
        (r.ok if shutil.which(tool) else r.err)(f"{tool}{'' if shutil.which(tool) else ' not found'}", fix)
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
        r.ok("Claude: an API key or token is set")
    elif shutil.which("claude"):
        r.ok("Claude: agents use your Claude Code sign-in (run `claude` once if you have not signed in)")
    else:
        r.warn("Claude: no API key and no Claude Code sign-in found",
               "set ANTHROPIC_API_KEY, or install Claude Code and run `claude` once to sign in")


def project(r: Report, path: str) -> None:
    try:
        cfg = config.load(path)
    except config.ConfigError as e:
        for line in str(e).splitlines():
            r.err(f"config: {line}")
        return
    r.ok(f"config: {cfg.project}, {len(cfg.repos)} repos")
    env = Path(path).resolve().parent / ".env"
    if env.is_file():
        tracked = _run("git", "-C", str(env.parent), "ls-files", "--error-unmatch", env.name)
        if tracked and tracked.returncode == 0:
            r.err(".env is committed to git: anyone who can read the repo has your passwords",
                  "git rm --cached .env, add .env to .gitignore, and change the passwords in it")
        else:
            r.ok(".env: your own settings, not in git")
    for w in cfg.warnings:
        r.warn(w)

    for repo in cfg.repos:
        p = cfg.root / repo["path"]
        if not (p / ".git").exists():
            r.err(f"repo {repo['name']}: {p} is not a git repository", f"git clone it there, or fix its path")
            continue
        branch = _run("git", "-C", str(p), "rev-parse", "--abbrev-ref", "HEAD")
        dirty = _run("git", "-C", str(p), "status", "--porcelain", "--untracked-files=no")
        r.ok(f"repo {repo['name']}: on {branch.stdout.strip() if branch else '?'}")
        if dirty and dirty.stdout.strip() and cfg.finish["mode"] == "merge":
            r.warn(f"repo {repo['name']}: uncommitted changes; merges wait until the checkout is clean")
        if cfg.finish["mode"] != "merge":
            remote = _run("git", "-C", str(p), "remote", "get-url", cfg.finish["remote"])
            if not (remote and remote.returncode == 0):
                r.err(f"repo {repo['name']}: no remote {cfg.finish['remote']!r} to push to", "set finish.remote")
        for tool in STACK_TOOLS.get(repo["stack"], []) + [shlex.split(repo[k])[0] for k in ("test", "run") if repo.get(k)]:
            if "/" in tool:  # a script in the repo, such as scripts/test.sh
                if not (p / tool).exists():
                    r.err(f"repo {repo['name']}: {tool} not found in the repo")
            elif not shutil.which(tool):
                r.err(f"repo {repo['name']}: {tool} not found (the {repo['stack']} stack or its commands need it)")

    if cfg.finish["mode"] == "pr":
        acc = cfg.finish.get("account")
        if not shutil.which("gh"):
            r.err("finish pr: gh not found", "install the GitHub CLI and run gh auth login")
        elif (t := _run("gh", "auth", "token", *(["--user", acc] if acc else []))) is None or t.returncode:
            r.err(f"finish pr: gh is not logged in{' as ' + acc if acc else ''}", "run gh auth login")
    if cfg.access == "full":
        try:
            sandbox.secrets_only("true")
            r.ok("sandbox.access full: agents run any command anywhere; secret files, secret variables and pushes "
                 "stay blocked")
        except RuntimeError as e:
            r.err(str(e))
    elif cfg.access == "open":
        r.ok("sandbox.access open: agents run any command; secret files, secret variables and pushes stay blocked")
    else:
        r.ok("sandbox.access strict: agents run only their listed commands "
             "(set sandbox.access: open to let them run any, see docs/configuration.md#sandbox)")
    if cfg.docker:
        if not sandbox.docker_socket():
            r.err("sandbox.docker: no Docker daemon found", "start Docker")
        else:
            r.ok(f"sandbox.docker: the gate may use {sandbox.docker_socket()}")

    status.use(cfg.status_url)
    try:
        status.init()
        r.ok(f"status database: {status.shown()}" + ("" if status.URL == "postgresql:///factory" else " (shared with the team)"))
    except Exception as e:
        r.err(f"status database {status.shown()}: {type(e).__name__}",
              "start Postgres, or set team.database (or FACTORY_DATABASE_URL) to one you can reach")

    store = knowledge.open_store(cfg)
    try:
        if cfg.knowledge_store == "gbrain":
            if not shutil.which("gbrain"):
                raise RuntimeError("gbrain not found")
            import psycopg
            psycopg.connect(cfg.knowledge_url, connect_timeout=5).close()
        else:
            store.init()
        r.ok(f"knowledge store: {cfg.knowledge_store}")
    except Exception as e:
        fixes = {"files": f"make {cfg.knowledge_path} writable",
                 "postgres": "check knowledge.url points at a database you can reach",
                 "gbrain": "install gbrain and start its database (docs/setup.md), or use store: files"}
        r.err(f"knowledge store {cfg.knowledge_store}: {e}", fixes[cfg.knowledge_store])

    if cfg.front_door.get("board") == "github":
        auth = _run("gh", "auth", "status")
        if not auth or auth.returncode:
            r.err("GitHub board: gh is missing or not signed in", "install the GitHub CLI and run: gh auth login")
        else:
            r.ok(f"GitHub board: {cfg.front_door['repo']} project {cfg.front_door['project']}")

    if any(s.get("apps") for s in cfg.qa):
        if not shutil.which("npx"):
            r.err("QA on the running app needs Node (npx) for the browser tools", "install Node.js 20 or newer")
        if not any(Path(c).exists() or shutil.which(c) for c in CHROME):
            r.warn("no Chrome found; the browser tools use Chrome by default", "install Google Chrome or Chromium")
        else:
            r.ok(f"browser QA: {cfg.browser_mcp}")
    who = _run("git", "config", "user.email")
    if cfg.status_url and not (who and who.stdout.strip()):
        r.warn("team: no git user.email, so teammates see your login name instead",
               "git config --global user.email you@example.com")


def doctor(path: str | None) -> int:
    r = Report()
    machine(r)
    if path:
        project(r, path)
    print("\n" + ("Ready." if not r.errors else f"{r.errors} problem(s) to fix first."))
    return 1 if r.errors else 0
