"""refile_late_snapshots on three real cases from an audit of its 136 refilings (texts shortened to the passages that
decide them):

- 28-1381's 2015 snapshot, captured 2016-09-18, holds Laws 2016 ch. 339's text, "Eff. until 1/1/17"; 2016's own,
  captured 2017-01-19, is ch. 57's, in force from 1/1/17. Two versions of 2016: the capture is kept, not dropped.
- 42-5159's 2012 snapshot, captured 2013-09-22, holds Laws 2013, 1st S.S., ch. 9; 2013 had only 42-5159.v2.md,
  "Eff. 1/1/15". 2013 has no version 1: the capture moves there as its version 1.
- 15-903's 2012 snapshot, captured 2013-09-22, holds Laws 2013, 1st S.S., ch. 3, whose OCR text carries the volume's
  running head ("FIRST SPECTAL SESSION -- 2013 Ch. 3, § 17") and misreads ("projectsbuilding", "title TV Indian"):
  a near miss at the old 60% cutoff, moved now."""

import sqlite3

import pytest

from azlex_mcp import store
from azlex_tools import index

SESSIONS = [  # slug, year, session, general effective date
    ("50th-legislature-1st-regular-session", 2011, "First Regular Session", "2011-07-20"),
    ("50th-legislature-2nd-regular-session", 2012, "Second Regular Session", "2012-08-02"),
    ("51st-legislature-1st-regular-session", 2013, "First Regular Session", "2013-09-13"),
    ("51st-legislature-1st-special-session", 2013, "First Special Session", None),
    ("51st-legislature-2nd-regular-session", 2014, "Second Regular Session", "2014-07-24"),
    ("52nd-legislature-1st-regular-session", 2015, "First Regular Session", "2015-07-03"),
    ("52nd-legislature-2nd-regular-session", 2016, "Second Regular Session", "2016-08-06"),
    ("53rd-legislature-1st-regular-session", 2017, "First Regular Session", "2017-08-09"),
]
COMPILED = {y: s for s, y, kind, _ in SESSIONS if "Regular" in kind and y <= 2016}

# --- 28-1381 ---------------------------------------------------------------------------------------------------------
DUI = "28-1381. Driving or actual physical control while under the influence; trial by jury; presumptions; sentencing"
DUI_D = (
    "D. It is not a defense to a charge of a violation of subsection A, paragraph 3 of this section that the person is "
    "using a drug as prescribed by a medical practitioner {rx}."
)
DUI_K = (
    "\n\nK. In addition to any other penalty prescribed by law, the judge shall order the person to pay an additional assessment."
)
DUI_M = "\n\nM. The judge shall report the conviction to the department, and the department shall {m}revoke the person's driving privilege."
DUI_P = (
    "\n\nP. The court may order a person who is convicted of a violation of this section that does not involve "
    "intoxicating liquor to equip any motor vehicle the person operates with a certified ignition interlock device "
    "pursuant to section 28-3319."
)
RX_OLD = "licensed pursuant to title 32, chapter 7, 11, 13 or 17"
RX_339 = "who is licensed pursuant to title 32 and who is authorized to prescribe the drug"
DUI_2014 = f"# {DUI}\n\n" + DUI_D.format(rx=RX_OLD) + DUI_K + DUI_M.format(m="")
DUI_2015_LATE = (  # filed under 2015 by its date: ch. 339's text, until ch. 57 took effect
    f"# {DUI}\n\n(L16, Ch. 339, sec. 2. Eff. until 1/1/17)\n\n" + DUI_D.format(rx=RX_339) + DUI_K + DUI_M.format(m="")
)
DUI_2016 = (  # 2016's own snapshot, captured 2017-01-19: ch. 57's
    f"# {DUI}\n\n" + DUI_D.format(rx=RX_339) + DUI_K + DUI_M.format(m="if the violation involved intoxicating liquor, ") + DUI_P
)
CH339 = (
    f"Sec. 2. Section 28-1381, Arizona Revised Statutes, is amended to read:\n\n{DUI}\n\n"
    + DUI_D.format(
        rx="WHO IS licensed pursuant to title 32~~, chapter 7, 11, 13 or 17~~ AND WHO IS AUTHORIZED TO PRESCRIBE THE DRUG"
    )
    + DUI_K
    + DUI_M.format(m="")
    + "\n\nApproved by the Governor May 18, 2016."
)
CH57 = (
    f"Sec. 1. Section 28-1381, Arizona Revised Statutes, is amended to read:\n\n{DUI}\n\n"
    + DUI_D.format(rx=RX_OLD)
    + DUI_K
    + DUI_M.format(m="IF THE VIOLATION INVOLVED INTOXICATING LIQUOR, ")
    + DUI_P.upper()
    + "\n\nApproved by the Governor March 24, 2016."
)

# --- 42-5159 ---------------------------------------------------------------------------------------------------------
USE = "42-5159. Exemptions"
USE_53 = (
    "53. Sales of electricity by a utility business that are measured by the kilowatt hour equivalent of conventional "
    "energy resources displaced by distributed renewable energy resources."
)
USE_54 = (
    "54. Computer data center equipment purchased by the owner, operator or qualified colocation tenant of the computer "
    "data center or an authorized agent of the owner, operator or qualified colocation tenant during the qualification "
    "period for use in a computer data center that is certified by the Arizona commerce authority under section 41-1519."
)
USE_B = "\n\nB. In addition to the exemptions allowed by subsection A of this section, the following are exempt from the use tax."
USE_2011 = f"# {USE}\n\nA. The following are exempt from the tax:\n\n{USE_53}{USE_B}"
USE_2012_LATE = (
    f"# {USE}\n\n(L13, 1SS, Ch. 9, sec. 7)\n\nA. The following are exempt from the tax:\n\n{USE_53}\n\n{USE_54}{USE_B}"
)
USE_2013_V2 = (
    f"# {USE}\n\n(L13, Ch. 255, sec. 17. Eff. 1/1/15)\n\nA. The following are exempt from the tax and the surcharge:\n\n"
    f"{USE_53}\n\n{USE_54}{USE_B}"
)
CH9 = (
    f"Sec. 7. Section 42-5159, Arizona Revised Statutes, is amended to read:\n\n{USE}\n\n"
    f"A. The following are exempt from the tax:\n\n{USE_53}\n\n{USE_54.upper()}{USE_B}\n\nApproved by the Governor June 17, 2013."
)
CH255 = (
    f"Sec. 17. Section 42-5159, Arizona Revised Statutes, is amended to read:\n\n{USE}\n\n"
    f"A. The following are exempt from the tax AND THE SURCHARGE:\n\n{USE_53}{USE_B}\n\nApproved by the Governor June 30, 2013."
)

# --- 15-903 ----------------------------------------------------------------------------------------------------------
BUDGET = "15-903. Budget format; prohibited expenditures"
BUDGET_B = (
    "B. The special education program subsection shall include, but is not limited to, programs for each disability "
    "classification as defined in section 15-761 and programs for gifted, vocational and {voc} education, remedial "
    "education and bilingual students."
)
BUDGET_D1 = (
    "\n\nD. The budget format shall contain distinct subsections for the following:\n\n1. Special programs to improve "
    "academic achievement of pupils in kindergarten programs and grades one through three as provided in section 15-482."
)
BUDGET_F = (
    "\n\nF. The special projects section shall include budgeted expenditures for state special projects, including "
    "special adult projects, career education, deficiencies correction fund projects{renewal} and new school facilities "
    "fund projects, such federal special projects as ESEA title programs, vocational education and title {iv} Indian "
    "education, and other special projects."
)
BUDGET_2011 = (
    f"# {BUDGET}\n\n"
    + BUDGET_B.format(voc="technological")
    + "\n\nC. The capital outlay section of the budget shall include separate subsections for unrestricted capital outlay "
    "and soft capital allocation. The soft capital allocation subsection shall include budgeted expenditures as "
    "prescribed in section 15-962. The unrestricted capital outlay subsection shall include budgeted expenditures for "
    "acquisitions by purchase, lease-purchase or lease of capital items as defined in the uniform system of financial "
    "records. These sections and subsections shall include:\n\n1. Land, buildings and improvements to land and buildings."
    + BUDGET_D1
    + BUDGET_F.format(renewal=", building renewal fund projects", iv="IV")
)
BUDGET_2012_LATE = (
    f"# {BUDGET}\n\n"
    + BUDGET_B.format(voc="technical")
    + "\n\nC. The capital outlay section of the budget shall include a subsection for unrestricted capital outlay. The "
    "unrestricted capital outlay subsection shall include budgeted expenditures for acquisitions by purchase, "
    "lease-purchase or lease of capital items as defined in the uniform system of financial records and shall "
    "include:\n\n1. Land, buildings and improvements to land and buildings." + BUDGET_D1 + BUDGET_F.format(renewal="", iv="IV")
)
CH3 = (  # as the OCR read it: the strike of "technological" lost, the running head in subsection D, misreads in F
    f"Sec. 16. Section 15-903, Arizona Revised Statutes, is amended to read:\n\n{BUDGET}\n\n"
    + BUDGET_B.format(voc="  TECHNICAL")
    + "\n\nC. The capital outlay section of the budget shall include ~~separate-subsections~~ A SUBSECTION for unrestricted "
    "capital outlay ~~and -soft-capital allocation. The-soft capital allocation subsection shall include budgeted "
    "expenditures os prescribed in section 15-962.~~\n\nThe unrestricted capital outlay subsection shall include budgeted "
    "expenditures for acquisitions by purchase, lease-purchase or lease of capital items as defined in the uniform system "
    "of financial records ~~-Fhese-sections-and-subsections~~ AND shall include:\n\n1. Land, buildings and improvements "
    "to land and buildings."
    + BUDGET_D1
    + " FIRST SPECTAL SESSION -- 2013 Ch. 3, § 17"
    + BUDGET_F.format(renewal="building ~~renewal fand-—projects~~", iv="TV")  # "projectsbuilding ~~renewal ..."
    + "\n\nApproved by the Governor June 17, 2013."
)

STATS: dict = {}  # what the pass counted


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(index.SCHEMA)
    for slug, year, session, general in SESSIONS:
        con.execute(
            "INSERT INTO sessions (slug, year, session, general_effective_date, acts_indexed) VALUES (?, ?, ?, ?, 1)",
            (slug, year, session, general),
        )
    for y, slug in COMPILED.items():
        con.execute("INSERT INTO compilations (year, slug, path, section_files) VALUES (?, ?, ?, 10)", (y, slug, f"{y}/{slug}"))
        for title in (15, 28, 42):
            con.execute("INSERT INTO coverage VALUES (?, ?, NULL, 5, 10)", (y, title))
    for aid, year, ch, slug, eff, num, sec, text, eff_date in (
        (339, 2016, "339", "52nd-legislature-2nd-regular-session", "2016-08-06", "2", "28-1381", CH339, None),
        (57, 2016, "57", "52nd-legislature-2nd-regular-session", "2016-12-31", "1", "28-1381", CH57, "2017-01-01"),
        (9, 2013, "9", "51st-legislature-1st-special-session", "2013-09-12", "7", "42-5159", CH9, None),
        (255, 2013, "255", "51st-legislature-1st-regular-session", "2013-09-13", "17", "42-5159", CH255, "2014-12-31"),
        (3, 2013, "3", "51st-legislature-1st-special-session", "2013-09-12", "16", "15-903", CH3, None),
    ):
        con.execute(
            "INSERT INTO acts (id, session_slug, year, kind, chapter, path, effective_date, effective_kind)"
            " VALUES (?, ?, ?, 'act', ?, ?, ?, 'general')",
            (aid, slug, year, ch, f"acts/{aid}", eff),
        )
        con.execute(
            "INSERT INTO act_units (act_id, number, kind, body_z) VALUES (?, ?, 'amendment', ?)", (aid, num, index.z(text))
        )
        con.execute(
            "INSERT INTO act_sections (act_id, act_section, action, section, target_kind, confidence, eff_date, eff_kind)"
            " VALUES (?, ?, 'amend', ?, 'ars', 'high', ?, ?)",
            (aid, num, sec, eff_date, "stated" if eff_date else None),
        )
    return con


def _snap(con, sec, year, version, ts, text):
    stem = sec if version == 1 else f"{sec}.v{version}"
    con.execute(
        "INSERT INTO section_versions (section, title, compilation_year, version, path, source, source_url, wayback_timestamp,"
        " sha256, chars, body_z) VALUES (?, ?, ?, ?, ?, 'wayback', 'http://web.archive.org/x', ?, ?, ?, ?)",
        (sec, int(sec.split("-")[0]), year, version, f"{year}/{COMPILED[year]}/title-{sec.split('-')[0]}/{stem}.md", ts,
         str(hash(text)), len(text), index.z(text)),
    )  # fmt: skip


@pytest.fixture(scope="module")
def con():
    con = _db()
    _snap(con, "28-1381", 2014, 1, "20141214185519", DUI_2014)
    _snap(con, "28-1381", 2015, 1, "20160918075644", DUI_2015_LATE)
    _snap(con, "28-1381", 2016, 1, "20170119113214", DUI_2016)
    _snap(con, "42-5159", 2011, 1, "20120101000000", USE_2011)
    _snap(con, "42-5159", 2012, 1, "20130922202111", USE_2012_LATE)
    _snap(con, "42-5159", 2013, 2, "20140413020231", USE_2013_V2)
    _snap(con, "15-903", 2011, 1, "20120415200930", BUDGET_2011)
    _snap(con, "15-903", 2012, 1, "20130922194503", BUDGET_2012_LATE)
    snapshot: dict = {}
    for sec, year in con.execute("SELECT section, compilation_year FROM section_versions"):
        snapshot.setdefault(sec, {"title": int(sec.split("-")[0]), "years": set()})["years"].add(year)
    STATS.update(index.refile_late_snapshots(con, snapshot, lambda *_: None))
    index.index_sections_table(con, snapshot)
    return con


def _refiled(con):
    return {
        r["section"]: dict(r)
        for r in con.execute("SELECT section, from_year, to_year, action, act, new_runs, found FROM refiled_snapshots")
    }


def test_the_counts(con):
    assert {k: STATS.get(k) for k in ("suspects", "moved", "dropped", "next_differs")} == {
        "suspects": 3, "moved": 2, "dropped": None, "next_differs": 1}  # fmt: skip


def test_a_version_the_next_year_lacks_is_kept(con):
    """28-1381: 2016's snapshot was captured after ch. 57 took effect; the 2015 capture is the only copy of ch. 339's."""
    assert "28-1381" not in _refiled(con)
    years = [r[0] for r in con.execute("SELECT compilation_year FROM section_versions WHERE section = '28-1381' ORDER BY 1")]
    assert years == [2014, 2015, 2016]
    r = store.get_section(con, "28-1381", compilation_year=2015)
    assert "who is authorized to prescribe the drug" in r["result"]["versions"][0]["body"]
    assert [c for c in r["caveats"] if c["code"] == "snapshot_gap" and "was captured on" in c["text"]]


def test_a_year_with_only_a_later_version_takes_the_capture_as_its_version_1(con):
    """42-5159: 2013 held only 42-5159.v2.md ("Eff. 1/1/15"); the 2012 capture of 1st S.S. ch. 9 is 2013's version 1."""
    assert _refiled(con)["42-5159"]["action"] == "moved"
    assert _refiled(con)["42-5159"]["act"] == "Laws 2013, 1st S.S., ch. 9"
    rows = con.execute(
        "SELECT compilation_year, version, path FROM section_versions WHERE section = '42-5159' ORDER BY 1, 2"
    ).fetchall()
    assert [tuple(r) for r in rows] == [
        (2011, 1, "2011/50th-legislature-1st-regular-session/title-42/42-5159.md"),
        (2013, 1, "2013/51st-legislature-1st-regular-session/title-42/42-5159.md"),
        (2013, 2, "2013/51st-legislature-1st-regular-session/title-42/42-5159.v2.md"),
    ]


def test_running_heads_are_not_the_acts_wording(con):
    text = index._amended_text(con, 3, "16", "15-903")
    assert text and "SPECTAL" not in text and "Ch. 3, §" not in text
    assert "section 15-482." in text


def test_a_near_miss_with_ocr_junk_in_the_act_moves(con):
    """15-903: the capture holds ch. 3's wording; what it lacks is the OCR's ("projectsbuilding", "title TV Indian")."""
    r = _refiled(con)["15-903"]
    assert (r["action"], r["to_year"], r["act"]) == ("moved", 2013, "Laws 2013, 1st S.S., ch. 3")
    # as in the index: 16 of 23 runs, the running head's 7 left out (16 of 30, 53%, missed the old 60% cutoff)
    assert (r["found"], r["new_runs"]) == (16, 23)
