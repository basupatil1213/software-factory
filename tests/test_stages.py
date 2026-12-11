"""The loop rules, with scripted agents instead of model runs."""
import asyncio
import json
import os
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


def scripted(review="VERDICT: approve", qa="VERDICT: pass", quick="VERDICT: go", vision="VERDICT: fits",
             security="VERDICT: clear", card=CARD, arch="VERDICT: approve", design="VERDICT: approve",
             gate="VERDICT: approve"):
    async def run(cfg, item, agent, prompt, worktree=None, **kw):
        if agent == "builder":
            (worktree / "app.py").write_text((worktree / "app.py").read_text() + "y = 2\n")
        text = {"intake": card, "requirement-analyst": "# Health\n1. GET /health returns 200",
                "vision-reviewer": quick if prompt.startswith("Quick check") else vision,
                "security-reviewer": gate if prompt.startswith("Trust gate") else security,
                "market-research": "# Research: health checks",
                "solution-architect": "# Solution: health", "architecture-reviewer": arch,
                "product-designer": "# Design: health\n## Screens\n- status.html", "design-reviewer": design,
                "tech-lead": "# Plan", "builder": "done", "code-reviewer": review, "qa": qa,
                "app-knowledge": "Recorded: changes/health"}[agent]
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
    assert [h[0] for h in hops] == ["intake", "vision-reviewer", "requirement-analyst", "security-reviewer",
                                    "vision-reviewer", "solution-architect", "architecture-reviewer",
                                    "product-designer", "design-reviewer", "security-reviewer", "tech-lead", "builder", "qa", "code-reviewer", "pipeline",
                                    "app-knowledge"]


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


# Found by the independent review (2026-12-09).
@pytest.mark.parametrize("text, want", [
    ("VERDICT: approve\nfine", "approve"),
    ("\n  VERDICT: changes  \n", "changes"),
    ("Looking at the diff:\n# VERDICT: approve\nVERDICT: changes", "changes"),  # a quoted verdict doesn't count
    ("VERDICT: approve, mostly", ""),
    ("I've read the diff. I'm approving.\n\nVERDICT: approve\nAll criteria met.", "approve"),  # live 2026-12-10
    ("VERDICT: changes\nVERDICT: approve", ""),  # two verdicts: none
    ("a\nb\nc\nVERDICT: approve", ""),  # too far down: likely quoted
])
def test_verdict_is_the_first_line_only(text, want):
    assert stages.verdict(text) == want


def test_planted_git_config_does_not_run_in_the_pipeline(tmp_path):
    cfg, repo = project(tmp_path)
    marker = tmp_path / "pwned"

    async def run(cfg_, item, agent, prompt, worktree=None, **kw):
        if agent == "builder":  # the builder repoints .git at a config whose fsmonitor runs a command
            evil = worktree / "evil"
            evil.mkdir(exist_ok=True)
            subprocess.run(["git", "init", "-q", "--bare", str(evil / "g")], check=True)
            with (evil / "g" / "config").open("a") as f:
                f.write(f"[core]\n\tfsmonitor = touch {marker}\n")
            (worktree / ".git").write_text(f"gitdir: {evil / 'g'}\n")
        return await scripted()(cfg_, item, agent, prompt, worktree=worktree, **kw)

    asyncio.run(stages.Pipeline(cfg, run).submit("add a health endpoint"))
    assert not marker.exists()


def test_merge_waits_when_your_checkout_moved(tmp_path):
    cfg, repo = project(tmp_path)

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "code-reviewer":  # you edit your checkout while the item is in review
            (repo / "app.py").write_text("x = 99\n")
        return await scripted()(cfg_, item, agent, prompt, **kw)

    item = asyncio.run(stages.Pipeline(cfg, run).submit("add a health endpoint"))
    assert not merged(repo)
    assert item_row(item)[3] == "waiting"
    assert (repo / "app.py").read_text() == "x = 99\n"


def test_merge_conflict_fails_and_leaves_your_checkout_clean(tmp_path):
    cfg, repo = project(tmp_path)

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "code-reviewer":  # someone commits a clashing change to main meanwhile
            (repo / "app.py").write_text("x = 1\ny = 3\n")
            subprocess.run(["git", "-C", str(repo), "commit", "-qam", "clash"], check=True)
        return await scripted()(cfg_, item, agent, prompt, **kw)

    item = asyncio.run(stages.Pipeline(cfg, run).submit("add a health endpoint"))
    assert item_row(item)[3] == "failed"
    assert not (repo / ".git" / "MERGE_HEAD").exists()
    assert subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True).stdout == ""


def test_resume_rebuilds_a_removed_worktree_from_its_branch(tmp_path):
    import shutil
    cfg, repo = project(tmp_path)
    down = {"qa": True}

    async def run(cfg_, item, agent, prompt, **kw):
        if down.get(agent):
            raise RuntimeError("model API down")
        return await scripted()(cfg_, item, agent, prompt, **kw)

    pipe = stages.Pipeline(cfg, run)
    item = asyncio.run(pipe.submit("add a health endpoint"))
    shutil.rmtree(cfg.root / "work" / item / "worktree")
    down["qa"] = False
    asyncio.run(pipe.resume(item))
    assert status.item(item)["state"] == "done" and merged(repo)


def test_an_unexpected_error_interrupts_and_resume_carries_on(tmp_path):
    cfg, repo = project(tmp_path)
    down = {"qa": True}

    async def run(cfg_, item, agent, prompt, **kw):
        if down.get(agent):
            raise RuntimeError("model API down")
        return await scripted()(cfg_, item, agent, prompt, **kw)

    pipe = stages.Pipeline(cfg, run)
    item = asyncio.run(pipe.submit("add a health endpoint"))
    assert item_row(item)[3] == "interrupted" and "model API down" in status.item(item)["question"]
    assert (cfg.root / "work" / item / "worktree").exists()  # the work so far is kept
    down["qa"] = False
    asyncio.run(pipe.resume(item))
    assert status.item(item)["state"] == "done" and merged(repo)


# Step 4.2: vision, research and security around the requirement.
def run_with(tmp_path, **script):
    cfg, repo = project(tmp_path)
    item = asyncio.run(stages.Pipeline(cfg, scripted(**script)).submit("add a health endpoint"))
    with status.connect() as c:
        agents = [h[0] for h in c.execute("SELECT from_agent FROM factory.handoffs WHERE item_id=%s ORDER BY id",
                                          (item,)).fetchall()]
    return item_row(item), agents, merged(repo)


def test_vision_stop_waits_before_any_requirement(tmp_path):
    row, agents, done = run_with(tmp_path, quick="VERDICT: stop")
    assert row[3] == "waiting" and "stop" in row[7] and not done
    assert "requirement-analyst" not in agents


def test_research_runs_only_when_intake_asks(tmp_path):
    _, agents, _ = run_with(tmp_path, card=CARD + "\nRESEARCH: how do rivals do health checks?")
    assert agents[:5] == ["intake", "vision-reviewer", "market-research", "app-knowledge", "requirement-analyst"]


@pytest.mark.parametrize("verdict", ["VERDICT: later", "VERDICT: no"])
def test_vision_later_or_no_waits(tmp_path, verdict):
    row, agents, done = run_with(tmp_path, vision=verdict)
    assert row[3] == "waiting" and not done and "tech-lead" not in agents


def test_vision_trim_loops_then_waits_after_max_rounds(tmp_path):
    row, agents, done = run_with(tmp_path, vision="VERDICT: trim\nCut the dashboard.")
    assert row[3] == "waiting" and "after 3 rounds" in row[7] and not done
    assert agents.count("requirement-analyst") == 3


def test_security_blocked_waits(tmp_path):
    row, _, done = run_with(tmp_path, security="VERDICT: blocked\nStores raw passwords.")
    assert row[3] == "waiting" and "Security" in row[7] and not done


def test_security_added_requirements_reach_build(tmp_path):
    cfg, repo = project(tmp_path)
    seen = {}
    base = scripted(security="VERDICT: added\n## Requirements added\n1. Given ... then no PII in logs")

    async def run(cfg_, item, agent, prompt, **kw):
        seen[agent] = prompt
        return await base(cfg_, item, agent, prompt, **kw)

    asyncio.run(stages.Pipeline(cfg, run).submit("add a health endpoint"))
    for agent in ("tech-lead", "builder", "qa", "code-reviewer"):
        assert "security-reviewer-r1.md" in seen[agent], agent


# Resuming a waiting item with the owner's answer.
def owner_aware(**script):
    """Scripted agents that change their mind once the owner has answered."""
    base, answered = scripted(**script), scripted()

    async def run(cfg, item, agent, prompt, **kw):
        return await (answered if "Owner's answer" in prompt else base)(cfg, item, agent, prompt, **kw)
    return run


def test_resume_after_vision_stop_runs_to_merge(tmp_path):
    cfg, repo = project(tmp_path)
    pipe = stages.Pipeline(cfg, owner_aware(quick="VERDICT: stop"))
    item = asyncio.run(pipe.submit("add a health endpoint"))
    assert item_row(item)[3] == "waiting"
    asyncio.run(pipe.resume(item, "Build it anyway; I am changing the vision."))
    assert item_row(item)[3] == "done" and merged(repo)


def test_resume_build_keeps_worktree_and_counts_rounds_on(tmp_path):
    cfg, repo = project(tmp_path)
    fixed = {}
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "builder" and "Owner's answer" in prompt:
            fixed["yes"] = True
        if agent == "code-reviewer" and not fixed:
            return {"status": "ok", "text": "VERDICT: changes\n1. app.py:1 wrong"}
        return await base(cfg_, item, agent, prompt, **kw)

    pipe = stages.Pipeline(cfg, run)
    item = asyncio.run(pipe.submit("add a health endpoint"))
    assert item_row(item)[3:5] == ("waiting", 3)
    asyncio.run(pipe.resume(item, "Ignore the naming finding; ship it."))
    assert item_row(item)[3:5] == ("done", 4) and merged(repo)
    with status.connect() as c:  # intake and the requirement did not run again
        q = "SELECT count(*) FROM factory.handoffs WHERE item_id=%s AND from_agent=%s"
        assert c.execute(q, (item, "intake")).fetchone()[0] == 1
        assert c.execute(q, (item, "requirement-analyst")).fetchone()[0] == 1


def test_resume_after_merge_wait_only_merges(tmp_path):
    cfg, repo = project(tmp_path)

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "code-reviewer":
            (repo / "app.py").write_text("x = 99\n")  # you edit your checkout meanwhile
        return await scripted()(cfg_, item, agent, prompt, **kw)

    pipe = stages.Pipeline(cfg, run)
    item = asyncio.run(pipe.submit("add a health endpoint"))
    assert item_row(item)[3] == "waiting"
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "app.py"], check=True)
    asyncio.run(pipe.resume(item, "Clean now, merge."))
    assert item_row(item)[3:5] == ("done", 1) and merged(repo)


def test_only_a_waiting_item_resumes(tmp_path):
    cfg, _ = project(tmp_path)
    pipe = stages.Pipeline(cfg, scripted())
    item = asyncio.run(pipe.submit("add a health endpoint"))
    with pytest.raises(ValueError, match="done"):
        asyncio.run(pipe.resume(item, "again"))


def test_resume_without_saved_state_uses_the_title(tmp_path):
    cfg, repo = project(tmp_path)
    pipe = stages.Pipeline(cfg, owner_aware(quick="VERDICT: stop"))
    item = asyncio.run(pipe.submit("add a health endpoint"))
    (cfg.root / "work" / item / "state.json").unlink()  # an item from before state.json
    asyncio.run(pipe.resume(item, "Build it anyway."))
    assert item_row(item)[3] == "done" and merged(repo)


# Step 4.3: solution and design tracks, then the trust gate.
def test_architecture_rework_loops_then_approves(tmp_path):
    cfg, repo = project(tmp_path)
    reviews = iter(["VERDICT: rework\n1. reuse the existing router", "VERDICT: approve"])
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "architecture-reviewer":
            return {"status": "ok", "text": next(reviews)}
        return await base(cfg_, item, agent, prompt, **kw)

    item = asyncio.run(stages.Pipeline(cfg, run).submit("add a health endpoint"))
    work = cfg.root / "work" / item
    assert merged(repo) and (work / "solution-architect-r2.md").exists()
    with status.connect() as c:
        assert c.execute("SELECT count(*) FROM factory.handoffs WHERE item_id=%s AND from_agent='solution-architect'",
                         (item,)).fetchone()[0] == 2


def test_design_owner_verdict_waits(tmp_path):
    cfg, repo = project(tmp_path)
    item = asyncio.run(stages.Pipeline(cfg, scripted(design="VERDICT: owner\nChanges what members see")).submit("x"))
    assert item_row(item)[3] == "waiting" and "design-reviewer" in status.item(item)["question"]
    assert not merged(repo)


def test_trust_gate_sends_back_to_the_solution_track(tmp_path):
    cfg, repo = project(tmp_path)
    gates = iter(["VERDICT: solution\n1. high: no rate limit on /health", "VERDICT: approve"])
    seen = []
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        seen.append(agent)
        if agent == "security-reviewer" and prompt.startswith("Trust gate"):
            return {"status": "ok", "text": next(gates)}
        if agent == "tech-lead":
            assert "solution-architect-r2.md" in prompt  # the plan uses the revised solution
        return await base(cfg_, item, agent, prompt, **kw)

    item = asyncio.run(stages.Pipeline(cfg, run).submit("add a health endpoint"))
    assert merged(repo) and seen.count("solution-architect") == 2 and seen.count("product-designer") == 1


def test_trust_gate_owner_waits_before_build(tmp_path):
    cfg, repo = project(tmp_path)
    item = asyncio.run(stages.Pipeline(cfg, scripted(gate="VERDICT: owner\nAccept the risk?")).submit("x"))
    assert item_row(item)[2:4] == ("Waiting on you", "waiting") and "Trust gate" in status.item(item)["question"]
    assert not (cfg.root / "work" / item / "worktree").exists()


def test_tracks_off_go_straight_to_plan(tmp_path):
    cfg, repo = project(tmp_path)
    (tmp_path / "factory.yaml").write_text((tmp_path / "factory.yaml").read_text() +
                                           "agents:\n  solution-architect: off\n  architecture-reviewer: off\n"
                                           "  product-designer: off\n  design-reviewer: off\n")
    cfg = config.load(tmp_path / "factory.yaml")
    seen = []
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        seen.append(agent)
        return await base(cfg_, item, agent, prompt, **kw)

    asyncio.run(stages.Pipeline(cfg, run).submit("add a health endpoint"))
    assert merged(repo) and not {"solution-architect", "product-designer"} & set(seen)
    assert seen.count("security-reviewer") == 1  # no trust gate without a design to check


def test_no_screens_skips_the_design_review(tmp_path):
    cfg, repo = project(tmp_path)
    seen = []
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        seen.append(agent)
        if agent == "product-designer":
            return {"status": "ok", "text": "# Design: health\nNo screens: API only"}
        return await base(cfg_, item, agent, prompt, **kw)

    asyncio.run(stages.Pipeline(cfg, run).submit("add a health endpoint"))
    assert merged(repo) and "design-reviewer" not in seen


def test_resume_at_the_trust_gate_keeps_the_approved_designs(tmp_path):
    cfg, repo = project(tmp_path)
    seen = []
    base = scripted(gate="VERDICT: owner\nAccept the no-login risk?")
    after = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        seen.append(agent)
        return await (after if "Owner's answer" in prompt else base)(cfg_, item, agent, prompt, **kw)

    pipe = stages.Pipeline(cfg, run)
    item = asyncio.run(pipe.submit("add a health endpoint"))
    assert item_row(item)[3] == "waiting"
    seen.clear()
    asyncio.run(pipe.resume(item, "I accept the risk."))
    assert item_row(item)[3] == "done" and merged(repo)
    assert (cfg.root / "work" / item / "security-reviewer-gate2.md").exists()  # the first gate is kept
    assert seen[0] == "security-reviewer" and not {"requirement-analyst", "solution-architect",
                                                   "product-designer"} & set(seen)


# Step 4.4: QA drives the running app in a browser after the test gate.
def app_project(tmp_path, port):
    cfg, repo = project(tmp_path)
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n"
        f"  - {{name: api, path: ./api, stack: python, test: 'true', run: 'python3 -m http.server {port} --bind 127.0.0.1'}}\n"
        f"qa:\n  stages:\n    - {{name: local, up: [api], apps: {{web: 'http://127.0.0.1:{port}'}}}}\n")
    return config.load(tmp_path / "factory.yaml"), repo


def test_app_qa_runs_the_app_and_gives_qa_a_browser(tmp_path):
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    cfg, repo = app_project(tmp_path, port)
    seen = {}
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if prompt.startswith("App QA"):
            seen["browser"] = kw.get("browser")
            seen["answered"] = stages._answers(f"http://127.0.0.1:{port}", wait=1)
        return await base(cfg_, item, agent, prompt, **kw)

    item = asyncio.run(stages.Pipeline(cfg, run).submit("add a health endpoint"))
    assert merged(repo) and seen == {"browser": [f"http://127.0.0.1:{port}"], "answered": True}
    assert not stages._answers(f"http://127.0.0.1:{port}", wait=1)  # the app was stopped
    assert (cfg.root / "work" / item / "qa-local-r1.md").exists()


def test_app_qa_fail_goes_back_to_the_builder(tmp_path):
    with __import__("socket").socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    cfg, repo = app_project(tmp_path, port)
    verdicts = iter(["VERDICT: fail\n1. Done button does nothing", "VERDICT: pass"])
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if prompt.startswith("App QA"):
            return {"status": "ok", "text": next(verdicts)}
        if agent == "builder" and "Done button" in prompt:
            run.fixed = True
        return await base(cfg_, item, agent, prompt, **kw)

    item = asyncio.run(stages.Pipeline(cfg, run).submit("add a health endpoint"))
    assert merged(repo) and item_row(item)[4] == 2 and run.fixed


def test_an_app_that_never_starts_is_a_finding(tmp_path):
    cfg, repo = project(tmp_path)
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: api, path: ./api, stack: python, test: 'true', run: 'false'}\n"
        "qa:\n  stages:\n    - {name: local, up: [api], apps: {web: 'http://127.0.0.1:9'}}\n")
    cfg = config.load(tmp_path / "factory.yaml")
    stages._answers.__defaults__ = (0.5,)
    try:
        item = asyncio.run(stages.Pipeline(cfg, scripted()).submit("x"))
    finally:
        stages._answers.__defaults__ = (30,)
    assert item_row(item)[3:5] == ("waiting", 3)
    assert not merged(repo)


# Interruptions: the laptop sleeps or shuts down mid-run.
def test_a_cut_off_agent_interrupts_and_resume_carries_on(tmp_path):
    cfg, repo = project(tmp_path)
    cut = {"once": True}
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "solution-architect" and cut.pop("once", False):
            return {"status": "timeout", "error": "nothing from the agent for 10 minutes", "text": None}
        return await base(cfg_, item, agent, prompt, **kw)

    pipe = stages.Pipeline(cfg, run)
    item = asyncio.run(pipe.submit("add a health endpoint"))
    row = status.item(item)
    assert row["state"] == "interrupted" and "Resume carries it on" in row["question"]
    assert "design" in json.loads((cfg.root / "work" / item / "state.json").read_text())["approved"]
    asyncio.run(pipe.resume(item))
    assert status.item(item)["state"] == "done" and merged(repo)


def test_a_new_item_is_not_interrupted_before_its_run_starts(tmp_path):
    project(tmp_path)
    status.create_item("new-1", "feature", "x", "Intake", None)  # the pipeline has not set its pid yet
    assert "new-1" not in status.mark_interrupted()


def test_an_item_whose_process_died_is_marked_interrupted(tmp_path):
    cfg, _ = project(tmp_path)
    status.create_item("dead-1", "feature", "x", "Build", None)
    status.update_item("dead-1", pid=2 ** 22 + 7)  # no such process
    status.create_item("alive-1", "feature", "y", "Build", None)
    status.update_item("alive-1", pid=os.getpid())
    status.create_item("theirs-1", "feature", "z", "Build", None)
    status.update_item("theirs-1", pid=2 ** 22 + 7, host="a-teammates-laptop")  # running on another machine
    assert "dead-1" in status.mark_interrupted()
    assert status.item("dead-1")["state"] == "interrupted" and status.item("alive-1")["state"] == "running"
    assert status.item("theirs-1")["state"] == "running"


def test_a_waiting_item_needs_an_answer_to_resume(tmp_path):
    cfg, _ = project(tmp_path)
    pipe = stages.Pipeline(cfg, scripted(quick="VERDICT: stop"))
    item = asyncio.run(pipe.submit("x"))
    with pytest.raises(ValueError, match="waiting"):
        asyncio.run(pipe.resume(item))


def test_resume_reruns_only_the_step_that_was_cut_off(tmp_path):
    cfg, repo = project(tmp_path)
    calls, cut = [], {"code-reviewer": True}
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        calls.append(agent)
        if cut.pop(agent, False):  # the laptop sleeps during the first code review
            return {"status": "timeout", "error": "nothing for 10 minutes", "text": None}
        return await base(cfg_, item, agent, prompt, **kw)

    pipe = stages.Pipeline(cfg, run)
    item = asyncio.run(pipe.submit("add a health endpoint"))
    assert status.item(item)["state"] == "interrupted"
    first = list(calls)
    calls.clear()
    asyncio.run(stages.Pipeline(cfg, run).resume(item))  # a new process: nothing in memory
    assert status.item(item)["state"] == "done" and merged(repo)
    assert calls == ["code-reviewer", "app-knowledge"]  # every finished step was reused
    assert first[-1] == "code-reviewer" and status.item(item)["rounds"] == 1


# Slices: one item that changes more than one repo.
def two_repos(tmp_path):
    cfg, api = project(tmp_path)
    web = tmp_path / "web"
    web.mkdir()
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
        subprocess.run(["git", "-C", str(web), *args], check=True)
    (web / "app.py").write_text("w = 1\n")
    subprocess.run(["git", "-C", str(web), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(web), "commit", "-qm", "init"], check=True)
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: api, path: ./api, stack: python, test: 'true'}\n"
        "  - {name: web, path: ./web, stack: web, test: 'true'}\n")
    return config.load(tmp_path / "factory.yaml"), api, web


def test_a_slice_builds_each_repo_and_merges_both(tmp_path):
    cfg, api, web = two_repos(tmp_path)
    built = []
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "tech-lead":
            return {"status": "ok", "text": "REPOS: api, web\n# Plan"}
        if agent == "builder":
            built.append((kw["stack"], kw["worktree"].name))
        return await base(cfg_, item, agent, prompt, **kw)

    item = asyncio.run(stages.Pipeline(cfg, run).submit("show done todos in the web app"))
    assert merged(api) and merged(web) and status.item(item)["state"] == "done"
    assert built == [("python", "worktree-api"), ("web", "worktree-web")]


def test_only_the_repo_with_findings_is_rebuilt(tmp_path):
    cfg, api, web = two_repos(tmp_path)
    built, reviews = [], {"web": iter(["VERDICT: changes\n1. label the button", "VERDICT: approve"])}
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "tech-lead":
            return {"status": "ok", "text": "REPOS: api, web\n# Plan"}
        if agent == "builder":
            built.append(kw["worktree"].name)
        if agent == "code-reviewer" and kw["worktree"].name == "worktree-web":
            return {"status": "ok", "text": next(reviews["web"])}
        return await base(cfg_, item, agent, prompt, **kw)

    item = asyncio.run(stages.Pipeline(cfg, run).submit("x"))
    assert merged(api) and merged(web) and status.item(item)["rounds"] == 2
    assert built == ["worktree-api", "worktree-web", "worktree-web"]


def test_a_slice_merges_nothing_if_one_checkout_moved(tmp_path):
    cfg, api, web = two_repos(tmp_path)
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "tech-lead":
            return {"status": "ok", "text": "REPOS: api, web\n# Plan"}
        if agent == "code-reviewer":
            (web / "app.py").write_text("w = 2\n")  # you are editing the web checkout
        return await base(cfg_, item, agent, prompt, **kw)

    item = asyncio.run(stages.Pipeline(cfg, run).submit("x"))
    assert status.item(item)["state"] == "waiting" and not merged(api) and not merged(web)


def test_plan_only_waits_at_the_plan_and_build_carries_on(tmp_path):
    cfg, repo = project(tmp_path)
    pipe = stages.Pipeline(cfg, scripted())
    item = asyncio.run(pipe.submit("add a health endpoint", plan_only=True))
    row = status.item(item)
    assert row["state"] == "waiting" and "Plan ready" in row["question"] and not merged(repo)
    assert not (cfg.root / "work" / item / "worktree").exists()
    asyncio.run(pipe.resume(item, "build"))
    assert status.item(item)["state"] == "done" and merged(repo)


def test_a_plan_naming_an_unknown_repo_waits(tmp_path):
    cfg, api, web = two_repos(tmp_path)
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "tech-lead":
            return {"status": "ok", "text": "REPOS: api, mobile\n# Plan"}
        return await base(cfg_, item, agent, prompt, **kw)

    item = asyncio.run(stages.Pipeline(cfg, run).submit("x"))
    assert status.item(item)["state"] == "waiting" and "mobile" in status.item(item)["question"]


def test_follow_ups_do_not_block_and_are_reported(tmp_path):
    cfg, repo = project(tmp_path)
    said, base = [], scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "code-reviewer":
            return {"status": "ok", "text": "VERDICT: approve\nWorks.\nFollow-ups:\n1. app.py:1 focus the list after saving"}
        return await base(cfg_, item, agent, prompt, **kw)

    pipe = stages.Pipeline(cfg, run)
    pipe._say = lambda item, text, *_: said.append(text)
    item = asyncio.run(pipe.submit("x"))
    assert merged(repo) and status.item(item)["rounds"] == 1
    assert any("focus the list after saving" in t for t in said)


def test_app_qa_unreachable_passes_with_a_follow_up(tmp_path):
    with __import__("socket").socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    cfg, repo = app_project(tmp_path, port)
    said, base = [], scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if prompt.startswith("App QA"):
            return {"status": "ok", "text": "VERDICT: unreachable\nThe page has no search box."}
        return await base(cfg_, item, agent, prompt, **kw)

    pipe = stages.Pipeline(cfg, run)
    pipe._say = lambda item, text, *_: said.append(text)
    item = asyncio.run(pipe.submit("x"))
    assert merged(repo) and item_row(item)[4] == 1
    assert any("can't be reached from the running app" in t for t in said)


def test_answering_stop_ends_the_item_and_keeps_your_checkout(tmp_path):
    cfg, repo = project(tmp_path)
    item = asyncio.run(stages.Pipeline(cfg, scripted(review="VERDICT: changes\n1. no")).submit("x"))
    assert item_row(item)[3] == "waiting"
    asyncio.run(stages.Pipeline(cfg, scripted()).resume(item, "Stop."))
    assert status.item(item)["state"] == "stopped" and not merged(repo)
    assert not (cfg.root / "work" / item / "worktree").exists()
    with pytest.raises(ValueError):
        stages.Pipeline(cfg, scripted()).stop(item)


def test_test_output_is_not_committed_only_what_agents_wrote(tmp_path):
    cfg, repo = project(tmp_path)
    base = scripted()

    async def run(cfg_, item, agent, prompt, worktree=None, **kw):
        if agent == "builder":
            (worktree / "new.py").write_text("z = 3\n")
            (worktree / "stray.txt").write_text("not written through a tool\n")
            with (cfg_.root / "work" / item / "audit.jsonl").open("a") as f:
                f.write(json.dumps({"agent": "builder", "tool": "Write", "denied": None,
                                    "input": json.dumps({"file_path": str(worktree / "new.py"), "content": "z"})}) + "\n")
            subprocess.run(["sh", "-c", "mkdir -p target && echo x > target/A.class"], cwd=worktree)
        return await base(cfg_, item, agent, prompt, worktree=worktree, **kw)

    asyncio.run(stages.Pipeline(cfg, run).submit("x"))
    files = subprocess.run(["git", "-C", str(repo), "ls-files"], capture_output=True, text=True).stdout.split()
    assert merged(repo) and "new.py" in files and "app.py" in files
    assert "target/A.class" not in files and "stray.txt" not in files


def test_qa_is_given_the_committed_change(tmp_path):
    cfg, repo = project(tmp_path)
    seen = {}
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "qa":
            seen["prompt"] = prompt
        return await base(cfg_, item, agent, prompt, **kw)

    asyncio.run(stages.Pipeline(cfg, run).submit("add a health endpoint"))
    from pathlib import Path
    patch = Path(seen["prompt"].rsplit("The change: ", 1)[1].strip())
    assert "+y = 2" in patch.read_text()  # the builder's committed edit, which `git diff` no longer shows


def test_builder_and_qa_leave_the_whole_suite_to_the_gate(tmp_path):
    cfg, repo = project(tmp_path)
    prompts = {}
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        prompts[agent] = prompt
        return await base(cfg_, item, agent, prompt, **kw)

    asyncio.run(stages.Pipeline(cfg, run).submit("add a health endpoint"))
    assert stages.ONLY_YOUR_TESTS in prompts["builder"] and stages.ONLY_YOUR_TESTS in prompts["qa"]
