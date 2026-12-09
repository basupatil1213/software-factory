# App Knowledge, Factory Coach and the feedback loop

## Agent 3: App Knowledge

The encyclopedia of the app. It knows the whole system end to end and answers other agents' questions. It answers, and never designs or decides.

**Store:** gbrain running on your own local Postgres with the pgvector extension (`gbrain init --url <postgres-url>`). A Postgres server allows many agents to connect at once. `gbrain doctor` checks that pgvector is installed.

**Code access:** read-only. When an answer depends on exact behaviour, it checks the code. If the store and the code disagree, the code wins and Agent 3 corrects the store.

**What the store holds:**

| Kind | One entry per | Holds |
|---|---|---|
| Features | feature | what it does for the member, screens, services, APIs and tables it uses |
| Journeys | user flow | end-to-end paths across features |
| System map | service, API, table, integration | what each part is for, who calls it, what data it owns |
| Links | relationship | feature, service, table and API links; "depends on", "conflicts with" |
| Decisions | decision | why things are the way they are |
| Requirements | approved requirement | the requirement, linked to the changes that delivered it |
| Change log | merged change | what changed, why, which requirement, which features |
| Glossary | term | domain words and what they mean here |
| In flight | active work item | what it will touch, from its solution and plan |

**Never stored:** source code, secrets, real member data.

**Every entry cites its source:** a commit, a file or a decision. Any agent can check it.

**Sole writer:** only Agent 3 writes to the store.

**Four jobs:**

| Job | When | Reads | Writes |
|---|---|---|---|
| Answer | any agent asks | store, then code if needed | only to fix drift; code wins |
| Record | after every merge | the merged change | change log, plus the features, links and system map entries it touched |
| Bootstrap | once, when a project joins | all repos and docs | the starting store, and a draft project config |
| Sweep | scheduled, for example nightly | store against code | fixes and a drift report |

## Company Knowledge

Knowledge about the business, not the code: who the company is, other products, business model, brand, constraints (team size, budget, deadlines, countries, regulators), partners and go-to-market plans.

**Where it lives:** markdown files in a `company/` folder in git, which you own. The store indexes them so agents can search them.

**Four ways in:**
1. **Guided interview:** the factory asks you one section at a time, drafts each page, and you confirm.
2. **Drop documents:** put decks, PDFs and brand guides in `company/inbox/`. The factory writes structured pages and lists gaps and contradictions for you to settle.
3. **Connect a source:** a read-only connector to Drive, Notion, Confluence or the website. Sweep proposes updates.
4. **Edit directly:** change the markdown file.

**Rules:**
- every fact cites its source;
- conflicts come to you, never guessed;
- agents only propose changes, you confirm;
- each page has a "last confirmed" date, and pages older than 90 days ask you to reconfirm.

## Agent 5: Factory Coach

**When:** on a schedule, for example weekly.

**Reads:** your ratings and the silent signals for each agent, plus cost per agent and model.

**Does:** finds patterns and proposes specific changes to an agent's instructions or model.

**You:** approve each change before the pipeline applies it.

**Checks:** whether a change made that agent's ratings better or worse, using versioned instructions.

## The feedback loop

- At every handoff the pipeline records which agent ran, its input, its output, the model used, and what the next agent did with it.
- You rate any handoff when you like, without stopping the pipeline: good or needs work, plus one line why.
- Silent signals are recorded too:
  - the next agent sent the work back;
  - you overrode a verdict;
  - a gap surfaced later that an earlier agent should have caught;
  - a bug's "how it got through" from the Bug Investigator;
  - a feature that missed its success metrics because the requirement or research was wrong.
- Feedback is stored apart from App Knowledge, in its own space in the same Postgres.
- Every agent's instructions are versioned.
