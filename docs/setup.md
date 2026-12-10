# Setup

From a fresh machine to your first item through the factory. About 20 minutes.

## 1. Your system

| System | Supported | Sandbox for agent-written code |
|---|---|---|
| macOS | yes | sandbox-exec (built in) |
| Linux | yes | bubblewrap: `sudo apt install bubblewrap` or `sudo dnf install bubblewrap` |
| Windows | inside WSL2 only | bubblewrap inside WSL2 |

Agents run tests and start apps from code they wrote. The factory runs that code only inside an OS sandbox, and native Windows has none it can use. On Windows:

```
wsl --install -d Ubuntu
```

Then open Ubuntu and follow the Linux steps. Keep your repos inside WSL (`~/code/...`), not on `/mnt/c`: it is much faster and git behaves.

## 2. Tools

You need:

- git
- [uv](https://docs.astral.sh/uv/getting-started/installation/), which also installs Python 3.12 or newer
- PostgreSQL 14 or newer, for the status database
- Claude access: an Anthropic API key in `ANTHROPIC_API_KEY`, or Claude Code installed and signed in once (run `claude`)
- Optional: the GitHub CLI (`gh auth login`) for a GitHub board
- Optional: Node.js 20 or newer and Chrome for QA on the running app

Then install the factory:

```
uv tool install git+https://github.com/basupatil1213/software-factory
```

To update it later: `uv tool upgrade software-factory`. With Claude Code, the plugin does this for you: `/plugin install software-factory --marketplace basupatil1213/software-factory`.

Postgres on a laptop:

```
brew install postgresql@17 && brew services start postgresql@17   # macOS
sudo apt install postgresql && sudo -u postgres createuser -s $USER # Linux, WSL2
createdb factory
```

## 3. Your project's config

Put a `factory.yaml` next to your repos. Start from [examples/sample-app/factory.yaml](../examples/sample-app/factory.yaml):

```yaml
project: my-app
repos:
  - { name: api, path: ./api, stack: python, test: uv run pytest -q, run: uv run python -m app }
  - { name: web, path: ./web, stack: web, test: npm test, run: npm start }
```

Every repo is a git checkout. One item can change several repos: the Tech Lead names them, each builds in its own worktree, and they merge together.

Add `work/` and `.factory/` to the project's `.gitignore`. Write `company/vision.md` (what the product is for and what it will not do), or turn the Vision Reviewer off. Every option is in [configuration.md](configuration.md).

## 4. Where App Knowledge lives

App Knowledge is the factory's notes about your app: how it works, past changes, research. Pick a store:

| Store | What you need | Good for |
|---|---|---|
| `files` (default) | nothing | one person; pages are Markdown in a folder you can read and commit |
| `postgres` | any Postgres database | a team sharing one set of notes; full-text search |
| `gbrain` | gbrain installed and its database running | semantic search over a large app |

```yaml
knowledge:
  store: files            # pages in ./knowledge
  # path: docs/knowledge  # another folder

knowledge:
  store: postgres
  url: postgresql://db.example.com/factory_knowledge

knowledge:
  store: gbrain
  # url: postgresql://localhost:5433/ak_my-app   (the default)
```

Agents use the same search and page tools with every store.

## 5. Check, then start

```
factory doctor factory.yaml
```

Doctor checks your system, the sandbox, git, uv, Claude access, every repo and its test and run commands, the status database, the knowledge store, the board and the browser tools. Each problem comes with the fix. Run it again until it says `Ready.`

```
factory init factory.yaml        # status tables and the knowledge store
factory bootstrap factory.yaml   # App Knowledge reads your repos once
factory submit factory.yaml "Add a health endpoint"
factory status factory.yaml
```

## 6. A board (optional)

With a GitHub board, people file issues and answer questions on them:

```yaml
front_door:
  board: github
  repo: my-org/my-app
  project: 5            # the GitHub project number
```

`factory sync factory.yaml` picks up issues labelled `factory`, runs them, and reads `/answer ...` comments. Run it on a schedule (cron, or a CI job). The first sync creates the label and the Stage field. If the field already exists, it prints the options to add by hand, because GitHub's API would clear every card's stage. In the project's UI, group the board by Stage.

Never file a security hole as an issue on a public board. Report it with `factory submit --security factory.yaml "..."`: the board gets an issue that says only "Security issue", and the details stay on your machine.

## 7. A team

Everyone runs their own factory on their own machine, against their own checkouts. To see each other's work, point everyone at one status database:

```yaml
team:
  database: postgresql://factory-db.internal/factory
```

Put only the address in the shared config: everyone who can read the repo can read it. Each person keeps the full URL, with the login and password, in a `.env` file next to `factory.yaml`, out of git:

```
FACTORY_DATABASE_URL=postgresql://factory_team:<password>@factory-db.internal/factory
FACTORY_GH_ACCOUNT=<your gh login, if you have more than one>
```

Each person needs:

- network access and a login to that database (one shared login for the team is simplest: every table belongs to it);
- `git config user.email` set, so their items show who owns them;
- the same `project:` name in their `factory.yaml`.

Then:

```
factory team factory.yaml                                  # what everyone is working on now
factory ask --team factory.yaml "Is anyone changing login?"
```

Intake also reads the team's work in flight, so it flags a request someone else is already building.

What is shared: each item's title, owner, stage, state, open question, and a one-line summary of each step. What stays on your machine: code, worktrees, the agents' full output under `work/`, and your Claude access. To share App Knowledge too, use `store: postgres` with one URL for everyone.

`FACTORY_DATABASE_URL` in your environment overrides `team.database`, for example to test against a local database.

## When something goes wrong

- **The laptop slept or the process ended:** the item shows `interrupted`. `factory resume factory.yaml <item>` carries on from the last finished step. `factory sync` does this by itself.
- **An item waits on you:** `factory status` shows the question. Answer with `factory answer factory.yaml <item> "..."` or `/answer ...` on its issue.
- **Anything else:** run `factory doctor factory.yaml` first.
