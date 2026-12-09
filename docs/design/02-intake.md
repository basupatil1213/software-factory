# Agent 15: Intake

The single door for all work. Sorting free text into a kind of work takes judgement, so this is an agent, on a fast and cheap model.

**Takes work from:** you (a chat command or a new issue on the board), the Product Strategist, and later bug reports, store reviews, release alerts and member feedback.

**For each item it:**
1. **Checks for duplicates:** asks App Knowledge whether this exists, is in flight, or was decided against. If so, it tells you instead of starting again.
2. **Checks there is enough to start:** if not, asks you the one missing thing.
3. **Sorts it into one path.**
4. **Sets priority:** severity for bugs, your stated priority for everything else.

## Paths

Stages: In (Intake), Rq (Requirement), So (Solution), De (Design), Tr (Trust gate), Pl (Plan), Dx (Diagnose), Bu (Build and review), QA, Re (Release and watch).

| Type | Path |
|---|---|
| New feature | In, Rq, So and De in parallel, Tr, Pl, Bu, QA, Re |
| Change to an existing feature | the same path, but Agent 1 writes only the change; Design runs only if screens change; the Vision Reviewer only if the purpose changes; Solution only if structure changes; Agent 10 always runs if data is involved |
| Bug | In, Dx, Bu, QA, Re |
| Security issue | In, Agent 10 first at top priority, then the bug path |
| Tech debt or upgrade | In, Pl, Architecture Reviewer if structural, Bu, QA with regression, Re |
| Question only | answered by App Knowledge or Market Research; nothing is built |
| Foundation | see [01-product.md](01-product.md) |

**Reclassifying is allowed.** A "small change" that turns out big moves to the feature path. A "bug" that is really a missing feature moves to the feature path. You get a one-line note each time.

Bugs and security issues skip the work-in-progress queue.
