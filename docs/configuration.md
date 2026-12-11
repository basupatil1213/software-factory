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
| `path` | yes | The git checkout. With `finish: merge`, merges land here, so keep it on its base branch with no uncommitted changes |
| `stack` | yes | Any name. `python`, `java`, `web`, `ios`, `android`, `infrastructure` and `ai-evals` have their own builder guides; any other stack (`go`, `rust`, ...) gets the general builder, which learns the stack from the repo |
| `test` | yes | The command that must pass. It runs in the OS sandbox with no network |
| `run` | for app QA | Starts the app, for QA on the running app |
| `commands` | no | Other commands the Builder may run in this repo, such as a generator for a checked-in file: `[scripts/generate-baseline.sh]`. Each is a command prefix, run in the sandbox. Builders otherwise run only git, `ls` and the test command |
| `warm` | no | Fills the item's package cache before any agent runs, with network, on your unchanged code. Default: the test command for `java`, `kotlin` and `android`, none for other stacks. `warm: ""` turns it off |

**Your own stack guide.** Put `factory-stacks/<stack>/builder.md` next to factory.yaml to teach the builder your stack: your framework, your test layout, your rules. It is used before the factory's own. Copy one from the factory's `factory/stacks/` to start. Set `stacks: <folder>` to use another folder.

**Package caches** (Maven, Gradle, Go, Cargo, npm, uv) live in the item's cache, not your home folder: the sandbox can't write there. Most tools download into it through the agents' narrow network. Maven and Gradle ignore that network's proxy, so for `java`, `kotlin` and `android` the pipeline runs `warm` first, before any agent has touched the code. The test gate then runs offline from the cache. A builder that adds a new JVM dependency can't download it: add it yourself, or say so in the request.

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
- `max_turns` raises or lowers how many steps one agent run may take, for example `bug-investigator: { max_turns: 80 }` for a large codebase. The default is in each agent's file (10 to 60). An agent that runs out stops the item.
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

The most one agent run may spend, in US dollars. A run that reaches it stops, and the item fails. Defaults: 3, and 5 for the Builder. Budgets apply only when agents pay per token (`ANTHROPIC_API_KEY`, Bedrock or Vertex). On a Claude plan sign-in the dollar figures are only what the API would charge, so there is no budget, and the dashboard leaves the dollars out. `factory status` shows each item's total.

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
  account: my-gh-login    # optional: the gh login for board calls, if you have more than one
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

Hosts agents' commands may reach, on top of each stack's package hosts (PyPI for python; npm for web; Maven Central and Gradle for java, kotlin and android; the Go proxy for go; crates.io for rust; RubyGems for ruby; NuGet for dotnet; Terraform for infrastructure). The test gate itself has no network.

```yaml
sandbox:
  access: open      # strict (default), open or full
```

How far agents' commands may go. **strict**: each agent runs only the commands its file lists (git, `ls`, the test command, the repo's `commands`), one plain command per call. **open**: any command, with pipes and scripts, so an agent can run a repo's generators, single tests or its own checks without you listing them.

What open keeps in place: commands still run in the OS sandbox, which writes only in the item's working copy and temp folders, cannot read secret files (`.env`, keys, `~/.ssh`, `~/.aws`, `gh` logins) and reaches only the allowed hosts. Secret-looking environment variables stay empty. `git push` and `gh` stay blocked: pushing and pull requests are the pipeline's, after its gate.

What open risks: agents read text you don't control (the request, issues, web pages, dependency code, test output). Text written to trick an agent can make it run commands as you inside those limits, such as deleting files in the working copy or sending the code it can read to an allowed host. Use open where the people who file requests are your team.

**full**: any command, with no network or write limits, so nothing in the OS sandbox gets in a tool's way (a JVM that needs the window server or to attach an agent, a test that calls a real service). One rule stays at the OS level: commands cannot read secret files and folders (`.env`, private keys, files named for credentials or secrets, `~/.ssh`, `~/.aws`, `gh` logins, `~/.docker`). Secret variables stay empty, and `git push` and `gh` stay blocked. What full risks on top of open: a tricked agent can change files anywhere you can and send what it reads to any host. macOS refuses secret files by name pattern; on Linux, bubblewrap hides the home secret folders, and a secrets file inside a repo is refused only by the check of the command text.

```yaml
sandbox:
  docker: true
```

For tests that start containers (Testcontainers, docker compose). The test gate, apps for QA and agents' commands may then use the Docker daemon; it is off by default, and the gate can't reach Docker at all without it.

**Read this before you turn it on.** Anything that can use Docker can start a container that mounts your whole disk, so code an agent writes can reach everything on the machine. Turn it on only on a machine or VM that holds nothing you can't afford to expose. Your `~/.docker` folder stays hidden, so registry logins don't reach the code: pull private images before a run. On Linux the gate keeps the host network when Docker is on, because containers publish their ports on the host.

## finish

```yaml
finish:
  mode: pr          # merge (default), branch or pr
  remote: origin
  account: my-gh-login
```

How a finished item ends:

| Mode | What happens |
|---|---|
| `merge` | Merges into your checkout. It never pushes |
| `branch` | Pushes the item's branch, `factory/<item>`, to `remote`. Your checkout is not touched |
| `pr` | Pushes the branch and opens a draft pull request against the branch your checkout was on. Several repos get one each, and each names the others |

With `branch` or `pr`, each item fetches the latest base from `remote` and starts from it, so pull requests are built on today's code, not on a stale local branch. Your clone itself is not changed.

`account` is optional: the gh login to open pull requests as, for when you have more than one. It defaults to `front_door.account`. A failed push or pull request waits for you; answer after fixing access and it tries again.

A security item is never pushed, whatever the mode: pushing would show anyone who can read the repo where the hole is. It ends with the fix on a local branch for you to release the way your security process says.

## skills

Each agent gets a few skills: short guides that teach method, such as test-first or a review checklist. The factory ships 44 from well-used open-source collections ([SOURCES.md](../factory/plugin/SOURCES.md) lists each source and licence). An agent sees only the skills its file lists, never your own installed ones.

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

## notify

```yaml
notify:
  desktop: true                     # macOS notification centre, or notify-send on Linux
  slack_webhook_env: FACTORY_SLACK  # optional: the env var that holds a Slack incoming-webhook URL
```

You hear when an item waits on you, finishes or fails. Put the webhook URL in the environment, never in this file; agents never see it. A security item's message says only that details are in the dashboard.

## wip_limit

```yaml
wip_limit: 3
```

How many items may run at once. Read but not enforced yet.

## Environment variables

Set them in your shell, or in a `.env` file next to `factory.yaml` (one `NAME=value` per line). A variable already set in your shell wins over the file. Keep `.env` out of git: `factory doctor` stops you if it is committed. Agents never see any of these values.

| Variable | Meaning |
|---|---|
| `ANTHROPIC_API_KEY` | Claude access for the agents. Without it, agents use your Claude Code sign-in |
| `FACTORY_DATABASE_URL` | The status database; overrides `team.database` |
| `FACTORY_GH_ACCOUNT` | Your gh login for pushes and pull requests; overrides `finish.account`, so a team can share one config |
