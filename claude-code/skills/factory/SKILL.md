---
name: factory
description: Use the software factory, a team of AI agents that turns a plain-words request into tested code merged into the user's repos (or a draft pull request). Use when the user wants to install or set up the factory, write or fix a factory.yaml, send it a request, answer a question it asked, see what it or the team is working on, or open its dashboard.
---

# Software factory

The factory is a command-line tool, `factory`. It runs on the user's machine, against their own git checkouts. Source and docs: https://github.com/basupatil1213/software-factory

## 1. Install the command

Check with `command -v factory`. If it is missing:

```
uv tool install git+https://github.com/basupatil1213/software-factory
```

No `uv`? Point the user at https://docs.astral.sh/uv/getting-started/installation/ and stop until it is there. To update later: `uv tool upgrade software-factory`.

The factory runs on macOS and Linux. On Windows it runs only inside WSL2.

## 2. Find or write the project's config

Each project has one `factory.yaml`, next to its repos. Look for it in the current folder and its parent. If the team already has one (often in a shared workspace repo), use theirs; do not write a second.

To write a new one, read the real repos first: for each repo, its stack, its test command and how it starts. Then read the option reference and write only the options this project needs:

- https://raw.githubusercontent.com/basupatil1213/software-factory/main/docs/configuration.md
- https://raw.githubusercontent.com/basupatil1213/software-factory/main/docs/setup.md

A minimal config:

```yaml
project: my-app
repos:
  - { name: api, path: ./api, stack: python, test: uv run pytest -q, run: uv run python -m app }
finish: { mode: pr }      # merge | branch | pr
```

Show the user the file before saving it. Never put a secret in it: the factory reads secrets from the environment.

In a shared team config, leave out `finish.account` and any database password. Each person's own settings go in a `.env` file next to `factory.yaml`, which must be in `.gitignore`: `FACTORY_DATABASE_URL=<the full URL with their login>` for the team database, and `FACTORY_GH_ACCOUNT=<their gh login>` if they have more than one. Ask the user to write that file themselves; do not ask them to paste passwords into the chat.

## 3. Check the machine

```
factory doctor factory.yaml
```

Before the first run, ask the user which access agents get, and set `sandbox.access` in `factory.yaml`:
- **strict** (the default): each agent runs only its listed commands. Safest; a fix that needs another command (a code generator, one test class) stops and asks.
- **full**: any command, no network or write limits. The OS still refuses secret files and folders; secret variables and pushes stay blocked. A tricked agent could change files anywhere or send code to any host.
- **open**: any command, still in the OS sandbox. Secret files, secret variables and pushes stay blocked, but text written to trick an agent (in a request, an issue or a dependency) could run commands inside those limits. Fits a team whose requests come from the team.

Fix each gap it names, in order, and run it again until it says `Ready.` It checks the sandbox, git, Claude access, every repo and its test command, the status database and the knowledge store. Gaps that need the user (a password, `gh auth login`, installing Postgres): tell them the exact command and wait.

Then once per project and machine:

```
factory init factory.yaml        # status tables and the knowledge store
factory bootstrap factory.yaml   # the agents read the repos once
```

## 4. Daily use

| The user wants to | Run |
|---|---|
| ask for a change | `factory submit factory.yaml "<the request, in their words>"` |
| plan only, no build yet | `factory submit --plan-only factory.yaml "<the request>"`; answer `build` later |
| report a security hole | `factory submit --security factory.yaml "<details>"` |
| see their items | `factory status factory.yaml` |
| see the whole team's items | `factory team factory.yaml` |
| answer a waiting question | `factory answer factory.yaml <item> "<answer>"` |
| carry on after the laptop slept | `factory resume factory.yaml <item>` |
| stop an item | `factory stop factory.yaml <item>` |
| watch it live | `factory dashboard factory.yaml`, then open http://127.0.0.1:8765 |
| ask about the app or the team's work | `factory ask --team factory.yaml "<question>"` |

`submit` runs for minutes and prints each step. Run it in the background and tell the user where to watch (the dashboard). Pass the user's request as they said it; do not rewrite it into a spec, because the factory's own agents do that.

When the factory stops to ask something, show the user the question as the factory asked it, and send back only their answer.

Use `factory <command> --help` for flags. Check the exact form there before running a command you have not run in this session.
