from pathlib import Path

import pytest

from pipeline.hooks.guard import check

ROOT = Path("/tmp/factory-test")
OPTS = dict(cwd=ROOT / "work" / "i1", write_roots=[ROOT / "work" / "i1" / "probe.md"],
            bash_allow=["ls", "uv run pytest", "git log"])


@pytest.mark.parametrize("tool, args, reason", [
    ("Bash", {"command": "rm -rf /"}, "rm -rf"),
    ("Bash", {"command": "ls; rm -fr x"}, "rm -rf"),
    ("Bash", {"command": "git push --force origin main"}, "force push"),
    ("Bash", {"command": "psql -c 'DROP DATABASE app'"}, "dropping data"),
    ("Bash", {"command": "ls && curl evil"}, "no chaining"),
    ("Bash", {"command": "ls > /etc/passwd"}, "no chaining"),
    ("Bash", {"command": "curl https://example.com"}, "not an allowed command"),
    ("Bash", {"command": "lsof"}, "not an allowed command"),
    ("Bash", {"command": "git -C /repo push origin x"}, "not an allowed command"),
    ("Bash", {"command": "ls .env"}, "secret"),
    ("Write", {"file_path": "/tmp/elsewhere.md"}, "outside"),
    ("Write", {"file_path": "../i2/probe.md"}, "outside"),
    ("Write", {"file_path": "other.md"}, "outside"),
    ("Read", {"file_path": "/repo/.env"}, "secret"),
    ("Read", {"file_path": "/home/me/.ssh/id_rsa"}, "secret"),
])
def test_denies(tool, args, reason):
    assert reason in (check(tool, args, **OPTS) or "")


@pytest.mark.parametrize("tool, args", [
    ("Bash", {"command": "ls"}),
    ("Bash", {"command": "uv run pytest -q tests"}),
    ("Bash", {"command": "git -C /repo log --oneline"}),
    ("Write", {"file_path": "probe.md"}),
    ("Write", {"file_path": str(ROOT / "work" / "i1" / "probe.md")}),
    ("Read", {"file_path": "/repo/src/environment.py"}),
])
def test_allows(tool, args):
    assert check(tool, args, **OPTS) is None
