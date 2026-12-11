# Changelog

## Unreleased

- **Plan only:** `factory submit --plan-only` runs a request through requirement, solution, design and plan, then waits with the plan. Answer `build` to build it, or `stop`.
- **A skill for every agent's gap:** 25 more skills. The Design, Architecture and Vision Reviewers get their first skills; the Bug Investigator gets systematic-debugging, the Code Reviewer ponytail-review, QA playwright-expert, the Solution Architect API and database design, Market Research competitor analysis and personas. Every Builder gets verification-before-completion, and the iOS, Android and web builders get skills for their stack.
- **Java stack guide:** `stack: java` now has its own builder guide, with java-architect and spring-boot-engineer.
- **Design, motion and lean-code skills:** the Product Designer gets ui-ux-pro-max and four of Emil Kowalski's animation skills (emil-design-eng, animate, choreograph, find-animation-opportunities), may run python3 for ui-ux-pro-max's search, and notes how each state change moves. Every Builder gets ponytail, so it writes only the code the task needs.
- **One full suite per round:** the Builder and QA run only the tests their change touches; the gate runs the whole test command once. With a long suite a round took three full runs.\n- **`sandbox.access: full`:** agents' commands run with no network or write limits; the OS still refuses secret files and folders, and secret variables, `git push` and `gh` stay blocked. For tools the sandbox gets in the way of.
- **Java tests refused their own local server on macOS:** Java's dual-stack sockets reach 127.0.0.1 as an IPv6 address the sandbox's localhost rule does not match, so whenever IPv6 was up (a VPN, for one) every local HTTP test failed with "Operation not permitted". Java in the gate and in agents' commands now uses IPv4 (`-Djava.net.preferIPv4Stack=true`).
- **QA reads the committed change:** the pipeline commits the Builder's work before QA, so `git diff` showed QA nothing and it reported every fix missing. QA now gets the change as a patch file.
- **`sandbox.access: open`:** agents may run any command (pipes, scripts, single tests), still inside the OS sandbox. Secret files, secret variables, `git push` and `gh` stay blocked. `factory doctor` shows the level in use. Default stays `strict`.
- **Java tests hung in agents' shells:** Java that draws images or fonts waited for ever for the macOS window server. Agents' Java now runs headless (`-Djava.awt.headless=true`, added to any `JAVA_TOOL_OPTIONS` you set).
- **Long test suites:** agents' commands run in the foreground for up to an hour and never in the background. A suite past Claude Code's 10-minute limit used to move to the background, where the Builder could not read its result, and the step then stalled.
- **`repos.<name>.commands`:** extra commands a Builder may run in that repo (a code generator, a baseline script). Before, a fix that needed one stopped half done.
- **Resume rebuilds a missing worktree** from the item's branch, so an item whose worktree was removed still carries on.
- **Crashes no longer lose work:** an unexpected error (the agent SDK, the network, a bug in the factory) now leaves the item interrupted with its worktree, and `factory resume` carries on from the last finished step. Only a deliberate failure fails it.
- **Large tool output:** the agent message limit is 64 MB, not the SDK's 1 MB; an edit to a big generated file or a long test log crashed the item.
- **Claude plans:** with a plan sign-in instead of an API key, budgets no longer stop agents and the dashboard hides dollar figures, which are only API-equivalent estimates there.
- **Dashboard:** the current step in the progress bar was drawn as a large blob, because it shared a class name with the "working now" box.
- **Interrupted too early:** a new item was written as running before its process was recorded, so a dashboard polling in that moment marked it interrupted. Items now record their process and machine when created.
- **`agents.<name>.max_turns`:** raise an agent's step limit for a large codebase; before, the limit was fixed in the agent's file and a big diagnosis ran out.
- **Fixes from a seven-repo setup:** `factory init` no longer crashes on the knowledge store; `factory doctor` finds test scripts inside the repo (`scripts/test.sh`) instead of calling them missing; the sandbox keeps `JAVA_HOME`, `ANDROID_HOME`, `ANDROID_SDK_ROOT` and `DEVELOPER_DIR`, so Maven, Gradle and Xcode use the toolchain you chose; one database connection is reused, so a team database over a VPN answers in about a second, not six.
- **`.env` next to `factory.yaml`:** each person's own settings (the team database URL, their gh login) without touching the shell profile. The shell still wins; `factory doctor` stops you if the file is committed and no longer prints the database password.
- **Team view fix:** on a shared status database, starting the factory marked teammates' running items as interrupted, because their processes are on other machines. Items now record their machine, and only that machine checks them.
- **`FACTORY_GH_ACCOUNT`:** each person's gh login for pushes and pull requests, so a team can share one `factory.yaml`.
- **Install from the GitHub link:** `uv tool install git+https://github.com/basupatil1213/software-factory`. The agents, stacks and skills now ship inside the package, so an install outside a clone works.
- **Claude Code plugin:** `/plugin install software-factory --marketplace basupatil1213/software-factory` adds a `factory` skill that installs the command, writes `factory.yaml` from your repos, runs `factory doctor`, and sends requests.
- **Dashboard layout:** requests in a list on the left (30%), the agent team in a ring on the right (70%); a picked request opens on the right with Overview, live work, Documents, and Time and cost tabs, and stays picked across a reload. Fraunces and Figtree type. A footer credits the author and links the source and the contributing guide. Phones get one pane at a time. Each agent shows its model (the one it last ran on, else the config's): on its face in the ring, beside the agent at work, in the live feed, and per agent under Time and cost.
- **Dashboard: live work, teammates and search.** Each agent's summarised thinking, messages and tool use stream to the item's `live.jsonl`, and the side panel shows them live, with a search and a filter per agent. Cards show who asked (git name and GitHub login, kept in the new `factory.people` table). The hand-offs show who passed the work to whom, with each agent's note. One search box finds requests by title, request text, agent or teammate. The dashboard applies new status tables on start; run `factory init` after upgrading if you submit before opening it.
- **Dashboard redesign:** one card per request, with what was asked, its status, the agent at work and a line for each agent who worked on it. Every agent has a name, a role and a drawn face; the team strip at the top lifts whoever is working now. Each request opens into its story, time and cost per agent, and rendered documents (sanitised).
- **Fixed:** with `finish: branch` or `pr`, the code reviewer's diff was taken against your local base, so when it was behind the remote, teammates' merged work showed up as part of the change. The diff now starts where the item started.
- **`factory dashboard`:** a page on this machine (127.0.0.1 only) that refreshes itself: every item with its stage, round, cost and age, the agent working now and for how long, each step with its verdict and document, each agent run with its time and cost, and an answer box for waiting items. It reads the status database and the work folder, so there is nothing new to run.
- **Notifications:** a desktop notification when an item waits on you, finishes or fails, and a Slack message if `notify.slack_webhook_env` names a webhook. A security item's message carries no details.
- **Fixed:** a bug report about tests that already fail on the base stopped for good, because the bug could not be proven. Answer `already red` and their failure is the proof; the fix must then make every test pass.
- **Fixed:** agents' own sandbox still denied every `.pem` file and every `.env.*` file, so HTTPS clients could not load the public CA bundle and `git status` failed on the example env file. It now denies private keys and real env files only.
- **Any stack:** a stack without its own guide gets the general builder, which learns the stack from the repo. Put your own guide in `factory-stacks/<stack>/builder.md`. Package caches (Maven, Gradle, Go, Cargo, npm) live in the item's cache, and java, kotlin, go, rust, ruby and dotnet get their package hosts.
- **`warm`:** before any agent runs, the pipeline fills the item's package cache with your own unchanged code and network allowed. Default for java, kotlin and android, whose tools ignore the agents' proxy.
- **`sandbox.docker`:** the test gate, apps for QA and agents' commands may use Docker, for Testcontainers and compose. Off by default.
- **Fixed:** "or stop" in a question did nothing; an answer of "stop" was read as guidance and ran more rounds. Answering `stop`, or `factory stop <config> <item>`, now ends a waiting or interrupted item with nothing merged or pushed.
- **Fixed:** the sandbox's secret-file rules blocked ordinary code and public files: any file named secret-something (a library's `secret.py`), the public CA bundle `cacert.pem` that HTTPS clients load, and even listing the example env file, which broke pytest's collection. The rules now cover secret data files (no extension or a data one), private keys, and folders named `secret(s)`, and they hide contents, not existence. macOS's sandbox regex mis-handles `[^/]`, which made the old rules wider than written.
- **Fixed:** agents' commands inherited the factory's whole environment, so a token or database URL in your shell was visible to them. Every variable that looks secret is now set empty for agents; the Claude CLI keeps what it needs to sign in.
- With `finish: branch` or `pr`, each item fetches the latest base from the remote and starts from it.
- `front_door.account`: the gh login for board calls, when you have more than one. `finish.account` defaults to it.
- **Fixed:** a round committed everything in the worktree, so build output from running the tests (`target/`, reports, caches) landed in the change when the repo had no `.gitignore` for it. A round now commits changes to tracked files and only the new files agents wrote themselves.
- **Fixed:** the test gate could connect to the Docker socket, and through it reach the whole machine. It is now blocked unless `sandbox.docker` is on.
- **`finish`:** an item can end at a pushed branch or a draft pull request instead of a local merge. `finish.account` picks the gh login. A security fix is never pushed.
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
