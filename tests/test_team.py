"""Team mode: one shared status database shows everyone's work, and Intake sees it."""
import asyncio

from pipeline import doctor, stages, status
from tests.test_stages import project, scripted


def test_items_carry_owner_project_and_step_summaries(tmp_path):
    cfg, _ = project(tmp_path)
    pipe = stages.Pipeline(cfg, scripted())
    pipe.owner = "priya@example.com"
    item = asyncio.run(pipe.submit("add a health endpoint"))
    row = status.item(item)
    assert row["owner"] == "priya@example.com" and row["project"] == "t"
    text = status.team_text("t", open_only=False)
    assert "priya@example.com" in text and "requirement-analyst" not in text.splitlines()[0]
    assert "app-knowledge: Recorded:" in text  # a step summary is visible


def test_intake_sees_teammates_work_in_flight(tmp_path):
    cfg, _ = project(tmp_path)
    status.create_item("other-1", "feature", "Search todos by text", "Build", None, "sam@example.com", "t")
    seen = {}
    base = scripted()

    async def run(cfg_, item, agent, prompt, **kw):
        if agent == "intake":
            seen["prompt"] = prompt
        return await base(cfg_, item, agent, prompt, **kw)

    asyncio.run(stages.Pipeline(cfg, run).submit("add text search"))
    assert "Search todos by text | sam@example.com | Build" in seen["prompt"]


def test_another_projects_items_stay_out(tmp_path):
    cfg, _ = project(tmp_path)
    status.create_item("x-1", "feature", "Unrelated", "Build", None, "a@b", "other-project")
    assert "Unrelated" not in status.team_text("t")


def test_status_database_precedence(monkeypatch):
    monkeypatch.setattr(status, "URL", "postgresql:///local")
    monkeypatch.delenv("FACTORY_DATABASE_URL", raising=False)
    status.use("postgresql://team-host/factory")
    assert status.URL == "postgresql://team-host/factory"
    monkeypatch.setenv("FACTORY_DATABASE_URL", "postgresql:///mine")
    status.use("postgresql://elsewhere/factory")
    assert status.URL == "postgresql:///mine"  # the variable wins, even one set after start by a project's env file


def test_doctor_names_each_gap(tmp_path, capsys):
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: api, path: ./api, stack: python, test: 'nosuchtool -q'}\n")
    (tmp_path / "api").mkdir()
    assert doctor.doctor(str(tmp_path / "factory.yaml")) == 1
    out = capsys.readouterr().out
    assert "is not a git repository" in out and "problem(s) to fix first" in out


def test_init_sets_up_status_and_knowledge(tmp_path, capsys):
    from pipeline import cli, config
    (tmp_path / "factory.yaml").write_text("project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true'}\n")
    assert cli.init(config.load(tmp_path / "factory.yaml")) == 0
    assert "App Knowledge (files)" in capsys.readouterr().out


def test_doctor_finds_test_scripts_in_the_repo(tmp_path, capsys):
    import subprocess
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: api, path: ./api, stack: python, test: scripts/test.sh, run: scripts/gone.sh}\n")
    (tmp_path / "api" / "scripts").mkdir(parents=True)
    (tmp_path / "api" / "scripts" / "test.sh").write_text("true\n")
    subprocess.run(["git", "init", "-q", str(tmp_path / "api")], check=True)
    doctor.doctor(str(tmp_path / "factory.yaml"))
    out = capsys.readouterr().out
    assert "scripts/test.sh not found" not in out and "scripts/gone.sh not found in the repo" in out
