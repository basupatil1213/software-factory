---
name: research-sources
description: Where to find primary sources for competitors, user opinion, rules and technical options, how to check that they are current, and how to cite them. Use for any research that ends up in a brief or a requirement.
---

# Research sources

Written for the factory. A finding is only as good as its source and its date.

## Rank your sources
1. **Primary:** the official thing itself. Docs, pricing page, changelog or release notes, the law's text, the regulator's own guidance, the app's store page.
2. **Secondary, named:** a reputable outlet or analyst quoting a primary source. Find and cite the primary source instead when you can.
3. **Leads only:** blogs, listicles, AI summaries, forum answers. Use them to find primary sources, never as the source.

When two sources disagree, cite both, say which is newer, and prefer the primary one.

## Technical options (libraries, vendors, APIs)
Check each of these live and date it:
- **Latest stable version and its date:** the package registry (pypi.org/project/<name>, npmjs.com/package/<name>, crates.io, Maven Central) or the project's releases page.
- **Health:** date of the last release, whether issues get answers, number of maintainers. A project with no release in 18 months is a flag, not a verdict.
- **Security:** open advisories in the GitHub Advisory Database (github.com/advisories) or OSV (osv.dev).
- **End of life:** endoflife.date for runtimes and frameworks; the vendor's own deprecation page.
- **Breaking changes:** the changelog, and any announced next major version.
- **Cost and limits:** the official pricing page. Note the currency, the plan name and any free-tier limits.

## Competitors
- Use the product's own site, help centre and pricing page for what it does and charges.
- Say what it leaves out only when you checked where it would be documented.
- Date pricing: it changes often.

## User voice
- App store pages (apps.apple.com, play.google.com), Reddit, product forums, review sites.
- These are anecdotes. Report patterns ("8 of the 20 newest reviews mention X"), not single quotes as facts, and say how many you read.

## Rules and law
- Primary text only: the official journal or legislation site (for example eur-lex.europa.eu, legislation.gov.uk, ecfr.gov) and the regulator's own guidance.
- Note the version or date in force. Never summarise law from memory.
- Where the meaning is unclear, say so and recommend a qualified person. Never conclude "compliant".

## Citing
- One finding per line, then `[source](url), checked <YYYY-MM-DD>`.
- Quote at most one short phrase from a source; summarise the rest in your own words.
- If a page is paywalled, blocked or gone, say so. Do not guess what it says.
- If you found nothing, write "No source found" for that question.
