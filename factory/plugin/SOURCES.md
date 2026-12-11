# Skill sources

Third-party skills, copied unchanged except for deleted files (listed per skill).
Licence texts are in `licenses/`. The factory adapts all of them at run time with
one rule block (`SKILL_RULES` in `pipeline/runner.py`): no asking, no commits, no installs.

Copied 2026-12-09; the design, animation, ponytail and per-agent gap skills 2026-12-11. Vetted for hidden instructions and chat-only steps before adding.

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
| review-animations | emilkowalski/skills @ 8191efe18fc8, skills/review-animations | MIT |  | design-reviewer |
| accessibility | addyosmani/web-quality-skills @ afa8da942115, skills/accessibility | MIT |  | design-reviewer |
| architecture-designer | Jeffallan/claude-skills @ 14dd6441ddd9, plugin/skills/architecture-designer | MIT |  | architecture-reviewer |
| codebase-design | mattpocock/skills @ de544d8daf3a, skills/engineering/codebase-design | MIT | agents/openai.yaml | architecture-reviewer |
| product-vision | phuryn/pm-skills @ 9af7bfd0bc47, pm-product-strategy/skills/product-vision | MIT |  | vision-reviewer |
| value-proposition | phuryn/pm-skills @ 9af7bfd0bc47, pm-product-strategy/skills/value-proposition | MIT |  | vision-reviewer |
| systematic-debugging | obra/superpowers @ 22f0b463e7a5, skills/systematic-debugging | MIT |  | bug-investigator |
| ponytail-review | DietrichGebert/ponytail @ 14f133a35df6, skills/ponytail-review | MIT |  | code-reviewer |
| verification-before-completion | obra/superpowers @ 22f0b463e7a5, skills/verification-before-completion | MIT |  | builder (every stack) |
| swiftui-pro | twostraws/SwiftUI-Agent-Skill @ f2920b639952, swiftui-pro | MIT | agents/openai.yaml, assets/ (icons) | builder (ios) |
| swift-expert | Jeffallan/claude-skills @ 14dd6441ddd9, plugin/skills/swift-expert | MIT |  | builder (ios) |
| jetpack-compose-performance | android/skills @ 3b5552aefa4c, jetpack-compose/jetpack-compose-performance | Apache-2.0 |  | builder (android) |
| testing-setup | android/skills @ 3b5552aefa4c, testing/testing-setup | Apache-2.0 |  | builder (android) |
| react-expert | Jeffallan/claude-skills @ 14dd6441ddd9, plugin/skills/react-expert | MIT |  | builder (web) |
| typescript-pro | Jeffallan/claude-skills @ 14dd6441ddd9, plugin/skills/typescript-pro | MIT |  | builder (web) |
| animation-performance | emilkowalski/skills @ 8191efe18fc8, skills/animation-performance | MIT |  | builder (web) |
| gsap-core | greensock/gsap-skills @ aed9cfd32777, skills/gsap-core | MIT |  | builder (web) |
| gsap-timeline | greensock/gsap-skills @ aed9cfd32777, skills/gsap-timeline | MIT |  | builder (web) |
| java-architect | Jeffallan/claude-skills @ 14dd6441ddd9, plugin/skills/java-architect | MIT |  | builder (java) |
| spring-boot-engineer | Jeffallan/claude-skills @ 14dd6441ddd9, plugin/skills/spring-boot-engineer | MIT |  | builder (java) |
| api-designer | Jeffallan/claude-skills @ 14dd6441ddd9, plugin/skills/api-designer | MIT |  | solution-architect |
| database-optimizer | Jeffallan/claude-skills @ 14dd6441ddd9, plugin/skills/database-optimizer | MIT |  | solution-architect |
| playwright-expert | Jeffallan/claude-skills @ 14dd6441ddd9, plugin/skills/playwright-expert | MIT |  | qa |
| competitor-analysis | phuryn/pm-skills @ 9af7bfd0bc47, pm-market-research/skills/competitor-analysis | MIT |  | market-research |
| user-personas | phuryn/pm-skills @ 9af7bfd0bc47, pm-market-research/skills/user-personas | MIT |  | market-research |

The factory's own skills (no third-party source): research-sources (market-research, security-reviewer).

Considered and left out: to-tickets, write-spec, domain-modeling (their whole process is a chat with a person).

To change any of this for one project, see "Skills" in the README or run `factory skills <factory.yaml>`.
