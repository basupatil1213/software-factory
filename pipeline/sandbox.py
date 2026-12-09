"""Runs the pipeline's own test gate in the OS sandbox: the gate runs code the agents wrote.
Writes only in the worktree, its cache and temp; no network; no secret files; no factory env vars."""
import os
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


def _profile(writable: list[Path]) -> str:
    real = lambda p: os.path.realpath(p)
    home = Path.home()
    rules = ["(version 1)", "(allow default)",
             '(deny network-outbound (remote ip "*:*"))',
             '(allow network-outbound (remote ip "localhost:*"))',  # tests talk to their own local server
             "(deny file-write*)",
             "(allow file-write* " + " ".join(f'(subpath "{real(p)}")' for p in writable) +
             ' (literal "/dev/null") (literal "/dev/zero") (literal "/dev/tty") (regex #"^/dev/fd/"))']
    rules += [f'(deny file-read* (regex #"{r}"))' for r in SECRET_READS]
    rules += [f'(deny file-read* (subpath "{real(home / h)}"))' for h in HOME_SECRETS]
    return "\n".join(rules)


def _sandboxed(cmd: list[str], cwd: Path, cache: Path) -> tuple[list[str], dict]:
    if sys.platform != "darwin":
        # ponytail: macOS only; Linux needs bubblewrap here (Claude Code's sandbox uses it there)
        raise RuntimeError("the test gate sandbox supports macOS only for now")
    cache.mkdir(parents=True, exist_ok=True)
    env = {k: os.environ[k] for k in ENV_KEEP if k in os.environ}
    env |= {"XDG_CACHE_HOME": str(cache), "TMPDIR": tempfile.gettempdir()}
    profile = _profile([cwd, cache, Path(tempfile.gettempdir()), Path("/private/tmp")])
    return ["sandbox-exec", "-p", profile, *cmd], env


def run(cmd: list[str], cwd: Path, cache: Path) -> subprocess.CompletedProcess:
    full, env = _sandboxed(cmd, cwd, cache)
    return subprocess.run(full, cwd=cwd, capture_output=True, text=True, env=env)


def start(cmd: list[str], cwd: Path, cache: Path, log: Path) -> subprocess.Popen:
    """Start an app for QA in the same sandbox, its output to log. The caller stops it."""
    full, env = _sandboxed(cmd, cwd, cache)
    return subprocess.Popen(full, cwd=cwd, env=env, stdout=log.open("w"), stderr=subprocess.STDOUT)
