# Configuration

A project is one `factory.yaml` next to its repos. `factory check factory.yaml` validates it, and `factory doctor factory.yaml` also checks the machine. Paths are relative to the file's folder.

A full example: [examples/sample-app/factory.yaml](../examples/sample-app/factory.yaml).

## Project layout

```
my-app/
  factory.yaml
  api/                 a git repo
  web/                 a git repo
  company/
    vision.md          what the product is for, and what it will not do (the Vision Reviewer judges against it)
    company.md         who you are, your members, your rules (optional)
  knowledge/           App Knowledge pages, with store: files (created by factory init)
  factory-skills/      your own skills (optional)
  work/                each item's files: agents' output, designs, diffs, logs (keep it out of git)
```

Add `work/` and `.factory/` to the project's `.gitignore`.

## project

```yaml
project: my-app
```

Required. Names the project in the status database, so several projects, and a whole team, can share one database.

## repos

```yaml
repos:
  - name: api
    path: ./api
    stack: python
    test: uv run pytest -q
    run: uv run python -m app.server
```

At least one. Each repo:

| Key | Required | Meaning |
|---|---|---|
| `name` | yes | Short name; the Tech Lead's plan uses it |
| `path` | yes | The git checkout. Merges land here, so keep it on its base branch with no uncommitted changes |
| `stack` | yes | Picks the builder: `python`, `web`, `ios`, `android`, `infrastructure`, `ai-evals` |
| `test` | yes | The command that must pass. It runs in the OS sandbox with no network |
| `run` | for app QA | Starts the app, for QA on the running app |

One item can change several repos. The Tech Lead lists them in build order with the contract between them. Each builds in its own worktree, only repos with findings are rebuilt, app QA runs them together, and they merge together or not at all.

## agents

```yaml
agents:
  market-research: off
  vision-reviewer: off
  security-reviewer: { on: false, risk_accepted: true }
  loops: { max_rounds: 3 }
```

Every agent is on by default.

- `off` skips an agent. Intake, App Knowledge, Tech Lead and Builder can't be turned off.
- The Security Reviewer can be turned off only with `risk_accepted: true`.
- A reviewer can't be on while its maker is off (Design Reviewer needs Product Designer; Architecture Reviewer needs Solution Architect).
- `instead: you` marks a stage as yours in `factory check`; the pipeline skips an agent that is off either way for now.
- `loops.max_rounds` caps each maker and reviewer pair (default 3). Past the cap, the item waits on you with the last findings.

`factory check` prints the path each work type takes with your choices.

## models

```yaml
models:
  default: claude-sonnet-5-5
  agents:
    code-reviewer: claude-opus-5-5
    intake: claude-haiku-5-5
  builders:
    ios: claude-opus-5-5
```

| Key | Meaning |
|---|---|
| `default` | Every agent not named below |
| `agents` | Per agent. Built in: Opus for the analysts, architects, reviewers and the Bug Investigator; Haiku for Intake and App Knowledge |
| `builders` | Per stack, for the Builder |

Known ids: `claude-fable-5-2`, `claude-opus-5-5`, `claude-opus-5`, `claude-sonnet-5-5`, `claude-sonnet-5`, `claude-haiku-5-5`.

## budgets

```yaml
budgets:
  per_run: { default: 3, builder: 5, solution-architect: 4 }
```

The most one agent run may spend, in US dollars. A run that reaches it stops, and the item fails. Defaults: 3, and 5 for the Builder. `factory status` shows each item's total.

## qa

```yaml
qa:
  browser: "@playwright/mcp@0.0.86"
  stages:
    - name: local
      up: [api, web]
      apps: { web: http://127.0.0.1:5173 }
```

| Key | Meaning |
|---|---|
| `stages[].name` | The stage's name, shown to QA |
| `stages[].up` | Repos to start with their `run` command: changed repos from their worktrees, the rest from your checkout, all in the OS sandbox |
| `stages[].apps` | Name to URL. QA opens these in a browser and walks every journey, with screenshots in `work/<item>/app-qa` |
| `browser` | The browser tools, an exact npm version of the Playwright MCP server. Needs Node and Chrome |

Without `apps`, QA writes and runs tests only. When nothing in the running app shows a change (an API-only fix behind a page that doesn't use it), app QA says so, the item passes on its tests and review, and the merge note says it wasn't checked in the app. One app QA run happens at a time per project, so app ports don't clash.

## knowledge

Where App Knowledge keeps its pages about your app.

```yaml
knowledge:
  store: files               # default
  path: knowledge            # files only; default "knowledge"
```

```yaml
knowledge:
  store: postgres
  url: postgresql://db.example.com/factory_knowledge
```

```yaml
knowledge:
  store: gbrain
  url: postgresql://localhost:5433/ak_my_app   # default
```

| Store | Needs | Search |
|---|---|---|
| `files` | nothing | word match over Markdown files |
| `postgres` | any Postgres database | full-text search; one shared URL gives a team one set of notes |
| `gbrain` | gbrain and its database | semantic search |

## front_door

A board where people file work and answer questions.

```yaml
front_door:
  board: github
  repo: my-org/my-app     # the repo that holds the issues
  project: 5              # the GitHub project number
```

`factory sync` runs issues labelled `factory`, reads `/answer` comments, and moves each card through the Stage field. Its options are Intake, Diagnose, Requirement, Solution, Trust, Plan, Build, QA, Waiting on you, Done and Failed; on a board made before an option existed, add it in GitHub (the sync prints which). Needs the GitHub CLI signed in (`gh auth login`). Only GitHub is supported.

## team

```yaml
team:
  database: postgresql://factory-db.internal/factory
```

One status database for the whole team. See [setup.md](setup.md#7-a-team). The `FACTORY_DATABASE_URL` environment variable overrides it; without either, the factory uses `postgresql:///factory` on your machine.

## sandbox

```yaml
sandbox:
  allowed_domains: [registry.example.com]
```

Hosts agents' commands may reach, on top of each stack's package hosts (PyPI for python, npm for web, Gradle and Maven for android, Terraform for infrastructure). The test gate itself has no network.

## skills

Each agent gets a few skills: short guides that teach method, such as test-first or a review checklist. The factory ships 11 from well-used open-source collections ([SOURCES.md](../factory/plugin/SOURCES.md) lists each source and licence). An agent sees only the skills its file lists, never your own installed ones.

```yaml
skills:
  dir: factory-skills
  agents:
    builder: { add: [house-style], remove: [python-pro] }
    code-reviewer: { add: [our-review-rules] }
```

- **Add your own:** put it in `factory-skills/skills/<name>/SKILL.md` and add it to an agent.
- **Change one of the factory's:** copy it to `factory-skills/skills/<same name>/` and edit the copy. Same name wins.
- **Check what each agent gets:** `factory skills factory.yaml`.

## wip_limit

```yaml
wip_limit: 3
```

How many items may run at once. Read but not enforced yet.

## Environment variables

| Variable | Meaning |
|---|---|
| `ANTHROPIC_API_KEY` | Claude access for the agents. Without it, agents use your Claude Code sign-in |
| `FACTORY_DATABASE_URL` | The status database; overrides `team.database` |
