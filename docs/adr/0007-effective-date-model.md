# ADR 0007: Effective dates come from the printed general effective date, the governor's signature and per-section clauses, with uncertainty kept explicit

- Status: accepted
- Date: 2026-10-17

## Context

Knowing why the 2025 compilation differs from 2024 requires knowing when
each act took effect. In Arizona, non-emergency acts take effect on the
general effective date, 91 days after the session adjourns sine die.
Emergency acts take effect when signed. Many acts carry sections headed
"Effective date", "Delayed repeal", "Retroactivity", "Applicability" or
"Conditional enactment" that change the date for all or part of the act, and
the amended statute text itself is full of dates ("from and after December
31, 2024" in tax law) that are not effective dates of the act.

## Decision

- Each session has a hand-curated record (`data/sessions.yaml`) with its
  convening date, sine die date and general effective date. The general
  effective date is taken from the printed line in the session-law volume
  when legible, otherwise computed as sine die plus 91 days, and the record
  says which.
- Each act's default effective date is the session's general effective
  date. An "Emergency" section makes it the governor's signature date parsed
  from "Approved by the Governor"; if that date cannot be read, the date is
  empty and uncertain.
- Effective-date clauses are read only from act-level units whose heading is
  in the known vocabulary, never from the amended statute text. A clause that
  names "Section N of this act" or a specific ARS section becomes a
  per-change override; a stated date is parsed, and one the act gives
  "from and after" is stored as the next day, the first day in force, as
  Legislative Council lists it (added 2026-12-05; the clause keeps the
  printed day); a conditional clause
  ("unless", "only if", "does not become effective") yields no date and the
  `uncertain` flag with the clause text; retroactivity and applicability are
  recorded as such and not confused with effectiveness.
- The history of a section reports `COALESCE(change date, act date)` and
  whether either is uncertain.

## Consequences

- Most acts get a correct date cheaply; the unusual ones are visibly
  unusual rather than silently wrong.
- The sessions file must be maintained by hand each year.
- Blended amendments (two acts amending the same section in one session) are
  recorded as separate events and left for the reader, per ADR 0003.

## Update 2026-11-06: special sessions from 1989 on take Legislative Council's date

The maintainer decided that a special session from 1989 on takes its general effective date from Legislative
Council's "General Effective Dates" page (`council_effective_date` in `data/sessions.yaml`; source `council`).
For a session whose measures all took effect on the governor's signature, that is the signing day, not sine die
plus 91 days (2000's 7th special: December 14, 2000). The page is followed as printed, including the two dates
that disagree with the volumes (2011 2nd special, May 17, 2011; 1993 6th special, December 10, 1994). Where the
page gives no date ("No Legislation", a measure referred to the ballot, or a blank), the session has no general
effective date (source `none`), and an act of it without its own date is dated uncertain. Regular sessions, and
special sessions before 1989, are unchanged: the printed date, else sine die plus 91 days.
