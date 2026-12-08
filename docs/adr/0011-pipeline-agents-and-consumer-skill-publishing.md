# ADR 0011: Pipeline agents and skills live in this repository; the consumer skill is published with each release

- Status: accepted (amends ADR 0006 and ADR 0009)
- Date: 2026-10-18

## Context

The work of improving the archive follows a few repeatable loops: probe the
split corpus, diagnose the worst volume from its page text, patch a rule
with a test, re-split that volume from the OCR cache, re-probe and check
that nothing else moved; test an OCR setting on pages with known garbles
before trusting it; re-split and rebuild after a rule change; add a new
session each year; cut a release. Each loop carries hard-won detail (the
ingest never deletes stale section files, zsh does not word-split
variables, commit signing fails when the password vault is locked, a rule
that fixes one volume can shift another by one) that so far existed only
in conversation.

Those loops serve a developer working in this codebase. The agent skill in
`skills/azlex-statutes/` serves a different reader, an agent answering
questions from the data, and must not be diluted with pipeline detail.
ADR 0009 placed that skill here because it changes with the server's tool
contracts; ADR 0006 placed the data elsewhere, in a repository that does
not exist yet. Consumers who clone the data will expect the skill there.

## Decision

- Pipeline agent definitions live in `.claude/agents/` and pipeline skills
  in `.claude/skills/` of this repository, and both are versioned. The rest
  of `.claude/` (local settings, worktrees, locks) stays ignored. Agents
  are modelled on the openstates `scraper-rewrite` pattern: a small
  frontmatter (`name`, `description`, `tools`, `model`, `permissionMode`)
  and a body of Input, Keys to your job, Recommended process, Approved
  commands and Report.
- The consumer skill keeps its single source in `skills/azlex-statutes/`,
  with a templated coverage block. Each release (`scripts/build_dist.sh`)
  copies it to `dist/skill/azlex-statutes/` and fills the coverage block
  from the manifest. That copy is the one the data repository will carry,
  next to the artifact, so a consumer always gets the skill that matches
  the data in hand.
- The consumer skill also describes how to read the Markdown tree directly,
  for agents that do not run the server.
- The data repository is still not created; the release folder under
  `dist/` is the complete publishable unit until it is.

## Consequences

- An agent can run the review loop with one instruction instead of
  rediscovering the process; the regression gate (control volumes from
  other eras) is enforced by the agent, not remembered by a person.
- Pipeline skills and agents change with the code and are reviewed with
  it; the consumer skill still changes with the server.
- The published skill copy is generated; editing it by hand is a mistake,
  the source is in `skills/`.
- Two skill locations now exist with different audiences; the README says
  which is which.

## Update (2026-10-23)

The consumer skill is also packaged as a Claude Code plugin
(`.claude-plugin/plugin.json` at the repository root), which bundles
`skills/azlex-statutes` with the MCP server run through `uvx`. The
pipeline skills and agents under `.claude/` are not part of the plugin.
The README is now written for users of the server; the operator's guide is
`docs/pipeline.md`.
