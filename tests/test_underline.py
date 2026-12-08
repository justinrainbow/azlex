"""The underline pass: a thin rule below the baseline marks a word as added (1978-82, 1990-95)."""

import json
from pathlib import Path
from typing import cast

import pytest

from azlex_tools.ocr import deletions
from azlex_tools.ocr.strikeout import Line, Word, _wrap_added, binarise, mark_struck, marked_text, page_text, prefer_added
from azlex_tools.ocr.underline import mark_underlined, wants_underline

W, H = 400, 80


def _page(
    words: list[tuple[int, int, float | None]], line_y1: int = 45, xheight: int = 20, next_line: bool = True
) -> tuple[bytes, list[Line]]:
    """A synthetic line of 4-px stems 6 px apart over the x-height; ``off`` puts a 2-px rule
    that many x-heights under the baseline (None: no rule). A second line follows below."""
    px = bytearray(W * H)
    line = Line(0, line_y1 - xheight - 8, W, line_y1, 0.0, 0.0, float(xheight))
    top = line_y1 - xheight
    for x, w, off in words:
        for cx in range(x, x + w, 6):
            for y in range(top, line_y1):
                for dx in range(4):
                    px[y * W + cx + dx] = 1
        if off is not None:
            y0 = line_y1 + int(off * xheight)
            for y in (y0, y0 + 1):
                for cx in range(x - 2, x + w + 2):
                    px[y * W + cx] = 1
        line.words.append(Word(x, top, w, xheight, "word", 95))
    lines = [line]
    if next_line:
        lines.append(
            Line(
                0,
                line_y1 + 12,
                W,
                line_y1 + 2 * xheight + 10,
                0.0,
                0.0,
                float(xheight),
                [Word(20, line_y1 + 30, 30, xheight, "next", 95)],
            )
        )
    return bytes(px), lines


@pytest.fixture(autouse=True)
def _upright_pages(monkeypatch):
    """The fixture pages are strips of a few words: keep the OCR rotation trial (tests/test_ocr_rotation.py)
    off them."""
    from azlex_tools.ocr import ocr

    monkeypatch.setattr(ocr, "wants_rotation_trial", lambda text, meta: False)


def _added(lines: list[Line]) -> list[bool]:
    return [w.added for w in lines[0].words]


def test_rule_under_the_baseline_marks_the_word_added():
    dark, lines = _page([(20, 80, 0.35), (120, 90, None), (230, 100, 0.6)], next_line=False)
    assert mark_underlined(dark, W, H, [lines]) == 2
    assert _added(lines) == [True, False, True]


def test_rule_through_the_middle_or_at_the_feet_is_not_an_underline():
    dark, lines = _page([(20, 80, -0.5), (120, 90, 0.0)], next_line=False)  # a strike; a bar along the baseline
    assert mark_underlined(dark, W, H, [lines]) == 0


def test_rule_under_part_of_a_word_does_not_mark_it():
    dark, lines = _page([(20, 120, None)], next_line=False)
    px = bytearray(dark)
    for y in (52, 53):
        for cx in range(20, 50):  # one changed letter underlined: "The" for "the"
            px[y * W + cx] = 1
    assert mark_underlined(bytes(px), W, H, [lines]) == 0


def test_footer_is_left_alone():
    # the footer underlines its own word "underline"; the bottom line of a page is never read
    h = 400
    px = bytearray(W * h)
    texts = ["Additions", "are", "indicated", "by", "underline;"]
    words = [Word(20 + 70 * i, 372, 60, 20, t, 90) for i, t in enumerate(texts)]
    for y in range(372, 392):
        for w in words:
            for cx in range(w.x, w.x + w.w, 6):
                px[y * W + cx] = 1
    for y in (397, 398):
        for cx in range(300, 362):
            px[y * W + cx] = 1
    body = Line(0, 100, W, 125, 0.0, 0.0, 20.0, [Word(20, 105, 60, 20, "law", 90)])
    footer = Line(0, 370, W, 392, 0.0, 0.0, 20.0, words)
    assert mark_underlined(bytes(px), W, h, [[body, footer]]) == 0


def test_underline_years():
    assert all(wants_underline(y) for y in (1978, 1980, 1982, 1990, 1993, 1995))
    assert not any(wants_underline(y) for y in (1977, 1983, 1986, 1989, 1996, 2001))


# ---------------------------------------------------------------------------
# Real page lines (crops of session-law pages with their hOCR lines; see test_strikeout.py).

FIX = Path(__file__).parent / "fixtures" / "underline"


def _real(name: str) -> tuple[bytes, int, int, list[list[Line]]]:
    import pymupdf

    meta = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
    pix = pymupdf.Pixmap(str(FIX / f"{name}.png"))
    width, height, top = meta["page_width"], meta["page_height"], meta["crop_top"]
    gray = bytearray(b"\xff" * (width * height))
    gray[top * width : top * width + len(pix.samples)] = pix.samples
    lines = []
    for ln in meta["lines"]:
        (x0, y0, x1, y1), (slope, offset) = ln["bbox"], ln["baseline"]
        lines.append(
            Line(
                x0,
                y0,
                x1,
                y1,
                slope,
                offset,
                ln["xheight"],
                [Word(x, y, w, h, text, conf) for x, y, w, h, text, conf in ln["words"]],
            )
        )
    return bytes(gray), width, height, [lines]


def _marks(name: str) -> tuple[list[list[Line]], list[list[str]]]:
    gray, width, height, pars = _real(name)
    dark = binarise(gray, 128)
    mark_struck(dark, width, height, pars)
    mark_underlined(dark, width, height, pars)
    return pars, [[w.text for w in line.words if w.added] for line in pars[0]]


def test_real_replacement_words_after_a_strike_1982():
    # 20935:1256: "board ~~of~~ for vocational and technical education", rule through the descenders
    pars, added = _marks("replacement_words_1982")
    assert added == [
        ["for", "and", "technical"],
        ["and"],
        ["technical"],
        ["The", "state", "board", "shall", "base", "the", "standards", "on"],
        ["vocational", "and", "technical", "competence."],
    ]
    assert [w.text for w in pars[0][0].words if w.struck] == ["ef"]


def test_real_rule_far_below_the_baseline_1978():
    # 20933:792: "§ ~~13-1057;~~ 13-3010 shall be guilty of a class 2 misdemeanor"
    _, added = _marks("far_below_1978")
    assert added == [[], ["13-3010", "class", "2"], []]


def test_real_rule_just_above_the_next_lines_capitals_1979():
    # 20937:252: a new section, every line underlined midway to the next line
    _, added = _marks("midway_1979")
    assert added[0] == "The director may permit parking facilities at the Southern Arizona mental".split()
    assert added[1] == "health center to be rented to persons attending functions authorized by the".split()


def test_real_1978_footer_above_the_page_number_is_left_alone():
    # 20933:56: "Changes or additions in text are indicated by underline" with the page number read as
    # a line of its own below it, so the footer is not the page's last line
    _, added = _marks("footer_above_page_number_1978")
    assert added[2] == []


def test_real_underlined_typewritten_heading_is_found_but_the_year_gate_keeps_it_out():
    # 20934:676 (1983, additions in CAPITALS): the section heading is typed underlined
    _, added = _marks("underlined_heading_1983")
    assert added[1] == ["Petition;", "who", "may", "file;", "grounds"]
    assert not wants_underline(1983)


def test_real_underlined_word_the_strike_test_took_is_given_back():
    # 20974:31 (1991): v6 strikes the underlined "fees"; a bill never strikes what it adds
    pars, added = _marks("struck_and_underlined_1991")
    fees = [w for w in pars[0][1].words if w.text == "fees"][0]
    assert fees.added and fees.struck  # both tests fire
    assert prefer_added(pars) == 1 and not fees.struck
    assert "fees" in page_text(pars).split()


def test_marked_page_wraps_added_runs_and_strips_back_to_the_clean_text():
    words = [Word(0, 0, 5, 5, t, 90) for t in ("shall", "meet", "weekly", "monthly", "at", "noon")]
    words[2].struck = True
    words[3].added = words[4].added = True
    line = Line(0, 0, 100, 10, 0.0, 0.0, 8.0, words)
    marked = marked_text([[line]])
    assert marked == "shall meet ~~weekly~~ ++monthly at++ noon\n"
    assert deletions.strip_struck(marked) == page_text([[line]]) == "shall meet monthly at noon\n"
    assert deletions.parse_marks(page_text([[line]]), marked) == ({2: ["weekly"]}, {2, 3})
    assert deletions.has_added(marked) and not deletions.has_added("a ++ b and c++d")


def test_added_words_are_matched_to_tesseracts_own_text():
    words = [Word(0, 0, 5, 5, t, 90) for t in ("a", "b", "c", "d")]
    words[1].added = words[2].added = True
    line = Line(0, 0, 100, 10, 0.0, 0.0, 8.0, words)
    text = "a b\nc d\n"  # Tesseract's reading breaks the line; an added run never spans a line break
    assert _wrap_added(text, [[line]]) == "a ++b++\n++c++ d\n"
    assert deletions.strip_struck(_wrap_added(text, [[line]])) == text


def test_added_runs_are_carried_into_the_units():
    from azlex_tools.ocr import azmemory_ingest as ing
    from azlex_tools.ocr import textclean
    from tests.test_deletions import CLEAN, MARKED

    marked = [
        MARKED[0].replace("MONTHLY at the", "++MONTHLY at++ the").replace("B. The board may act.", "B. The board ++may act.++"),
        MARKED[1],
    ]
    units = ing.split_sections(CLEAN, "session-laws")
    bodies = [textclean.reflow("\n".join(u["lines"])) for u in units]
    shown = deletions.marked_bodies(CLEAN, {1: marked[0], 2: marked[1]}, units, bodies)
    body = next(s for s in shown if s and "++" in s)
    assert "~~weekly~~ ++MONTHLY at++ the capitol" in body and "++may act.++" in body
    assert all(s is None or deletions.strip_struck(s) == b for s, b in zip(shown, bodies))


def _page_units(name: str) -> tuple[list[str], dict[int, str]]:
    clean = (FIX / f"{name}.txt").read_text(encoding="utf-8")
    marked = (FIX / f"{name}.marked.txt").read_text(encoding="utf-8")
    assert deletions.parse_marks(clean, marked) is not None
    return [clean], {1: marked}


def test_real_appropriation_table_underlines_stay_unmarked():
    # 20909:917 (1980 general appropriation act): typed subheadings and sum rules are underlined, and the
    # detector marks them ("++Basic skills++", "++1,123,100++"); the unit does not amend a statute, so its
    # body carries no ++ marks and is exactly the clean text
    from azlex_tools.ocr import textclean

    pages, marked = _page_units("page_20909_0917")
    assert "++Basic skills++" in marked[1]
    lines = [ln for ln in pages[0].splitlines()[1:] if ln.strip()]  # the page as one unit, running head left out
    units = [{"lines": lines, "pages": [1]}]
    bodies = [textclean.reflow("\n".join(lines))]
    assert not deletions.amends(bodies[0])
    assert deletions.marked_bodies(pages, marked, units, bodies) == [None]


def test_real_amending_unit_keeps_its_added_runs():
    # 20925:1006 (1981): "Section 1. Section 17-336 ... is amended to read:" carries ++may issue a complimen-++ ...;
    # the appropriation section on the same page ("Sec. 6. Appropriation; purpose") gets none
    from azlex_tools.ocr import azmemory_ingest as ing
    from azlex_tools.ocr import textclean

    pages, marked = _page_units("page_20925_1006")
    units = ing.split_sections(pages, "session-laws")
    bodies = [textclean.reflow("\n".join(u["lines"])) for u in units]
    shown = deletions.marked_bodies(pages, marked, units, bodies)
    amending = [i for i, b in enumerate(bodies) if deletions.amends(b)]
    assert amending and all(shown[i] is None or "++" not in cast(str, shown[i]) for i in range(len(units)) if i not in amending)
    body = shown[amending[-1]]
    assert body is not None
    assert "++2. A veteran of the armed forces" in body and "~~A-complimentary_ticense-may_beissued-by~~" in body
    assert deletions.strip_struck(body) == bodies[amending[-1]]


def test_cached_pages_of_underline_years_need_the_underline_pass(tmp_path):
    from azlex_tools.ocr import underline
    from azlex_tools.ocr.ocr import pages_without_strikeouts, up_to_date, write_cache
    from azlex_tools.ocr.strikeout import VERSION

    v6 = {"model": "best", "strikeouts": VERSION}
    both = {**v6, "underline": underline.VERSION, "added_words": 3}
    assert up_to_date(v6, "best", strikeouts=True)  # no year given: as before
    assert up_to_date(v6, "best", strikeouts=True, year=1986)  # a CAPITALS year never needs it
    assert not up_to_date(v6, "best", strikeouts=True, year=1991)
    assert not up_to_date({**both, "underline": underline.VERSION - 1}, "best", strikeouts=True, year=1980)
    assert up_to_date(both, "best", strikeouts=True, year=1991)
    assert up_to_date(v6, "best", strikeouts=False, year=1991)  # no strikeout pass wanted, no underline pass
    write_cache(tmp_path, 1, "a", v6)
    write_cache(tmp_path, 2, "b", both)
    assert pages_without_strikeouts(tmp_path, 2) == {}
    assert pages_without_strikeouts(tmp_path, 2, 1986) == {}
    assert pages_without_strikeouts(tmp_path, 2, 1993) == {"best": [1]}


def test_ocr_job_marks_additions_only_in_underline_years(tmp_path, monkeypatch):
    # _ocr_one with the strikeout pass: an underline year records the underline version and the count
    import pymupdf

    from azlex_tools.ocr import ocr, strikeout, underline

    doc = pymupdf.open()
    doc.new_page(width=200, height=200)
    doc.new_page(width=200, height=200)
    monkeypatch.setattr(ocr, "_DOC", doc)
    monkeypatch.setattr(ocr, "_STOP", None)
    monkeypatch.setattr(ocr, "run_tesseract", lambda png, lang, psm, tess, hocr=False: ("a b\n", 90.0, "tsv", "<html/>"))
    monkeypatch.setattr(ocr, "tesseract_version", lambda: "5.3.4")  # no tesseract binary needed (CI)
    calls = []

    def fake_mark_page(gray, w, h, hocr, text, *, underline=False, **kw):
        calls.append(underline)
        return strikeout.PageMarks(text, 0, "", "a ++b++\n" if underline else "", 0, 1 if underline else 0)

    monkeypatch.setattr(strikeout, "mark_page", fake_mark_page)
    for page, year in ((1, 1991), (2, 1986)):
        _, text, meta = ocr._ocr_one((page, 72, "eng", 3, str(tmp_path), None, True, True, year))
        assert text == "a b\n"
    assert calls == [True, False]
    cached1, cached2 = ocr.read_cached(tmp_path, 1), ocr.read_cached(tmp_path, 2)
    assert cached1 is not None and cached2 is not None
    assert cached1[1]["underline"] == underline.VERSION
    assert cached1[1]["added_words"] == 1 and ocr.read_marked(tmp_path, 1) == "a ++b++\n"
    assert "underline" not in cached2[1] and ocr.read_marked(tmp_path, 2) is None


# ---------------------------------------------------------------------------
# With strikeout version 7: split words, the pass run again from the kept hOCR, and stale pages.


def test_split_piece_struck_beside_an_underlined_piece_and_neighbour():
    # "fund,—account" with the rule over "—account" only, the word and the next one underlined; and
    # "20-537,section" with the rule over "20-537," only, "section" underlined
    ws = [Word(0, 0, 5, 5, t, 90) for t in ("the", "fund,—account", "money", "20-537,section", "of")]
    ws[1].struck, ws[1].split, ws[1].added = True, (5, "R"), True
    ws[2].added = True
    ws[3].struck, ws[3].split, ws[3].added = True, (7, "L"), True
    line = Line(0, 0, 100, 10, 0.0, 0.0, 8.0, ws)
    assert ws[1].pieces() == [("fund,", False, True), ("—account", True, False)]
    assert prefer_added([[line]]) == 0 and ws[1].struck and ws[3].struck  # the struck part stays struck
    marked = marked_text([[line]])
    assert marked == "the ++fund,++ ~~—account~~ ++money++ ~~20-537,~~ ++section++ of\n"
    clean = page_text([[line]])
    assert clean == "the fund, money section of\n"
    assert page_text([[line]], struck=True) == "—account 20-537,\n"
    assert deletions.strip_struck(marked) == clean


def _hocr_from(pars: list[list[Line]], width: int, height: int) -> str:
    out = [f"<div class='ocr_page' id='page_1' title='image \"page.png\"; bbox 0 0 {width} {height}; ppageno 0'>"]
    for i, line in enumerate(pars[0]):
        out.append(f"<p class='ocr_par' id='par_1_{i}' title=\"bbox {line.x0} {line.y0} {line.x1} {line.y1}\">")
        out.append(
            f"<span class='ocr_line' id='line_1_{i}' title=\"bbox {line.x0} {line.y0} {line.x1} {line.y1}; "
            f'baseline {line.slope} {line.offset}; x_size {line.xheight}; x_descenders 0; x_ascenders 0">'
        )
        for j, w in enumerate(line.words):
            text = w.text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            out.append(
                f"<span class='ocrx_word' id='word_1_{i}_{j}' title='bbox {w.x} {w.y} {w.x + w.w} {w.y + w.h}; "
                f"x_wconf {w.conf}'>{text}</span>"
            )
        out.append("</span>\n</p>")
    out.append("</div>")
    return "\n".join(out)


def _cached_v6_page(tmp_path, monkeypatch, name: str, cache: str) -> str:
    """The fixture page in a one-page PDF, cached by strikeout v6 with its hOCR kept; Tesseract stubbed."""
    import pymupdf

    from azlex_tools.ocr import ocr, strikeout
    from tests.test_strikeout import _pdf_of

    gray, width, height, pars = _real(name)
    hocr = _hocr_from(pars, width, height)
    monkeypatch.setattr(ocr, "_DOC", pymupdf.open(_pdf_of(tmp_path / f"{name}.pdf", gray, width, height)))
    monkeypatch.setattr(ocr, "_STOP", None)
    monkeypatch.setattr(ocr, "tesseract_version", lambda: "5.3.4")
    monkeypatch.setattr(strikeout, "_run_tesseract_hocr", lambda png, tessdata, lang="eng": "")
    meta = {
        "engine": "tesseract 5.3.4",
        "lang": "eng",
        "dpi": 300,
        "psm": 3,
        "model": "fast",
        "confidence": 90.0,
        "strikeouts": 6,
        "struck_words": 1,
        "recovered_words": 0,
    }
    ocr.write_cache(tmp_path / cache, 1, "old text\n", meta, None, "fees\n", "~~fees~~\n", hocr)
    return hocr


_COUNTS = ("strikeouts", "struck_words", "recovered_words", "underline", "added_words")


@pytest.mark.slow
def test_hocr_reuse_runs_the_underline_pass_in_an_underline_year(tmp_path, monkeypatch):
    # 20974:31 (1991): the v6 page struck the underlined "fees"; v7 from the kept hOCR, with the underline
    # pass, gives it back as ++added++ and records the underline version, as a fresh reading does
    from azlex_tools.ocr import ocr, strikeout, underline

    hocr = _cached_v6_page(tmp_path, monkeypatch, "struck_and_underlined_1991", "c1991")
    _cached_v6_page(tmp_path, monkeypatch, "struck_and_underlined_1991", "c1986")
    monkeypatch.setattr(ocr, "run_tesseract", lambda *a, **k: pytest.fail("the page was read again"))
    _, text, meta = ocr._ocr_one((1, 300, "eng", 3, str(tmp_path / "c1991"), None, True, True, 1991))
    assert text is not None and meta is not None
    assert meta["strikeouts"] == strikeout.VERSION == 9
    assert meta["underline"] == underline.VERSION and meta["added_words"] > 0
    marked = ocr.read_marked(tmp_path / "c1991", 1)
    cached = ocr.read_cached(tmp_path / "c1991", 1)
    assert marked is not None and cached is not None
    assert "used_oil fees++" in marked and "fees" in text.split()  # the v6 strike given back
    assert deletions.strip_struck(marked) == text == cached[0]
    assert ocr.up_to_date(meta, "fast", True, 1991)
    # the same page in a CAPITALS year: no underline pass, no ++ marks, no underline keys
    _, text86, meta86 = ocr._ocr_one((1, 300, "eng", 3, str(tmp_path / "c1986"), None, True, True, 1986))
    assert meta86 is not None
    assert meta86["strikeouts"] == strikeout.VERSION and "underline" not in meta86 and "added_words" not in meta86
    marked86 = ocr.read_marked(tmp_path / "c1986", 1) or ""
    assert "++" not in marked86 and (not marked86 or deletions.strip_struck(marked86) == text86)
    # a fresh full reading of the page gives what the reuse gave
    monkeypatch.setattr(ocr, "run_tesseract", lambda png, lang, psm, tess=None, hocr=False: ("own\n", 90.0, "tsv", page_hocr))
    page_hocr = hocr
    _, fresh, fmeta = ocr._ocr_one((1, 300, "eng", 3, str(tmp_path / "fresh"), None, True, True, 1991))
    assert fmeta is not None
    assert fresh == text and ocr.read_marked(tmp_path / "fresh", 1) == marked
    assert {k: fmeta[k] for k in _COUNTS} == {k: meta[k] for k in _COUNTS}


def test_stale_pages_need_the_current_strikeouts_and_in_underline_years_the_underline_pass(tmp_path, monkeypatch):
    from azlex_tools.ocr import ocr, underline
    from azlex_tools.ocr.ocr import pages_without_strikeouts, up_to_date, write_cache
    from azlex_tools.ocr.strikeout import VERSION

    v7 = {"model": "fast", "strikeouts": VERSION}
    ul = {"underline": underline.VERSION, "added_words": 2}
    assert not up_to_date({**v7, "strikeouts": VERSION - 1, **ul}, "fast", True, 1991)  # old strikeouts, current underline
    assert not up_to_date({**v7, "strikeouts": VERSION - 1}, "fast", True, 1986)
    assert not up_to_date(v7, "fast", True, 1980)  # underline missing
    assert not up_to_date({**v7, **ul, "underline": underline.VERSION - 1}, "fast", True, 1994)  # underline old
    assert up_to_date({**v7, **ul}, "fast", True, 1980) and up_to_date(v7, "fast", True, 2021)
    assert not up_to_date({**v7, **ul}, "best", True, 1980)  # another model
    for p, meta in enumerate(({**v7, "strikeouts": VERSION - 1, **ul}, v7, {**v7, **ul}), 1):
        write_cache(tmp_path / "s", p, "t\n", meta)
    assert pages_without_strikeouts(tmp_path / "s", 3, 1991) == {"fast": [1, 2]}
    assert pages_without_strikeouts(tmp_path / "s", 3, 2021) == {"fast": [1]}
    # a current page of an underline year without the underline pass takes the hOCR path, not a full reading
    _cached_v6_page(tmp_path, monkeypatch, "struck_and_underlined_1991", "c")
    cached = ocr.read_cached(tmp_path / "c", 1)
    assert cached is not None
    text, meta = cached
    write_cache(tmp_path / "c", 1, text, {**meta, "strikeouts": VERSION})  # hocr.gz is left in place
    monkeypatch.setattr(ocr, "run_tesseract", lambda *a, **k: pytest.fail("the page was read again"))
    again = []
    real = ocr._strikeouts_again
    monkeypatch.setattr(ocr, "_strikeouts_again", lambda *a, **k: again.append(a) or real(*a, **k))
    _, _, meta = ocr._ocr_one((1, 300, "eng", 3, str(tmp_path / "c"), None, True, True, 1991))
    assert meta is not None
    assert len(again) == 1 and meta["underline"] == underline.VERSION
    # once it has it, the page is up to date: neither path runs again
    ocr._ocr_one((1, 300, "eng", 3, str(tmp_path / "c"), None, True, True, 1991))
    assert len(again) == 1
