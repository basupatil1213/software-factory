# Solution and design stage

After the requirement is approved, two tracks run in parallel. The Solution Architect and the Product Designer stay in sync on what each screen needs from the system.

## Agent 6: Solution Architect

**Input:** the approved requirement.

**Uses:**
- App Knowledge for the current architecture: services, data, APIs, decisions already made.
- Market Research for the technical options already checked live. It can ask for more.
- Web access for official docs.

**Produces a solution design:**
- **Components:** which services, apps and repos change, and what is new.
- **Data:** model changes, migrations, where each piece of data lives.
- **APIs:** contracts between apps, backend and AI, plus third-party integrations.
- **Non-functional:** how each speed, scale, offline and accessibility need is met.
- **Traceability:** every acceptance criterion mapped to where it is implemented.
- **Options considered:** each alternative and why it was rejected, as decision records.
- **Risks:** what could go wrong in the build and how to reduce it.

**Loops with Agent 1** when the design shows a requirement is unclear or too costly. Agent 1 comes to you only if it changes what the member gets.

## Agent 7: Architecture Reviewer

**Reviews:** Agent 6's solution design, before any build work.

**Checks against:**
- **Decisions already made:** recorded architecture decisions and the tech baseline.
- **Consistency:** reuses existing services and patterns instead of inventing new ones.
- **Operations:** deploys, safe migrations, monitoring, failure in production.
- **Cost:** model calls, infrastructure, third-party fees.
- **Tech debt:** nothing the next feature trips over.

**Verdict:** approve, approve with changes, or rework.

**Loop with Agent 6:** up to 3 rounds. Comes to you when they still disagree, a change affects the member, or the design needs to break a recorded decision.

Privacy, security and compliance are not in this agent's scope. Agent 10 owns them.

## Agent 8: Product Designer

**Starts:** when the requirement is approved, at the same time as Agent 6.

**Uses:**
- the requirement's journeys, failure and empty states, and accessibility needs;
- App Knowledge for the existing design system, screens and patterns;
- Market Research for how competitors handle the same flow.

**Produces:**
- the flows: every step of each journey, screen by screen;
- the screens: built from the design system, in every state (loading, empty, error, success);
- the words on screen, in the product's voice;
- an accessibility pass: contrast, text sizes, screen reader labels;
- each screen mapped to the journeys and acceptance criteria it serves.

**Loops with Agent 6** on what each screen needs from the system, and with Agent 1 if a journey does not work once drawn.

## Agent 9: Design Reviewer

**Reviews:** Agent 8's flows and screens.

**Checks:**
- **Design system:** right components, spacing, type and colour; no one-off styles.
- **Consistency:** feels like the same product, follows existing patterns.
- **Journeys:** every step drawn, every state covered.
- **Clarity:** one clear action per screen, plain words.
- **Accessibility:** contrast, text sizes, tap targets, screen reader labels.
- **Traceability:** every acceptance criterion that touches a screen is visibly met.

**Verdict:** approve, approve with changes, or rework.

**Loop with Agent 8:** up to 3 rounds, same rules. You can open any approved design and give feedback, which feeds the Factory Coach.
