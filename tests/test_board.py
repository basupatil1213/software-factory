"""The GitHub front door, against a fake board that records what would be sent."""
import asyncio

from pipeline import board as gh_board
from pipeline import stages, status
from tests.test_stages import project, scripted


class FakeBoard:
    def __init__(self):
        self.stages, self.comments, self.reacts, self.issues = [], {}, {}, []

    def open(self, title, body):
        self.issues.append(title)
        return 7

    def add(self, issue):
        self.issues.append(issue)

    def stage(self, issue, stage):
        self.stages.append(stage)

    def comment(self, issue, body):
        cid = 1000 + len(self.comments)
        self.comments[cid] = body
        return cid

    def reactions(self, comment_id):
        return self.reacts.get(comment_id, [])


def test_card_follows_stages_and_every_handoff_is_posted(tmp_path):
    cfg, _ = project(tmp_path)
    board = FakeBoard()
    item = asyncio.run(stages.Pipeline(cfg, scripted(), board).submit("add a health endpoint"))
    assert board.stages == ["Intake", "Requirement", "Solution", "Trust", "Plan", "Build", "QA", "Done"]
    assert status.item(item)["issue"] == 7
    handoffs = [b for b in board.comments.values() if b.startswith("**")]
    assert [h.split("**")[1] for h in handoffs] == [
        "intake → requirement-analyst", "vision-reviewer → requirement-analyst",
        "requirement-analyst → security-reviewer", "security-reviewer → vision-reviewer",
        "vision-reviewer → tech-lead", "solution-architect → architecture-reviewer",
        "architecture-reviewer → solution-architect", "product-designer → design-reviewer",
        "design-reviewer → product-designer", "security-reviewer → tech-lead", "tech-lead → builder",
        "builder → qa", "qa → code-reviewer", "code-reviewer → pipeline", "app-knowledge → done"]
    assert all("React 👍 or 👎" in h for h in handoffs)


def test_waiting_goes_to_its_column_with_the_question(tmp_path):
    cfg, _ = project(tmp_path)
    board = FakeBoard()
    asyncio.run(stages.Pipeline(cfg, scripted(review="VERDICT: changes"), board).submit("x", issue=12))
    assert board.issues == [12]
    assert board.stages[-1] == "Waiting on you"
    assert any(b.startswith("**Waiting on you.** No agreement after 3 rounds") for b in board.comments.values())


def test_thumbs_down_lands_in_feedback_once(tmp_path):
    cfg, _ = project(tmp_path)
    board = FakeBoard()
    item = asyncio.run(stages.Pipeline(cfg, scripted(), board).submit("x"))
    with status.connect() as c:
        hid, cid = c.execute("SELECT id, comment_id FROM factory.handoffs WHERE item_id=%s AND from_agent='code-reviewer'",
                             (item,)).fetchone()
    board.reacts[cid] = [("-1", "me"), ("eyes", "me")]
    assert gh_board.sync_ratings(board, status) == 1
    assert gh_board.sync_ratings(board, status) == 0
    with status.connect() as c:
        assert c.execute("SELECT rating, signal FROM factory.feedback WHERE handoff_id=%s", (hid,)).fetchall() == \
            [(-1, "reaction:me:-1")]


def test_second_submit_for_the_same_issue_is_skipped(tmp_path):
    cfg, _ = project(tmp_path)
    pipe = stages.Pipeline(cfg, scripted(), FakeBoard())
    assert asyncio.run(pipe.submit("add a health endpoint", issue=7))
    assert asyncio.run(pipe.submit("add a health endpoint", issue=7)) is None


def test_agent_text_cannot_mention_people():
    assert "@​someone" in gh_board.handoff_comment("qa", "pipeline", None, "x.md", "ping @someone")


def test_a_failing_board_never_stops_the_work(tmp_path):
    class DownBoard(FakeBoard):
        def __getattribute__(self, name):
            if name in ("open", "add", "stage", "comment"):
                def fail(*a, **k):
                    raise RuntimeError("API rate limit exceeded")
                return fail
            return object.__getattribute__(self, name)

    cfg, repo = project(tmp_path)
    item = asyncio.run(stages.Pipeline(cfg, scripted(), DownBoard()).submit("add a health endpoint"))
    assert status.item(item)["state"] == "done", status.item(item)["question"]


def test_sync_resumes_a_waiting_item_from_an_answer_comment(tmp_path, monkeypatch):
    from pipeline import cli
    from tests.test_stages import owner_aware

    class AnsweringBoard(FakeBoard):
        replies = []

        def setup(self):
            pass

        def new_issues(self, known):
            return []

        def answers(self, issue):
            return self.replies

    cfg, repo = project(tmp_path)
    board = AnsweringBoard()
    run = owner_aware(quick="VERDICT: stop")
    item = asyncio.run(stages.Pipeline(cfg, run, board).submit("add a health endpoint"))
    assert status.item(item)["state"] == "waiting"
    monkeypatch.setattr(cli, "make_board", lambda cfg: board)
    real = stages.Pipeline
    monkeypatch.setattr(stages, "Pipeline", lambda cfg, board=None: real(cfg, run, board))
    cli.sync(cfg)                       # no answer yet: still waiting
    assert status.item(item)["state"] == "waiting"
    board.replies = [(5001, "Build it anyway.")]
    cli.sync(cfg)
    assert status.item(item)["state"] == "done", status.item(item)["question"]
    board.replies = [(5001, "Build it anyway.")]
    cli.sync(cfg)                       # the same comment is not used twice (the item is done anyway)
    assert status.item(item)["answered_comment"] == 5001

