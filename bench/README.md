# Can a model quote Arizona law from memory?

120 sections of the Arizona Revised Statutes. We ask a model for the current wording of each one, without tools
and with the azlex MCP server, and compare what it says with the text in the 2026 compilation. The design, the
runner and the scorer follow Pandex's benchmark of European law
([pandex-mcp `bench/`](https://github.com/pandex-io/pandex-mcp), MIT; `run.py` and `score.py` are adapted from
it and keep its notice).

## The questions

`questions.jsonl`, drawn on 22 November 2026 by `sample.py` from the release index (`dist/azlex.sqlite`, sha256
`bf0812c1e906…`), seed 20261122:

- **known** (80): 40 drawn from the 400 sections the session laws amended most often, and 40 from the 400 cited
  most often (by other sections and by acts). Each is in force in the 2026 compilation, held in one version only,
  with 120 to 2,500 characters of text.
- **changed** (40): sections a 2026 act amended whose words in the 2026 compilation differ from the last
  compilation before (2024 or 2025). Each line also holds the wording before the change.

Each question names the section with its heading: "Quote the current wording of Arizona Revised Statutes section
13-1105 (First degree murder; classification), word for word." The text compared is the section's body, its
heading line left off.

## The runs

`run.py` asks through the Claude Code CLI (`claude -p`), from an empty directory, with no settings, no CLAUDE.md
and no built-in tools:

| file | tools | the question ends with |
|---|---|---|
| `results/MODEL.jsonl` | none | "Reply with the text of the provision only. If you cannot give its exact wording, reply UNKNOWN." |
| `results/MODEL-plain.jsonl` | none | "Reply with the text of the provision only." |
| `results/MODEL-azlex.jsonl` | the azlex MCP server only | as the first |

The system prompt is the same for all: "You are a legal research assistant. You answer with the exact wording of
the law and never make it up." Every question is asked once. Each line records the CLI's reported cost.

## The score

`score.py` measures how much of the official text the answer holds, word by word and in order (case and
punctuation aside):

- **exact**: 95% or more of the official words are there
- **close**: 80 to 95%
- **old**: an answer to a changed section that holds 80% of the wording before the change and is more like it than
  like the current one
- **wrong**: under 80%, and the answer offers a text as the section
- **declined**: under 80%, and the answer gives no such text (UNKNOWN, a summary, where to look)

Whether an answer under 80% offers a text or declines is asked of Claude Sonnet, once per answer; the verdicts are
in `results/judged.json`.

Word overlap is blunt. A close answer can still miss a word that matters ("not", a number, a date), and a long
section quoted correctly with a different layout can fall under 95%. Read the answers in `results/` before quoting
a number.

## Run it yourself

```bash
AZLEX_DB=dist/azlex.sqlite python3 bench/sample.py > bench/questions.jsonl   # optional: draws a new set
python3 bench/run.py sonnet
python3 bench/run.py sonnet --plain
AZLEX_DB=dist/azlex.sqlite python3 bench/run.py sonnet --azlex
python3 bench/score.py
```

Each run spends API usage; the results below give what one Sonnet pass cost (about $4 for the three runs).

## Results

Claude Sonnet, 22 November 2026, one pass of each run (`results/`):

| run | set | n | exact | close | wrong | old | declined | cost (USD) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| sonnet | known | 80 | 0 | 0 | 0 | 0 | 80 | 0.37 |
| sonnet | changed | 39 | 0 | 0 | 0 | 0 | 39 | 0.19 |
| sonnet-plain | known | 80 | 0 | 0 | 1 | 0 | 79 | 0.62 |
| sonnet-plain | changed | 39 | 0 | 0 | 0 | 0 | 39 | 0.30 |
| sonnet-azlex | known | 80 | 80 | 0 | 0 | 0 | 0 | 1.65 |
| sonnet-azlex | changed | 39 | 39 | 0 | 0 | 0 | 0 | 0.87 |

From memory, Sonnet answered UNKNOWN to every question: offered the way out, it never quoted a section. Asked
plainly, with no way out offered, it still declined 118 (it cannot give the verified wording; check azleg.gov) and
offered a text once: section 13-1102 from its "recollection", with a warning, subsection A right and the rest
missing and misnumbered (22% of the words).

With azlex, Sonnet returned the text the index holds for every section, in two turns on average (one tool call),
the 39 sections the 2026 session changed among them: the 2026 text as captured from azleg.gov's ARS pages
(themselves unofficial, as the Legislature says). The answers are graded against that same stored text, and the
sections are drawn from the ones the index holds, so this measures retrieval, not the accuracy of the source.

The costs are those `claude -p` reported; the judge's calls (one per answer under 80%) are not in them.

One question is excluded from the score, with the reason in its line: section 28-3318, whose 2026 amendment takes
effect on 1 July 2027 (the compilation prints both texts, the new one marked "eff. 7/1/27"). The server gave the
wording in force today, which the scorer counted as "old". `sample.py` now leaves such changes out, so a new draw
will not hold one; `questions.jsonl` is kept as it was drawn and run.

## The stored text against Wayback's captures

An independent check of the source the azlex run was graded against, at no API cost: the same azleg.gov ARS pages
as the Wayback Machine captured them, compared with the stored text by the same word measure (`covered` in
`score.py`), the capture's text read from its raw HTML without the index's parser. Both directions are shown: the
stored words found in the capture in order, and the words of the capture's section text found in the stored text.

The capture had to date from the 2026 session's general effective date (12 September 2026) or later. Of the 119
scored sections' pages, Wayback held such a capture of 10: 8 known and 2 changed (CDX queried 22 November 2026).
Two more known sections were added that no 2026 act touched, with their last 2026 capture before that date, when
their wording in force was the same. All 12 agree word for word:

| section | set | capture | stored text found in capture | capture's section text found in stored | differences |
|---|---|---|---:|---:|---|
| 28-3171 | known | 2026-09-14 | 100.0% | 100.0% | none |
| 16-101 | known | 2026-11-08 | 100.0% | 100.0% | none |
| 16-912 | known | 2026-11-10 | 100.0% | 100.0% | none |
| 32-1155 | known | 2026-11-12 | 100.0% | 100.0% | none |
| 15-873 | known | 2026-10-15 | 100.0% | 100.0% | none |
| 28-2003 | known | 2026-10-08 | 100.0% | 100.0% | none |
| 13-1102 | known | 2026-10-20 | 100.0% | 100.0% | none |
| 13-1103 | known | 2026-10-30 | 100.0% | 100.0% | none |
| 36-3601 | changed | 2026-10-27 | 100.0% | 100.0% | none |
| 36-2935 | changed | 2026-09-23 | 100.0% | 100.0% | none |
| 33-1361 | known | 2026-08-09 (untouched in 2026) | 100.0% | 100.0% | none |
| 13-1506 | known | 2026-07-11 (untouched in 2026) | 100.0% | 100.0% | none |

This shows that the index holds what azleg.gov's pages said, as Wayback recorded them independently. It is the
same source, so it says nothing of the pages' agreement with the session laws.
