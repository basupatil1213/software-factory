# Access

Each agent gets the least access its job needs, enforced by the system and not asked of the agent.

## Who can do what

| Access | Only |
|---|---|
| Write code | Builders, in their own worktree |
| Open pull requests | Builders |
| Merge | the pipeline, after gates pass |
| Deploy | Release Manager, with its own keys |
| Write App Knowledge | App Knowledge |
| Write the board | the pipeline |
| Outside tools | through read-only connectors |
| Change agent instructions | the pipeline, after your approval of a Coach proposal |
| Secrets | no agent; connectors and CI hold them |
| Real member data | no agent; test accounts and data only |

## Folders

- `factory/`: templates and agent instructions. Read-only to every agent.
- `work/<item-id>/`: one folder per work item. Each agent writes only its own file and reads the others.
- `company/`: read by all; agents propose changes, you confirm.
- Repos: read-only, except Builders in their own worktree.

## Tools per agent

| Agent | Write | Bash (allowlisted commands only) | Web | Other |
|---|---|---|---|---|
| 19 Strategist, 1 Requirement | own work file | none | yes, or through 2 | knowledge store, read |
| 2 Market Research | own work file | none | yes | |
| 4, 7, 9 Reviewers | own verdict file | none | none | |
| 10 Security | own work file | scanners only | yes | |
| 6 Solution Architect | own work file | none | yes | |
| 8 Designer | own design folder | render screens only | through 2 | |
| 11 Tech Lead | plan file | none | none | |
| 12 Builders | own worktree | build, test, lint, scan, git on own branch | docs and package registries | open pull request |
| 13 Code Reviewer | pull request comments | none | docs | |
| 14 QA, 16 Bug Investigator | own report, failing test | stack up and down, tests, browser and simulator drivers | none | test accounts |
| 17 Release Manager | release notes | deploy commands from config | none | deploy keys |
| 18 Watcher | own report | none | none | read-only connectors |
| 3 App Knowledge | knowledge store | read-only git, search | none | |
| 5 Coach | proposals only | none | none | feedback store |
| 15 Intake | item card | none | none | knowledge store, read |

## Enforcement

- **Tool allowlists per agent:** each agent's settings list exactly the tools and commands it may use, generated from the project config.
- **No open Bash** for any agent.
- **Sandboxed file access:** writing outside its own folder is refused.
- **Read-only web:** no agent posts, signs up or submits anything. Builders reach only docs and package registries.
- **Separate GitHub tokens:** builders push branches only; branch protection blocks direct pushes; only the pipeline's token merges.
- **Command guards:** a hook blocks force push, `rm -rf`, dropping databases and reading secret files, whatever an allowlist says.
- **Audit log:** every tool call recorded with agent, item and time.
