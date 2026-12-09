# Agent 18: Release Watcher

Two jobs on two timescales.

## 1. Watch, from release through the first days

- Compares errors, crashes, slow responses, failed calls and log patterns with the week before release.
- On a spike, files a bug through Intake with evidence and severity.
- On anything critical, alerts you and the Release Manager at once.
- Reads member voice: store reviews and support messages about the feature.

## 2. Measure, weeks later

- Checks the requirement's success metrics against their targets.
- Verdict: met, partly met, or missed, with likely reasons.
- Recommends: keep, improve (a change request through Intake), or remove.
- Reports to you, Agent 1, the Vision Reviewer and the Product Strategist. App Knowledge records the outcome on the feature's entry.
- Tells the Factory Coach when a feature missed because the requirement or research was wrong.

**Privacy:** aggregate numbers only, never an individual, following the minimum group sizes in the compliance register.

## Connectors

Agents reach outside tools only through connectors, set once per project. No agent holds a key.

```yaml
watch:
  errors: sentry
  analytics: posthog
  reviews: [app-store, play-store]
  watch_days: 7
  measure_after_days: 30

connectors:
  sentry:    { type: mcp, key_from: env:SENTRY_READ_TOKEN }
  posthog:   { type: mcp, key_from: env:POSTHOG_READ_KEY }
  app-store: { type: api, key_from: keychain:asc-readonly }
```

- A connector is an MCP server or a small API client. The agent calls its tools and never makes raw API calls.
- Keys live in an environment variable, the keychain or a secrets manager. The agent sees data, never the key.
- You create read-only keys with the smallest scope each tool allows. The factory never creates accounts or keys. The Release Manager has its own separate deploy keys.
- The factory ships connector templates for common tools. Any MCP server or command can be added.
- At onboarding, each connector gets one test call, and you are warned if a key has more access than needed.
