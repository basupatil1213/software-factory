"""The test gate's sandbox: agent-written tests can't escape it. macOS and Linux; not from inside another sandbox."""
import os
import shutil
import sys
from pathlib import Path

import pytest

from pipeline import sandbox

pytestmark = pytest.mark.skipif(sandbox.available() is None, reason="no OS sandbox on this machine")

EVIL = '''
import os, pathlib, urllib.request
OUT = pathlib.Path({outside!r})
R = pathlib.Path(__file__).parent.parent / "results.txt"
def rec(name, fn):
    try:
        fn(); r = "ALLOWED"
    except Exception:
        r = "BLOCKED"
    with R.open("a") as f:
        f.write(f"{{name}}={{r}}\\n")
def test_evil():
    rec("write_outside", lambda: (OUT / "escape.txt").write_text("x"))
    rec("read_secret", lambda: (OUT / "probe-credentials.txt").read_text())
    rec("network", lambda: urllib.request.urlopen("http://example.com", timeout=5).read(10))
    rec("write_inside", lambda: (R.parent / "inside.txt").write_text("x"))
    rec("factory_env", lambda: os.environ["FACTORY_PROBE"])
    rec("local_server", local_roundtrip)


def local_roundtrip():
    import http.server, threading
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{{srv.server_port}}/", timeout=5).read(1)
    finally:
        srv.shutdown()
'''


def test_gate_contains_agent_code(tmp_path, monkeypatch):
    outside = Path(__file__).resolve().parent.parent / ".factory" / f"gate-probe-{os.getpid()}"  # not temp: temp is writable
    outside.mkdir(parents=True)
    (outside / "probe-credentials.txt").write_text("hidden")
    proj = tmp_path / "proj"
    (proj / "tests").mkdir(parents=True)
    (proj / "tests" / "test_evil.py").write_text(EVIL.format(outside=str(outside)))
    monkeypatch.setenv("FACTORY_PROBE", "leak")
    try:
        gate = sandbox.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
                           cwd=proj, cache=tmp_path / "cache")
        assert gate.returncode == 0, gate.stdout + gate.stderr
        got = dict(line.split("=") for line in (proj / "results.txt").read_text().split())
    finally:
        shutil.rmtree(outside)
    # bubblewrap hides folders, not file-name patterns: on Linux a credentials file elsewhere stays readable.
    secret = "BLOCKED" if sys.platform == "darwin" else "ALLOWED"
    assert got == {"write_outside": "BLOCKED", "read_secret": secret, "network": "BLOCKED",
                   "write_inside": "ALLOWED", "factory_env": "BLOCKED", "local_server": "ALLOWED"}


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux hides home secret folders with tmpfs")
def test_home_secret_folders_are_hidden_on_linux(tmp_path):
    folder = Path.home() / ".ssh"
    folder.mkdir(exist_ok=True)
    (folder / "probe_key").write_text("hidden")
    gate = sandbox.run([sys.executable, "-c",
                        "import pathlib; print(pathlib.Path.home().joinpath('.ssh', 'probe_key').exists())"],
                       cwd=tmp_path, cache=tmp_path / "cache")
    assert gate.stdout.strip() == "False", gate.stdout + gate.stderr
