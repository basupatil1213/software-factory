# Software Factory

A team of AI agents that takes a product from idea to measured releases, for any project.

Agents talk to each other inside a stage. Plain code moves work between stages, and that code is the only part that merges or asks you anything.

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

## Design

The design is in [docs/design](docs/design). Start with [00-overview.md](docs/design/00-overview.md). The visual sign-off page is [docs/signoff/index.html](docs/signoff/index.html).

## Status

The design is approved. The factory is not built yet.
