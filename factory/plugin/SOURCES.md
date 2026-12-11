# Skill sources

Third-party skills, copied unchanged except for deleted files (listed per skill).
Licence texts are in `licenses/`. The factory adapts all of them at run time with
one rule block (`SKILL_RULES` in `pipeline/runner.py`): no asking, no commits, no installs.

Copied 2026-12-09; the design, animation and ponytail skills 2026-12-11. Vetted for hidden instructions and chat-only steps before adding.

| Skill | Source (repo @ commit, path) | Licence | Files removed | Used by |
|---|---|---|---|---|
| tdd | mattpocock/skills @ 1fffdf0c54d9, skills/engineering/tdd | MIT | agents/openai.yaml | builder, qa |
| incremental-implementation | addyosmani/agent-skills @ 57d90c8b288b, skills/incremental-implementation | MIT | | builder |
| code-simplification | addyosmani/agent-skills @ 57d90c8b288b, skills/code-simplification | MIT | | builder |
| python-pro | Jeffallan/claude-skills @ 14dd6441ddd9, plugin/skills/python-pro | MIT | references/packaging.md | builder (python) |
| code-review-and-quality | addyosmani/agent-skills @ 57d90c8b288b, skills/code-review-and-quality | MIT | references/shared/agent-first-clis.md, performance-checklist.md | code-reviewer |
| find-bugs | getsentry/skills @ a582c51ee29d, skills/find-bugs | Apache-2.0 | | code-reviewer |
| test-master | Jeffallan/claude-skills @ 14dd6441ddd9, plugin/skills/test-master | MIT | references/ performance-testing, automation-frameworks, qa-methodology, e2e-testing, security-testing, test-reports | qa |
| test-scenarios | phuryn/pm-skills @ 9af7bfd0bc47, pm-execution/skills/test-scenarios | MIT | | requirement-analyst |
| user-stories | phuryn/pm-skills @ 9af7bfd0bc47, pm-execution/skills/user-stories | MIT | | requirement-analyst |
| writing-plans | obra/superpowers @ 22f0b463e7a5, skills/writing-plans | MIT | | tech-lead |
| architecture-decision-records | wshobson/agents @ 31c8c6b062bf, plugins/documentation-generation/skills/architecture-decision-records | MIT | | app-knowledge |
| security-requirement-extraction | wshobson/agents @ 31c8c6b062bf, plugins/security-scanning/skills/security-requirement-extraction | MIT | references/details.md (Python templates) | security-reviewer |
| gdpr-data-handling | wshobson/agents @ 31c8c6b062bf, plugins/hr-legal-compliance/skills/gdpr-data-handling | MIT | | security-reviewer |
| ui-ux-pro-max | nextlevelbuilder/ui-ux-pro-max-skill @ 95b29e8302d4, .claude/skills/ui-ux-pro-max | MIT | scripts/tests/ | product-designer |
| emil-design-eng | emilkowalski/skills @ 8191efe18fc8, skills/emil-design-eng | MIT | | product-designer |
| animate | emilkowalski/skills @ 8191efe18fc8, skills/animate | MIT | | product-designer |
| choreograph | emilkowalski/skills @ 8191efe18fc8, skills/choreograph | MIT | | product-designer |
| find-animation-opportunities | emilkowalski/skills @ 8191efe18fc8, skills/find-animation-opportunities | MIT | | product-designer |
| ponytail | DietrichGebert/ponytail @ 14f133a35df6, skills/ponytail | MIT | | builder (every stack) |

The factory's own skills (no third-party source): research-sources (market-research, security-reviewer).

Considered and left out: to-tickets, write-spec, domain-modeling (their whole process is a chat with a person).

To change any of this for one project, see "Skills" in the README or run `factory skills <factory.yaml>`.
