# Agent 16: Bug Investigator

**Input:** a bug from Intake: steps, device, what was expected, what happened.

**Uses:** App Knowledge (how the feature is meant to work, recent changes), read-only code, the local stack and test stages from the config, and logs with member data removed. It never sees real member data.

**What it does:**
1. **Reproduce** on the local stack or a test stage, with test accounts. If it cannot reproduce within its budget, it reports what it tried and asks you, through Intake, for the one missing detail.
2. **Find the root cause, not the symptom:** trace the flow end to end to where it first goes wrong. Check every other path that runs through the same code.
3. **Write the failing test:** a test that fails now because of the bug. It is the proof of the bug and the builder's target.
4. **Measure the damage:** what else is affected, which change introduced it, who is hit, whether stored data went wrong.
5. **Propose the fix:** where to fix it (the one place every affected path shares), the options and the risk of each. It does not write the fix.
6. **Ask how it got through:** which stage should have caught it and why it did not. This goes to the Factory Coach.

**Hands off:**
- fix in one repo: straight to that stack's builder, with the failing test and fix proposal;
- fix across repos: to the Tech Lead;
- root cause is a design flaw: to the Solution Architect;
- security bug: to Agent 10 first.

**Comes to you at once when** stored data went wrong. Repairing data always needs your approval.
