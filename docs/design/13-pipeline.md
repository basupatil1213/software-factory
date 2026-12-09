# The pipeline

Plain code, not an agent. Agents talk to each other directly inside a stage. Between stages, the pipeline moves the work.

**It owns:**
- one status table: every work item, its stage, its round counts, its cost; the single source of truth;
- the stage rules (for example "fits: next stage; not now: ask the user");
- round caps on every loop;
- the handoff log for the feedback loop;
- failures and retries;
- merging, after the gates pass; no agent can merge;
- shared numbers: migration versions and app build numbers are handed out at merge time, never chosen by agents;
- every notification to you.

If a stage later needs judgement about what to do next, that judgement becomes an agent inside the stage, not part of the pipeline.

## Front door: GitHub for now

- **Submit:** a chat command such as `/factory "members should be able to..."`, or a new issue. Both go to Intake.
- **Status:** one card per item on a GitHub Project board, one column per stage. Each card shows type, stage, round counts, cost so far, and links to every document and pull request. The pipeline writes the board; the board is a view of the status table.
- **Waiting on you:** one column. Each question stands alone: context in two lines, the options, the agent's recommendation. You answer in a comment or in chat.
- **Rate handoffs:** each handoff posts a short comment. React 👍 or 👎 and optionally reply with why.
- **Notifications:** only for "waiting on you", critical alerts and releases.
- **Documents:** each item's files in `work/<item-id>/`, linked from the card.

A dashboard can come later as a read-and-click layer over the same status table, with no migration.

## Several features at once

1. **In-flight entries:** App Knowledge keeps what each active item will touch.
2. **Overlap checks** at Intake (same idea), Solution (same components) and Plan (same files).
3. **Collisions:**

| Collision | What happens |
|---|---|
| Same code, compatible changes | higher priority goes first, the other builds on top |
| Same shared piece | one shared task, built once |
| Same screen or behaviour, different intent | you decide |

4. **Work-in-progress limit** in the config, for example 3 features. New ones wait at Intake in priority order. Bugs and security issues skip the queue.
5. **Shared numbers** come from the pipeline.
6. **Testing the combination:** each local QA run gets its own stack; regression runs after every merge; deploys to shared stages go through a queue.
7. **Release stays independent** per feature.

## Cost limits

Every run is measured: tokens and cost per agent, model, item and stage, plus outside costs such as CI minutes.

```yaml
budgets:
  per_item: { feature: 40, change: 15, bug: 8, tech_debt: 10 }   # dollars, placeholders
  per_run:  { default: 3, builder: 5 }
  factory:  { daily: 60, monthly: 1000 }
  warn_at: 80%
```

- **80%:** a note on the card and to you; nothing stops.
- **100% of an item:** the item pauses at its next handoff and asks you: add budget, simplify, or stop.
- **100% daily or monthly:** no new runs; work in progress finishes its step and waits. Security issues and critical bugs are exempt.
- **Runaway guards:** the per-run budget, a stop on repeated actions with no progress, the 3-round cap.
- **Estimate first:** the Tech Lead's estimate comes to you before build if it is over budget.
- **Cost feeds the Coach** next to ratings, per agent and model.
