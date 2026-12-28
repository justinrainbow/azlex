# azlex-data

The data releases of [azlex](https://github.com/justinrainbow/azlex): an SQLite index of the Arizona Revised
Statutes as they stood year by year, joined with the session laws that changed them, and with the
Legislature's bills, votes, members, elections and budgets around them.

This repository holds no code. Each release carries:

| File | What it is |
|---|---|
| `azlex.sqlite` | The index (about 1.9 GB). |
| `MANIFEST.json` | Its sha256, size, build commit, licence, sources and the build's counts. |
| `azlex-statutes-skill.zip` | The agent skill that explains the tools, with this release's coverage filled in. |
| `LicenseRef-civicAPI.txt` | Present only when the release holds civicAPI rows (see Licence). |

Download the latest release with the server's own command, which checks the sha256:

```
uvx azlex-mcp fetch-data
```

The skill comes with the Claude Code plugin (see the code repository's README). To add it to another client, unzip
`azlex-statutes-skill.zip`, which holds one folder, `azlex-statutes/`, and add that folder where the client keeps its
skills (for Claude Code without the plugin, `~/.claude/skills/`).

## Licence

The index is dedicated to the public domain under CC0 1.0 (`LICENSE`), throughout: the 2026 general election
is the Secretary of State's official canvass. If a release holds rows from civicAPI (none in this one), their
terms ship beside it as `LicenseRef-civicAPI.txt` and the manifest's `license` names them.

## Sources

The manifest's `sources` lists each source, what it provides and how to cite it; the code repository's README
has the same list as a table. The Session Laws, the House and Senate journals, the Summary of Legislation books,
the governors' message volumes and the bill files come from the scans the Arizona Memory Project (Arizona State
Library, Archives and Public Records) publishes, which it marks "No Copyright – United States". The
Secretary of State's publicity pamphlets are marked in copyright: the index gives their facts and links and the
measures' own text only (the law put to the voters), not Legislative Council's analysis or the arguments for and
against. The Attorney General opinions on Arizona Memory are marked in copyright too, but their full text is
included wherever it is held (all but 12 opinions: 8 with no source text, which the coverage tool counts as "none (no
text held)", and 4 azag.gov lists as pending): an official's legal opinion is public domain under the government edicts doctrine (Georgia v.
Public.Resource.Org, Inc., 590 U.S. 255 (2020)), per the maintainer's reading; each row keeps the source's own label
(`rights`) beside that basis (`rights_basis`).

Scans courtesy of the Arizona Memory Project, Arizona State Library, Archives and Public Records
(https://azmemory.azlibrary.gov/). Legislators' library ids, and facts checked against them, from the State
Library's "Arizona State Legislators: Then & Now" (https://apps.azlibrary.gov/officials/).

The index is not an official publication. The official Arizona Revised Statutes are published commercially;
check anything that matters against an official source.

## Coverage

What each release holds, year by year, is in its `MANIFEST.json` and in the skill's coverage section. The
`coverage` tool of the server gives the same summary, with the exceptions listed.

Bills are not all here. Bill numbers are given out in order, so a number missing inside a session's range is a
bill the index does not hold. Measured across regular sessions, the share of bill numbers held is:

- 1912-1969: about a quarter to a half. The sources for these years (the Session Laws, the journals' indexes and
  histories of bills) record mainly the bills that passed or reached a floor vote; most bills that died in
  committee are not in the index at all.
- 1970-1979: nearly all, from the bill files and the journals.
- 1980-1996: about 70%.
- 1997 on: bills are listed from the texts azleg.gov posted, as the Wayback Machine captured them, plus files
  fetched from azleg.gov where it never did. 2014-2025 are complete or nearly so. Sessions with known gaps
  include 2004, 2005 (House: under half), 2010-2013 (House) and 2026; amendments have the same kind of gaps,
  notably 2022 and 2025.

The 2026 session (57th Legislature, 2nd regular session) has no floor votes: the House and Senate had not posted
its journals when this release was built, and the votes enter the index from the journals. Its amendments are in the
index only in part: those whose pages were captured from azleg.gov (most through the Wayback Machine), adopted and
proposed; the rest azleg.gov posted only through its bill status application, which the index does not draw on.
Its sponsors are the names on each introduced bill's "Introduced by" line: the names before its colon are read as prime
sponsors and those after it as co-sponsors, as in the journals' histories of bills.

A bill that is not in the index is not evidence that the bill did not exist or did not pass: check the session's
journals or azleg.gov.

Floor votes before 1997 come from the journals and are checked only against them: each journal's share of
flagged votes, and how many the journal's history of bills confirms, are in
[floor-votes-before-1997.md](floor-votes-before-1997.md).

How accurate each table is, measured by audits of samples against the sources, is in [ACCURACY.md](ACCURACY.md).
What changed in this release, and its known limits, are in [RELEASE_NOTES.md](RELEASE_NOTES.md).

Election results read from scanned canvasses (the 1974-1996 canvasses, and some pages of the 2012-2024 ones) are settled where two readings by different models
lay a candidate's figures out alike and the counties sum to the total. Some rows are settled by a looser check:
a summing reading accepted where another model's reading has the same total and differs in one or two counties
by a digit (a third reading breaks a tie where both sum), or one reading's table whose figures another reading's
text holds without their columns. Their totals are borne out by two readings, but a county's figure may be a
digit off or under the wrong county. Such rows' `election_results.read` ends in `-slip`, `-slip-witnessed` or
`-loose`: 152 rows in this release, 138 of them 1974-1996 and 14 from 2012-2024 canvasses read from scanned PDF pages.
The server's `get_election_results` adds a `read_note` saying so to the 54 of them in races spanning counties; in a
one-county race the county's figure is the total, which two readings bear out.

## Reading the index directly

The server's tools (`azlex-mcp`) are the supported way to read the index: its tables are not a stable interface and
may change between releases, and a full data dictionary is not in this release. The index is an SQLite file;
`sqlite3 azlex.sqlite .schema` lists its tables, some with comments. Reading it yourself, mind these points.

- Text: `section_versions.body_z` (a section's text in one compilation) and `act_units.body_z` (a unit of an act)
  are zlib-compressed UTF-8: in Python, `zlib.decompress(body_z).decode()`. Some columns hold JSON (for example
  `election_results.counties`, `member_changes.refs`, `sections.snapshot_years`, `districts.geometry`).
- A section's text: `section_versions` has one row per section, compilation year and version (version 2 is usually
  a text with a delayed effective date). A row is evidence for its capture only (`wayback_timestamp` or
  `fetched_at`), not for the law of a later date.
- The acts that changed it: `act_sections` joined to `acts`. A change's own `eff_kind`, `eff_date` and `eff_clause`
  hold where set; where they are null, the act's `effective_kind` and `effective_date` apply. `eff_kind`
  "conditional" means the change waits on its clause, whatever date its act has: its `eff_date` is null, so
  `COALESCE(s.eff_date, a.effective_date)` gives it its act's date, which is the earliest it could take effect, not
  the day it did. `acts.effective_kind` "rejected" is an act the voters rejected (never in force); "proclamation",
  one in force on the governor's proclamation of the vote. `action` "mention" is a citation only, and `confidence`
  "low" a row the parser could not classify; `basis` says how a row was read. Two acts effective the same day have
  no order the index knows: the query below orders them by chapter.
- Some changes' dates are settled from the acts' words, not by a rule (ADR 0017; `data/review/date_settlements.tsv`
  in the code repository): their `basis` ends "effective date settled by reading the act's words, read by machine,
  not checked by a person", with the words quoted. A change settled as never in force is in `never_in_force` (the
  repealing act and its day); the server marks it `never_took_effect`. These are machine readings, not a person's.
- A reused number: the rows for a section number include every section that held it. A number repealed (or
  renumbered away) and later added again carried a different section before the add. The server works out that
  split into earlier sections when asked; the index does not store it. RELEASE_NOTES.md's item on titles repealed
  and enacted anew says where the split rests on the order of events alone.
- Members: `members` has one row per member per session (`session_slug`), so a year with special sessions lists
  people more than once. `note` says where one left or was appointed. `member_changes.how` is resigned, died,
  expelled, recalled, declined to take the oath, other, or empty where no source says.
- Election results: `election_results.read` says how a row was read: `text` from a PDF's text layer, `ocr` one OCR
  reading of a scan (rely on the total, not the counties; a race read by OCR alone may be missing candidates: the
  OCR can lose a candidate's whole line, and no check on the page shows it), two readers joined by "+" where both
  agreed, and the `-slip` and `-loose` endings above. `checked` is true where the counties sum to the total.
  `winner_by` says where a winner mark came from: `canvass` (the canvass prints it), `roster` (the candidate sat in
  the session that election seated), `general` (a primary candidate who was the party's candidate in that year's
  general), `votes` (the top candidate of a one-seat race whose figures are all checked), `votes and officials`
  (the Corporation Commission's top candidates, each on the next term's officials list) or `recount` (a recount
  settled the race; on one row, the candidate it took the win from). It is null on every other row: no winner is marked.

What a section said in a year (the newest snapshot at or before it; decompress `body_z` for the text):

```sql
SELECT compilation_year, version, heading, coalesce(wayback_timestamp, fetched_at) AS captured, body_z
FROM section_versions
WHERE section = '13-3601' AND compilation_year <= 2003
ORDER BY compilation_year DESC, version
LIMIT 1;
```

Which acts changed it:

```sql
SELECT a.year, a.chapter, a.bill, s.act_section, s.action,
       COALESCE(s.eff_date, a.effective_date) AS effective, COALESCE(s.eff_kind, a.effective_kind) AS kind
FROM act_sections s JOIN acts a ON a.id = s.act_id
WHERE s.section = '13-3601' AND s.target_kind = 'ars' AND s.action <> 'mention'
ORDER BY effective, a.year, CAST(a.chapter AS INTEGER);
```

Who represented a district in a year:

```sql
SELECT DISTINCT chamber, name, party, note
FROM members
WHERE year = 2023 AND district = 13
ORDER BY chamber, name;
```

`MANIFEST.json`: `artifact`, `bytes` and `sha256` identify the file; `git_sha` the code that built it (`git_dirty`
true if uncommitted changes went in); `license` its licence; `inputs` the sha256 of the inputs kept outside git;
`sources` each source and how to cite it; `compilations` and `sessions_with_acts` what the index holds;
`second_readings` and `state_library_legislators` two inputs' counts; `stats` the build's counts; `verification` its
checks (the register's facts passed, the consistency rules over their thresholds, known errors still open).
