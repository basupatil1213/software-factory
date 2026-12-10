# Changelog

## Unreleased

- **Security path:** the Security Reviewer triages a reported hole first (confirmed, contain or none: severity, exposure, what the fix must guarantee, who must be told). The bug path then proves and fixes it, and the Security Reviewer checks the fix before it merges. `factory submit --security` opens a neutral issue; a security item posts only step names to the board and nothing to the team view.
- **Bug path:** Intake sends bugs to the Bug Investigator, which finds the root cause and writes a failing test. The pipeline proves the test fails on today's code, then the fix builds with the test in place and unchangeable. Security bugs get the Security Reviewer first; fixes across repos get the Tech Lead; damaged data and design flaws wait on you.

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
