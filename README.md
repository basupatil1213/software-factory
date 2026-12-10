# Software Factory

A team of AI agents that takes a product from idea to measured releases, for any project.

Agents talk to each other inside a stage. Plain code moves work between stages, and that code is the only part that merges or asks you anything.

**Start here:** [docs/setup.md](docs/setup.md) takes you from a fresh machine (macOS, Linux, or Windows with WSL2) to your first item. `factory doctor factory.yaml` checks your setup and says how to fix each gap.

## How work flows

```
Product Strategist (19) ──features in roadmap order──▶ Intake (15)
                                                          │
            ┌─────────────────────────────────────────────┘
            ▼
  Requirement (1, with 2, 4, 10)
            │
     ┌──────┴──────┐
     ▼             ▼
  Solution       Design
  (6 ↔ 7)        (8 ↔ 9)        run in parallel, kept in sync
     └──────┬──────┘
            ▼
  Trust gate (10)  ▶  Plan (11)  ▶  Build (12 ↔ 13)  ▶  QA (14)  ▶  Release (17)  ▶  Watch (18)
                                         ▲                 │                              │
                                         └── Diagnose (16) ◀── bugs                       │
                                                                                          │
  outcomes and feedback ◀─────────────────────────────────────────────────────────────────┘
```

Always on: App Knowledge (3), Company Knowledge, Factory Coach (5), the pipeline (code), the feedback loop.

### When a run is cut off

If the laptop sleeps or shuts down, or the process ends, the item is not lost. An agent that sends nothing for
10 minutes after the laptop wakes (`idle_minutes` in its instructions) is stopped, and the item becomes
**interrupted**. So does any item still marked running when its process is gone. `factory resume factory.yaml
<item>` carries it on from its saved place: approved designs, the worktree and its round count are kept.
`factory sync` resumes interrupted items by itself.

### Stacks

Each repo names a stack, and the factory ships a builder for it: `python`, `web`, `ios`, `android`,
`infrastructure` and `ai-evals` (prompts and their eval sets), in `factory/stacks/<stack>/builder.md`. The
infrastructure builder never applies anything, and the ai-evals builder never lowers the pass bar.

### QA on the running app

A QA stage with `apps` gets a browser run after the test gate: the pipeline starts each repo in `up` with its
`run` command (the changed repo from its worktree, all in the OS sandbox), waits for the URLs, and QA walks
every journey as a member would, with screenshots, against the approved screens. A failure goes back to the
builder like any other finding. The browser is the Playwright MCP server, pinned in `qa.browser`
(default `@playwright/mcp@0.0.86`), and may open only the app's own origins.

```yaml
qa:
  stages:
    - name: local
      up: [api, web]
      apps: { web: http://127.0.0.1:5173 }
```

### When an item waits on you

An item stops at "Waiting on you" with one question: Intake needs something, the Vision Reviewer or Security
Reviewer said no, the agents could not agree in the round limit, or your checkout moved before the merge.
Answer it and it carries on from where it stopped, with your answer as the owner's decision:

- `factory answer factory.yaml <item> "<your answer>"`, or
- a comment on its issue that starts with `/answer`, picked up by the next `factory sync`.

## Skills

Each agent gets a few skills: short guides that teach method, such as test-first or a review checklist.
The factory ships 11, taken from well-used open-source collections; `factory/plugin/SOURCES.md` lists
where each came from and its licence. An agent sees only the skills its file lists
(`skills: [...]` in `factory/agents/<agent>.md`), never your own installed ones.

A project changes them in its `factory.yaml`, without editing the factory:

```yaml
skills:
  dir: factory-skills          # default; holds the project's own skills
  agents:
    builder: {add: [house-style], remove: [python-pro]}
    code-reviewer: {add: [our-review-rules]}
```

- **Add your own:** put it in `factory-skills/skills/<name>/SKILL.md` and add it to an agent.
- **Change one of the factory's:** copy it to `factory-skills/skills/<same name>/` and edit the copy. Same name wins.
- **Check what each agent gets:** `factory skills factory.yaml`.

## Design

The design is in [docs/design](docs/design). Start with [00-overview.md](docs/design/00-overview.md). The visual sign-off page is [docs/signoff/index.html](docs/signoff/index.html).

## Status

Built and tested through Plan, Build, QA (tests and the running app), Review and Merge. Release and After release are designed, not built.
