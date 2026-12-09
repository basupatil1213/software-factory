"""Which skills each agent gets, and how a project changes them."""
from pathlib import Path

import pytest

from pipeline import config, runner


def skill(root: Path, name: str) -> None:
    (root / "skills" / name).mkdir(parents=True)
    (root / "skills" / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: test\n---\nx\n")


def setup(tmp_path, skills_yaml=""):
    factory = tmp_path / "factory-plugin"
    for n in ("tdd", "review-checklist"):
        skill(factory, n)
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: app, path: ., stack: python, test: pytest}\n" + skills_yaml)
    return config.load(tmp_path / "factory.yaml"), factory


def test_agent_file_lists_the_skills(tmp_path):
    cfg, factory = setup(tmp_path)
    assert runner.agent_skills(cfg, "builder", {"skills": ["tdd"]}, factory) == ["factory:tdd"]


def test_project_adds_removes_and_overrides(tmp_path):
    cfg, factory = setup(tmp_path, "skills:\n  agents:\n    builder: {add: [house-style], remove: [review-checklist]}\n")
    skill(tmp_path / "factory-skills", "house-style")
    skill(tmp_path / "factory-skills", "tdd")  # the project's own version wins
    got = runner.agent_skills(cfg, "builder", {"skills": ["tdd", "review-checklist"]}, factory)
    assert got == ["project:tdd", "project:house-style"]


def test_unknown_skill_is_an_error(tmp_path):
    cfg, factory = setup(tmp_path, "skills:\n  agents:\n    builder: {add: [nope]}\n")
    with pytest.raises(ValueError, match="'nope'"):
        runner.agent_skills(cfg, "builder", {}, factory)


@pytest.mark.parametrize("yaml, error", [
    ("skills:\n  agents:\n    buildr: {add: [x]}\n", "unknown agent"),
    ("skills:\n  agents:\n    builder: [x]\n", "add: \\[...\\]"),
])
def test_config_rejects(tmp_path, yaml, error):
    with pytest.raises(config.ConfigError, match=error):
        setup(tmp_path, yaml)
