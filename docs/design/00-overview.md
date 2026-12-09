# Overview

## Principles

1. **One job per agent.** Each agent has one job, one input and one output.
2. **Makers have checkers.** Every agent that produces work has an independent agent that reviews it.
3. **Loops are capped.** A maker and its checker go back and forth for at most 3 rounds.
4. **A clean approve moves on by itself.** You get a one-line note and a log of what changed in the loop.
5. **You are asked only for decisions that are yours:**
   - stopping or deferring a feature;
   - a change that alters what the member gets;
   - accepting a known risk;
   - breaking a recorded architecture decision;
   - a disagreement that lasts past 3 rounds;
   - releases to environments set to need approval.
6. **Coordination is plain code, not an agent.** Stage rules, round caps, handoffs and notifications are rules, and code follows rules exactly at no model cost.
7. **Project-agnostic.** The factory ships templates. Each project brings one config file that names its repos, stacks, test stages, release targets, connectors, models, budgets and which agents are on.
8. **Live sources, never memory, for anything that changes:** library versions, APIs, laws, platform policies, known vulnerabilities. Every such finding is cited and dated "checked on".

## Agents

| # | Agent | Stage |
|---|---|---|
| 19 | Product Strategist | Product |
| 15 | Intake | Intake |
| 1 | Requirement Analyst | Requirement |
| 2 | Market Research | Requirement |
| 4 | Vision Reviewer | Requirement |
| 10 | Security, Privacy and Compliance Reviewer | Requirement and Trust gate |
| 6 | Solution Architect | Solution |
| 7 | Architecture Reviewer | Solution |
| 8 | Product Designer | Design |
| 9 | Design Reviewer | Design |
| 11 | Tech Lead | Plan |
| 12 | Builders, one per stack, many copies | Build |
| 13 | Code Reviewer | Build |
| 14 | QA | QA |
| 16 | Bug Investigator | Bugs |
| 17 | Release Manager | Release |
| 18 | Release Watcher | After release |
| 3 | App Knowledge | Always on |
| 5 | Factory Coach | Always on |

Numbers are the order the agents were designed in, not the order they run.

## Documents

| File | Covers |
|---|---|
| [01-product.md](01-product.md) | Product Strategist, Company Knowledge, the foundation path |
| [02-intake.md](02-intake.md) | Intake and the paths by work type |
| [03-requirement.md](03-requirement.md) | Requirement Analyst, Market Research, Vision Reviewer |
| [04-trust.md](04-trust.md) | Security, Privacy and Compliance Reviewer, both touchpoints |
| [05-solution-and-design.md](05-solution-and-design.md) | Solution Architect, Architecture Reviewer, Product Designer, Design Reviewer |
| [06-plan.md](06-plan.md) | Tech Lead |
| [07-build-and-review.md](07-build-and-review.md) | Builders and Code Reviewer |
| [08-qa.md](08-qa.md) | QA and test stages |
| [09-bugs.md](09-bugs.md) | Bug Investigator |
| [10-release.md](10-release.md) | Release Manager |
| [11-after-release.md](11-after-release.md) | Release Watcher and connectors |
| [12-knowledge-and-coach.md](12-knowledge-and-coach.md) | App Knowledge, Factory Coach, feedback loop |
| [13-pipeline.md](13-pipeline.md) | The code pipeline, front door, several features at once, cost limits |
| [14-access.md](14-access.md) | Permissions, folders, tools per agent |
| [15-config.md](15-config.md) | The project config file |
