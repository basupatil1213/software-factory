# Contributing

## Set up

```bash
uv sync
createdb factory_test
uv run pytest -q
```

Tests use the `factory_test` database (`FACTORY_DATABASE_URL` overrides it) and empty its tables before each test. They never call Claude: agents are faked in `tests/test_stages.py`. The sandbox tests run only where an OS sandbox exists (macOS, or Linux with bubblewrap), and not from inside another sandbox.

To try a change live, copy `examples/sample-app` somewhere outside the repo, `git init` its `api` and `web` folders, and run `factory submit` against the copy. A live item costs a few dollars of Claude usage.

## Where things are

| Path | What |
|---|---|
| `pipeline/stages.py` | The pipeline: stages, rounds, resume, merge |
| `pipeline/runner.py` | Runs one agent with its tools, skills, sandbox and budget |
| `pipeline/hooks/guard.py` | The guard every tool call goes through |
| `pipeline/sandbox.py` | The OS sandbox for the test gate and apps |
| `pipeline/config.py` | Loads and validates `factory.yaml` |
| `pipeline/status.py`, `status.sql` | The status database |
| `pipeline/knowledge.py` | App Knowledge stores |
| `pipeline/board.py` | The GitHub board |
| `pipeline/doctor.py` | `factory doctor` |
| `factory/agents/` | Each agent's instructions; the front matter sets its skills, tools and limits |
| `factory/stacks/<stack>/` | Per-stack builders |
| `factory/plugin/skills/` | The shipped skills; record each source in `SOURCES.md` |
| `docs/design/` | The design the code follows |

## Rules

- A change to the pipeline comes with a test that fails without it.
- Keep the factory generic: no project, company or product names in agents, skills or code.
- Agents' instructions are plain English, short sentences, no em dashes.
- Anything that loosens the guard, the sandbox or the verdict parsing needs a test that shows the attack it still stops.
- Commit messages: `feat:`, `fix:`, `docs:`, then what changed and why.
