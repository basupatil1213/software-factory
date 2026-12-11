"""The security fix path: triage first, then the bug path held to the brief, and nothing secret on the board."""
import asyncio
import sys

import pytest

from pipeline import stages, status
from tests.test_bugs import BUG_CARD, DIAG, SHOWS_BUG, agents, bug_project, bug_run
from tests.test_stages import merged

SEC_CARD = BUG_CARD.replace("TYPE: bug", "TYPE: security")
BRIEF = ("VERDICT: confirmed\n## Severity\nHigh: anyone can read x.\n## The fix must guarantee\n"
         "1. Given x, when read, then it is 2.\n## Contain now\nnone")


class Board:
    """Records what would go on a public issue."""
    def __init__(self):
        self.opened, self.comments = [], []

    def open(self, title, body):
        self.opened.append((title, body))
        return 7

    def add(self, issue): pass
    def stage(self, issue, stage): pass

    def comment(self, issue, text):
        self.comments.append(text)
        return len(self.comments)


def sec_run(brief=BRIEF, fix_checks=("VERDICT: approve",), calls=None, card=SEC_CARD):
    base, checks = bug_run(calls=calls), iter(fix_checks)

    async def run(cfg, item, agent, prompt, **kw):
        if calls is not None and agent in ("intake", "security-reviewer"):
            calls.append((agent, prompt))
        if agent == "intake":
            return {"status": "ok", "text": card}
        if agent == "security-reviewer" and prompt.startswith("Security issue"):
            return {"status": "ok", "text": brief}
        if agent == "security-reviewer" and prompt.startswith("Fix check"):
            return {"status": "ok", "text": next(checks)}
        return await base(cfg, item, agent, prompt, **kw)
    return run


def test_a_security_issue_is_triaged_then_fixed_and_checked(tmp_path):
    cfg, repo = bug_project(tmp_path)
    item = asyncio.run(stages.Pipeline(cfg, sec_run()).submit("anyone can read x"))
    assert merged(repo) and status.item(item)["state"] == "done"
    assert agents(item) == ["intake", "security-reviewer", "bug-investigator", "builder", "qa", "code-reviewer",
                            "security-reviewer", "pipeline", "app-knowledge"]


def test_the_brief_reaches_the_investigator_and_the_builder(tmp_path):
    cfg, repo = bug_project(tmp_path)
    calls = []
    asyncio.run(stages.Pipeline(cfg, sec_run(calls=calls)).submit("x"))
    prompts = dict((a, p) for a, p in calls)
    assert "security-reviewer-triage.md" in prompts["bug-investigator"]
    assert "Security requirements (must also be met)" in prompts["builder"]


def test_a_fix_the_security_check_rejects_goes_back_to_the_builder(tmp_path):
    cfg, repo = bug_project(tmp_path)
    calls = []
    run = sec_run(fix_checks=("VERDICT: changes\n1. app.py:1 the other read path is still open", "VERDICT: approve"),
                  calls=calls)
    item = asyncio.run(stages.Pipeline(cfg, run).submit("x"))
    builds = [p for a, p in calls if a == "builder"]
    assert merged(repo) and status.item(item)["rounds"] == 2 and "other read path" in builds[1]


def test_contain_waits_then_the_answer_goes_straight_to_diagnosis(tmp_path):
    cfg, repo = bug_project(tmp_path)
    calls = []
    run = sec_run(brief=BRIEF.replace("confirmed", "contain"), calls=calls)
    item = asyncio.run(stages.Pipeline(cfg, run).submit("x"))
    assert status.item(item)["state"] == "waiting" and "Contain this now" in status.item(item)["question"]
    asyncio.run(stages.Pipeline(cfg, run).resume(item, "Key rotated."))
    assert merged(repo)
    names = [a for a, _ in calls]
    assert names.count("intake") == 1 and names.count("security-reviewer") == 2  # triage once, fix check once


def test_no_risk_waits_for_you(tmp_path, no_notifications):
    cfg, repo = bug_project(tmp_path)
    item = asyncio.run(stages.Pipeline(cfg, sec_run(brief=BRIEF.replace("confirmed", "none"))).submit("x"))
    assert "no real risk" in status.item(item)["question"] and not merged(repo)
    assert len(no_notifications) == 1 and no_notifications[0][0].startswith("Waiting on you: ")


def test_submit_security_keeps_details_off_the_board(tmp_path, no_notifications):
    cfg, repo = bug_project(tmp_path)
    board = Board()
    secret = "the token is in the page source"
    item = asyncio.run(stages.Pipeline(cfg, sec_run(card=BUG_CARD), board=board).submit(secret, security=True))
    assert merged(repo)
    assert board.opened == [("Security issue", f"Details are kept off the board. Item `{item}`.")]
    assert not any(secret in c or "anyone can read" in c or "x is 1" in c for c in board.comments)
    assert any("security-reviewer" in c for c in board.comments)  # the steps still show
    assert status.item(item)["title"] == "Security issue"  # the shared team view shows nothing more
    assert no_notifications == [("Done: Security issue", "Details are in the dashboard.")]
    with status.connect() as c:
        assert not any(c.execute("SELECT summary FROM factory.handoffs WHERE item_id=%s AND summary IS NOT NULL",
                                 (item,)).fetchall())


def test_intake_finding_security_turns_the_board_quiet(tmp_path):
    cfg, repo = bug_project(tmp_path)
    board = Board()
    item = asyncio.run(stages.Pipeline(cfg, sec_run(), board=board).submit("x"))
    assert merged(repo)
    after_intake = board.comments[2:]  # started, intake's own card; then quiet
    assert all("Brief" not in c and "Severity" not in c and "High" not in c for c in after_intake)


def test_the_team_view_hides_a_security_items_question(tmp_path):
    cfg, repo = bug_project(tmp_path)
    item = asyncio.run(stages.Pipeline(cfg, sec_run(brief=BRIEF.replace("confirmed", "contain"))).submit("x"))
    text = status.team_text(cfg.project)
    assert item in text and "waiting on its owner" in text and "Contain" not in text


def test_open_access_allows_any_command_but_not_secrets_or_pushes(tmp_path):
    from pipeline.hooks import guard

    def check(cmd, open_):
        return guard.check("Bash", {"command": cmd}, cwd=tmp_path, write_roots=[tmp_path],
                           bash_allow=["git status"], any_command=open_)
    assert check("scripts/generate-baseline.sh && mvn -q test -Dtest=FooTest | tail", True) is None
    assert check("scripts/generate-baseline.sh", False).startswith("blocked: not an allowed command")
    for bad in ("cat .env", "git push origin main", "git -C repo push", "ls && gh pr create", "rm -rf /"):
        assert check(bad, True), bad


def test_access_must_be_strict_or_open(tmp_path):
    import pytest
    from pipeline import config
    base = "project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true'}\n"
    (tmp_path / "factory.yaml").write_text(base)
    assert config.load(tmp_path / "factory.yaml").access == "strict"
    (tmp_path / "factory.yaml").write_text(base + "sandbox: {access: open}\n")
    cfg = config.load(tmp_path / "factory.yaml")
    assert cfg.access == "open" and any("access is open" in w for w in cfg.warnings)
    (tmp_path / "factory.yaml").write_text(base + "sandbox: {access: all}\n")
    with pytest.raises(config.ConfigError, match="sandbox.access"):
        config.load(tmp_path / "factory.yaml")


@pytest.mark.skipif(sys.platform != "darwin", reason="the macOS secrets-only profile")
def test_full_access_command_reads_anything_but_secret_files(tmp_path):
    import subprocess
    from pipeline import sandbox
    (tmp_path / "notes.txt").write_text("plain")
    (tmp_path / "api-keys.txt").write_text("sk-123")
    def run(cmd):
        return subprocess.run(sandbox.secrets_only(cmd), shell=True, capture_output=True, text=True)
    assert run(f"cat {tmp_path}/notes.txt").stdout == "plain"
    leaked = run(f"cd {tmp_path} && cat a*-keys.txt")  # a glob the text check cannot see
    assert "sk-123" not in leaked.stdout and leaked.returncode != 0
    assert run(f"echo hi > {tmp_path}/out.txt").returncode == 0  # writes anywhere you can


def test_full_is_an_access_level(tmp_path):
    from pipeline import config
    (tmp_path / "factory.yaml").write_text("project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true'}\n"
                                           "sandbox: {access: full}\n")
    cfg = config.load(tmp_path / "factory.yaml")
    assert cfg.access == "full" and any("access is full" in w for w in cfg.warnings)
