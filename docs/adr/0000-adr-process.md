# ADR 0000: Record architecture decisions as ADRs

- Status: accepted
- Date: 2026-10-17

## Context

azlex is a long-running archive and tooling project whose shape is set by a
small number of deliberate choices about scope, sources, data model and
delivery. Those choices were made in conversation and would otherwise live
only in chat history.

## Decision

Every decision that constrains future work is recorded in `docs/adr/` as a
numbered Markdown file (`NNNN-kebab-title.md`) with the sections Status,
Date, Context, Decision and Consequences. A decision is changed by writing a
new ADR that supersedes the old one, never by editing history. The index in
`docs/adr/README.md` lists every ADR with its status.

## Consequences

Agents and people reading the repo can find out why things are the way they
are without the original conversation. The MCP server exposes the decision
list so an agent can learn the project's limits. Recording a decision costs a
few minutes; not recording it costs the next person a day.
