# Contributing

Thanks for helping. Issues and pull requests are welcome. For anything
bigger than a fix, open an issue first.

## Setup

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh   # or: brew install uv
uv sync                                           # Python 3.11+, the server and the pipeline
uv run pytest                                     # tests over saved fixtures; needs no network or data
```

The OCR tests need a `tesseract` binary and skip themselves without one.
[docs/pipeline.md](docs/pipeline.md) explains how the data is built.

## Ground rules

- **Be gentle with the sources.** The azleg.gov crawler keeps the 120 s
  delay its robots.txt asks for, and only one crawler runs against it at a
  time. Arizona Memory Project volumes are downloaded by hand in a browser
  (its robots.txt disallows automated downloads); nothing here fetches
  from it. Every crawler's User-Agent carries the project's contact address
  (`AZLEX_CONTACT` in `azlex/settings.py`); a fork sets its own.
- **Crawlers use Scrapy**, so they resume from `JOBDIR` and cache every
  response.
- **The Markdown archive is the source of truth** and the SQLite index is
  derived from it (ADR 0005). Fix parsing in the code, then rebuild; don't
  patch the database.
- **Splitter and parser changes come with a test** taken from the real page
  line, and with a probe of the affected volumes before and after
  (`scripts/diagnostics/probe_split.py`): a fix in one volume must not shift another.
- **Honest output.** A tool result says what it doesn't know (ADR 0003).
  New behaviour that guesses must say so through a caveat; the codes are
  listed in `skills/azlex-statutes/references/caveats.md`.
- **Decisions** are recorded as ADRs in [docs/adr/](docs/adr/).

## Pull requests

Keep them focused, say how you checked the change (tests, probe totals,
the tool output before and after), and make sure `uv run pytest` passes.
Commits are signed.
