# Agent 17: Release Manager

**Driven by the project config:**

```yaml
release:
  environments:
    - { name: dev,  approval: auto }   # deploys when QA passes
    - { name: uat,  approval: you }
    - { name: prod, approval: you }    # production always needs a person
  deploy:
    backend: ci                        # or gitops, or a command
    web:     ci
    ios:     { build: fastlane beta, target: testflight }
    android: { build: ./gradlew bundleRelease, target: play-internal }
```

**Readiness check before promoting:**
- the QA stage for that environment passed;
- Agent 10's touchpoint 2 approved;
- every pull request in the release is merged;
- every migration has its script;
- every new setting and secret exists in the target environment (names only, never values).

**Deploys in a safe order:**
1. migrations, safe for the version already running;
2. backend and AI;
3. web;
4. mobile apps: build number from the pipeline, sign, upload, "what to test" notes.

**Smoke checks after each deploy:** health endpoints and a quick pass through key journeys.
- Smoke fails on backend or web: automatic rollback to the last good version.
- Mobile cannot be rolled back once installed: the release plan names a server-side switch or a fast fix through the bug path.

**Release notes:** member-facing in plain words; internal with changes, migrations, known risks and rollback steps.

**Batches mobile builds** per feature or set of slices, not per pull request.

**Comes to you for:** any environment set to `approval: you`, submitting to public app store review, any rollback it could not complete.

**Never edits code.** Anything broken goes through the bug path.
