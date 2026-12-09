"""The loop rules, with scripted agents instead of model runs."""
import asyncio
import subprocess

import pytest

from pipeline import config, stages, status

CARD = "TYPE: change\nTITLE: Add health endpoint\nPRIORITY: 3\nDUPLICATE: none\nMISSING: none"


def project(tmp_path, gate="true"):
    repo = tmp_path / "api"
    repo.mkdir()
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    (repo / "app.py").write_text("x = 1\n")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "init"], check=True)
    (tmp_path / "factory.yaml").write_text(
        f"project: t\nrepos:\n  - {{name: api, path: ./api, stack: python, test: '{gate}'}}\n")
    status.init()
    return config.load(tmp_path / "factory.yaml"), repo


def scripted(review="VERDICT: approve", qa="VERDICT: pass"):
    async def run(cfg, item, agent, prompt, worktree=None, **kw):
        if agent == "builder":
            (worktree / "app.py").write_text((worktree / "app.py").read_text() + "y = 2\n")
        text = {"intake": CARD, "requirement-analyst": "# Health\n1. GET /health returns 200",
                "tech-lead": "# Plan", "builder": "done", "code-reviewer": review, "qa": qa}[agent]
        return {"status": "ok", "text": text}
    return run


def merged(repo):
    return "Merge" in subprocess.run(["git", "-C", str(repo), "log", "--oneline", "main"],
                                     capture_output=True, text=True).stdout


def item_row(item):
    return next(r for r in status.items() if r[0] == item)


def test_happy_path_merges(tmp_path):
    cfg, repo = project(tmp_path)
    item = asyncio.run(stages.Pipeline(cfg, scripted()).submit("add a health endpoint"))
    assert merged(repo)
    assert item_row(item)[2:5] == ("Done", "done", 1)
    with status.connect() as c:
        hops = c.execute("SELECT from_agent, to_agent FROM factory.handoffs WHERE item_id=%s ORDER BY id",
                         (item,)).fetchall()
    assert [h[0] for h in hops] == ["intake", "requirement-analyst", "tech-lead", "builder",
                                    "code-reviewer", "qa", "pipeline"]


def test_reviewer_that_always_rejects_stops_at_round_3(tmp_path):
    cfg, repo = project(tmp_path)
    item = asyncio.run(stages.Pipeline(cfg, scripted(review="VERDICT: changes\n1. no")).submit("x"))
    row = item_row(item)
    assert row[3:5] == ("waiting", 3)
    assert "No agreement after 3 rounds" in row[7]
    assert not merged(repo)


@pytest.mark.parametrize("qa, gate", [("VERDICT: fail\n1. GET /health: 500", "true"),
                                      ("VERDICT: pass", "false")])
def test_failing_qa_does_not_merge(tmp_path, qa, gate):
    cfg, repo = project(tmp_path, gate)
    item = asyncio.run(stages.Pipeline(cfg, scripted(qa=qa)).submit("x"))
    assert item_row(item)[3] == "waiting"
    assert not merged(repo)
