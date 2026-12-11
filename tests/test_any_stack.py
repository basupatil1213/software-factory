"""Any framework: the general builder, a project's own stack guides, package caches, Docker in the gate,
and an item that ends at a pushed branch or a draft pull request."""
import asyncio
import subprocess
import sys

import pytest

from pipeline import runner, sandbox, stages, status
from tests.test_security import sec_run
from tests.test_bugs import bug_project
from tests.test_stages import project, scripted


def test_a_stack_without_a_guide_gets_the_general_builder():
    _, text, _ = runner.load_agent("builder", stack="cobol")
    assert "a stack the factory has no guide for" in text
    _, text, _ = runner.load_agent("builder", stack="python")
    assert "Builder for Python" in text


def test_the_projects_own_stack_guide_wins(tmp_path):
    (tmp_path / "python").mkdir()
    (tmp_path / "python" / "builder.md").write_text("---\nmax_turns: 5\n---\nOur own Python builder.")
    spec, text, _ = runner.load_agent("builder", stack="python", project_stacks=tmp_path)
    assert text == "Our own Python builder." and spec["max_turns"] == 5


@pytest.mark.skipif(not sandbox.available(), reason="no OS sandbox")
def test_package_caches_live_in_the_items_cache(tmp_path):
    cache = tmp_path / "cache"
    out = sandbox.run(["sh", "-c", 'mkdir -p "$GRADLE_USER_HOME" && echo "$MAVEN_OPTS"'], tmp_path, cache)
    assert out.returncode == 0, out.stderr
    assert (cache / "gradle").is_dir() and f"-Dmaven.repo.local={cache / 'm2'}" in out.stdout


DOCKER = sandbox.docker_socket() if sandbox.available() else None


@pytest.mark.skipif(not DOCKER, reason="no Docker daemon")
def test_the_gate_reaches_docker_only_when_the_project_allows_it(tmp_path):
    cmd = [sys.executable, "-c", "import socket,sys; s=socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); print('ok')",
           DOCKER]
    assert sandbox.run(cmd, tmp_path, tmp_path / "c", docker=True).stdout.strip() == "ok"
    assert sandbox.run(cmd, tmp_path, tmp_path / "c").returncode != 0


def remote_project(tmp_path, mode, monkeypatch, gate="true"):
    cfg, repo = (bug_project(tmp_path) if gate == "bug" else project(tmp_path))
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", str(bare)], check=True)
    subprocess.run(["git", "-C", str(repo), "push", "-q", "origin", "main"], check=True)
    cfg.finish = {"mode": mode, "remote": "origin", "account": None}
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "gh").write_text(f'#!/bin/sh\necho "$@" >> {tmp_path}/gh.log\necho https://github.com/o/r/pull/9\n')
    (bin_ / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{__import__('os').environ['PATH']}")
    return cfg, repo, bare


def branches(bare):
    return subprocess.run(["git", "-C", str(bare), "branch", "--list"], capture_output=True, text=True).stdout


def test_finish_branch_pushes_and_leaves_your_checkout_alone(tmp_path, monkeypatch):
    cfg, repo, bare = remote_project(tmp_path, "branch", monkeypatch)
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "main"], capture_output=True, text=True).stdout
    item = asyncio.run(stages.Pipeline(cfg, scripted()).submit("x"))
    assert status.item(item)["state"] == "done" and f"factory/{item}" in branches(bare)
    assert subprocess.run(["git", "-C", str(repo), "rev-parse", "main"], capture_output=True, text=True).stdout == head
    assert not (tmp_path / "gh.log").exists()


def test_finish_pr_opens_a_draft_against_the_base(tmp_path, monkeypatch):
    cfg, repo, bare = remote_project(tmp_path, "pr", monkeypatch)
    said = []
    pipe = stages.Pipeline(cfg, scripted())
    pipe._say = lambda item, text, *_: said.append(text)
    item = asyncio.run(pipe.submit("x"))
    log = (tmp_path / "gh.log").read_text()
    assert f"factory/{item}" in branches(bare) and "pr create --draft --base main --head factory/" in log
    assert any("https://github.com/o/r/pull/9" in t for t in said)


def test_a_failed_push_waits_and_the_answer_tries_again(tmp_path, monkeypatch):
    cfg, repo, bare = remote_project(tmp_path, "branch", monkeypatch)
    subprocess.run(["git", "-C", str(repo), "remote", "set-url", "--push", "origin", str(tmp_path / "nowhere")], check=True)
    item = asyncio.run(stages.Pipeline(cfg, scripted()).submit("x"))
    assert status.item(item)["state"] == "waiting" and "Pushing" in status.item(item)["question"]
    subprocess.run(["git", "-C", str(repo), "remote", "set-url", "--push", "origin", str(bare)], check=True)
    asyncio.run(stages.Pipeline(cfg, scripted()).resume(item, "fixed"))
    assert status.item(item)["state"] == "done" and f"factory/{item}" in branches(bare)


def test_a_security_fix_is_never_pushed(tmp_path, monkeypatch):
    cfg, repo, bare = remote_project(tmp_path, "pr", monkeypatch, gate="bug")
    item = asyncio.run(stages.Pipeline(cfg, sec_run()).submit("x"))
    assert status.item(item)["state"] == "done" and "factory/" not in branches(bare)
    assert f"factory/{item}" in subprocess.run(["git", "-C", str(repo), "branch"], capture_output=True, text=True).stdout


def test_jvm_stacks_warm_the_cache_before_any_agent_runs(tmp_path):
    cfg, repo = project(tmp_path)
    cfg.repos[0] |= {"stack": "java", "test": "sh -c 'echo warmed > $XDG_CACHE_HOME/w; mkdir -p target'"}
    seen = []
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "builder":
            seen.append((sandbox.cache_dir(item) / "w").exists())
        return await base(cfg_, item, agent, prompt, **kw)

    item = asyncio.run(stages.Pipeline(cfg, run).submit("x"))
    assert seen and seen[0] and (cfg.root / "work" / item / "warm-api.log").exists()
    assert "target" not in subprocess.run(["git", "-C", str(repo), "show", "--stat", "main"],
                                          capture_output=True, text=True).stdout  # its build output was cleaned


def test_a_failed_warm_up_waits_before_any_build(tmp_path):
    cfg, repo = project(tmp_path)
    cfg.repos[0] |= {"stack": "python", "warm": "false"}
    item = asyncio.run(stages.Pipeline(cfg, scripted()).submit("x"))
    assert status.item(item)["state"] == "waiting" and "Getting api's packages failed" in status.item(item)["question"]


def test_warm_command_defaults():
    from pipeline.config import warm_command
    assert warm_command({"stack": "java", "test": "mvn test"}) == "mvn test"
    assert warm_command({"stack": "java", "test": "mvn test", "warm": ""}) is None
    assert warm_command({"stack": "python", "test": "pytest"}) is None
    assert warm_command({"stack": "go", "test": "go test", "warm": "go mod download"}) == "go mod download"


def test_agents_do_not_see_secret_looking_variables():
    env = {"GH_TOKEN": "t", "FACTORY_DATABASE_URL": "pg://x", "AWS_SECRET_ACCESS_KEY": "a", "PGPASSWORD": "p",
           "STRIPE_KEY": "s", "ANTHROPIC_API_KEY": "k", "CLAUDE_CODE_OAUTH_TOKEN": "o", "PATH": "/bin", "LANG": "C"}
    assert runner.hidden_env(env) == {"GH_TOKEN": "", "FACTORY_DATABASE_URL": "", "AWS_SECRET_ACCESS_KEY": "",
                                      "PGPASSWORD": "", "STRIPE_KEY": ""}
    bedrock = env | {"CLAUDE_CODE_USE_BEDROCK": "1"}
    assert "AWS_SECRET_ACCESS_KEY" not in runner.hidden_env(bedrock)


def test_a_pr_item_starts_from_the_remotes_latest_base(tmp_path, monkeypatch):
    cfg, repo, bare = remote_project(tmp_path, "branch", monkeypatch)
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", "-b", "main", str(bare), str(other)], check=True)
    (other / "teammate.py").write_text("t = 1\n")
    for args in (["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "teammate"], ["push", "-q", "origin", "HEAD:main"]):
        subprocess.run(["git", "-C", str(other), *args], check=True)
    item = asyncio.run(stages.Pipeline(cfg, scripted()).submit("x"))
    files = subprocess.run(["git", "-C", str(bare), "ls-tree", "-r", "--name-only", f"factory/{item}"],
                           capture_output=True, text=True).stdout.split()
    assert "teammate.py" in files and not (repo / "teammate.py").exists()  # your clone is untouched
    diffs = "".join(p.read_text() for p in (cfg.root / "work" / item).glob("diff*.patch"))
    assert diffs and "teammate.py" not in diffs  # the reviewer sees only this change


def test_agent_commands_never_go_to_the_background():
    from pipeline import runner
    env = runner.ISOLATION_ENV
    assert env["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] == "1"
    assert int(env["BASH_MAX_TIMEOUT_MS"]) >= 30 * 60_000  # a long suite finishes in the foreground


def test_agents_java_runs_headless_and_keeps_your_options():
    from pipeline import runner
    ip4, gui = "-Djava.net.preferIPv4Stack=true", "-Djava.awt.headless=true"
    assert runner.headless_java({})["JAVA_TOOL_OPTIONS"] == f"{ip4} {gui}"
    assert runner.headless_java({"JAVA_TOOL_OPTIONS": "-Xmx2g"})["JAVA_TOOL_OPTIONS"] == f"-Xmx2g {ip4} {gui}"
