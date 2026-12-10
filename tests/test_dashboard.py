"""The dashboard: live items, documents only from the item's folder, answers only with the page's token."""
import json
import subprocess
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

from claude_agent_sdk import TextBlock, ThinkingBlock, ToolUseBlock

from pipeline import dashboard, notify, runner, stages, status


@pytest.fixture
def site(tmp_path, monkeypatch):
    models = {"default": "claude-default-x", "agents": {"builder": "claude-sonnet-x"}}
    cfg = SimpleNamespace(project="demo", root=tmp_path, models=models,
                          model_for=lambda a, stack=None: models["agents"].get(a, models["default"]))
    (tmp_path / "work" / "i1").mkdir(parents=True)
    (tmp_path / "work" / "i1" / "builder-r1.md").write_text("VERDICT: done")
    (tmp_path / "secret.txt").write_text("not for the page")
    status.create_item("i1", "feature", "Add export", "Build", project="demo", owner=stages.owner())
    status.update_item("i1", state="waiting", question="Which format?", step="builder-r1")
    status.create_item("other", "feature", "Elsewhere", "Build", project="another")
    started = []
    monkeypatch.setattr(dashboard, "subprocess", SimpleNamespace(Popen=lambda cmd, **kw: started.append(cmd),
                                                                 STDOUT=subprocess.STDOUT))
    server = ThreadingHTTPServer(("127.0.0.1", 0), None)
    server.RequestHandlerClass = dashboard.handler(cfg, "/x/factory.yaml", "tok", server.server_port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", started
    server.shutdown()


def get(url):
    with urllib.request.urlopen(url) as r:
        return r.status, r.read().decode()


def post(url, **form):
    try:
        with urllib.request.urlopen(url + "/answer", data=urlencode(form).encode()) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_the_page_lists_this_projects_items_with_the_live_step(site):
    base, _ = site
    assert "tok" in get(base)[1]
    rows = json.loads(get(base + "/api/items")[1])["items"]
    assert [r["id"] for r in rows] == ["i1"] and rows[0]["step"] == "builder-r1" and rows[0]["question"] == "Which format?"


def test_documents_come_only_from_the_items_own_folder(site):
    base, _ = site
    assert get(base + "/doc/i1/builder-r1.md")[1] == "VERDICT: done"
    for bad in ("/doc/i1/..%2F..%2Fsecret.txt", "/doc/..%2Fsecret.txt/x.md", "/doc/i1/state.py"):
        with pytest.raises(urllib.error.HTTPError):
            get(base + bad)


def test_an_answer_needs_the_pages_token_and_carries_the_item_on(site):
    base, started = site
    assert post(base, token="wrong", item="i1", text="CSV") == 403
    assert post(base, token="tok", item="i1", text="CSV") == 202
    assert started[0][-3:] == ["/x/factory.yaml", "i1", "CSV"] and status.item("i1")["state"] == "running"
    assert post(base, token="tok", item="i1", text="again") == 409  # no longer waiting


def test_each_agent_shows_its_model(site):
    base, _ = site
    got = json.loads(get(base + "/api/agents")[1])["models"]
    assert got["builder"] == "claude-sonnet-x" and got["qa"] == "claude-default-x"
    assert json.loads(get(base + "/api/items")[1])["items"][0]["step_model"] == "claude-sonnet-x"


def test_the_live_feed_and_the_owners_name(site, tmp_path):
    base, _ = site
    status.remember(stages.owner(), "Ada Lovelace", "ada")
    status.remember(stages.owner(), None)  # a later run without a login keeps both
    row = json.loads(get(base + "/api/items")[1])["items"][0]
    assert (row["owner_name"], row["owner_github"], row["latest"]) == ("Ada Lovelace", "ada", None)
    live = tmp_path / "work" / "i1" / "live.jsonl"
    runner.feed(live, "builder", [ThinkingBlock("Tests first.", ""), TextBlock("Writing it."),
                                  ToolUseBlock("t1", "Read", {"file_path": "a.py"})])
    got = json.loads(get(base + "/api/live/i1")[1])
    assert [(x["kind"], x["text"][:11]) for x in got["lines"]] == [("think", "Tests first"), ("say", "Writing it."),
                                                                     ("tool", '{"file_path')]
    assert json.loads(get(base + "/api/items")[1])["items"][0]["latest"]["kind"] == "tool"
    runner.feed(live, "builder", [TextBlock("Done.")])
    assert [x["text"] for x in json.loads(get(base + f"/api/live/i1?after={got['next']}")[1])["lines"]] == ["Done."]
    assert json.loads(get(base + "/api/live/..")[1])["lines"] == []


def test_a_request_under_another_host_name_is_refused(site):
    base, _ = site
    req = urllib.request.Request(base + "/api/items", headers={"Host": "evil.example:80"})
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(req)


def test_a_slack_message_goes_only_where_the_config_names_a_webhook(monkeypatch, no_notifications):
    cfg = SimpleNamespace(notify={"desktop": False, "slack_webhook_env": "TEAM_HOOK"})
    notify.send(cfg, "Done: x", "PR")
    assert no_notifications == []
    monkeypatch.setenv("TEAM_HOOK", "https://hooks.example/1")
    notify.send(cfg, "Done: x", "PR")
    assert no_notifications == [("Done: x", "PR")]


def test_the_agents_panel_sums_the_last_days_runs_for_this_project(site):
    base, _ = site
    from datetime import datetime, timedelta, timezone
    t = datetime.now(timezone.utc)
    for item, cost in (("i1", 0.5), ("i1", 0.25), ("other", 9.0)):
        status.log_run(item_id=item, agent="builder", model="m", instructions_version="v", status="ok",
                       cost_usd=cost, started_at=t - timedelta(seconds=30))
    r = json.loads(get(base + "/api/agents")[1])
    assert r["agents"] == [{"agent": "builder", "runs": 2, "cost": 0.75, "seconds": pytest.approx(60, abs=5)}]
    assert r["spend"] == 0.75
