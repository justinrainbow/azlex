# ADR 0003: The full join covers 1997 onward; everything the server says carries its evidence and its gaps

- Status: accepted
- Date: 2026-10-17

## Context

Bill records (text, versions, votes, sponsors) exist online from the 1997
session onward. Before that only the session laws (acts) and the historical
codes exist, and Arizona's statutes were recodified in 1913, 1928, 1939 and
1956 under different numbering, so a section's timeline across those breaks
needs a concordance that does not exist yet. Compilation snapshots are
complete only for some years and some titles, and a "compilation year" in
our archive is a bucket of captures taken at different times, not one
instant.

## Decision

The full join (section versions, acts, bills, votes, people) is built for
1997 to the present. Earlier years are archive only: section text where a
code exists and acts as OCR'd units, without attribution of changes to
sections. If more records are found later the horizon moves back; if not,
that is acceptable.

The server never claims to know more than the sources show:

- A section's text is only ever reported from a snapshot that exists, with
  the capture date of that snapshot. For a year with no snapshot the answer
  is the nearest earlier snapshot plus the list of acts that touched the
  section since, never a reconstructed text.
- Every answer carries a `coverage` block (which snapshot was used, its
  capture date, which years have snapshots for this section, how complete
  the title is in each year, which sessions have acts indexed) and a
  `caveats` list drawn from a fixed set of codes shared by the server and
  the skill: `snapshot_gap`, `partial_title`, `multiple_versions`,
  `effective_uncertain`, `ocr_text`, `parser_recall`,
  `live_crawl_in_progress`, `truncated`, `struck_text`.
- Ambiguity is presented, not resolved: when a year has two versions of a
  section, both are returned; when an effective date depends on a condition,
  the clause is quoted and the date is left empty.

## Consequences

- Answers are longer and sometimes less satisfying than a confident guess
  would be. That is the point: the first users are professionals who will
  check the citation.
- The index needs per-(year, title) completeness figures and per-section
  snapshot lists, not just the files.
- The skill must teach agents to relay the caveats rather than smooth them
  over.

## Update (2026-10-31)

Acts before 1997 now carry what their own text says they change, in the
numbering of the code then in force: A.R.S. sections from 1956, the Arizona
Code of 1939 (`target_kind` `code1939`, "AC1939 38-502"), the Revised Code of
1928 (`rc1928`, "RC1928 2158"), and the Revised Statutes of 1913 and 1901
(`rs1913`, `rs1901`), whose Civil and Penal Codes are numbered separately
("RS1913 Civil 2498", "RS1901 Penal 944"). A change is read only where the
citation is the subject of an "is amended", "is repealed" or "is amended by
adding" sentence and the code is named; the rest stay mentions.

These are records of the acts, not a join. No text of the older codes is in
the archive and no table carries their numbers into the A.R.S., and the full
join still starts in 1997. The section tools look a section up by its key, and
every code's label is its own: the 1939 Code's numbers have the A.R.S. form,
so they carry the code's name too, and A.R.S. § 38-502's history no longer
lists the acts that changed Code 1939 § 38-502 (179 such numbers until this
update).
