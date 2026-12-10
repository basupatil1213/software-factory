"""The bug path: diagnose, prove the bug with a failing test, then fix it. Agents are scripted."""
import asyncio
import subprocess
from pathlib import Path

from pipeline import config, stages, status
from tests.test_stages import CARD, item_row, merged, project, scripted
from tests.test_stages import two_repos

BUG_CARD = CARD.replace("TYPE: change", "TYPE: bug")
DIAG = ("REPOS: api\nCAUSE: app.py:1 sets x to 1\nDATA: none\nSECURITY: no\nROUTE: fix\nMISSING: none\n"
        "## Root cause\nx is 1.\n## Failing test\napi/tests/test_x.sh")
SHOWS_BUG = 'grep -q "x = 2" app.py\n'
RUNNER = 'for t in tests/*.sh; do [ -e "$t" ] || continue; sh "$t" || exit 1; done\n'


def bug_project(tmp_path):
    cfg, repo = project(tmp_path, gate="sh run_tests.sh")
    (repo / "run_tests.sh").write_text(RUNNER)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "test runner"], check=True)
    return cfg, repo


def bug_run(diags=(DIAG,), tests=(SHOWS_BUG,), builder=None, calls=None):
    """An investigator that writes tests[n] in round n, and a builder that fixes x."""
    base, rounds = scripted(card=BUG_CARD), {"n": 0}
    calls = calls if calls is not None else []

    async def run(cfg, item, agent, prompt, worktree=None, **kw):
        calls.append((agent, prompt))
        if agent == "bug-investigator":
            n = min(rounds["n"], len(tests) - 1)
            rounds["n"] += 1
            folder = Path(prompt.split("each round): ")[1].splitlines()[0]) / "api" / "tests"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "test_x.sh").write_text(tests[n])
            return {"status": "ok", "text": diags[min(n, len(diags) - 1)]}
        if agent == "builder":
            if builder:
                builder(worktree, prompt)
            else:
                (worktree / "app.py").write_text("x = 2\n")
            return {"status": "ok", "text": "done"}
        return await base(cfg, item, agent, prompt, worktree=worktree, **kw)
    return run


def agents(item):
    with status.connect() as c:
        return [r[0] for r in c.execute("SELECT from_agent FROM factory.handoffs WHERE item_id=%s ORDER BY id",
                                        (item,)).fetchall()]


def test_a_bug_is_proven_then_fixed_and_its_test_lands(tmp_path):
    cfg, repo = bug_project(tmp_path)
    item = asyncio.run(stages.Pipeline(cfg, bug_run()).submit("x shows 1, should be 2"))
    assert merged(repo) and item_row(item)[2:4] == ("Done", "done")
    assert agents(item) == ["intake", "bug-investigator", "builder", "qa", "code-reviewer", "pipeline", "app-knowledge"]
    assert (repo / "tests" / "test_x.sh").read_text() == SHOWS_BUG  # the proof stays as a regression test
    log = subprocess.run(["git", "-C", str(repo), "log", "--format=%s", "main"], capture_output=True, text=True).stdout
    assert "failing test for" in log


def test_a_test_that_passes_today_goes_back_to_the_investigator(tmp_path):
    cfg, repo = bug_project(tmp_path)
    calls = []
    item = asyncio.run(stages.Pipeline(cfg, bug_run(tests=("true\n", SHOWS_BUG), calls=calls)).submit("x"))
    prompts = [p for a, p in calls if a == "bug-investigator"]
    assert len(prompts) == 2 and "did not prove the bug" in prompts[1]
    assert merged(repo) and status.item(item)["state"] == "done"


def test_a_bug_never_proven_waits_and_nothing_is_built(tmp_path):
    cfg, repo = bug_project(tmp_path)
    calls = []
    item = asyncio.run(stages.Pipeline(cfg, bug_run(tests=("true\n",), calls=calls)).submit("x"))
    assert status.item(item)["state"] == "waiting" and "No failing test proved the bug" in status.item(item)["question"]
    assert "builder" not in [a for a, _ in calls] and not merged(repo)


def test_a_builder_that_edits_the_failing_test_is_sent_back(tmp_path):
    cfg, repo = bug_project(tmp_path)
    seen = []

    def builder(wt, prompt):
        seen.append(prompt)
        if len(seen) == 1:  # round 1: make the test pass by gutting it
            (wt / "tests" / "test_x.sh").write_text("true\n")
        else:  # round 2: put it back and fix the code
            (wt / "tests" / "test_x.sh").write_text(SHOWS_BUG)
            (wt / "app.py").write_text("x = 2\n")

    item = asyncio.run(stages.Pipeline(cfg, bug_run(builder=builder)).submit("x"))
    assert "failing test was changed" in seen[1]
    assert merged(repo) and status.item(item)["rounds"] == 2
    assert (repo / "tests" / "test_x.sh").read_text() == SHOWS_BUG


def test_bad_stored_data_waits_then_the_answer_carries_on_without_a_new_diagnosis(tmp_path):
    cfg, repo = bug_project(tmp_path)
    calls = []
    run = bug_run(diags=(DIAG.replace("DATA: none", "DATA: 12 todos saved with the wrong owner"),), calls=calls)
    item = asyncio.run(stages.Pipeline(cfg, run).submit("x"))
    assert status.item(item)["state"] == "waiting" and "Stored data went wrong" in status.item(item)["question"]
    asyncio.run(stages.Pipeline(cfg, run).resume(item, "Fix the code; I'll repair the 12 rows."))
    assert merged(repo) and [a for a, _ in calls].count("bug-investigator") == 1


def test_a_design_flaw_waits_for_you(tmp_path):
    cfg, repo = bug_project(tmp_path)
    item = asyncio.run(stages.Pipeline(cfg, bug_run(diags=(DIAG.replace("ROUTE: fix", "ROUTE: design"),))).submit("x"))
    assert "cause is in the design" in status.item(item)["question"] and not merged(repo)


def test_a_security_bug_gets_the_security_check_first(tmp_path):
    cfg, repo = bug_project(tmp_path)
    diag = DIAG.replace("SECURITY: no", "SECURITY: yes: anyone can read x")
    item = asyncio.run(stages.Pipeline(cfg, bug_run(diags=(diag,))).submit("x"))
    hops = agents(item)
    assert hops.index("security-reviewer") < hops.index("builder") and merged(repo)


def test_repo_tests_already_failing_stop_the_proof(tmp_path):
    cfg, repo = bug_project(tmp_path)
    (repo / "tests").mkdir()
    (repo / "tests" / "test_old.sh").write_text("false\n")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "broken"], check=True)
    item = asyncio.run(stages.Pipeline(cfg, bug_run()).submit("x"))
    assert "already fail" in status.item(item)["question"] and not merged(repo)


def test_a_fix_across_repos_goes_through_the_tech_lead(tmp_path):
    cfg, api, web = two_repos(tmp_path)
    (api / "run_tests.sh").write_text(RUNNER)
    subprocess.run(["git", "-C", str(api), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(api), "commit", "-qm", "runner"], check=True)
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: api, path: ./api, stack: python, test: 'sh run_tests.sh'}\n"
        "  - {name: web, path: ./web, stack: web, test: 'true'}\n")
    cfg = config.load(tmp_path / "factory.yaml")
    base = bug_run(diags=(DIAG.replace("REPOS: api", "REPOS: api, web"),))

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "tech-lead":
            return {"status": "ok", "text": "REPOS: api, web\n# Plan"}
        return await base(cfg_, item, agent, prompt, **kw)

    item = asyncio.run(stages.Pipeline(cfg, run).submit("x"))
    assert "tech-lead" in agents(item) and merged(api) and merged(web)


def test_none_with_a_reason_is_still_none():
    assert stages.empty("none. Search only reads") and stages.empty("None (no data)") and stages.empty(None)
    assert not stages.empty("12 rows saved with the wrong owner") and not stages.empty("nonexistent ids")


def test_data_none_with_a_reason_does_not_stop_the_fix(tmp_path):
    cfg, repo = bug_project(tmp_path)
    run = bug_run(diags=(DIAG.replace("DATA: none", "DATA: none. Search only reads, nothing stored is wrong"),))
    item = asyncio.run(stages.Pipeline(cfg, run).submit("x"))
    assert merged(repo) and status.item(item)["state"] == "done"


def test_a_new_round_starts_with_an_empty_test_folder(tmp_path):
    cfg, repo = bug_project(tmp_path)
    base = bug_run(tests=("true\n", SHOWS_BUG))
    rounds = {"n": 0}

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "bug-investigator":
            rounds["n"] += 1
            if rounds["n"] == 1:  # a stray file from the first round must not reach the repo
                folder = Path(prompt.split("): ")[1].splitlines()[0]) / "api" / "tests"
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "test_stray.sh").write_text("true\n")
        return await base(cfg_, item, agent, prompt, **kw)

    asyncio.run(stages.Pipeline(cfg, run).submit("x"))
    assert merged(repo) and not (repo / "tests" / "test_stray.sh").exists()


def test_a_report_about_tests_that_already_fail_goes_on_when_you_say_so(tmp_path):
    cfg, repo = bug_project(tmp_path)
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests" / "already.sh").write_text("exit 1\n")  # the suite is red on the base
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "red"], check=True)
    calls = []

    def fixes_both(worktree, prompt):
        (worktree / "app.py").write_text("x = 2\n")
        (worktree / "tests" / "already.sh").write_text("exit 0\n")

    run = bug_run(builder=fixes_both, calls=calls)
    item = asyncio.run(stages.Pipeline(cfg, run).submit("the suite is red"))
    assert status.item(item)["state"] == "waiting" and "already red" in status.item(item)["question"]
    asyncio.run(stages.Pipeline(cfg, run).resume(item, "Already red: that is the report."))
    assert merged(repo) and status.item(item)["state"] == "done"
    assert [a for a, _ in calls].count("bug-investigator") == 1  # the diagnosis was kept, not redone
