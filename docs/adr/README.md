# Architecture decision records

| ADR | Title | Status |
|---|---|---|
| [0000](0000-adr-process.md) | Record architecture decisions as ADRs | accepted |
| [0001](0001-product-goal-join-of-statute-versions-and-legislative-events.md) | The product is the join between statute versions and the legislative events that changed them | accepted |
| [0002](0002-phased-delivery.md) | Deliver in three phases, with an early release in the first week | accepted |
| [0003](0003-join-horizon-1997-onward-and-honest-uncertainty.md) | The full join covers 1997 onward; every answer carries its evidence and its gaps | accepted |
| [0004](0004-sources-and-access-policy.md) | Sources and how we access them | accepted |
| [0005](0005-markdown-files-are-the-source-of-truth-sqlite-index-is-derived.md) | Markdown files are the source of truth; the SQLite index is derived | accepted |
| [0006](0006-code-only-repository-data-artifacts-elsewhere.md) | This repository holds code; data artifacts live elsewhere | accepted |
| [0007](0007-effective-date-model.md) | Effective dates: printed general date, signature date, per-section clauses, explicit uncertainty | accepted |
| [0008](0008-mcp-server-python-fastmcp-local-first-hosted-later.md) | MCP server in Python/FastMCP, local-first, hosted later | accepted |
| [0009](0009-agent-skill-lives-in-skills-directory.md) | The agent skill is versioned with the server under `skills/` | accepted |
| [0010](0010-scrapy-and-markdown-archive-layout.md) | Scrapy, Markdown archive layout, cached OCR and re-splittable heuristic | accepted |
| [0011](0011-pipeline-agents-and-consumer-skill-publishing.md) | Pipeline agents and skills live here; the consumer skill is published with each release | accepted |
| [0012](0012-browser-app-in-web-as-an-mcp-client.md) | A browser app in `web/`, in Node, that reaches the index only through the MCP server | accepted |
| [0013](0013-appropriations-from-the-annual-financial-report.md) | Appropriations and their spending, from GAO's Annual Financial Report, linked to the acts that made them | accepted |
| [0014](0014-executive-budget-beside-the-afr.md) | The Executive Budget's agency tables beside the AFR: the Governor's recommendation, and actuals for the AFR's missing years | accepted |
| [0015](0015-azlex-tools-subpackages.md) | azlex_tools grouped into subpackages by source | accepted |
| [0016](0016-verifying-the-index.md) | Verifying the index: a register of verified facts checked on every build, consistency rules, sampled audits with published error rates | accepted |
| [0017](0017-dates-settled-from-the-acts-words.md) | Effective dates no rule reads are settled row by row from the acts' words, as machine readings, in a review file | accepted |
