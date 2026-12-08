"""Struck wording (``~~deleted~~``) carried from marked pages into page files, units, the parser and the index."""

import json
import re

from azlex_tools import frontmatter
from azlex_tools.ocr import azmemory_ingest as ing
from azlex_tools.ocr import deletions, textclean
from azlex_tools.session_laws import acts

# Two printed pages of a bill-form act. The marked text is the clean text with the struck words in place;
# the lines that were struck whole exist only there.
CLEAN = [
    "LAWS OF ARIZONA\n"
    "CHAPTER 1\nAN ACT\nRELATING TO BOARDS.\nBe it enacted by the Legislature of the State of Arizona:\n"
    "Section 1. Section 1-101, Arizona Revised Statutes, is amended to read:\n"
    "1-101. Board meetings\n"
    "A. The board shall meet MONTHLY at the capitol.\n"
    "B. The board may act.\n"
    "Sec. 2. Section 1-102, Arizona Revised Statutes, is amended to read:\n"
    "1-102. Districts\n"
    "ARTICLE 3\n",
    "LAWS OF ARIZONA\nSec. 3. Effective date\nThis act is effective from and after December 31, 1979.\n",
]
MARKED = [
    "LAWS OF ARIZONA\n"
    "CHAPTER 1\nAN ACT\nRELATING TO BOARDS.\nBe it enacted by the Legislature of the State of Arizona:\n"
    "Section 1. Section 1-101, Arizona Revised Statutes, is amended to read:\n"
    "1-101. Board meetings\n"
    "A. The board shall meet ~~weekly~~ MONTHLY at the capitol.\n"
    "~~B. The board shall keep minutes.~~\n"
    "B. The board may act. ~~in emergencies only~~\n"
    "~~C. Old subsection.~~\n"
    "Sec. 2. Section 1-102, Arizona Revised Statutes, is amended to read:\n"
    "1-102. Districts\n"
    "ARTICLE ~~2~~ 3\n",
    "LAWS OF ARIZONA\n"
    "~~D. A line struck at the top of the page.~~\n"
    "Sec. 3. Effective date\n"
    "This act is effective from and after December 31, 1979.\n",
]


def _units():
    units = ing.split_sections(CLEAN, "session-laws")
    bodies = [textclean.reflow("\n".join(u["lines"])) for u in units]
    return units, bodies


def test_strip_struck_removes_runs_and_leaves_ocr_noise():
    assert deletions.strip_struck("shall meet ~~weekly~~ MONTHLY") == "shall meet MONTHLY"
    assert deletions.strip_struck("~~B.~~ C. The board") == "C. The board"
    assert deletions.strip_struck("act. ~~one two~~\n\nSec. 2.") == "act.\n\nSec. 2."
    noise = "Bookkeeper and Ste- ~~ nographer __ … ee 1 ~~ June"  # tildes OCR'd from print, not a mark
    assert deletions.strip_struck(noise) == noise and not deletions.has_struck(noise)
    assert not deletions.has_struck("text ~~~ ~~~ more")
    assert deletions.strip_struck("PIGS. ~~apd—asses~~~") == "PIGS."  # a struck word that ends in a tilde


def test_parse_marked_requires_the_same_reading():
    runs = deletions.parse_marked(CLEAN[0], MARKED[0])
    assert runs is not None and "weekly" in [r for rs in runs.values() for r in rs]
    assert deletions.parse_marked(CLEAN[0].replace("MONTHLY", "DAILY"), MARKED[0]) is None


def test_struck_runs_land_in_the_span_they_fall_in():
    units, bodies = _units()
    assert [(u["chapter"], u["section"]) for u in units] == [("1", None), ("1", "1"), ("1", "2"), ("1", "3")]
    shown = deletions.marked_bodies(CLEAN, {1: MARKED[0], 2: MARKED[1]}, units, bodies)
    assert shown[0] is None  # nothing struck in the title
    s1, s2, s3 = shown[1], shown[2], shown[3]
    assert s1 is not None and s2 is not None
    assert "meet ~~weekly~~ MONTHLY at the capitol. ~~B. The board shall keep minutes.~~" in s1
    # the run at the end of the section's last line and the whole struck line after it stay in section 1
    assert s1.endswith("B. The board may act. ~~in emergencies only C. Old subsection.~~")
    assert s2.startswith("Sec. 2.") and "ARTICLE ~~2~~ 3" in s2  # never handed to the dot-leader repair
    # a line struck under the next page's running head belongs to the span before the heading below it
    assert s2.endswith("~~D. A line struck at the top of the page.~~") and s3 is None
    for body, marked in zip(bodies, shown):
        assert marked is None or deletions.strip_struck(marked) == body


def test_a_page_whose_marked_text_is_another_reading_is_left_clean():
    units, bodies = _units()
    stale = MARKED[0].replace("MONTHLY", "DAILY")
    assert deletions.marked_bodies(CLEAN, {1: stale}, units, bodies) == [None] * len(units)


def test_parser_ignores_struck_runs():
    u = acts.Unit(
        number="2",
        text="Sec. 2. Section 36-2202, ~~and section 36-9999,~~ Arizona Revised Statutes, is amended to read:\n\n36-2202. y",
    )
    assert u.marked is not None and u.marked.startswith("Sec. 2. Section 36-2202, ~~and") and "~~" not in u.text
    acts.classify_unit(u)
    assert [c.section for c in acts.parse_unit_changes(u)] == ["36-2202"]


def _ingest(tmp_path, monkeypatch, with_marked: bool, out_name: str, recovered: bool = False):
    import pymupdf

    from azlex_tools.ocr import ocr

    pdf_dir = tmp_path / "pdf"
    if not (pdf_dir / "998.pdf").exists():
        pdf_dir.mkdir(exist_ok=True)
        doc = pymupdf.open()
        for _ in CLEAN:
            doc.new_page()  # no text layer: every page comes from the OCR cache
        doc.save(pdf_dir / "998.pdf")
        (tmp_path / "manifest.json").write_text(
            json.dumps(
                {
                    "items": [
                        {
                            "node_id": "998",
                            "title": "Session laws, State of Arizona, 1988 Thirty-Eighth Legislature, 2nd Regular Session",
                        }
                    ]
                }
            )
        )
    cache = tmp_path / f"ocr-{out_name}"
    for n, (clean, marked) in enumerate(zip(CLEAN, MARKED), start=1):
        struck = len(re.findall(r"~~(.+?)~~", marked))
        counts = {"struck_words": 0, "recovered_words": struck} if recovered else {"struck_words": struck}
        ocr.write_cache(
            cache / "998",
            n,
            clean,
            {
                "engine": "tesseract 5.3.4",
                "lang": "eng",
                "dpi": 300,
                "psm": 3,
                "model": "best",
                "strikeouts": 6,
                **counts,
                "confidence": 90.0,
            },
            struck="x\n",
            marked=marked if with_marked else "",
        )

    def cached_only(pdf, cache_dir, pages, **kw):
        return {p: ocr.read_cached(cache_dir, p) for p in pages if ocr.read_cached(cache_dir, p)}

    monkeypatch.setattr(ocr, "ocr_pdf", cached_only)
    out = tmp_path / out_name
    assert (
        ing.main(
            [
                str(pdf_dir),
                "--manifest",
                str(tmp_path / "manifest.json"),
                "--out",
                str(out),
                "--ocr",
                "missing",
                "--ocr-cache",
                str(cache),
            ]
        )
        == 0
    )
    return out / "1988" / "38th-legislature-2nd-regular-session" / "session-laws"


def test_ingest_shows_wording_only_the_second_pass_found(tmp_path, monkeypatch):
    # a page whose struck lines Tesseract dropped: the first pass struck nothing, the second pass read them again
    vol = _ingest(tmp_path, monkeypatch, True, "recovered", recovered=True)
    fields, body = frontmatter.read(vol / "pages" / "p0001.md")
    assert fields["deletions"] == "marked" and fields["struck_words"] == 0 and fields["recovered_words"] == 5
    assert body.strip() == MARKED[0].strip()


def test_ingest_shows_struck_wording_and_splits_as_without_it(tmp_path, monkeypatch):
    vol = _ingest(tmp_path, monkeypatch, True, "marked")
    plain = _ingest(tmp_path, monkeypatch, False, "plain")
    fields, body = frontmatter.read(vol / "pages" / "p0001.md")
    assert fields["deletions"] == "marked" and fields["struck_words"] == 5
    assert body.strip() == MARKED[0].strip()
    pfields, pbody = frontmatter.read(plain / "pages" / "p0001.md")
    assert "deletions" not in pfields and "struck_words" not in pfields and pbody.strip() == CLEAN[0].strip()

    files = sorted(p.relative_to(vol) for p in (vol / "sections").rglob("*.md"))
    assert files == sorted(p.relative_to(plain) for p in (plain / "sections").rglob("*.md"))
    for rel in files:
        f, b = frontmatter.read(vol / rel)
        pf, pb = frontmatter.read(plain / rel)
        assert f == pf and deletions.strip_struck(b) == pb
    s1 = frontmatter.read(vol / "sections" / "chapter-1" / "section-1.md")[1]
    assert "~~weekly~~ MONTHLY" in s1

    a, b = acts.parse_act_dir(vol / "sections" / "chapter-1"), acts.parse_act_dir(plain / "sections" / "chapter-1")
    assert [(c.action, c.section) for c in a.changes] == [(c.action, c.section) for c in b.changes]
    assert [u.text for u in a.units] == [u.text for u in b.units]
    assert any(u.marked and "~~weekly~~" in u.marked for u in a.units)


def test_long_units_align_in_windows_as_a_whole_match_would():
    import difflib
    import random

    rnd = random.Random(7)
    words = ["the", "section", "of", "and", "is", "amended", "to", "read"] + [f"w{i}" for i in range(400)]
    a = [rnd.choice(words) for _ in range(9000)]
    b = list(a)
    for k in sorted(rnd.sample(range(len(b)), 60), reverse=True):  # OCR-like noise: drops, swaps, insertions
        op = k % 3
        if op == 0:
            del b[k]
        elif op == 1:
            b[k] = b[k] + "-"
        else:
            b.insert(k, "x")
    full = {
        (i + k, j + k) for i, j, n in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks() for k in range(n)
    }
    win = {(i + k, j + k) for i, j, n in deletions._blocks(a, b) for k in range(n)}
    assert len(win & full) >= 0.99 * len(full) and len(win - full) <= 0.01 * len(full)


def test_struck_words_misread_by_the_rule_are_mended_and_kept_text_is_not():
    marked = (
        "The applicant shall ~~succoccfully eomplote within a poriod of ninoty days aftor tho~~ "
        "SUCCESSFULLY COMPLETE an exaninatlon ~~in addition te the foregoing purpeses~~ as provided."
    )
    out, n = deletions.mend_struck(marked)
    assert "~~successfully complete within a period of ninety days after the~~" in out
    assert "~~in addition to the foregoing purposes~~" in out
    assert "exaninatlon" in out  # kept text is never touched
    assert deletions.strip_struck(out) == deletions.strip_struck(marked) and n == 8
    # fragments and words with no single nearest statute word stay as read
    assert deletions.mend_struck("x ~~rr er arr et eet~~ y")[1] == 0
    assert deletions.mend_struck("x ~~Ne~~ A person")[0] == "x ~~Ne~~ A person"
