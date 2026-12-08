import shutil
from pathlib import Path

import pytest

from azlex_tools import frontmatter, index
from azlex_tools.bill_status import bill_texts
from azlex_tools.elections import elections
from azlex_tools.governor import governor_message, vetoes
from azlex_tools.journals import journal_sponsors, journal_votes
from azlex_tools.people import committees, officials, rosters
from azlex_tools.session_laws import bill_tables

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixture_text():
    def _load(rel: str, encoding: str = "utf-8") -> str:
        return (FIXTURES / rel).read_bytes().decode(encoding, errors="replace")

    return _load


def _section_file(root: Path, year: str, slug: str, section: str, body: str, version=None, source="wayback", ts="20031013013138"):
    name = f"{section}{'.v%d' % version if version else ''}.md"
    p = root / year / slug / "title-13" / "chapter-36" / name
    fm = {
        "section": section,
        "version": version,
        "title": 13,
        "chapter": "36",
        "chapter_name": "FAMILY OFFENSES",
        "article": None,
        "heading": "Domestic violence",
        "compilation_year": int(year),
        "source": source,
        "source_url": f"http://x/{section}",
        "wayback_timestamp": ts,
        "creation_date": None,
        "structure_source": "wayback",
        "fetched_at": "2026-10-17T00:00:00Z",
        "sha256": "0",
    }
    frontmatter.write_if_changed(p, frontmatter.dump(fm) + f"\n# {section}. Domestic violence\n\n{body}\n")


def _readme(root: Path, year: str, slug: str, archived: int, listed: int):
    (root / year / slug / "README.md").write_text(
        f"# Arizona Revised Statutes - {slug}\n\n| Title | Name | Sections archived | Sections listed |\n|---|---|---|---|\n"
        f"| [13](title-13/README.md) | Criminal Code | {archived} | {listed} |\n"
    )


def build_synthetic_index(root: Path, dbp: Path, workers: int = 1) -> dict:
    """A tiny ars/ tree (two compilations of 13-4517, the 2023 chapter-130/199 fixtures, a few synthetic acts)
    indexed into `dbp`. Returns the build statistics. Shared by the store tests and the MCP server tests."""
    FIX = FIXTURES / "acts"
    _section_file(root, "2003", "46th-legislature-1st-regular-session", "13-4517", "A. Old text.\n\nB. Same paragraph.")
    _readme(root, "2003", "46th-legislature-1st-regular-session", 601, 848)
    _section_file(
        root, "2025", "57th-legislature-1st-regular-session", "13-4517", "A. New text.\n\nB. Same paragraph.", ts="20260117220401"
    )
    _section_file(
        root, "2025", "57th-legislature-1st-regular-session", "13-4517", "A. Delayed text.", version=2, ts="20260117220402"
    )
    _readme(root, "2025", "57th-legislature-1st-regular-session", 329, 981)
    vol = root / "2023" / "56th-legislature-1st-regular-session" / "session-laws-chapters-1-to-205"
    shutil.copytree(FIX / "2023" / "chapter-130", vol / "sections" / "chapter-130")
    shutil.copytree(FIX / "2023" / "chapter-199", vol / "sections" / "chapter-199")
    (vol / "README.md").write_text(
        frontmatter.dump(
            {
                "node_id": "293252",
                "source_url": "https://azmemory.azlibrary.gov/nodes/view/293252",
                "volume_title": "Session laws, State of Arizona, 2023, Fifty-Sixth Legislature, 1st Regular Session",
            }
        )
        + "\n# vol\n"
    )
    # an act whose citation has one OCR-damaged digit (13-4511 for 13-4517) and one in a title with no coverage;
    # its section 2 shows wording the bill struck (~~...~~), which the parser, search and cites must not see
    cdir = vol / "sections" / "chapter-200"
    frontmatter.write_if_changed(
        cdir / "chapter.md",
        frontmatter.dump({"chapter": "200", "section": None, "pages": [1500]})
        + "\nCHAPTER 200\nH.B. 2999\nAN ACT\nBe it enacted:\n",
    )
    frontmatter.write_if_changed(
        cdir / "section-1.md",
        frontmatter.dump({"chapter": "200", "section": "1", "pages": [1500]})
        + "\nSection 1. Section 13-4511, Arizona Revised Statutes, is amended to read:\n\n13-4517. x\n",
    )
    frontmatter.write_if_changed(
        cdir / "section-2.md",
        frontmatter.dump({"chapter": "200", "section": "2", "pages": [1500]})
        + "\nSec. 2. Section 36-2202, ~~and section 36-9999 relating to zoos,~~ Arizona Revised Statutes, is amended to read:\n\n36-2202. y\n",
    )
    # a number the snapshots never knew but the act confirms in its quoted heading (repealed or renumbered before
    # they began, as title 42's were in 1999): kept, though a one-digit variant (13-4517) exists
    frontmatter.write_if_changed(
        cdir / "section-3.md",
        frontmatter.dump({"chapter": "200", "section": "3", "pages": [1500]})
        + "\nSec. 3. Section 13-4512, Arizona Revised Statutes, is amended to read:\n\n13-4512. Old tax\n",
    )
    # the printed Chapter-Bill tables: both give ch. 200 a bill its heading misread (H.B. 2999), and agree with ch. 199's
    (vol.parent / bill_tables.OUT_NAME).write_text(
        bill_tables.render_session(
            vol.parent,
            {
                "pages": [("293252", 25)],
                "rows": {
                    199: {
                        "heading": "SB1454",
                        "printed": 1454,
                        "both": True,
                        "reread": None,
                        "bill": "SB1454",
                        "basis": "heading",
                        "indexed": True,
                    },
                    200: {
                        "heading": "HB2999",
                        "printed": 2899,
                        "both": True,
                        "reread": None,
                        "bill": "HB2899",
                        "basis": "tables",
                        "indexed": True,
                    },
                    201: {
                        "heading": None,
                        "printed": 2541,
                        "both": False,
                        "reread": None,
                        "bill": None,
                        "basis": "none",
                        "indexed": True,
                    },
                },
            },
        )
    )
    # ch. 201's first page is missing from the scan: no heading, so the bill is the one table's
    c201 = cdir.parent / "chapter-201"
    frontmatter.write_if_changed(
        c201 / "chapter.md",
        frontmatter.dump({"chapter": "201", "section": None, "pages": [1502], "chapter_inferred": True})
        + "\nCh. 201, § 1 56th LEGISLATURE\n\nx\n",
    )
    # the session's roster, officials and governor's message, as the front-matter extractors write them
    session = vol.parent
    (session / rosters.OUT_NAME).write_text(
        rosters.render_session(
            session,
            [
                {
                    "chamber": "senate",
                    "name": "Ken Bennett",
                    "party": "R",
                    "district": 1,
                    "counties": [],
                    "home": "Prescott",
                    "page": 6,
                    "role": "Majority Whip",
                },
                {
                    "chamber": "house",
                    "name": "Selina Bliss",
                    "party": "R",
                    "district": 1,
                    "counties": [],
                    "home": "Prescott",
                    "page": 7,
                },
                {
                    "chamber": "house",
                    "name": "Liz Harris",
                    "party": "R",
                    "district": 13,
                    "counties": [],
                    "home": "Chandler",
                    "page": 8,
                    "note": "Expelled 4/12/23",
                },
                {
                    "chamber": "house",
                    "name": "Julie Willoughby",
                    "party": "R",
                    "district": 13,
                    "counties": [],
                    "home": "Chandler",
                    "page": 8,
                    "note": "Appointed 5/5/23",
                },
                {
                    "chamber": "house",
                    "name": "Rosanna Gabaldón",
                    "party": "D",
                    "district": 2,
                    "counties": [],
                    "home": "Green Valley",
                    "page": 7,
                },
            ],
            ["293252 p6", "293252 p7", "293252 p8"],
            [{"chamber": "house", "role": "Chief Clerk", "name": "Krystle Isvoranu", "page": 7}],
        )
    )
    (session / officials.OUT_NAME).write_text(
        officials.render_session(
            session,
            [
                {"body": "State", "office": "Governor", "name": "KATIE HOBBS", "party": None, "district": None},
                {"body": "Congress", "office": "Representative", "name": "PAUL GOSAR", "party": None, "district": 9},
            ],
            ["293252 p5"],
        )
    )
    gm = session / governor_message.OUT_NAME
    gm.write_text(
        frontmatter.dump(
            {
                "kind": "governor-message",
                "session": session.name,
                "year": 2023,
                "title": "STATE OF THE STATE ADDRESS",
                "governor": "KATIE HOBBS",
                "governor_from": "heading",
                "date": "January 9 2023",
                "messages": 1,
                "source_pages": ["session-laws-chapters-1-to-205/p0019"],
            }
        )
        + "\nThe governor's message, from the pages' OCR.\n\n<!-- session-laws-chapters-1-to-205/p0019 -->\n\n"
        "Speaker Toma, President Petersen, members of the legislature: water is our most precious resource.\n"
    )
    (session / vetoes.OUT_NAME).write_text(
        vetoes.render(
            session,
            [
                {
                    "date": "March 24 2023",
                    "to": "Dear Speaker Toma",
                    "bills": ["HB2162"],
                    "line_item": False,
                    "signer": "Katie Hobbs",
                    "pages": ["session-laws-chapters-1-to-205/p1380"],
                    "text": "Today, I vetoed House Bill 2162.",
                }
            ],
            [],
        )
    )
    (session / elections.OUT_NAME).write_text(
        elections.render(
            session,
            [
                {
                    "number": 308,
                    "election": "2022 General",
                    "yes": 1250320,
                    "no": 1176304,
                    "passed": True,
                    "description": "Amending Sections 1-502 and 15-1803",
                    "pages": ["session-laws-chapters-1-to-205/p1390"],
                }
            ],
        )
    )
    # the 2024 general's Proposition 311 as the 2025 volume would print it, so the 2024 pamphlet excerpt
    # (tests/fixtures/pamphlets) has its ballot measure (the votes are made up, not the canvass)
    s2025 = root / "2025" / "57th-legislature-1st-regular-session"
    (s2025 / elections.OUT_NAME).write_text(
        elections.render(
            s2025,
            [
                {
                    "number": 311,
                    "election": "2024 General",
                    "yes": 1000,
                    "no": 900,
                    "passed": True,
                    "description": "Amending Title 12, Chapter 1, Article 1",
                    "pages": [],
                }
            ],
        )
    )
    (session / committees.OUT_NAME).write_text(
        committees.render(
            session,
            [
                {"chamber": "house", "committee": "Health and Human Services", "role": "chair", "name": "Selina Bliss"},
                {"chamber": "joint", "committee": "Legislative Audit", "role": "ex-officio", "name": "Ben Toma"},
            ],
            "Open States bulk data",
            "2023-04",
        )
    )
    # the journals' floor roll calls (azlex_tools.journals.journal_votes): SB 1454 (ch. 199) in each chamber, a name no roster
    # member fits ("Doe"), and a vote that failed
    tally = lambda kind, names, count=None: {"kind": kind, "count": len(names) if count is None else count, "names": names}
    vote = lambda chamber, date, page, measure, outcome, tallies, title=None: {
        "chamber": chamber,
        "year": 2023,
        "session": session.name,
        "date": date,
        "page": page,
        "measure": measure,
        "title": title,
        "motion": "third reading",
        "order": "THIRD READING OF BILLS",
        "context": None,
        "outcome": outcome,
        "outcome_basis": "count",
        "emergency": False,
        "tallies": tallies,
        "notes": [],
        "checks": [],
    }
    votes = [
        vote(
            "senate",
            "2023-03-01",
            120,
            "SB1454",
            "passed",
            [tally("yes", ["Bennett", "Doe"], 16), tally("no", [], 14)],
            "An Act amending section 13-4517, ARS; relating to victims' rights.",
        ),
        vote("house", "2023-04-10", 410, "SB1454", "passed", [tally("yes", ["Bliss", "Gabaldón"], 31), tally("no", [], 29)]),
        vote("house", "2023-04-11", 415, "HB2162", "failed", [tally("yes", ["Gabaldón"], 29), tally("no", ["Bliss"], 31)]),
    ]
    for v in votes:
        v["checks"] = []  # the fixture's tallies name a few members for counts of a full chamber
    src = [
        {"chamber": c, "year": 2023, "url": f"https://www.az{c}.gov/{c}-journal-2023.pdf", "sha256": "0" * 64}
        for c in ("senate", "house")
    ]
    (session / journal_votes.OUT_NAME).write_text(journal_votes.render(session.name, 2023, votes, src))
    # the Senate journal's index of senators (azlex_tools.journals.journal_sponsors): Ken Bennett prime sponsor of SB 1454
    senators = [
        {
            "name": "BENNETT, KEN",
            "party": "R",
            "district": 1,
            "page": 600,
            "prime_printed": 1,
            "total_printed": 2,
            "checks": [],
            "items": [
                {"measure": "SB1454", "prime": True, "chapter": 199, "vetoed": False, "title": "victims' rights; notice"},
                {"measure": "HB2162", "prime": False, "chapter": None, "vetoed": True, "title": "assault; schools"},
            ],
        }
    ]
    (session / journal_sponsors.OUT_NAME).write_text(
        journal_sponsors.render(session.name, 2023, senators, {"url": "https://www.azsenate.gov/senate-journal-2023.pdf"})
    )
    w = "https://web.archive.org/web/20230301000000id_/https://www.azleg.gov/legtext/56leg/1R/bills/"
    versions = [
        {"bill": "HB2689", "version": "p", "version_name": "introduced", "label": None, "title": "legislative dispositions",
         "act_head": "AMENDING SECTION 13-4517, ARIZONA REVISED STATUTES", "sections_cited": ["13-4517"], "chars": 900,
         "url": None, "wayback_url": w + "HB2689P.pdf", "timestamp": "20230301000000", "sha256": "a"},
        {"bill": "HB2689", "version": "h", "version_name": "House engrossed", "label": "House Engrossed",
         "title": None, "act_head": "AMENDING SECTIONS 13-4517 AND 36-2921, ARIZONA REVISED STATUTES",
         "sections_cited": ["13-4517", "36-2921"], "chars": 950, "url": None, "wayback_url": w + "HB2689H.pdf",
         "timestamp": "20230401000000", "sha256": "b"},
        {"bill": "SB1999", "version": "p", "version_name": "introduced", "label": None, "title": "never enacted",
         "act_head": "AMENDING SECTION 13-4517, ARIZONA REVISED STATUTES", "sections_cited": ["13-4517"], "chars": 400,
         "url": None, "wayback_url": w + "SB1999P.pdf", "timestamp": "20230301000000", "sha256": "c"},
    ]  # fmt: skip
    (session / bill_texts.OUT_NAME).write_text(bill_texts.render(session.name, 2023, versions))
    # a second, poorer scan of the same book (sorted first, so the better one must replace it): one act per chapter
    scan2 = root / "2023" / "56th-legislature-1st-regular-session" / "session-laws-another-scan"
    for name in ("chapter.md", "section-1.md", "section-2.md"):
        shutil.copy(
            FIX / "2023" / "chapter-130" / name,
            (scan2 / "sections" / "chapter-130" / name).parent.mkdir(parents=True, exist_ok=True)
            or scan2 / "sections" / "chapter-130" / name,
        )
    (scan2 / "README.md").write_text(
        frontmatter.dump({"node_id": "999999", "source_url": "https://azmemory.azlibrary.gov/nodes/view/999999"}) + "\n# scan 2\n"
    )
    # the same slug under another year is another session (a mis-catalogued title), never a duplicate scan
    other_year = root / "2024" / "56th-legislature-1st-regular-session" / "session-laws"
    shutil.copytree(FIX / "2023" / "chapter-130", other_year / "sections" / "chapter-130")
    (other_year / "README.md").write_text(
        frontmatter.dump({"node_id": "777777", "source_url": "https://azmemory.azlibrary.gov/nodes/view/777777"})
        + "\n# other year\n"
    )
    # one district of a synthetic map, so the index reads no fetched map data
    import json

    from azlex_tools.elections import districts

    square = {
        "type": "Polygon",
        "coordinates": [[[-112.0, 33.0], [-111.0, 33.0], [-111.0, 34.0], [-112.0, 34.0], [-112.0, 33.0]]],
    }
    # the build reads districts.OUT; set for it and put back after, so a later test sees the real path whatever the order
    #
    saved_out = districts.OUT
    districts.OUT = root / "districts.jsonl"
    districts.OUT.write_text(
        json.dumps({"map": "irc-2022", "kind": "legislative", "district": 4, "name": "District 4", "population": 244298,
                    "competitiveness_dem_pct": 51.2, "counties": {"Maricopa": 243613}, "geometry": square,
                    "first_year": 2022, "last_year": 2030, "source": "the commission"}) + "\n"
        + json.dumps({"map": "tiger-2012", "kind": "legislative", "district": 4, "name": "State Senate District 4",
                      "counties": {"Yuma": 115399, "Maricopa": 80394}, "geometry": square,
                      "first_year": 2012, "last_year": 2020, "source": "TIGER/Line"}) + "\n"
        + (FIXTURES / "elections_2022" / "districts.jsonl").read_text()
    )  # fmt: skip
    # the 2022 general sample (tests/fixtures/elections_2022): its canvass rows beside the session the election chose,
    # and its filings in place of the fetched file, so the index is the same in any checkout
    from azlex_tools.elections import canvass_results, sos_candidates

    shutil.copyfile(
        FIXTURES / "elections_2022" / "election-results.md",
        root / "2023" / "56th-legislature-1st-regular-session" / canvass_results.OUT_NAME,
    )
    saved_filings = sos_candidates.OUT
    sos_candidates.OUT = FIXTURES / "elections_2022" / "candidates.jsonl"
    # the Attorney General's opinions: a few of azag.gov's records and Arizona Memory's items with their OCR
    # (tests/fixtures/ag_opinions), never the maintainer's own folders
    # and the publicity pamphlets' manifest with the 1998 and 2024 excerpts (tests/fixtures/pamphlets): both read
    # their manifest from one downloads folder and their pages from one OCR folder, so the two fixtures are copied
    # into a temporary pair of each, with a temporary page cache and no vision-model readings
    import os
    import tempfile

    from azlex_tools import ag_opinions, downloads
    from azlex_tools.elections import pamphlets
    from azlex_tools.ocr import vlm

    opinions, pamphlet_fix = FIXTURES / "ag_opinions", FIXTURES / "pamphlets"
    scratch = Path(tempfile.mkdtemp(prefix="azlex-synthetic-"))
    for src in (opinions / "downloads", pamphlet_fix):
        for manifest in src.glob("manifest_*.tsv"):
            (scratch / "downloads").mkdir(exist_ok=True)
            shutil.copyfile(manifest, scratch / "downloads" / manifest.name)
    for src in (opinions / "ocr", pamphlet_fix / "ocr"):
        shutil.copytree(src, scratch / "ocr", dirs_exist_ok=True)
    saved_vlm = vlm.VLM_ROOT
    vlm.VLM_ROOT = scratch / "vlm"  # none: the maintainer's GPU readings never reach the synthetic index
    # the member changes of 1912-2006 only: the 2007-2025 journals' footnotes (azleg_journals.tsv) name leavers the
    # synthetic 2023 roster lacks, whose added rows would change its seats
    from azlex_tools.journals import member_changes

    saved_changes = member_changes.SOURCES_DIR
    shutil.copytree(saved_changes, scratch / "member_changes", ignore=shutil.ignore_patterns("azleg_journals.tsv"))
    member_changes.SOURCES_DIR = scratch / "member_changes"
    saved_reviewed = ag_opinions.REVIEWED
    ag_opinions.REVIEWED = scratch / "reviewed"  # nor a human reviewer's opinion pages (real node ids may match)
    env_keys = (ag_opinions.ENV, downloads.ENV, downloads.OCR_ENV, pamphlets.CACHE_ENV, pamphlets.TEXT_ENV)
    saved_env = {k: os.environ.get(k) for k in env_keys}
    os.environ.pop(pamphlets.TEXT_ENV, None)  # the release's default: the pamphlets' commentary held back
    os.environ.update({ag_opinions.ENV: str(opinions / "azag"), downloads.ENV: str(scratch / "downloads"),
                       downloads.OCR_ENV: str(scratch / "ocr"), pamphlets.CACHE_ENV: str(scratch / "pamphlet_pages")})  # fmt: skip
    try:
        return index.build(
            root,
            dbp,
            index.sessions_data.DEFAULT_PATH,
            fts_from=1997,
            log=lambda *a: None,
            validate_threshold=0.7,
            workers=workers,
        )
    finally:
        districts.OUT = saved_out
        sos_candidates.OUT = saved_filings
        vlm.VLM_ROOT = saved_vlm
        ag_opinions.REVIEWED = saved_reviewed
        member_changes.SOURCES_DIR = saved_changes
        shutil.rmtree(scratch, ignore_errors=True)
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


@pytest.fixture(scope="session")
def synthetic_index(tmp_path_factory):
    """(path, build stats) of the synthetic index, built once per test session."""
    root = tmp_path_factory.mktemp("ars")
    dbp = tmp_path_factory.mktemp("dist") / "t.sqlite"
    return dbp, build_synthetic_index(root, dbp)
