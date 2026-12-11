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
ENV_KEEP = ("PATH", "HOME", "USER", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "SHELL",
            "JAVA_HOME", "ANDROID_HOME", "ANDROID_SDK_ROOT", "DEVELOPER_DIR")  # where toolchains live, no secrets

# Secret files, as sandbox regexes; the same files guard.SECRET_GLOBS keeps from agents.
# Secret-named data files only (no extension, or a data one), as in guard: code such as langsmith/secret.py stays
# readable. Explicit character classes: macOS's sandbox regex mis-handles negated ones like [^/] here.
_C = "[-_.a-zA-Z0-9]"
_DATA = r"(\.(json|ya?ml|txt|env|key|pem|p12|pfx|toml|ini|cfg|conf|properties|csv|xml))?$"
# Private keys, not certificates: CA bundles such as certifi's cacert.pem are public, and TLS needs them.
SECRET_READS = [r"/\.env(\." + _C + "*)?$", "/" + _C + r"*([Kk][Ee][Yy]|[Pp][Rr][Ii][Vv])" + _C + r"*\.pem$",
                r"\.(key|p12|pfx)$", r"/id_[rd]sa" + _C + "*$", r"/\.(npm|net)rc$",
                "/" + _C + "*([Cc]redentials?|[Ss]ecrets?|[Aa][Pp][Ii][-_]?[Kk][Ee][Yy][Ss]?)[-_a-zA-Z0-9]*" + _DATA,
                "/" + _C + "*[Ss]ecrets?/"]
HOME_SECRETS = (".ssh", ".aws", ".config/gh", ".docker")


def cache_env(cache: Path) -> dict:
    """Package caches inside the item's cache, for any stack: home is not writable in the sandbox."""
    return {"XDG_CACHE_HOME": str(cache), "GRADLE_USER_HOME": str(cache / "gradle"),
            "MAVEN_OPTS": f"-Dmaven.repo.local={cache / 'm2'}", "GOMODCACHE": str(cache / "go-mod"),
            "GOCACHE": str(cache / "go-build"), "CARGO_HOME": str(cache / "cargo"),
            "npm_config_cache": str(cache / "npm")}


def docker_socket() -> str | None:
    """The Docker daemon's socket on this machine, or None when Docker isn't there."""
    host = os.environ.get("DOCKER_HOST", "")
    if not host and shutil.which("docker"):
        try:
            host = subprocess.run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                                  capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            host = ""
    path = host.removeprefix("unix://") if host.startswith("unix://") else "/var/run/docker.sock"
    return os.path.realpath(path) if os.path.exists(path) else None


def cache_dir(item: str) -> Path:
    """Per-item caches (uv, pip), shared by the item's agents and its gate; home isn't writable in the sandbox."""
    return Path(os.path.realpath(tempfile.gettempdir())) / "factory-cache" / item


def _profile(writable: list[Path] | None, network: bool = False, socket: str | None = None,
             hide: str | None = None) -> str:
    """writable None: no write limits (sandbox.access full), only the secret-file rules."""
    real = lambda p: os.path.realpath(p)
    home = Path.home()
    rules = ["(version 1)", "(allow default)"]
    if not network:
        rules += ['(deny network-outbound (remote ip "*:*"))',
                  '(allow network-outbound (remote ip "localhost:*"))']  # tests talk to their own local server
    if writable is not None:
        rules += ["(deny file-write*)",
                  "(allow file-write* " + " ".join(f'(subpath "{real(p)}")' for p in writable) +
                  ' (literal "/dev/null") (literal "/dev/zero") (literal "/dev/tty") (regex #"^/dev/fd/"))']
    # Contents only: tools such as pytest stat every file in the repo, and a file's existence is no secret.
    rules += [f'(deny file-read-data (regex #"{r}"))' for r in SECRET_READS]
    rules += [f'(deny file-read* (subpath "{real(home / h)}"))' for h in HOME_SECRETS]
    if hide:  # Docker can reach the whole machine; blocking reads alone does not stop a socket connect
        rules += [f'(deny file-read* file-write* (literal "{hide}"))',
                  f'(deny network-outbound (remote unix-socket (path-literal "{hide}")))']
    if socket:  # the Docker socket only, even when it lives under the hidden ~/.docker
        rules += [f'(allow file-read* file-write* (literal "{socket}"))',
                  f'(allow network-outbound (remote unix-socket (path-literal "{socket}")))']
    return "\n".join(rules)


def _bwrap(cmd: list[str], writable: list[Path], network: bool, socket: str | None = None,
          hide: str | None = None) -> list[str]:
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
    if socket:
        args += ["--bind", socket, socket]
    if hide:  # the read-only system bind still lets a socket connect; cover it
        args += ["--ro-bind", "/dev/null", hide]
    # ponytail: with Docker the gate keeps the host network: containers publish their ports on the host's
    # localhost. Docker can reach the whole machine anyway, so a network wall would only look safe.
    if not network and not socket:
        args.append("--unshare-net")
    return args + ["--", *cmd]


def available() -> str | None:
    """The sandbox this machine uses, or None when there is none (native Windows, or Linux without bwrap)."""
    if sys.platform == "darwin":
        return "sandbox-exec" if shutil.which("sandbox-exec") else None
    if sys.platform.startswith("linux"):  # WSL2 is Linux here
        return "bwrap" if shutil.which("bwrap") else None
    return None


def secrets_only(command: str, docker: bool = False) -> str:
    """sandbox.access full: one shell command with every limit lifted (network, writes, the window server)
    except reading secret files and folders, which the OS still refuses whatever the command does."""
    import shlex
    found = docker_socket()
    socket, hide = (found, None) if docker else (None, found)
    if available() == "sandbox-exec":
        return shlex.join(["sandbox-exec", "-p", _profile(None, True, socket, hide), "/bin/bash", "-c", command])
    if available() == "bwrap":
        # ponytail: bubblewrap hides folders, not file patterns: home secret folders are hidden, a secrets file
        # inside a repo is refused only by the guard's check of the command text.
        args = ["bwrap", "--dev-bind", "/", "/"]
        args += [a for h in HOME_SECRETS if (Path.home() / h).exists() for a in ("--tmpfs", str(Path.home() / h))]
        args += ["--ro-bind", "/dev/null", hide] if hide else []
        return shlex.join([*args, "--", "/bin/bash", "-c", command])
    raise RuntimeError("sandbox.access full needs an OS sandbox to keep secret files out: "
                       "install bubblewrap on Linux; on Windows run the factory in WSL2")


def ipv4_java(env: dict | None = None) -> dict:
    """Java's dual-stack sockets reach 127.0.0.1 as ::ffff:127.0.0.1, which macOS's sandbox rule for localhost
    does not match: a test's own local server is refused ("Operation not permitted") whenever IPv6 is up, such
    as on a VPN. IPv4 sockets match it. Added to any JAVA_TOOL_OPTIONS already set."""
    opts = (os.environ if env is None else env).get("JAVA_TOOL_OPTIONS", "")
    return {"JAVA_TOOL_OPTIONS": f"{opts} -Djava.net.preferIPv4Stack=true".strip()}


def _sandboxed(cmd: list[str], cwd: Path, cache: Path, network: bool, docker: bool = False) -> tuple[list[str], dict]:
    kind = available()
    if not kind:
        raise RuntimeError("no OS sandbox: install bubblewrap on Linux; on Windows run the factory in WSL2")
    cache.mkdir(parents=True, exist_ok=True)
    env = {k: os.environ[k] for k in ENV_KEEP if k in os.environ}
    env |= cache_env(cache) | {"TMPDIR": tempfile.gettempdir()} | ipv4_java()
    found = docker_socket()
    socket, hide = (found, None) if docker else (None, found)
    if docker and not socket:
        raise RuntimeError("sandbox.docker is on, but no Docker daemon was found: start Docker")
    if socket:  # your ~/.docker stays hidden (registry logins): pull private images before a run
        env |= {"DOCKER_HOST": f"unix://{socket}", "DOCKER_CONFIG": str(cache / "docker")}
    writable = [cwd, cache, Path(tempfile.gettempdir()), Path("/private/tmp" if kind == "sandbox-exec" else "/tmp")]
    if kind == "bwrap":
        return _bwrap(cmd, writable, network, socket, hide), env
    # ponytail: on macOS, apps for QA get the gate's localhost-only network; that is enough to serve the browser.
    return ["sandbox-exec", "-p", _profile(writable, network, socket, hide), *cmd], env


def run(cmd: list[str], cwd: Path, cache: Path, network: bool = False, docker: bool = False) -> subprocess.CompletedProcess:
    """network=True only for code no agent wrote (your own tests on your own branch), to install packages.
    docker=True opens the Docker socket (sandbox.docker)."""
    full, env = _sandboxed(cmd, cwd, cache, network=network, docker=docker)
    return subprocess.run(full, cwd=cwd, capture_output=True, text=True, env=env)


def start(cmd: list[str], cwd: Path, cache: Path, log: Path, docker: bool = False) -> subprocess.Popen:
    """Start an app for QA in the sandbox, its output to log. The caller stops it. On Linux it shares the
    host network, so the browser can reach it; its files are locked down as in the gate."""
    # Linux needs the host network so the browser reaches the app; on macOS localhost already does.
    full, env = _sandboxed(cmd, cwd, cache, network=sys.platform != "darwin", docker=docker)
    return subprocess.Popen(full, cwd=cwd, env=env, stdout=log.open("w"), stderr=subprocess.STDOUT)
