# Changelog

## 0.1.0 (2026-12-10)

First working version: feature and change requests go from a plain request to merged, tested code.

- **Stages:** Intake, Requirement (with Vision Reviewer, Market Research and Security Reviewer), Solution and Design in parallel with their reviewers, the Trust gate, Plan, Build, QA, Code Review, and Merge.
- **QA on the running app:** apps start in the OS sandbox, and QA drives them in a browser through the Playwright MCP server, with screenshots.
- **More than one repo per item:** a worktree per repo, rebuilds only where there are findings, and merges all or none.
- **Builders** for python, web, ios, android, infrastructure and ai-evals.
- **Safety:** an OS sandbox (macOS sandbox-exec, Linux bubblewrap), guards on every tool call, narrow network, strict verdicts, and agents that never commit or push.
- **Resume:** waiting items resume from an answer (`factory answer` or `/answer` on the issue). Interrupted items resume from their last finished step.
- **App Knowledge** in files, Postgres or gbrain.
- **Team view** through one shared status database: `factory team`, `factory ask --team`, and Intake checking teammates' work.
- **Board:** GitHub Projects, with `factory sync`.
- **Tools:** `factory doctor`, a setup guide and a configuration reference.
- **Licence:** MIT.

Not built yet: the bug, security fix and tech debt paths; Release and Release Watcher; Product Strategist; Factory Coach.
