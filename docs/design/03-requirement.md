# Requirement stage

The goal: a complete requirement, from the member's side and the system's side, that fits the rest of the product.

## Agent 1: Requirement Analyst

**Works with:** you, back and forth, until the requirement is clear.

**Input:** a feature or change from Intake.

**What it does:**
- Questions the idea and pushes back where it is weak.
- Writes the user side: journeys, screens described in words, edge cases, what the member gets.
- Writes the system side: data, services, APIs, what changes where.
- Asks App Knowledge how the feature fits with existing features: overlaps, conflicts, where it belongs.
- Lists the gaps. For each gap it asks you to confirm or decide, or works the gap out with you.
- Calls Market Research for competitors, user voice and technical options.

**Output: a requirement that includes:**
- user journeys and system behaviour;
- fit with existing features;
- acceptance criteria: testable statements of what "done" means;
- success metrics: how we know after launch that it worked, and the analytics events each metric needs;
- non-functional needs: speed, offline behaviour, scale, accessibility;
- failure and empty states: what the member sees when data is missing, a device is not connected, or something errors;
- privacy and security requirements added by Agent 10.

**Done when:** no gaps are open and the Vision Reviewer returns "fits". A clean "fits" moves to the next stage without waiting for you.

## Agent 2: Market Research

**Called by:** Agent 1, Agent 6, Agent 19, and any agent that needs outside facts.

**Researches:**
- **Competitors:** how similar products do this feature, what they charge, what they leave out.
- **User voice:** app store reviews, forums, Reddit. What people love, complain about and ask for.
- **Standards and rules:** clinical guidelines, privacy law, platform policies where relevant.
- **Evidence:** research papers when the feature makes a claim.
- **Technical options:** vendors, APIs and libraries, with cost, limits and lock-in.

**Live data, never memory, for technical options:**
- latest stable version and its release date, from the official source;
- health: last release, project activity, open security issues, deprecation or end-of-life notices;
- announced breaking changes or a major version close to release;
- fit with our stack, using the versions App Knowledge reports;
- every item dated "checked on".

An option that is outdated, near end of life or about to break is flagged, and the brief recommends the current choice.

**Output:** a short brief. Every finding has a source link and date, and fact is kept separate from opinion. It ends with "what this means for our feature": ideas to take, mistakes to avoid, gaps no competitor fills.

**Rules:** primary sources first, no claim without a source, never decides. Every brief is saved through App Knowledge, linked to the requirement, so the same research is not redone.

## Agent 4: Vision Reviewer

**Checks against:** the vision doc (vision, mission, target member, current priorities) and Company Knowledge.

**Two touchpoints:**

1. **Quick check on the raw idea**, before Agent 1 spends effort.
   - Verdict: go, go smaller, or stop.
   - Why, tied to a line in the vision doc.
   - What Agent 1 should watch for.
2. **Full review of the finished requirement.**
   - Verdict: fits, fits if trimmed (with exactly what to cut and why), not now (with what has to be true first), or doesn't fit (with which part of the vision it works against).
   - Scorecard, one line each: serves the core member? right time? strengthens or dilutes? smaller version with most of the value? crosses a hard line?
   - Evidence: every point quotes the vision doc line it judges against.
   - Open questions the vision doc does not cover. Your answers are added to the vision doc.

**Loop with Agent 1:** up to 3 rounds. On "fits if trimmed", Agent 1 makes the trim and sends it back.

**Comes to you when:**
- the verdict is "not now" or "doesn't fit";
- a trim would change what the member gets;
- they still disagree after 3 rounds;
- the vision doc does not cover the question.

Every verdict is saved through App Knowledge next to the requirement.
