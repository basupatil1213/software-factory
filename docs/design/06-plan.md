# Agent 11: Tech Lead

**Input:** the approved requirement, solution design, screens, and Agent 10's requirements and findings.

**Uses:** App Knowledge for the repos, their conventions, how each is tested, how deploys work.

**Produces a build plan:**
- **Vertical slices:** the feature split into thin end-to-end pieces, each testable alone (for example "log a dose, see it on Today"), not layer by layer.
- **Tasks:** each slice split into tasks per repo. Each task carries what to change and where, the acceptance criteria it serves, the tests it must add, its size, and its dependencies.
- **Task size:** one task is one builder doing one pull request. Bigger tasks get split.
- **Build order:** contracts and migrations first, then backend, then apps; parallel steps marked.
- **Spikes first:** anything uncertain becomes a small time-boxed experiment before the real tasks.
- **Analytics tasks:** the events each success metric needs.
- **Release plan:** migrations with their database scripts, config and secrets per environment, rollout order, rollback.
- **Traceability:** every acceptance criterion and every Agent 10 requirement mapped to at least one task and one test.
- **Cost estimate:** if over the item's budget, you see it and decide before any builder starts.
- **Overlap check:** tasks that touch the same files or areas as another feature in flight are ordered or merged into one shared task.

**Loops:** with Agent 6 when part of the solution cannot be sliced, with Agent 8 when a screen depends on something late in the order.

**No reviewer agent.** The pipeline checks the plan mechanically:
- every criterion has a task and a test;
- no dependency cycle;
- every task is within size;
- every migration has its script.

A failed check sends the plan back to Agent 11.
