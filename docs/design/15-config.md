# The project config

One file per project, kept in the project. App Knowledge's Bootstrap drafts it; you confirm it. The factory ships the templates and defaults; the file only says what differs.

```yaml
project: example

repos:
  - name: backend
    path: ../backend            # or a git URL
    stack: java-spring
    test: ./mvnw test -pl {module}
    run: ./mvnw spring-boot:run
    needs: [postgres]
    max_builders: 3
  - name: ios
    path: ../ios
    stack: swift-ios
    test: xcodebuild test -scheme App
    max_builders: 2
  - name: web
    path: ../web
    stack: typescript-web
    test: npm test
    max_builders: 2

qa:        # see 08-qa.md
release:   # see 10-release.md
watch:     # see 11-after-release.md
connectors: # see 11-after-release.md
budgets:   # see 13-pipeline.md

wip_limit: 3

front_door:
  board: github-projects       # or linear, jira, through a connector
  notify: slack                # or email, push

models:
  default: claude-sonnet-5-5
  agents:
    product-strategist:    claude-opus-5-5
    requirement-analyst:   claude-opus-5-5
    vision-reviewer:       claude-opus-5-5
    solution-architect:    claude-opus-5-5
    architecture-reviewer: claude-opus-5-5
    security-reviewer:     claude-opus-5-5
    factory-coach:         claude-opus-5-5
    app-knowledge:         claude-haiku-5-5
    intake:                claude-haiku-5-5
  builders:                    # optional per-stack override
    swift-ios: claude-opus-5-5

agents:
  vision-reviewer:       { on: false, instead: you }
  architecture-reviewer: { on: false, instead: skip }
  product-designer:      off   # API-only project
  design-reviewer:       off
  security-reviewer:     on    # off needs risk_accepted: true
  release-watcher:       off
  loops: { max_rounds: 3 }
```

## Models

- Factory defaults live in the factory; a project overrides only what it needs.
- Stronger models where a mistake travels far (requirement, architecture, security, review), mid-tier where work is bounded (building, planning, design), fast where an agent is called constantly (App Knowledge, Intake).
- Every run records its model, so the Coach can compare models on real work.
- The pipeline checks that every named model exists before running anything.

## Turning agents on and off

| Agents | Can be turned off? |
|---|---|
| Pipeline, Intake, App Knowledge, Tech Lead, Builders | no, core |
| Security, Privacy and Compliance Reviewer | only with `risk_accepted: true` |
| All others | yes: `instead: you` sends the step to you; `instead: skip` drops it and marks the handoff "not checked" |

**Checked before any run.** The pipeline stops with a clear message if a core agent is off, a pair makes no sense (for example the Design Reviewer on while the Designer is off), or a risky agent is off without saying so.

**Shows what will run:** after validation it prints the effective path for each work type, so you see what changed before any work starts.

Per-agent settings (round caps, models, budgets, approval points) live in the same file. Everything else keeps the factory defaults.
