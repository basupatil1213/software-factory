# Software Factory

A team of AI agents that turns a product request into merged, tested code in your own repos.

You write a request in plain words, such as "let members mark a todo done". The factory writes the requirement, designs the solution and the screens, checks them for security, plans the work, builds it in a separate git worktree, tests it, drives the running app in a browser, reviews the code, and merges it into your checkout. It stops and asks you when it needs a decision.

It works for any project: you describe your repos and their test commands in one `factory.yaml`. It runs on your machine, with your Claude access, and never pushes anything.

## Contents

- [Features](#features)
- [Quick start](#quick-start)
- [How work flows](#how-work-flows)
- [Commands](#commands)
- [Safety](#safety)
- [Working as a team](#working-as-a-team)
- [Documentation](#documentation)
- [Development](#development)

## Features

- **From request to pull request.** Write what you want in plain words. Intake sorts it, then it moves through requirement, design, build, QA and review until it merges into your checkout, or lands as a branch or a draft pull request.
- **Checks before code.** A requirement analyst, a vision check and a security review shape the request before anyone builds it.
- **Solution and screen design in parallel**, each with its own reviewer, then a trust gate: a threat model of the design before any code is written.
- **Build with proof.** Builders write tests first, QA writes more, a code reviewer blocks only real defects, and every change must pass your own test command in a sandbox with no network.
- **QA on the running app.** The app is started and driven in a real browser, with a screenshot of every state.
- **Bug reports.** The root cause is found, a failing test is proven to fail on today's code, and only then is the fix built. The test stays as a regression test.
- **Security issues.** Triage first, then a proven hole, the fix and a security check of the fix. Nothing about the hole goes on the board, and a security fix is never pushed on its own.
- **Several repos in one change.** Each repo builds in its own worktree, they are tested together, and they merge together or not at all.
- **Any stack.** Each repo names its own test command. Python, web, iOS, Android, infrastructure and AI evals come with builder guides, any other stack gets a general builder, and you can add your own guide. Tests that start containers can use Docker.
- **A live dashboard.** `factory dashboard` opens a page on your machine. On the left, every request: what it is, whose it is (name and GitHub login), and who is on it now. On the right, your agent team in a ring, in pipeline order, each with a name, a role and a face; the ones working now lift up and say what they are doing. Pick a request and the right side shows it: what was asked, how each agent handed the work on, the agents working live as they think, talk and use tools, every document, and time and cost. One search finds requests, agents and teammates, and you answer waiting questions there.
- **Tells you when it needs you.** A desktop notification when an item waits on you, finishes or fails, and a Slack message too if you set a webhook.
- **Picks up where it stopped** after the laptop sleeps or the process ends.
- **A GitHub Projects board** to file work, follow it and answer questions with `/answer` comments.
- **Team view.** Point everyone at one status database to see what the whole team is working on.

Systems: macOS and Linux. Windows inside WSL2.

## Quick start

**With Claude Code.** Install the plugin, then ask Claude to set the factory up for your project:

```
/plugin install software-factory --marketplace basupatil1213/software-factory
```

It installs the `factory` command, writes your `factory.yaml` from your real repos, runs the checks, and sends your requests. Or call it by name: `/software-factory:factory`.

**By hand.**

```bash
uv tool install git+https://github.com/basupatil1213/software-factory
createdb factory
```

Next to your repos, write a `factory.yaml`:

```yaml
project: my-app
repos:
  - { name: api, path: ./api, stack: python, test: uv run pytest -q, run: uv run python -m app }
```

Then:

```bash
factory doctor factory.yaml       # checks everything, names the fix for each gap
factory init factory.yaml         # status tables and the knowledge store
factory bootstrap factory.yaml    # the factory reads your repos once
factory submit factory.yaml "Add a health endpoint that returns ok"
factory status factory.yaml
```

The full guide, from a fresh machine, is [docs/setup.md](docs/setup.md). Every config option is in [docs/configuration.md](docs/configuration.md). A working example is [examples/sample-app](examples/sample-app).

## How work flows

```mermaid
flowchart TD
    R(["Your request"]) --> I["<b>Intake</b><br/>sorts it, checks for duplicates"]
    I --> Q["<b>Requirement</b><br/>Requirement Analyst, checked for<br/>vision, market and security"]
    Q --> S & D
    subgraph P ["In parallel"]
        S["<b>Solution</b><br/>Architect ⇄ Reviewer"]
        D["<b>Design</b><br/>Designer ⇄ Reviewer"]
    end
    S & D --> T{"<b>Trust gate</b><br/>threat model"}
    T -- "findings" --> P
    T -. "needs a decision" .-> Y(["Waits on you"])
    T -- "approved" --> L["<b>Plan</b><br/>Tech Lead: repos, contract, steps"]
    L --> B["<b>Build</b>, each repo in its own worktree<br/>Builder → QA tests → Code Reviewer<br/>→ test gate in the OS sandbox"]
    B -- "findings: back to the Builder" --> B
    B -- "passes" --> A["<b>QA on the running app</b><br/>every journey in a browser"]
    A -- "fails" --> B
    A -- "passes" --> M(["<b>Merge</b><br/>all repos or none"])
```

Agents talk to each other inside a stage. Plain Python moves work between stages, and only that code merges, writes to the board or asks you anything. Each maker and reviewer pair has a round limit (3 by default). When they can't agree, the item waits on you with the last findings. The Code Reviewer sends a build back only for real defects; design gaps and polish come back as follow-ups in the merge note.

**Bugs** take a shorter path. The Bug Investigator finds the root cause and writes a failing test; it never writes the fix. The pipeline runs that test on today's code in the sandbox, and it must fail there while the repo's other tests pass. Then a fix in one repo goes straight to its builder; a fix across repos goes to the Tech Lead first, and a security bug to the Security Reviewer. The failing test goes into the repo first and must not change: the builder makes it pass, and it lands with the fix as a regression test. A bug that damaged stored data, or whose cause is in the design, waits on you.

**Security issues** go to the Security Reviewer first. It confirms the hole, rates it, lists what the fix must guarantee, and says what you must contain now (a key to rotate) and who must be told. Then the bug path runs, held to that list, and the Security Reviewer checks the finished fix before it can merge. Report one with `factory submit --security factory.yaml "..."`: its issue on the board says only "Security issue", and no step posts details there or to the team view. Never file a security issue as a public issue.

**When an item waits on you**, it has one question. Answer it and the item carries on from where it stopped:

```bash
factory answer factory.yaml <item> "Accept the risk; it runs on localhost only."
```

Or comment `/answer ...` on its issue; the next `factory sync` picks it up.

**When a run is cut off** (laptop sleep, shutdown, a killed process), the item becomes `interrupted`. `factory resume factory.yaml <item>` carries on from the last finished step; nothing finished runs twice. `factory sync` resumes interrupted items by itself.

## Commands

| Command | What it does |
|---|---|
| `factory doctor [config]` | Checks the machine and the project, and names the fix for each gap |
| `factory check <config>` | Validates the config and prints each work type's path |
| `factory init <config>` | Creates the status tables and the knowledge store |
| `factory bootstrap <config>` | App Knowledge reads every repo and writes cited pages |
| `factory submit [--security] <config> "<request>"` | Runs one request through the factory; `--security` keeps its details off the board |
| `factory dashboard <config> [--port 8765]` | A live page on this machine: items, the step running now, documents, and an answer box |
| `factory status <config>` | Lists items with stage, rounds, cost and open questions |
| `factory answer <config> <item> "<text>"` | Answers a waiting item; it carries on. The answer `stop` ends it |
| `factory stop <config> <item>` | Ends a waiting or interrupted item; nothing merges or pushes |
| `factory resume <config> <item>` | Carries on an interrupted item |
| `factory sync <config>` | Runs new board issues, answers and interrupted items; run it on a schedule |
| `factory ask [--team] <config> "<question>"` | Asks App Knowledge; `--team` adds what the team is working on |
| `factory team [--all] <config>` | What everyone on the team is working on |
| `factory skills <config>` | Each agent's skills and where each comes from |

## Safety

Agents write and run code, so the factory treats that code as untrusted.

- **OS sandbox.** Tests and apps the agents wrote run in sandbox-exec (macOS) or bubblewrap (Linux). They write only to the worktree, its cache and temp. The test gate has no network. Secret folders such as `~/.ssh` and `~/.aws` are hidden, and so are the factory's environment variables. Agents' own commands get every variable that looks secret (tokens, keys, passwords, database URLs) set empty. On Linux, secret-named files inside a repo stay readable to those commands; agents' own tools still refuse them.
- **Guards on every tool call.** No `rm -rf`, no force push, no dropping tables, no reading files that look like secrets, no shell tricks that hide a command.
- **Agents never commit, push or merge.** The pipeline commits in the worktree. By default it merges only into a clean checkout on its base branch and never pushes; with `finish: branch` or `pr` it pushes the item's own branch and opens a draft pull request. A security fix is never pushed.
- **No Docker unless you say so.** The test gate can't reach the Docker daemon unless `sandbox.docker` is on, because Docker can reach the whole machine.
- **Narrow network.** Agents' commands reach only their stack's package hosts plus the hosts you list. The browser for QA opens only your app's own origins.
- **Strict verdicts.** A stage moves on only on one exact `VERDICT:` line at the top of the agent's reply, so text quoted from code can't approve a stage.
- **Your setup stays out.** Agents run with none of your Claude Code settings, plugins, connectors or memory.

## Working as a team

Everyone runs their own factory against their own checkouts. To see each other's work, point everyone at one status database:

```yaml
team:
  database: postgresql://factory-db.internal/factory
```

`factory team` lists the work in flight with owners and the latest steps. `factory ask --team` answers from it. Intake reads it, so it flags a request a teammate is already building. Code and the agents' full output stay on each machine. Details are in [docs/setup.md](docs/setup.md#7-a-team).

## Documentation

- [docs/setup.md](docs/setup.md): from a fresh machine to your first item
- [docs/configuration.md](docs/configuration.md): every `factory.yaml` option
- [docs/design](docs/design): the full design; start with [00-overview.md](docs/design/00-overview.md)
- [factory/agents](factory/agents): each agent's instructions
- [factory/plugin/SOURCES.md](factory/plugin/SOURCES.md): where each shipped skill comes from, and its licence
- [CHANGELOG.md](CHANGELOG.md)

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md). In short:

```bash
uv sync
createdb factory_test
uv run pytest -q
```

Security issues: see [SECURITY.md](SECURITY.md).

## Licence

[MIT](LICENSE). The shipped skills keep their own licences (MIT or Apache-2.0), listed in [factory/plugin/SOURCES.md](factory/plugin/SOURCES.md).
