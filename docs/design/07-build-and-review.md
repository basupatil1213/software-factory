# Build and code review

## Agent 12: Builders

**One builder template per stack**, shipped with the factory: for example java-spring, python, swift-ios, kotlin-android, typescript-web, infrastructure (Terraform, Kubernetes, gitops), and a generic fallback. A project can add its own. The project config maps each repo to a stack.

**Many copies at once.** The pipeline starts as many copies of a builder as there are ready tasks for that stack, up to the stack's cap in the config. A task is ready once everything it depends on is merged.

**Each copy works alone:**
- its own git worktree and branch;
- its own ports and its own test database in Docker;
- one task, one branch, one pull request.

**Rules:**
1. **Test first:** write the failing test from the task's acceptance criteria, then make it pass.
2. **Stay in scope:** only what the task says. Anything else becomes a note to Agent 11.
3. **Repo conventions:** asks App Knowledge how the repo does things before writing anything new.
4. **Live docs:** checks the current official docs for every framework, library or API it uses, against the version in the repo.
5. **New dependency:** latest stable version, checked live, with its health checked.
6. **Vulnerability scan:** runs the stack's scanner on dependencies it touches and looks up live advisories.
7. **Tests on touched modules only,** not the full suite.
8. **Draft pull request,** linked to its task. It never merges and never pushes to a main branch.

**Done checklist before the pull request:**
1. Builds, lint and format pass, tests pass, no secrets in the diff. The description lists each acceptance criterion with the test that proves it.
2. **Proof for screen work:** runs the app, takes screenshots of every state, compares them with the approved screens, attaches them.
3. **Staying current:** updates from the base branch and resolves conflicts in its own files. A conflict in someone else's work goes to Agent 11.
4. **Contract mismatch:** never works around it. Raises it to Agent 11, which fixes the contract first.
5. **Safe migrations:** works with the version already in production. Add first, remove only later.
6. **Config and secrets:** never in code. New ones are listed in the pull request and added to the release plan.
7. **Knowing when to stop:** a budget of attempts and time. If tests still fail, it stops and reports what it tried. Deleting, skipping or weakening a test to get green is never allowed.
8. **Real failure or flaky test:** a failure unrelated to its change is reported with evidence, and that test is not touched.

**Upgrades and vulnerabilities are raised, never fixed silently inside a task:**

| Finding | Builder does | Who decides |
|---|---|---|
| Existing dependency outdated, no risk | notes it in the pull request, carries on | Agent 11 adds an upgrade task later |
| Upgrade needed for this task to work | stops that part, raises it | Agent 11, with Agent 6 if the solution changes |
| Vulnerability, low or medium | raises it, carries on | Agent 11 plans the fix, Agent 10 confirms severity |
| Vulnerability, critical or high | stops, raises it; the pull request cannot merge | Agent 10 sets severity and fix, Agent 11 schedules it first |
| A safer library would be better | raises it | Agent 6 decides, Agent 2 researches if needed |

**Goes back to Agent 11 when** the task is unclear, bigger than sized, or blocked by something not in the plan.

## Agent 13: Code Reviewer

**One reviewer template per stack,** the same stacks as the builders.

**Independent:** starts fresh with none of the builder's context. The config can put it on a different model from the builder.

**The pipeline runs the mechanical checks first:** build, lint, tests, vulnerability scan, secret scan. A red check goes straight back to the builder.

**Checks:**
- **Does the task:** every acceptance criterion it claims is actually met.
- **Real tests:** test behaviour, would fail if the code broke, none weakened, skipped or deleted.
- **Scope:** only what the task asked.
- **Matches the solution:** follows Agent 6's design and the contract; drift is flagged.
- **Secure code:** input checks, authorization on every endpoint, no sensitive data in logs.
- **Safe migrations.**
- **Simple and readable:** reuses what exists, no needless abstraction, follows repo conventions.
- **Performance:** no obvious slow paths.
- **Proof:** screenshots match the approved screens.
- **AI features:** eval sets pass; a prompt change that drops the score is blocked.

**Output:** comments tied to lines, tagged must-fix or suggestion, plus a verdict: approve, changes requested, or wrong approach (sent to Agent 11).

**Loop with the builder:** up to 3 rounds. Pulls in Agent 6 on design drift and Agent 10 on security findings. Comes to you only on a lasting disagreement or a risk to accept.

**Approved pull requests wait.** Nothing merges until the slice passes the first QA stage.
