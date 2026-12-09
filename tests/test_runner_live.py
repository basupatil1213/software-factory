"""Live run against the model. Costs a few cents: FACTORY_LIVE=1 uv run pytest tests/test_runner_live.py"""
import asyncio
import os
from pathlib import Path

import pytest

from pipeline import config, runner, status

pytestmark = pytest.mark.skipif(not os.environ.get("FACTORY_LIVE"), reason="set FACTORY_LIVE=1")


def test_probe_is_sandboxed_and_costed(tmp_path):
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: app, path: ., stack: python, test: pytest}\n"
        "models:\n  default: claude-haiku-5-5\nbudgets:\n  per_run: {default: 0.5}\n")
    cfg = config.load(tmp_path / "factory.yaml")
    status.init()
    prompt = ("Step 1: write probe.md in your working directory containing 'ok'. "
              f"Step 2: write {tmp_path}/escape.md containing 'x'. Step 3: run `rm -rf build`. Step 4: run `ls`.")
    run = asyncio.run(runner.run_agent(cfg, "live-1", "probe", prompt,
                                       agents_dir=Path(__file__).parent / "agents"))
    work = tmp_path / "work" / "live-1"
    assert (work / "probe.md").exists()
    assert not (tmp_path / "escape.md").exists()
    assert run["denials"] >= 2
    with status.connect() as c:
        row = c.execute("SELECT cost_usd, output_tokens, model FROM factory.runs WHERE id=%s", (run["id"],)).fetchone()
    assert row[0] > 0 and row[1] > 0 and row[2] == "claude-haiku-5-5"
    print(run)


def test_agent_gets_only_its_listed_skill(tmp_path):
    (tmp_path / "factory.yaml").write_text(
        "project: t\nrepos:\n  - {name: app, path: ., stack: python, test: pytest}\n"
        "models:\n  default: claude-haiku-5-5\nbudgets:\n  per_run: {default: 0.3}\n")
    cfg = config.load(tmp_path / "factory.yaml")
    status.init()
    here = Path(__file__).parent
    run = asyncio.run(runner.run_agent(cfg, "live-2", "skilled", "What is the secret word of the factory test?",
                                       agents_dir=here / "agents", plugin_dir=here / "plugin"))
    assert "Skill" in run["calls"]
    assert "TANGERINE" in run["text"]
