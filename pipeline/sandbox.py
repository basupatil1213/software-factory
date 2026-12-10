"""Runs the pipeline's own test gate in the OS sandbox: the gate runs code the agents wrote.
Writes only in the worktree, its cache and temp; no network; no secret files; no factory env vars.
macOS uses sandbox-exec; Linux, and WSL2 on Windows, use bubblewrap."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Kept from the factory's environment; everything else (tokens, database URLs) is dropped.
ENV_KEEP = ("PATH", "HOME", "USER", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "SHELL")

# Secret files, as sandbox regexes; the same files guard.SECRET_GLOBS keeps from agents.
SECRET_READS = [r"/\.env(\.[^/]*)?$", r"\.pem$", r"/id_[rd]sa[^/]*$", r"/\.(npm|net)rc$",
                r"credential[^/]*$", r"secret[^/]*(/|$)", r"[Aa][Pp][Ii][-_]?[Kk][Ee][Yy][^/]*$"]
HOME_SECRETS = (".ssh", ".aws", ".config/gh", ".docker")


def cache_dir(item: str) -> Path:
    """Per-item caches (uv, pip), shared by the item's agents and its gate; home isn't writable in the sandbox."""
    return Path(os.path.realpath(tempfile.gettempdir())) / "factory-cache" / item


def _profile(writable: list[Path], network: bool = False) -> str:
    real = lambda p: os.path.realpath(p)
    home = Path.home()
    rules = ["(version 1)", "(allow default)"]
    if not network:
        rules += ['(deny network-outbound (remote ip "*:*"))',
                  '(allow network-outbound (remote ip "localhost:*"))']  # tests talk to their own local server
    rules += ["(deny file-write*)",
             "(allow file-write* " + " ".join(f'(subpath "{real(p)}")' for p in writable) +
             ' (literal "/dev/null") (literal "/dev/zero") (literal "/dev/tty") (regex #"^/dev/fd/"))']
    rules += [f'(deny file-read* (regex #"{r}"))' for r in SECRET_READS]
    rules += [f'(deny file-read* (subpath "{real(home / h)}"))' for h in HOME_SECRETS]
    return "\n".join(rules)


def _bwrap(cmd: list[str], writable: list[Path], network: bool) -> list[str]:
    """Linux: bubblewrap. The whole system read-only, the given folders writable, home secrets hidden.
    Without network the command gets its own loopback only, so tests can still run local servers."""
    args = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--die-with-parent", "--new-session"]
    for p in writable:
        args += ["--bind", os.path.realpath(p), os.path.realpath(p)]
    for h in HOME_SECRETS:
        if (Path.home() / h).exists():
            args += ["--tmpfs", str(Path.home() / h)]
    # ponytail: bubblewrap hides folders, not file patterns, so a secrets file inside the repo stays readable
    # here (agents' own tools still refuse it). The macOS profile blocks the patterns too.
    if not network:
        args.append("--unshare-net")
    return args + ["--", *cmd]


def available() -> str | None:
    """The sandbox this machine uses, or None when there is none (native Windows, or Linux without bwrap)."""
    if sys.platform == "darwin":
        return "sandbox-exec" if shutil.which("sandbox-exec") else None
    if sys.platform.startswith("linux"):  # WSL2 is Linux here
        return "bwrap" if shutil.which("bwrap") else None
    return None


def _sandboxed(cmd: list[str], cwd: Path, cache: Path, network: bool) -> tuple[list[str], dict]:
    kind = available()
    if not kind:
        raise RuntimeError("no OS sandbox: install bubblewrap on Linux; on Windows run the factory in WSL2")
    cache.mkdir(parents=True, exist_ok=True)
    env = {k: os.environ[k] for k in ENV_KEEP if k in os.environ}
    env |= {"XDG_CACHE_HOME": str(cache), "TMPDIR": tempfile.gettempdir()}
    writable = [cwd, cache, Path(tempfile.gettempdir()), Path("/private/tmp" if kind == "sandbox-exec" else "/tmp")]
    if kind == "bwrap":
        return _bwrap(cmd, writable, network), env
    # ponytail: on macOS, apps for QA get the gate's localhost-only network; that is enough to serve the browser.
    return ["sandbox-exec", "-p", _profile(writable, network), *cmd], env


def run(cmd: list[str], cwd: Path, cache: Path, network: bool = False) -> subprocess.CompletedProcess:
    """network=True only for code no agent wrote (your own tests on your own branch), to install packages."""
    full, env = _sandboxed(cmd, cwd, cache, network=network)
    return subprocess.run(full, cwd=cwd, capture_output=True, text=True, env=env)


def start(cmd: list[str], cwd: Path, cache: Path, log: Path) -> subprocess.Popen:
    """Start an app for QA in the sandbox, its output to log. The caller stops it. On Linux it shares the
    host network, so the browser can reach it; its files are locked down as in the gate."""
    # Linux needs the host network so the browser reaches the app; on macOS localhost already does.
    full, env = _sandboxed(cmd, cwd, cache, network=sys.platform != "darwin")
    return subprocess.Popen(full, cwd=cwd, env=env, stdout=log.open("w"), stderr=subprocess.STDOUT)
