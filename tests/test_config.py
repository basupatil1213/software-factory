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


def test_a_stack_without_a_builder_is_an_error(tmp_path):
    (tmp_path / "factory.yaml").write_text("project: t\nrepos:\n  - {name: a, path: ., stack: cobol, test: 'true'}\n")
    with pytest.raises(config.ConfigError, match="no builder for 'cobol'; known: .*web"):
        config.load(tmp_path / "factory.yaml")


def test_qa_up_needs_a_repo_with_a_run_command(tmp_path):
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: a, path: ., stack: python, test: 'true'}\n"
        "qa:\n  stages:\n    - {name: local, up: [a], apps: {web: 'localhost:3000'}}\n")
    with pytest.raises(config.ConfigError) as e:
        config.load(tmp_path / "factory.yaml")
    assert "a is not a repo with a run command" in str(e.value) and "needs an http(s) URL" in str(e.value)
