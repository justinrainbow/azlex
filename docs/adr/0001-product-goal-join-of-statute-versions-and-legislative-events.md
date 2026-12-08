# ADR 0001: The product is the join between statute versions and the legislative events that changed them

- Status: accepted
- Date: 2026-10-17

## Context

The project began as an archive of the Arizona Revised Statutes (ARS) as
Markdown, reaching back as far as public sources allow, with the Arizona
Session Laws (1912 to present) added as a second source. The underlying
interest is how the statutes change over the years and what happened at the
capitol to cause each change. Two datasets answer that: compilations (the
full ARS text as of a year) show *what* changed; session laws, bills, votes
and legislators show *why*. Neither alone is the goal.

## Decision

The product is the join between the two: for any ARS section, the versions
that exist, the acts that changed it, and in later phases the bills, votes
and people behind those acts. The archive is the foundation and remains
valuable on its own, but every design choice is judged by whether it serves
the join. The join is exposed to AI agents through an MCP server and an
agent skill, with people reading the Markdown directly as a secondary path.

## Consequences

- Acts must be indexed by the ARS sections they touch; compilations must be
  indexed by section and year; both must carry provenance.
- The data model has four spines: section versions, acts, bills (phase two)
  and legislators (phase two), with change events linking them.
- Features that do not feed the join (for example full semantic search of
  everything) are deferred until the join works.
