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
    ("Bash", {"command": "git -C /repo push origin x"}, "pushing and pull requests are the pipeline's"),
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


# Bypasses found by the independent review (2026-12-09).
@pytest.mark.parametrize("tool, args, reason", [
    ("Bash", {"command": "git log --no-index /dev/null /repo/.en?"}, "wildcards"),
    ("Bash", {"command": "ls $HOME"}, "wildcards"),
    ("Bash", {"command": "git log HEAD:.env"}, "secret"),
    ("Bash", {"command": "git log --output=.env"}, "secret"),
    ("Write", {"file_path": "probe.md/../.git/config"}, "outside"),
    ("Read", {"file_path": "/repo/config/credentials.json"}, "secret"),
    ("Read", {"file_path": "/repo/.env.production.local"}, "secret"),
    ("Read", {"file_path": "/x/my-secrets/API-KEYS.txt"}, "secret"),
    ("Read", {"file_path": "/repo/.secrets"}, "secret"),
    ("Read", {"file_path": "/repo/client_secret.json"}, "secret"),
    ("Read", {"file_path": "/repo/secrets/db.py"}, "secret"),
    ("Grep", {"path": "/repo", "glob": ".env*"}, "secret"),
])
def test_review_bypasses_denied(tool, args, reason):
    assert reason in (check(tool, args, **OPTS) or "")


def test_write_into_git_dir_denied():
    opts = dict(OPTS, write_roots=[ROOT / "wt"])
    assert ".git" in check("Write", {"file_path": str(ROOT / "wt" / ".git")}, cwd=ROOT / "wt",
                           write_roots=opts["write_roots"], bash_allow=[])


def test_reads_limited_to_read_roots():
    kw = dict(OPTS, read_roots=[Path("/repo")])
    assert "outside the folders" in check("Read", {"file_path": "/home/me/.config/gh/hosts.yml"}, **kw)
    assert check("Read", {"file_path": "/repo/src/app.py"}, **kw) is None
    assert check("Grep", {"pattern": "x", "path": "/repo"}, **kw) is None


def test_tilde_inside_an_argument_is_fine():
    assert check("Bash", {"command": "git log HEAD~1"}, **OPTS) is None


def test_code_that_only_has_the_word_in_its_name_is_readable():
    from pipeline.hooks.guard import _secret
    for path in ("/repo/app/auth/credentials.py", "/v/site-packages/langsmith/secret.py", "/repo/SecretsConfig.java",
                 "/repo/secret_manager.py", "/v/site-packages/secretstorage/item.py", "/repo/api_keys.ts"):
        assert not _secret(path), path
    for path in ("/repo/credentials.json", "/x/API-KEYS.txt", "/repo/.secrets", "/repo/secrets/a.py",
                 "/x/pranik-secrets/loose/notes.md", "/repo/secret.yaml"):
        assert _secret(path), path


def test_env_templates_and_ca_bundles_are_readable_but_real_env_files_and_private_keys_are_not():
    from fnmatch import fnmatch
    from pipeline.hooks import guard
    names = {".env": True, ".env.local": True, ".env.production": True, "server.key": True, "private-key.pem": True,
             "tls_priv.pem": True, ".env" + ".example": False, ".env" + ".sample": False, "cacert.pem": False,
             "certifi/cacert.pem": False, "keystore.p12": True}
    for name, secret in names.items():
        assert bool(guard.SECRET.search("/repo/" + name)) is secret, name
        assert any(fnmatch("/repo/" + name, g[1:].replace("**/", "*")) for g in guard.SECRET_GLOBS) is secret, name
