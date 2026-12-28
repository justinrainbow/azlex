"""scripts/verify: the verified-facts register, its gate, the consistency rules, the audit importer and the accuracy
page (ADR 0016)."""

import json
import os
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "verify"))

import accuracy_report  # noqa: E402
import check_facts  # noqa: E402
import import_audit  # noqa: E402
import invariants  # noqa: E402
import register  # noqa: E402

# the built index the "dist" tests check; AZLEX_DB points them at another build (a worktree has no dist/)
DB = Path(os.environ.get("AZLEX_DB") or ROOT / "dist" / "azlex.sqlite")


def _fact(**kw) -> dict[str, str]:
    base = {"id": "f1", "table": "acts", "key": json.dumps({"session_slug": "s1", "chapter": "51"}), "field": "bill",
            "expected": "SB59", "source_url": "https://azmemory.azlibrary.gov/nodes/view/20954", "source_page": "p. 35",
            "source_quote": "", "checked_by": "journal", "checked_on": "2026-12-01", "sample": "targeted", "note": "",
            "stratum": ""}  # fmt: skip
    return {**base, **kw}


@pytest.fixture
def con():
    c = sqlite3.connect(":memory:")
    c.executescript(
        """CREATE TABLE acts (id INTEGER PRIMARY KEY, session_slug TEXT, year INTEGER, chapter TEXT, bill TEXT,
                              kind TEXT, reprint_of INTEGER, signed_date TEXT, effective_date TEXT, effective_kind TEXT);
           CREATE TABLE act_sections (id INTEGER PRIMARY KEY, act_id INTEGER, act_section TEXT, action TEXT,
                                      section TEXT, new_number TEXT, confidence TEXT);
           INSERT INTO acts VALUES (1, 's1', 1913, '51', 'SB59', 'act', NULL, '1913-04-03', NULL, NULL);
           INSERT INTO acts VALUES (2, 's1', 1913, '52', 'HB72', 'act', NULL, '1913-04-01', NULL, NULL);
           INSERT INTO acts VALUES (3, 's1', 1913, '53', 'HB72', 'act', NULL, NULL, NULL, NULL);
           INSERT INTO act_sections VALUES (1, 1, '1', 'repeal', '30-431', NULL, 'high');"""
    )
    yield c
    c.close()


def test_a_fact_passes_fails_or_is_unresolved(con):
    rows = [
        _fact(id="pass"),
        _fact(id="int-key", key=json.dumps({"session_slug": "s1", "chapter": 51})),  # 51 and "51" alike
        _fact(id="fail", expected="SB60"),
        _fact(id="none", key=json.dumps({"session_slug": "s1", "chapter": "99"})),
        _fact(id="two", key=json.dumps({"session_slug": "s1", "bill": "HB72"}), field="chapter", expected="52"),
        _fact(id="row", key=json.dumps({"session_slug": "s1", "bill": "SB59"}), field="(row)", expected=""),
        _fact(
            id="joined",
            table="act_sections",
            key=json.dumps({"session_slug": "s1", "chapter": "51", "section": "30-431"}),
            field="confidence",
            expected="high",
        ),  # fmt: skip
    ]
    r = check_facts.check(con, rows)
    kinds = {f["id"]: f["kind"] for f in r["failures"]}
    assert kinds == {"fail": "fail", "none": "unresolved", "two": "unresolved"}
    assert r["counts"] == {"pass": 4, "fail": 1, "unresolved": 2, "invalid": 0}
    assert next(f for f in r["failures"] if f["id"] == "fail")["got"] == "SB59"


def test_a_ballot_measure_reprint_does_not_double_the_contest_s_key():
    # 1980 Special Prop 105: Council's memo row (281, the 1981 volume) and the 1980 5th special session volume's printing
    # of the same result (265, same_as 281), which the index gives the contest's election and number
    c = sqlite3.connect(":memory:")
    c.executescript(
        """CREATE TABLE ballot_measures (id INTEGER PRIMARY KEY, session_slug TEXT, election TEXT, number INTEGER,
                                         yes INTEGER, same_as INTEGER);
           INSERT INTO ballot_measures VALUES (265, 'v1980', '1980 Special', 105, 173822, 281);
           INSERT INTO ballot_measures VALUES (281, 'v1981', '1980 Special', 105, 173822, NULL);
           INSERT INTO ballot_measures VALUES (300, 'v1983', '1982 General', 106, 10, NULL);
           INSERT INTO ballot_measures VALUES (301, 'v1983', '1982 General', 106, 11, NULL);"""
    )
    key = {"election": "1980 Special", "number": 105}
    rows = [
        _fact(id="pair", table="ballot_measures", key=json.dumps(key), field="yes", expected="173822"),
        _fact(id="reprint", table="ballot_measures", key=json.dumps({**key, "session_slug": "v1980"}), field="same_as",
              expected="281"),
        _fact(id="named", table="ballot_measures", key=json.dumps({**key, "same_as": None}), field="session_slug",
              expected="v1981"),
        # two rows neither a reprint: still unresolved
        _fact(id="two", table="ballot_measures", key=json.dumps({"election": "1982 General", "number": 106}),
              field="yes", expected="10"),
    ]  # fmt: skip
    r = check_facts.check(c, rows)
    assert {f["id"]: f["kind"] for f in r["failures"]} == {"two": "unresolved"}
    assert register.resolve(c, "ballot_measures", key, "session_slug") == [("v1981",)]


def test_a_row_of_the_wrong_shape_is_invalid(con):
    rows = [
        _fact(id="a", source_url=""),
        _fact(id="b", key=json.dumps({"id": 1})),  # a row id: ids change between builds
        _fact(id="c", checked_by="model"),
        _fact(id="d", table="no_such_table"),
        _fact(id="e", source_quote=" ".join(["word"] * 15)),
        _fact(id="e"),
    ]
    r = check_facts.check(con, rows)
    assert r["counts"]["invalid"] == 6 and r["counts"]["pass"] == 0


def test_the_register_is_well_formed():
    rows = register.read(register.FACTS)
    assert rows, "data/verify/facts.tsv is empty"
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), "an id is listed twice"
    bad = {r["id"]: b for r in rows if (b := register.validate(r))}
    assert not bad, list(bad.items())[:5]
    # every fact cites a page, except a file whose URL is itself the source
    assert all(r["source_page"] or r["source_url"].startswith("https://www.azleg.gov/") for r in rows)


def test_seeds_are_reproducible_and_all_in_the_register():
    import seed_facts

    have = {r["id"] for r in register.read(register.FACTS)}
    seeds = seed_facts.seeds()
    assert {s["id"] for s in seeds} <= have
    # the review files' later reading of a change replaces an earlier one (review rows 729-730 over 637 and 640)
    by_id = {s["id"]: s for s in seeds}
    assert "rv-637-renumber-30-431" not in by_id
    assert by_id["rv-729-renumber-30-431"]["expected"] == "48-1611"


def test_a_restating_section_is_known_from_the_review_files_quote_without_the_act_files():
    # a clone of the code has no ars/: 1998 ch. 276 sec. 6 is read from data/review/reviewed.md row 17's "page says"
    import seed_facts

    quotes = seed_facts._page_says()[(1998, "276", "6")]
    assert seed_facts._restates("no-such-session", "276", "6", quotes)
    assert not seed_facts._restates("no-such-session", "276", "6", [])


def test_wilson():
    assert register.wilson(0, 0) == (0.0, 1.0)
    lo, hi = register.wilson(0, 30)
    assert lo == 0.0 and round(hi, 4) == 0.1135
    lo, hi = register.wilson(5, 100)
    assert round(lo, 4) == 0.0215 and round(hi, 4) == 0.1118


def _write_findings(path: Path, rows: list[dict]) -> None:
    cols = (*register.COLUMNS, "verdict", "index_value")
    path.write_text("\t".join(cols) + "\n" + "".join("\t".join(r.get(c, "") for c in cols) + "\n" for r in rows))


def test_an_audit_is_loaded_counted_and_its_errors_kept_after_the_fix(tmp_path):
    facts, known, unsettled = tmp_path / "facts.tsv", tmp_path / "known.tsv", tmp_path / "unsettled.tsv"
    register.write([_fact(id="seed")], facts, header="the register")
    k = json.dumps({"year": 2006, "chamber": "house", "date": "2006-02-02", "measure": "HB2661"})
    audit = dict(table="floor_votes", key=k, field="yes", checked_by="audit-web", sample="audit-2026-12-seed1")
    findings = tmp_path / "findings.tsv"
    _write_findings(findings, [
        _fact(id="a1", expected="37", verdict="agrees", **audit),
        _fact(id="a2", expected="38", verdict="index-wrong", index_value="37", **audit),
        _fact(id="a3", expected="", verdict="ambiguous", **audit),
        _fact(id="a4", expected="", verdict="unverifiable", **audit),
    ])  # fmt: skip
    counts = import_audit.load(findings, facts, known, unsettled)
    assert counts == {"agrees": 1, "index-wrong": 1, "ambiguous": 1, "unverifiable": 1, "index-missing": 0, "skipped": 0}
    assert import_audit.load(findings, facts, known, unsettled)["skipped"] == 4  # loading twice adds nothing
    assert [r["id"] for r in register.read(facts)] == ["seed", "a1"]
    assert facts.read_text().startswith("# the register\n")

    def table():
        return accuracy_report.tally(
            register.read(facts), register.read(known, register.KNOWN_ERROR_COLUMNS),
            register.read(unsettled, register.UNSETTLED_COLUMNS))["audit-2026-12-seed1"]["floor_votes, 1997-"]  # fmt: skip

    assert dict(table()) == {"agrees": 1, "wrong": 1, "ambiguous": 1, "unverifiable": 1}
    import_audit.mark_fixed("a2", "2026-12-09", facts, known)
    assert [r["id"] for r in register.read(facts)] == ["seed", "a1", "a2"]
    assert register.read(known, register.KNOWN_ERROR_COLUMNS)[0]["fixed_on"] == "2026-12-09"
    assert dict(table()) == {"agrees": 1, "wrong": 1, "ambiguous": 1, "unverifiable": 1}  # still an error
    page = accuracy_report.render(
        register.read(facts), register.read(known, register.KNOWN_ERROR_COLUMNS),
        register.read(unsettled, register.UNSETTLED_COLUMNS))  # fmt: skip
    assert "| floor_votes, 1997- | 2 | 1 | 50.0% |" in page and "needs a caveat" in page


def test_a_missing_fact_counts_as_completeness_and_a_targeted_audit_gives_no_rate(tmp_path):
    facts, known, unsettled = tmp_path / "facts.tsv", tmp_path / "known.tsv", tmp_path / "unsettled.tsv"
    k = json.dumps({"session_slug": "s1", "bill": "SB1050", "status": "adopted"})
    rnd = dict(table="bill_amendments", key=k, field="(row)", checked_by="audit-web", sample="audit-x-seed1",
               stratum="bill_amendments, 1997-")  # fmt: skip
    tgt = {**rnd, "sample": "audit-x-known"}
    findings = tmp_path / "findings.tsv"
    _write_findings(findings, [
        _fact(id="m1", expected="", verdict="index-missing", **rnd),
        _fact(id="m2", expected="", verdict="agrees", **rnd),
        _fact(id="m3", expected="", verdict="agrees", **rnd),
        _fact(id="t1", expected="", verdict="index-wrong", index_value="x", **tgt),
        _fact(id="t2", expected="", verdict="agrees", **tgt),
    ])  # fmt: skip
    assert import_audit.load(findings, facts, known, unsettled)["index-missing"] == 1
    assert register.read(unsettled, register.UNSETTLED_COLUMNS)[0]["verdict"] == "index-missing"
    # a build fills the gap: the fact joins the register, its note says until when the index lacked it, and the
    # audit still counts it missing, not agreeing (as a fixed error stays an error)
    before = accuracy_report.tally(register.read(facts), [], register.read(unsettled, register.UNSETTLED_COLUMNS))
    import_audit.mark_fixed("m1", "2026-12-07", facts, known, unsettled)
    fixed = next(r for r in register.read(facts) if r["id"] == "m1")
    assert fixed["note"].endswith("the index lacked it until fixed 2026-12-07")
    assert [r["id"] for r in register.read(unsettled, register.UNSETTLED_COLUMNS)] == ["m1"]
    after = accuracy_report.tally(register.read(facts), [], register.read(unsettled, register.UNSETTLED_COLUMNS))
    assert after == before
    with pytest.raises(ValueError, match="already in"):
        import_audit.mark_fixed("m1", "2026-12-08", facts, known, unsettled)
    with pytest.raises(ValueError, match="nor index-missing"):
        import_audit.mark_fixed("m2", "2026-12-08", facts, known, unsettled)
    meta = {"audit-x-known": {"design": "targeted", "title": "Known facts", "caveats": "Not random. | Memory left out."}}
    page = accuracy_report.render(
        register.read(facts), register.read(known, register.KNOWN_ERROR_COLUMNS),
        register.read(unsettled, register.UNSETTLED_COLUMNS), meta)  # fmt: skip
    # random: the missing fact is out of n (2 agree, 0 wrong) and counted as completeness, 2 of 3 held
    assert "| bill_amendments, 1997- | 2 | 0 | 0.0% | 0.0% to 65.8% | 0 | 0 | 1 | 2 of 3 (21% to 94%) |" in page
    # targeted: labelled, caveats listed, its total gives no rate and it is not held to the bar
    assert "**Targeted, not random.** Known facts" in page and "- Memory left out." in page
    assert "| **all** | 2 | 1 | - | - |" in page
    assert "audit-x-known: bill_amendments" not in page.split("## Strata over the 5% bar")[1]
    assert "`audit-x-known` (targeted, not a rate): 1 error in 2 facts checked" in page


def test_random_audits_are_pooled_by_stratum_for_the_bar(tmp_path):
    facts, known, unsettled = tmp_path / "facts.tsv", tmp_path / "known.tsv", tmp_path / "unsettled.tsv"
    findings = tmp_path / "findings.tsv"
    rows = []
    for sample, count in (("audit-x-seed1", 40), ("audit-x-seed2", 40)):
        for i in range(count):
            k = json.dumps({"election": "2010 General", "candidate": f"{sample}-{i}"})
            rows.append(
                _fact(
                    id=f"{sample}-{i}",
                    table="election_results",
                    key=k,
                    field="(row)",
                    expected="",
                    checked_by="audit-web",
                    sample=sample,
                    stratum="election_results, 1997-",
                    verdict="agrees",
                )
            )
    _write_findings(findings, rows)
    import_audit.load(findings, facts, known, unsettled)
    page = accuracy_report.render(
        register.read(facts), register.read(known, register.KNOWN_ERROR_COLUMNS),
        register.read(unsettled, register.UNSETTLED_COLUMNS))  # fmt: skip
    # each audit alone: 0 of 40, upper bound 8.8%; pooled: 0 of 80, 4.6%, under the bar
    assert "| election_results, 1997- | 40 | 0 | 0.0% | 0.0% to 8.8% |" in page
    assert "| election_results, 1997- | 80 | 0 | 0.0% | 0.0% to 4.6% | 0 | 0 | 0 | - | 2 | 80 |" in page
    assert page.split("## Strata over the 5% bar")[1].split("## Method")[0].strip().endswith("None.")


def test_the_pooled_table_counts_the_rows_behind_a_strata_facts(tmp_path):
    facts, known, unsettled = tmp_path / "facts.tsv", tmp_path / "known.tsv", tmp_path / "unsettled.tsv"
    findings = tmp_path / "findings.tsv"
    rows = []
    for sample in ("audit-x-seed1", "audit-x-seed2"):
        for i in range(2):
            k = json.dumps({"election": "2010 General", "candidate": f"{sample}-{i}"})
            for field in ("(row)", "votes", "winner"):
                rows.append(
                    _fact(
                        id=f"{sample}-{i}-{field}",
                        table="election_results",
                        key=k,
                        field=field,
                        expected="1",
                        checked_by="audit-web",
                        sample=sample,
                        stratum="election_results, 1997-",
                        verdict="agrees",
                    )
                )
    _write_findings(findings, rows)
    import_audit.load(findings, facts, known, unsettled)
    page = accuracy_report.render(
        register.read(facts), register.read(known, register.KNOWN_ERROR_COLUMNS),
        register.read(unsettled, register.UNSETTLED_COLUMNS))  # fmt: skip
    # 12 facts, 3 on each of 4 rows
    assert "| election_results, 1997- | 12 | 0 | 0.0% |" in page and "| 2 | 4 |" in page
    assert "(0 of 12 facts from 4 rows, audit-x-seed1, audit-x-seed2;" in page


def test_an_audit_row_without_a_source_or_an_audit_sample_is_refused(tmp_path):
    findings = tmp_path / "findings.tsv"
    _write_findings(findings, [_fact(id="x", source_url="", verdict="agrees", sample="audit-1"),
                               _fact(id="y", verdict="agrees", sample="targeted")])  # fmt: skip
    with pytest.raises(ValueError, match="2 rows rejected"):
        import_audit.load(findings, tmp_path / "f.tsv", tmp_path / "k.tsv", tmp_path / "u.tsv")


def test_the_accuracy_page_says_when_no_audit_is_loaded():
    page = accuracy_report.render([_fact()], [], [])
    assert "No audit has been loaded yet" in page and "## Method" in page


def test_invariants_find_what_breaks_them(tmp_path, monkeypatch):
    db = tmp_path / "x.sqlite"
    c = sqlite3.connect(db)
    c.executescript(
        """CREATE TABLE acts (id INTEGER PRIMARY KEY, session_slug TEXT, year INTEGER, chapter TEXT, bill TEXT,
                              kind TEXT, reprint_of INTEGER, signed_date TEXT, effective_date TEXT, effective_kind TEXT,
                              source_url TEXT);
           CREATE TABLE sessions (slug TEXT, convened TEXT, sine_die TEXT);
           CREATE TABLE floor_votes (id INTEGER PRIMARY KEY, session_slug TEXT, year INTEGER, chamber TEXT, date TEXT,
                                     measure TEXT, motion TEXT, outcome TEXT, yes INTEGER, no INTEGER, not_voting INTEGER,
                                     excused INTEGER, absent INTEGER, vacant INTEGER, source_url TEXT);
           INSERT INTO sessions VALUES ('s', '2003-01-13', '2003-06-20');
           INSERT INTO acts VALUES (1, 's', 2003, '1', 'HB1', 'act', NULL, '2003-01-01', '2002-12-31', 'general', 'u');
           INSERT INTO acts VALUES (2, 's', 2003, '3', 'HB1', 'act', NULL, '2003-02-01', NULL, NULL, NULL);
           INSERT INTO acts VALUES (3, 's', 2003, '3', 'HB3', 'act', NULL, '2003-02-30', NULL, NULL, 'u');
           INSERT INTO floor_votes VALUES (1, 's', 2003, 'senate', '2003-06-19', 'HB2378', 'veto override', 'passed',
                                           14, 15, 1, NULL, NULL, NULL, 'u');
           INSERT INTO floor_votes VALUES (2, 's', 2003, 'house', '2003-07-01', 'HB1', 'third reading', 'passed',
                                           40, 21, NULL, NULL, NULL, NULL, 'u');
           ALTER TABLE floor_votes ADD COLUMN act_id INTEGER;"""
    )
    c.commit()
    c.close()
    monkeypatch.setattr(invariants, "KNOWN_GAPS", {})
    con = invariants.connect(db)
    got = {r["name"]: r["count"] for r in invariants.run(con) if r["status"] != "skipped"}
    con.close()
    assert got["act_signed_before_session"] == 1  # signed 2003-01-01, convened 2003-01-13
    assert got["act_signed_after_effective"] == 1
    assert got["act_chapter_unique"] == 1 and got["act_bill_unique"] == 1
    assert got["chapter_gaps"] == 1  # chapter 2
    assert got["override_passed_two_thirds"] == 1 and got["floor_vote_passed_with_fewer_yes"] == 1
    assert got["floor_vote_over_seats"] == 1  # 61 of 60 seats
    assert got["floor_vote_outside_session"] == 1 and got["calendar_dates"] == 1
    assert got["provenance_acts"] == 1 and got["provenance_floor_votes"] == 0


def test_an_emergency_act_passed_over_a_veto_needs_three_fourths(tmp_path):
    # 1947 SB54 (ch. 79): the House's 39-16 of 58 seats is short of 44; the act left as an emergency is flagged
    db = tmp_path / "v.sqlite"
    c = sqlite3.connect(db)
    c.executescript(
        """CREATE TABLE acts (id INTEGER PRIMARY KEY, session_slug TEXT, chapter TEXT, effective_kind TEXT);
           CREATE TABLE floor_votes (id INTEGER PRIMARY KEY, act_id INTEGER, year INTEGER, chamber TEXT, date TEXT,
                                     measure TEXT, motion TEXT, outcome TEXT, yes INTEGER, no INTEGER);
           INSERT INTO acts VALUES (3019, '18th-legislature-1st-regular-session', '79', 'emergency');
           INSERT INTO acts VALUES (3021, '18th-legislature-1st-regular-session', '80', 'emergency');
           INSERT INTO floor_votes VALUES (506, 3019, 1947, 'house', '1947-03-19', 'SB54', 'veto override', 'passed', 39, 16);
           INSERT INTO floor_votes VALUES (514, 3021, 1947, 'house', '1947-03-19', 'HB309', 'veto override', 'passed', 52, 2);"""
    )
    c.commit()
    c.close()
    con = invariants.connect(db)
    (rule,) = [r for r in invariants.RULES if r.name == "emergency_override_three_fourths"]
    got = con.execute(rule.sql).fetchall()
    con.close()
    assert [(r[0], r[5], r[7]) for r in got] == [(506, 39, 58)]


@pytest.mark.dist
@pytest.mark.skipif(not DB.exists(), reason="dist/azlex.sqlite is not built (AZLEX_DB names another build)")
def test_every_register_fact_holds_in_the_built_index():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        r = check_facts.check(con, register.read(register.FACTS))
    finally:
        con.close()
    assert not r["failures"], "\n".join(f"{f['kind']} {f['id']}: {f['detail']}" for f in r["failures"][:20])


@pytest.mark.dist
@pytest.mark.skipif(not DB.exists(), reason="dist/azlex.sqlite is not built (AZLEX_DB names another build)")
def test_the_consistency_rules_run_on_the_built_index():
    con = invariants.connect(DB)
    try:
        results = invariants.run(con, examples=1)
    finally:
        con.close()
    assert len(results) >= 15 and all(r["status"] != "skipped" for r in results)


def test_more_winners_than_seats_in_a_race_is_flagged(tmp_path):
    # 2012 primary SD17: Bill Gates read twice (the OCR's "DEN", the reader's DEM), both marked winners; a House race's
    # two winners and two parties' primary nominees are not
    db = tmp_path / "v.sqlite"
    c = sqlite3.connect(db)
    c.executescript(
        """CREATE TABLE election_results (id INTEGER PRIMARY KEY, election TEXT, election_year INTEGER, office TEXT,
                                          district INTEGER, party TEXT, candidate TEXT, winner INTEGER, status TEXT);
           INSERT INTO election_results VALUES (1, '2012 Primary', 2012, 'State Senator', 17, 'DEM', 'Bill Gates', 1, NULL);
           INSERT INTO election_results VALUES (2, '2012 Primary', 2012, 'State Senator', 17, 'DEM', 'Bill  Gates', 1, NULL);
           INSERT INTO election_results VALUES (3, '2012 Primary', 2012, 'State Senator', 17, 'REP', 'Steve Yarbrough', 1, NULL);
           INSERT INTO election_results VALUES (4, '2012 General', 2012, 'State Representative', 17, 'REP', 'A', 1, NULL);
           INSERT INTO election_results VALUES (5, '2012 General', 2012, 'State Representative', 17, 'REP', 'B', 1, NULL);"""
    )
    c.commit()
    c.close()
    con = invariants.connect(db)
    (rule,) = [r for r in invariants.RULES if r.name == "election_winners_over_seats"]
    got = con.execute(rule.sql).fetchall()
    con.close()
    assert [(r[0], r[1], r[2], r[3], r[4]) for r in got] == [("2012 Primary", "State Senator", 17, "DEM", 2)]


def test_a_district_with_more_or_fewer_members_than_its_seats_is_flagged(tmp_path):
    # 1997 House: the roster prints Sally Ann Gonzales's district as 16 (three members there, one in 10); a seat's
    # second holder (2011 House 19, Justin Pierce appointed for Kirk Adams) is not one too many
    db = tmp_path / "m.sqlite"
    c = sqlite3.connect(db)
    c.executescript(
        """CREATE TABLE members (id INTEGER PRIMARY KEY, session_slug TEXT, year INTEGER, chamber TEXT, name TEXT,
                                 district INTEGER, note TEXT);
           CREATE TABLE member_changes (session_slug TEXT, chamber TEXT, left_member_id INTEGER,
                                        successor_member_id INTEGER);
           INSERT INTO members VALUES (1, '43rd-legislature-1st-regular-session', 1997, 'house', 'Gonzales, Sally Ann', 16, NULL);
           INSERT INTO members VALUES (2, '43rd-legislature-1st-regular-session', 1997, 'house', 'Gray, Linda', 16, NULL);
           INSERT INTO members VALUES (3, '43rd-legislature-1st-regular-session', 1997, 'house', 'Weiers, Jim', 16, NULL);
           INSERT INTO members VALUES (4, '43rd-legislature-1st-regular-session', 1997, 'house', 'Valadez, Ramon', 10, NULL);
           INSERT INTO members VALUES (5, '43rd-legislature-1st-regular-session', 1997, 'senate', 'Soltero, Victor', 10, NULL);
           INSERT INTO members VALUES (6, '50th-legislature-1st-regular-session', 2011, 'house', 'Adams, Kirk D', 19,
                                       'resigned 2011-04-28; succeeded by Justin Scott Pierce');
           INSERT INTO members VALUES (7, '50th-legislature-1st-regular-session', 2011, 'house', 'Olson, Justin', 19, NULL);
           INSERT INTO members VALUES (8, '50th-legislature-1st-regular-session', 2011, 'house', 'Pierce, Justin', 19,
                                       'sworn in on May 25, 2011; appointed to succeed Kirk David Adams (resigned)');"""
    )
    c.commit()
    c.close()
    con = invariants.connect(db)
    (rule,) = [r for r in invariants.RULES if r.name == "district_seats"]
    got = con.execute(rule.sql).fetchall()
    con.close()
    assert sorted((r[0], r[3], r[4]) for r in got) == [("fewer than its seats", 10, 1), ("more than its seats", 16, 3)]


def test_officers_pool_into_role_and_a_census_stratum_is_not_held_to_the_bar():
    def facts(sample, stratum, n, table="members"):
        return [_fact(id=f"{sample}-{stratum}-{i}", table=table, key=json.dumps({"i": i, "s": stratum}), sample=sample,
                      stratum=stratum) for i in range(n)]  # fmt: skip

    rows = (
        facts("audit-a", "members, 1912-1966, officers", 1)
        + facts("audit-b", "members, 1912-1966, role", 73)
        + facts("audit-a", "member_changes, 1967-1996", 30, "member_changes")
        + facts("audit-c", "member_changes, 1967-1996", 29, "member_changes")
    )
    page = accuracy_report.render(rows, [], [])
    pooled = page.split("## Random audits pooled by stratum")[1].split("## Strata over")[0]
    assert "| members, 1912-1966, role | 74 | 0 | 0.0% | 0.0% to 4.9% |" in pooled and "officers |" not in pooled
    assert "- members, 1912-1966, role: Pooled with the seed1208 audit's one officer fact" in pooled
    bar = page.split("## Strata over the 5% bar")[1].split("## Method")[0]
    # 0 of 59 has an upper bound of 6.1%, but every row was checked: listed apart, not as needing a caveat
    assert "None." in bar and "Not held to the bar (a census, not a sample): member_changes, 1967-1996." in bar


def test_a_wrong_row_fixed_by_its_removal_is_marked_without_a_register_fact(tmp_path):
    facts, known, unsettled = tmp_path / "facts.tsv", tmp_path / "known.tsv", tmp_path / "unsettled.tsv"
    register.write([_fact(id="seed")], facts, header="the register")
    k = json.dumps({"session_slug": "27th-legislature-4th-special-session", "chamber": "senate", "left_name": None,
                    "successor_name": "Charles W. Sechrist"})  # fmt: skip
    findings = tmp_path / "findings.tsv"
    _write_findings(findings, [_fact(id="r69", table="member_changes", key=k, field="(row)", expected="(no such change)",
                                     checked_by="audit-web", sample="audit-x", verdict="index-wrong")])  # fmt: skip
    import_audit.load(findings, facts, known, unsettled)
    import_audit.mark_fixed("r69", "2026-12-08", facts, known, unsettled, absent=True)
    (row,) = register.read(known, register.KNOWN_ERROR_COLUMNS)
    assert row["fixed_on"] == "2026-12-08" and row["note"].endswith("fixed by the row's absence (no register fact)")
    assert [r["id"] for r in register.read(facts)] == ["seed"]  # a fact naming no row would be unresolved
    with pytest.raises(ValueError, match="already fixed"):
        import_audit.mark_fixed("r69", "2026-12-09", facts, known, unsettled, absent=True)
    with pytest.raises(ValueError, match="not in"):
        import_audit.mark_fixed("nope", "2026-12-09", facts, known, unsettled, absent=True)


def test_a_page_list_entry_that_is_not_a_string_is_a_violation(tmp_path):
    # an index that holds a page entry as a bare number: a row once held 1970's Proposition 102's as [1040, 1049, 1067]
    db = tmp_path / "p.sqlite"
    c = sqlite3.connect(db)
    c.executescript(
        """CREATE TABLE ballot_measures (session_slug TEXT, number INTEGER, pages TEXT);
           INSERT INTO ballot_measures VALUES ('a', 102, '[1040, 1049, 1067]');
           INSERT INTO ballot_measures VALUES ('b', 103, '["session-laws/p0049"]');
           INSERT INTO ballot_measures VALUES ('c', 104, NULL);"""
    )
    c.commit()
    c.close()
    con = invariants.connect(db)
    rules = {r.name: r for r in invariants.page_list_rules()}
    assert len(con.execute(rules["page_refs_ballot_measures"].sql).fetchall()) == 3
    con.close()
    assert rules["page_refs_vetoes"].tables == ("vetoes",)  # skipped where the table is missing


def test_a_change_made_conditional_through_a_misread_number_is_flagged_where_that_number_is_a_statute(tmp_path):
    # 1986 ch. 415 sec. 30 names "35-4650" (the act amends 35-460): read so only while no source knows 35-4650
    assert invariants.misread_of("Section 35-4650, Arizona Revised Statutes, as amended by this act, ...", "35-460") == "35-4650"
    assert invariants.misread_of("Section 35-460, ... and section 35-4650 ...", "35-460") is None  # names it itself
    assert invariants.misread_of("Section 35-4a60 ...", "35-460") is None and invariants.misread_of(None, "35-460") is None
    db = tmp_path / "m.sqlite"
    c = sqlite3.connect(db)
    c.executescript(
        """CREATE TABLE act_sections (id INTEGER PRIMARY KEY, act_id INTEGER, act_section TEXT, section TEXT,
                                     eff_kind TEXT, eff_clause TEXT);
           CREATE TABLE section_versions (section TEXT);
           INSERT INTO act_sections VALUES (1, 7, '13', '35-460', 'conditional',
             'Section 35-4650, Arizona Revised Statutes, as amended by this act, becomes effective ...');
           INSERT INTO act_sections VALUES (2, 7, '14', '35-461', 'conditional', 'Section 35-461 ... becomes effective');"""
    )
    c.commit()
    c.close()
    (rule,) = [r for r in invariants.RULES if r.name == "conditional_misread_is_no_statute"]
    con = invariants.connect(db)
    assert con.execute(rule.sql).fetchall() == []  # no source knows 35-4650
    con.close()
    c = sqlite3.connect(db)
    c.execute("INSERT INTO section_versions VALUES ('35-4650')")  # a compilation holds it: the reading was wrong
    c.commit()
    c.close()
    con = invariants.connect(db)
    assert con.execute(rule.sql).fetchall() == [(1, 7, "13", "35-460", "35-4650")]
    con.close()
