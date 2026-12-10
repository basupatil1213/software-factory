import textwrap

import pytest

from pipeline import config

BASE = """
project: t
repos:
  - {name: api, path: ., stack: python, test: pytest}
"""


def write(tmp_path, extra=""):
    p = tmp_path / "factory.yaml"
    p.write_text(BASE + textwrap.dedent(extra))
    return p


@pytest.mark.parametrize("extra, error", [
    ("agents:\n  tech-lead: off\n", "core agent"),
    ("agents:\n  security-reviewer: off\n", "risk_accepted"),
    ("agents:\n  product-designer: off\n", "design-reviewer: on while product-designer is off"),
    ("agents:\n  vison-reviewer: off\n", "unknown agent"),
    ("models:\n  default: gpt-5\n", "unknown model"),
    ("front_door:\n  board: github\n  repo: x\n  project: 1\n", "owner/name"),
    ("front_door:\n  board: github\n  repo: a/b\n", "project number"),
    ("front_door:\n  board: jira\n", "not supported yet"),
])
def test_rejects(tmp_path, extra, error):
    with pytest.raises(config.ConfigError, match=error):
        config.load(write(tmp_path, extra))


def test_paths_follow_agents(tmp_path):
    cfg = config.load(write(tmp_path, """
        agents:
          product-designer: off
          design-reviewer: off
          security-reviewer: {on: false, risk_accepted: true}
          vision-reviewer: {on: false, instead: you}
          solution-architect: {on: false, instead: you}
          architecture-reviewer: off
    """))
    feature = config.paths(cfg)["Feature"]
    assert feature == ["Intake", "Requirement", "Solution(you)", "Plan", "Build", "QA(local)", "Release"]
    assert cfg.max_rounds == 3


def test_model_for(tmp_path):
    cfg = config.load(write(tmp_path, "models:\n  builders: {python: claude-opus-5-5}\n"))
    assert cfg.model_for("intake") == "claude-haiku-5-5"
    assert cfg.model_for("builder", "python") == "claude-opus-5-5"
    assert cfg.model_for("builder", "swift-ios") == "claude-sonnet-5-5"


def test_any_stack_loads_and_one_without_a_guide_gets_the_general_builder(tmp_path):
    (tmp_path / "factory.yaml").write_text("project: t\nrepos:\n  - {name: a, path: ., stack: cobol, test: 'true'}\n")
    cfg = config.load(tmp_path / "factory.yaml")
    assert any("general builder" in w and "factory-stacks/cobol/builder.md" in w for w in cfg.warnings)


def test_java_gets_maven_hosts_and_finish_and_docker_are_read(tmp_path):
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: a, path: ., stack: java, test: 'true'}\n"
        "sandbox: {docker: true}\nfinish: {mode: pr, account: someone}\n")
    cfg = config.load(tmp_path / "factory.yaml")
    assert "repo.maven.apache.org" in cfg.allowed_domains and cfg.docker
    assert cfg.finish == {"mode": "pr", "remote": "origin", "account": "someone"}
    assert any("whole machine" in w for w in cfg.warnings)


def test_each_person_can_open_pull_requests_as_themselves(tmp_path, monkeypatch):
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true'}\nfinish: {mode: pr, account: someone}\n")
    monkeypatch.setenv("FACTORY_GH_ACCOUNT", "me")
    assert config.load(tmp_path / "factory.yaml").finish["account"] == "me"


def test_a_dot_env_next_to_the_config_is_read_and_the_shell_wins(tmp_path, monkeypatch):
    from pipeline import status
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true'}\nfinish: {mode: pr}\n")
    (tmp_path / ".env").write_text("# mine\nexport FACTORY_GH_ACCOUNT='me'\n"
                                   "FACTORY_DATABASE_URL=postgresql://team:s3cret@db.example/factory\nX_SHELL=file\n")
    monkeypatch.setattr(config.os, "environ", {"X_SHELL": "shell"})
    assert config.load(tmp_path / "factory.yaml").finish["account"] == "me"
    assert config.os.environ["X_SHELL"] == "shell"
    assert status.shown(config.os.environ["FACTORY_DATABASE_URL"]) == "postgresql://team:***@db.example/factory"


def test_finish_mode_must_be_known(tmp_path):
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: a, path: ., stack: java, test: 'true'}\nfinish: {mode: ship}\n")
    with pytest.raises(config.ConfigError, match="finish.mode"):
        config.load(tmp_path / "factory.yaml")


def test_qa_up_needs_a_repo_with_a_run_command(tmp_path):
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true'}\n"
        "qa:\n  stages:\n    - {name: local, up: [a], apps: {web: 'localhost:3000'}}\n")
    with pytest.raises(config.ConfigError) as e:
        config.load(tmp_path / "factory.yaml")
    assert "a is not a repo with a run command" in str(e.value) and "needs an http(s) URL" in str(e.value)


def test_an_agents_turn_limit_can_be_raised(tmp_path):
    (tmp_path / "factory.yaml").write_text("project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true'}\n"
                                           "agents:\n  bug-investigator: { max_turns: 80 }\n")
    assert config.load(tmp_path / "factory.yaml").agents["bug-investigator"].max_turns == 80
    (tmp_path / "factory.yaml").write_text("project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true'}\n"
                                           "agents:\n  builder: { max_turns: lots }\n")
    with pytest.raises(config.ConfigError, match="max_turns"):
        config.load(tmp_path / "factory.yaml")


def test_budgets_apply_only_when_paying_per_token(tmp_path, monkeypatch):
    (tmp_path / "factory.yaml").write_text("project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true'}\n")
    cfg = config.load(tmp_path / "factory.yaml")
    for k in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX"):
        monkeypatch.delenv(k, raising=False)
    assert cfg.budget_for("builder") is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert cfg.budget_for("builder") == 5


def test_repo_commands_must_be_a_list(tmp_path):
    (tmp_path / "factory.yaml").write_text("project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true', "
                                           "commands: [scripts/gen.sh]}\n")
    assert config.load(tmp_path / "factory.yaml").repos[0]["commands"] == ["scripts/gen.sh"]
    (tmp_path / "factory.yaml").write_text("project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true', "
                                           "commands: scripts/gen.sh}\n")
    with pytest.raises(config.ConfigError, match="commands"):
        config.load(tmp_path / "factory.yaml")
