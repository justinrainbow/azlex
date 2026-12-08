"""The strikeout pass: a thin rule through the x-height middle marks a word as deleted."""

import json
import shutil
from pathlib import Path

import pytest

from azlex_tools.ocr.strikeout import (
    Line,
    Word,
    binarise,
    find_rules,
    mark_struck,
    marked_text,
    otsu_threshold,
    page_text,
    parse_hocr,
    recover_struck,
)

W, H = 400, 60


def _page(words: list[tuple[int, int, bool]], line_y1: int = 45, xheight: int = 20) -> tuple[bytes, Line]:
    """A synthetic line: each word is a run of 4-px stems 6 px apart over the x-height,
    with a 2-px rule through the middle when struck."""
    px = bytearray(W * H)
    line = Line(0, line_y1 - xheight - 8, W, line_y1, 0.0, 0.0, float(xheight))
    top = line_y1 - xheight
    for x, w, struck in words:
        for cx in range(x, x + w, 6):
            for y in range(top, line_y1):
                for dx in range(4):
                    px[y * W + cx + dx] = 1
        if struck:
            mid = line_y1 - xheight // 2
            for y in (mid - 1, mid):
                for cx in range(x - 8, x + w + 8):  # the rule overshoots the word, as printed
                    px[y * W + cx] = 1
        line.words.append(Word(x, top, w, xheight, "struck" if struck else "clean", 40 if struck else 95))
    return bytes(px), line


@pytest.fixture(autouse=True)
def _upright_pages(monkeypatch):
    """The fixture pages are strips of a few words: keep the OCR rotation trial (tests/test_ocr_rotation.py)
    off them."""
    from azlex_tools.ocr import ocr

    monkeypatch.setattr(ocr, "wants_rotation_trial", lambda text, meta: False)


def test_struck_word_is_marked_and_clean_neighbour_is_not():
    dark, line = _page([(20, 80, True), (120, 90, False), (230, 100, True)])
    assert mark_struck(dark, W, H, [[line]]) == 2
    assert [w.struck for w in line.words] == [True, False, True]


def test_stems_alone_never_look_struck():
    dark, line = _page([(20, 80, False), (120, 90, False)])
    assert mark_struck(dark, W, H, [[line]]) == 0


def test_dashes_and_lone_letters_need_the_rule_beside_them():
    dark, line = _page([(20, 80, True), (120, 90, False)])
    line.words[0].text, line.words[1].text = "--", "A"
    assert mark_struck(dark, W, H, [[line]]) == 0  # the dash is a stroke itself; the A has no rule beside it
    dark, line = _page([(20, 80, True), (112, 20, True)])  # the rule runs from the first word into the space before the A
    line.words[1].text = "A"
    assert mark_struck(dark, W, H, [[line]]) == 2


def test_arcs_along_the_x_height_top_are_not_a_strikeout():
    dark, line = _page([(20, 80, False), (120, 90, False)])
    px = bytearray(dark)
    top = line.y1 - int(line.xheight)
    for x, w, _ in [(20, 80, False), (120, 90, False)]:
        for y in (top, top + 1):  # a dark bar along the x-height top, as aligned arcs of a, n, d make
            for cx in range(x, x + w):
                px[y * W + cx] = 1
    line.xheight = float(int(line.xheight) * 2)  # the geometry misjudged the x-height, so the band lands on that bar
    assert mark_struck(bytes(px), W, H, [[line]]) == 0


def _erase_overshoot(dark: bytes, line: Line, spans: list[range]) -> bytes:
    px = bytearray(dark)
    mid = line.y1 - int(line.xheight) // 2
    for y in (mid - 1, mid):
        for cx in (c for r in spans for c in r):
            px[y * W + cx] = 0
    return bytes(px)


def test_bare_numbers_and_the_enacting_clause_need_more_than_dark_rows():
    dark, line = _page([(20, 30, True), (70, 90, False)])
    line.words[0].text = "4"  # one chunk of figure: the crossbar of a 4 is as dark and juts into the gap by its stem
    assert mark_struck(_erase_overshoot(dark, line, [range(12, 20), range(50, 58)]), W, H, [[line]]) == 0
    dark, line = _page([(20, 100, False), (140, 80, True)])
    line.words[0].text, line.words[1].text = "CHAPTER", "344"  # bold chapter number: dark through and through
    assert mark_struck(_erase_overshoot(dark, line, [range(132, 140), range(220, 228)]), W, H, [[line]]) == 0
    dark, line = _page([(20, 40, True), (70, 30, True), (110, 120, True)])
    for w, text in zip(line.words, ("Be", "it", "enacted")):
        w.text = text
    assert mark_struck(dark, W, H, [[line]]) == 0  # the enacting clause is never struck
    dark, line = _page([(20, 40, True), (72, 40, True)])  # one rule through both, running on across the space
    line.words[0].text, line.words[1].text = "22.", "23."
    assert mark_struck(dark, W, H, [[line]]) == 2  # struck list numbers have the rule running on beside them


def test_rule_at_the_baseline_is_not_a_strikeout():
    dark, line = _page([(20, 80, False)])
    px = bytearray(dark)
    for cx in range(10, 110):  # an underline just under the baseline
        px[(line.y1 + 1) * W + cx] = 1
    assert mark_struck(bytes(px), W, H, [[line]]) == 0


def test_page_text_drops_struck_words_and_empty_lines():
    a = Line(0, 0, 100, 20, 0, 0, 10, [Word(0, 0, 30, 10, "keep", 90), Word(40, 0, 30, 10, "gone", 30, struck=True)])
    b = Line(
        0, 30, 100, 50, 0, 0, 10, [Word(0, 30, 30, 10, "all", 30, struck=True), Word(40, 30, 30, 10, "gone", 30, struck=True)]
    )
    c = Line(0, 60, 100, 80, 0, 0, 10, [Word(0, 60, 30, 10, "next", 90)])
    assert page_text([[a, b], [c]]) == "keep\n\nnext\n"
    assert page_text([[a, b], [c]], struck=True) == "gone\nall gone\n"
    assert marked_text([[a, b], [c]]) == "keep ~~gone~~\n~~all gone~~\n\nnext\n"


def test_parse_hocr_reads_geometry_and_words():
    hocr = """<div class='ocr_page'><p class='ocr_par' id='par_1_1' title="bbox 0 0 100 40">
<span class='ocr_line' id='line_1_1' title="bbox 10 10 90 40; baseline 0.01 -5; x_size 30; x_descenders 6; x_ascenders 8">
<span class='ocrx_word' id='word_1_1' title='bbox 10 12 40 36; x_wconf 93'>Sec.</span>
<span class='ocrx_word' id='word_1_2' title='bbox 45 12 90 36; x_wconf 41'><strong>2.</strong></span>
</span></p></div>"""
    pars = parse_hocr(hocr)
    assert len(pars) == 1 and len(pars[0]) == 1
    line = pars[0][0]
    assert line.xheight == 16 and line.baseline(10) == 35 and round(line.baseline(90), 1) == 35.8
    assert [(w.text, w.conf, w.x, w.w) for w in line.words] == [("Sec.", 93, 10, 30), ("2.", 41, 45, 45)]


def test_otsu_separates_ink_from_paper():
    samples = bytes([250] * 900 + [30] * 100)
    thr = otsu_threshold(samples)
    assert 30 <= thr < 250
    dark = binarise(samples, thr)
    assert dark.count(1) == 100


def test_cache_is_stale_without_the_pass_only_when_it_is_wanted():
    from azlex_tools.ocr.ocr import up_to_date

    best = {"model": "best", "confidence": 90.0}
    assert up_to_date(best, "best", strikeouts=False)
    assert not up_to_date(best, "best", strikeouts=True)
    from azlex_tools.ocr.strikeout import VERSION

    assert up_to_date({**best, "strikeouts": VERSION}, "best", strikeouts=True)
    assert not up_to_date({**best, "strikeouts": VERSION - 1}, "best", strikeouts=True)  # an older test
    assert not up_to_date({"confidence": 90.0}, "best", strikeouts=False)  # a fast page, best wanted


def test_strikeouts_apply_from_1978_unless_forced():
    from azlex_tools.ocr.azmemory_ingest import OcrOptions, Volume, wants_strikeouts

    old, new = Volume("1", "t", 1977, "session-laws", None, "v"), Volume("2", "t", 1978, "session-laws", None, "v")
    assert not wants_strikeouts(OcrOptions(), old) and wants_strikeouts(OcrOptions(), new)
    assert wants_strikeouts(OcrOptions(strikeouts="on"), old)
    assert not wants_strikeouts(OcrOptions(strikeouts="off"), new)


def test_pages_without_the_pass_are_grouped_by_model(tmp_path):
    from azlex_tools.ocr.ocr import pages_without_strikeouts, write_cache

    cache = tmp_path / "20911"
    write_cache(cache, 1, "a", {"confidence": 90.0})
    write_cache(cache, 2, "b", {"confidence": 80.0, "model": "best"})
    from azlex_tools.ocr.strikeout import VERSION

    write_cache(cache, 3, "c", {"confidence": 80.0, "model": "best", "strikeouts": VERSION, "struck_words": 0})
    write_cache(cache, 4, "d", {"confidence": 80.0, "model": "best", "strikeouts": VERSION - 1, "struck_words": 0})
    assert pages_without_strikeouts(cache, 5) == {"fast": [1], "best": [2, 4]}


def test_hocr_is_kept_gzipped_for_later_detector_versions(tmp_path):
    import gzip

    from azlex_tools.ocr.ocr import write_cache

    write_cache(tmp_path, 1, "a", {"confidence": 90.0}, hocr="<html>page</html>")
    write_cache(tmp_path, 2, "b", {"confidence": 90.0})
    assert gzip.open(tmp_path / "p0001.hocr.gz", "rt").read() == "<html>page</html>"
    assert not (tmp_path / "p0002.hocr.gz").exists()


# ---------------------------------------------------------------------------
# Real page lines. Each fixture is a binarised crop of a session-law page (the PNG) and the
# Tesseract hOCR lines inside it (the JSON); the crop goes back into a blank page of the
# original size so the page-relative rules (running head, footer) see what they saw.

FIX = Path(__file__).parent / "fixtures" / "strikeout"


def _real(name: str) -> tuple[bytes, int, int, list[list[Line]]]:
    import pymupdf

    meta = json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))
    pix = pymupdf.Pixmap(str(FIX / f"{name}.png"))
    width, height, top = meta["page_width"], meta["page_height"], meta["crop_top"]
    assert pix.n == 1 and pix.width == width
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


def _struck(name: str) -> list[list[str]]:
    gray, width, height, pars = _real(name)
    mark_struck(binarise(gray, 128), width, height, pars)  # the crops are black and white already
    return [[w.text for w in line.words if w.struck] for line in pars[0]]


def test_real_renumbered_list_numbers_are_struck_and_the_new_ones_kept():
    # 20909:625 "5. 7. "Veterinarian" means ..." with the old 5. and 6. struck: read 5: and 6
    assert _struck("renumbered_list") == [["5:"], [], ["6"]]


def test_real_renumbered_subsection_letter_is_struck():
    assert _struck("renumbered_letter") == [["F"]]  # 20910:153 "F. G. If the contractor", F. struck
    assert _struck("subsection_letter") == [["B="]]  # 20911:900 "subsection C— D", the old C read B=


def test_clean_letters_and_numbers_in_marker_places_need_the_ordinary_evidence():
    # "A. 1." starts a subsection and its first paragraph; "subsections A, B" lists letters: nothing struck
    from azlex_tools.ocr.strikeout import _old_marker

    def words(*texts: str) -> list[Word]:
        return [Word(10 * i, 0, 8, 8, t, 90) for i, t in enumerate(texts)]

    assert not _old_marker(words("A.", "1.", "The"), 0) and not _old_marker(words("1.", "A.", "The"), 0)
    assert not _old_marker(words("subsections", "A,", "B", "and"), 1)
    assert _old_marker(words("28:", "19.", "The"), 0) and _old_marker(words("45.", "16.", "The"), 0)
    assert _old_marker(words("B»", "C.", "Brand"), 0) and _old_marker(words("subsection", "B=", "D", "of"), 1)


def test_real_underlined_figure_is_not_struck():
    # 20933:984: "provided in §§ 13-688 and 13-689" is struck, the underlined "class 4 felony" is not
    struck = _struck("class_4_felony")[0]
    assert "12-688" in struck and "18-689" in struck and "4" not in struck and "felony." not in struck


def test_real_long_dotty_blob_is_struck():
    # 20911:553: a drifting, dotty rule through a 1,000 px dash-joined blob; no single row crosses its gaps
    assert _struck("long_dotty_blob") == [["sale-signed-ty-the-guaer-ef-the-hidee-er-ivasteeky-and"]]


def test_real_hole_in_a_struck_run_is_filled():
    # 20937:111, bold serif: "of" and "a" inside "The notice of hearing to ... revoke a license" were left out
    struck = _struck("hole_in_run")[0]
    assert struck == [
        "The",
        "notice",
        "of",
        "hearing",
        "te",
        "suspend",
        "or",
        "revoke",
        "a",
        "Heense",
        "issued",
        "pursuant",
        "te",
    ]


def test_real_footer_and_headings_are_never_struck():
    assert _struck("footer_above_binder_line") == [[], []]  # 20935:1153: a binder's line sits below the footer
    assert _struck("chapter_heading") == [[]]
    assert _struck("enacting_clause") == [[]]


def _recover(ocr) -> tuple[list[list[Line]], str, int, list[bytes]]:
    """The second pass on 20935:229, where Tesseract dropped three struck list items whole."""
    gray, width, height, pars = _real("dropped_struck_lines")
    dark = binarise(gray, 128)
    assert mark_struck(dark, width, height, pars) == 0
    before = page_text(pars)
    seen: list[bytes] = []

    def read(png: bytes) -> str:
        seen.append(png)
        return ocr(png)

    n = recover_struck(dark, width, height, pars, read).added
    assert page_text(pars) == before  # the page text never changes: recovered words are struck
    return pars, marked_text(pars), n, seen


def test_second_pass_adds_dropped_struck_lines_in_reading_order():
    hocr = (FIX / "dropped_struck_lines.hocr").read_text(encoding="utf-8")  # what tesseract read in the strips
    pars, marked, n, seen = _recover(lambda png: hocr)
    assert n == 16 and len(seen) == 1
    assert marked == (
        "3. The blind and visually impaired advisory committee.\n"
        "~~4. The fire advisory council.~~\n"
        "~~5. The stato fire marshall.~~\n"
        "6 4, The developmental disabilities advisory council.\n"
        "~~7. The veterans’ service advicory council.~~\n"
        "Sec. 14. Repeal\n"
    )
    # what was read again has the rules erased: no long rule is left in the strips
    import pymupdf

    pix = pymupdf.Pixmap(seen[0])
    strips = bytes(1 if v < 128 else 0 for v in pix.samples)
    assert not [r for r in find_rules(strips, pix.width, pix.height, 18.0) if r.x1 - r.x0 >= 4 * 18]


def test_second_pass_adds_only_words_with_a_rule_through_them():
    hocr = (FIX / "dropped_struck_lines.hocr").read_text(encoding="utf-8")
    # a word read in the blank band above the first strip, where no rule runs, is not added
    ghost = (
        "<p class='ocr_par' id='par_9_9' title=\"bbox 54 2 300 30\"><span class='ocr_line' id='line_9_9' "
        'title="bbox 54 2 300 30; baseline 0 -2; x_size 30; x_descenders 6; x_ascenders 8">'
        "<span class='ocrx_word' id='word_9_9' title='bbox 54 4 300 28; x_wconf 95'>ghost</span></span></p>"
    )
    pars, marked, n, _ = _recover(lambda png: ghost + hocr)
    assert n == 16 and "ghost" not in marked
    _, marked, n, _ = _recover(lambda png: "")  # nothing read: nothing added
    assert n == 0 and "~~" not in marked


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="needs the tesseract binary")
def test_second_pass_with_tesseract_reads_the_struck_items():
    from azlex_tools.ocr.strikeout import _run_tesseract_hocr

    pars, marked, n, _ = _recover(lambda png: _run_tesseract_hocr(png, None))
    struck = " ".join(w.text for line in pars[0] for w in line.words if w.struck)
    for word in ("fire", "advisory", "marshall.", "veterans’", "council."):
        assert word in struck
    assert "developmental" not in struck and "blind" not in struck


# ---------------------------------------------------------------------------
# Version 7, from real page lines too.


def test_real_footer_with_a_deep_bottom_margin_is_never_struck():
    # 21005:340 (2010): the footer, its "strikeout" printed struck, starts at 0.84 of the page height
    assert _struck("footer_deep_margin") == [[], [], []]


def test_real_section_heading_keyword_is_never_struck():
    # 256958:337 (2021): "See. 2. Section 41-1093.04, ... is amended to read:" had "See." struck, which cost the
    # page text its "Sec." and the splitter section 2; a section struck whole would have its number struck too
    assert _struck("section_heading_keyword") == [[], [], []]
    from azlex_tools.ocr.strikeout import _SEC_HEAD, _SEC_NUM

    assert all(_SEC_HEAD.match(t) for t in ("Sec.", "See.", "Sce,", "Scc:", "Seo", "Soc;"))
    assert _SEC_NUM.match("2.") and not _SEC_NUM.match("2") and not _SEC_HEAD.match("Seen")
    dark, line = _page([(20, 60, True), (100, 30, True), (150, 100, True)])  # a section struck whole: all of it
    for w, text in zip(line.words, ("Sec.", "2.", "Repeal")):
        w.text = text
    assert mark_struck(dark, W, H, [[line]]) == 3
    dark, line = _page([(20, 60, True), (100, 30, False), (150, 100, False)])
    for w, text in zip(line.words, ("Sec.", "2.", "Repeal")):
        w.text = text
    assert mark_struck(dark, W, H, [[line]]) == 0


def test_real_struck_top_line_is_not_taken_for_the_running_head():
    # 21031:385 (2018) has no running head: its first line is struck body text at the top edge
    struck = _struck("struck_top_line")
    assert struck[0] == ["Le", "TACT", "CAA", "or-sirnilar-abbreviations-likely-or-intended-to-be-confused"]
    assert "An-individual-whe-is-gualified-as-a-eertified" in struck[1]


def test_running_head_needs_to_read_like_one():
    from azlex_tools.ocr.strikeout import _edge_lines

    def line(y0: int, *texts: str) -> Line:
        return Line(
            100, y0, 1500, y0 + 30, 0.0, 0.0, 18.0, [Word(100 + 200 * i, y0, 150, 30, t, 90) for i, t in enumerate(texts)]
        )

    head = line(280, "Ch.", "79,", "§", "1", "56th", "LEGISLATURE")  # 2024: at 0.11 of the height
    body = line(400, "the", "board", "shall", "adopt", "rules")
    assert id(head) in _edge_lines([head, body], 2700)
    struck = line(30, "or-similar-abbreviations-likely-or-intended-to-be-confused", "by", "the", "public")
    assert id(struck) not in _edge_lines([struck, body], 2700)


def test_real_struck_letter_on_a_line_of_capitals():
    # 21031:385: the old "E.A." is struck through the lower-case x-height middle, below the band
    # that the cap height of the UPPER CASE insertion around it puts there
    assert _struck("caps_line_old_letter")[1] == ['"EA"']


def test_real_rule_starting_inside_a_token_splits_it():
    # 21026:864: "SECTIONS 20-537~~, section 20-538, section~~ ... 20-544~~, section~~ AND": the section numbers stay
    gray, width, height, pars = _real("mixed_section_list")
    mark_struck(binarise(gray, 128), width, height, pars)
    clean, marked = page_text(pars), marked_text(pars)
    assert "SECTIONS 20-537 20-539.section" not in clean
    assert "SECTIONS 20-537\nTHROUGH" in clean and "SECTIONS 20-543, 20-544 AND 20-545;" in clean
    assert "20-537 ~~,—section—20-538,—section 20-539.section" in marked
    assert "20-544 ~~,—section~~ AND" in marked
    from azlex_tools.ocr import deletions

    assert deletions.parse_marked(clean, marked) is not None


def test_real_rule_starting_at_a_glued_comma_leaves_the_word():
    # 21022:1012: "the council's accounts~~, which are administered by ...~~": "accounts" is kept
    struck = _struck("mixed_comma_rule")
    assert "accounts" not in struck[0] and struck[0][:3] == ["which", "are", "administered"]


def test_real_faint_rule_on_a_grey_scan():
    # 338597:426 (2024, 8-bit): "chairman's" and "chairmen" are struck by a rule lighter than the page's
    # one threshold; it is found on the lighter mask, and nothing else on these lines is struck
    from azlex_tools.ocr.strikeout import add_faint_rules

    gray, width, height, pars = _real("faint_rule_gray")
    otsu = json.loads((FIX / "faint_rule_gray.json").read_text(encoding="utf-8"))["otsu"]
    dark = binarise(gray, otsu)
    assert mark_struck(dark, width, height, pars) == 0  # the bug: one threshold drops the rule
    gray, width, height, pars = _real("faint_rule_gray")
    mark_struck(add_faint_rules(dark, gray, width, height, 18.0), width, height, pars)
    assert [[w.text for w in line.words if w.struck] for line in pars[0]] == [[], ["ehatrman's"], [], ["ehairmen"], []]


def _recover_fixture(name: str) -> tuple[list[list[Line]], int]:
    gray, width, height, pars = _real(name)
    dark = binarise(gray, 128)
    mark_struck(dark, width, height, pars)
    hocr = (FIX / f"{name}.hocr").read_text(encoding="utf-8")
    return pars, recover_struck(dark, width, height, pars, lambda png: hocr).added


def test_real_tall_unmarked_reading_of_a_struck_line_is_marked_not_doubled():
    # 20922:560: hOCR merged the struck "fund for special education costs of" with the line below, so
    # its first reading sat unmarked in a two-line box; the second pass reads it again and marks that
    pars, n = _recover_fixture("tall_unmarked_twin")
    clean, marked = page_text(pars), marked_text(pars)
    assert "fund for special" not in clean and "editention" not in clean
    assert "~~fund for special editention costs of~~" in marked
    assert marked.count("special") == 1  # not added a second time


def test_real_struck_two_line_box_stays_unless_read_again():
    # 20999:917: the struck "the transferee of a" sits in a box spanning two lines; the strip words under
    # it read the dropped line below ("transferable license ..."), not it, so it is kept
    pars, n = _recover_fixture("tall_struck_junk")
    marked = marked_text(pars)
    assert "~~»_the—transteree—-of—a~~" in marked and "transferable license" in marked


# ---------------------------------------------------------------------------
# Running a newer detector from the kept hOCR instead of reading the page again.


def _hocr_of(name: str) -> tuple[str, bytes, int, int]:
    """A fixture as Tesseract would have given it: hOCR for its lines on the full page, and the page image."""
    gray, width, height, pars = _real(name)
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
    return "\n".join(out), gray, width, height


def _pdf_of(path: Path, gray: bytes, width: int, height: int) -> Path:
    """A one-page PDF whose image renders back to ``gray`` at 300 dpi."""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=width * 72 / 300, height=height * 72 / 300)
    page.insert_image(page.rect, pixmap=pymupdf.Pixmap(pymupdf.csGRAY, width, height, gray, False))
    doc.save(path)
    return path


@pytest.mark.parametrize("name", ["hole_in_run", "chapter_heading"])
def test_cached_hocr_gives_the_text_a_fresh_reading_gives(tmp_path, monkeypatch, name):
    import pymupdf

    from azlex_tools.ocr import ocr, strikeout

    hocr, gray, width, height = _hocr_of(name)
    monkeypatch.setattr(ocr, "_DOC", pymupdf.open(_pdf_of(tmp_path / "vol.pdf", gray, width, height)))
    monkeypatch.setattr(ocr, "tesseract_version", lambda: "5.3.4")
    monkeypatch.setattr(strikeout, "_run_tesseract_hocr", lambda png, tessdata, lang="eng": "")  # no strips read
    full_reads = []

    def tesseract(png, lang, psm, tessdata_dir=None, hocr=False):
        full_reads.append(png)
        return "Tesseract's own txt\n", 90.0, "level\tconf\ttext\n", page_hocr

    page_hocr = hocr
    monkeypatch.setattr(ocr, "run_tesseract", tesseract)
    fresh, again = tmp_path / "fresh", tmp_path / "again"
    _, text, meta = ocr._ocr_one((1, 300, "eng", 3, str(fresh), None, True, True, None))
    assert meta is not None
    assert len(full_reads) == 1 and meta["strikeouts"] == strikeout.VERSION
    # the same page cached by the previous version, its hOCR kept: only the detector runs again
    old = {**meta, "strikeouts": strikeout.REREAD_FREE - 1, "struck_words": 99}
    ocr.write_cache(again, 1, "older text", old, None, "older struck", "older ~~marked~~", hocr)
    _, text2, meta2 = ocr._ocr_one((1, 300, "eng", 3, str(again), None, True, True, None))
    assert len(full_reads) == 1  # no full-page reading
    assert text2 == text and meta2 == meta
    for kind in ("txt", "struck.txt", "marked.txt"):
        a, b = fresh / f"p0001.{kind}", again / f"p0001.{kind}"
        assert a.exists() == b.exists() and (not a.exists() or a.read_text() == b.read_text())
    # struck words or none, the text is built from the hOCR, never Tesseract's own txt
    assert text == strikeout.page_text(parse_hocr(hocr)) or meta["struck_words"]
    assert text != "Tesseract's own txt\n"
    if name == "hole_in_run":
        assert meta["struck_words"] == 13 and text == "&\n"  # "& The notice of hearing ..." with the run struck
    else:
        assert meta["struck_words"] == 0


def test_cached_hocr_of_a_best_page_has_its_strips_read_with_the_best_model(tmp_path, monkeypatch):
    import pymupdf

    from azlex_tools.ocr import ocr, strikeout

    hocr, gray, width, height = _hocr_of("dropped_struck_lines")
    monkeypatch.setattr(ocr, "_DOC", pymupdf.open(_pdf_of(tmp_path / "vol.pdf", gray, width, height)))
    monkeypatch.setattr(ocr, "run_tesseract", lambda *a, **k: pytest.fail("the page was read again"))
    strips = (FIX / "dropped_struck_lines.hocr").read_text(encoding="utf-8")
    models = []

    def read_strips(png, tessdata_dir, lang="eng"):
        models.append(tessdata_dir)
        return strips

    monkeypatch.setattr(strikeout, "_run_tesseract_hocr", read_strips)
    best = tmp_path / "best"
    best.mkdir()
    cache = tmp_path / "cache"
    meta = {
        "engine": "tesseract 5.3.4",
        "lang": "eng",
        "dpi": 300,
        "psm": 3,
        "model": "best",
        "confidence": 80.0,
        "strikeouts": strikeout.REREAD_FREE - 1,
        "struck_words": 0,
        "recovered_words": 0,
    }
    ocr.write_cache(cache, 1, "old", meta, None, hocr=hocr)
    _, text, meta2 = ocr._ocr_one((1, 300, "eng", 3, str(cache), str(best), True, True, None))
    assert meta2 is not None
    assert models == [str(best)] and meta2["recovered_words"] == 16 and meta2["model"] == "best"
    assert "~~5. The stato fire marshall.~~" in (cache / "p0001.marked.txt").read_text(encoding="utf-8")


def test_cached_hocr_that_does_not_fit_the_page_is_not_used(tmp_path, monkeypatch):
    import pymupdf

    from azlex_tools.ocr import ocr

    hocr, gray, width, height = _hocr_of("chapter_heading")
    monkeypatch.setattr(ocr, "_DOC", pymupdf.open(_pdf_of(tmp_path / "vol.pdf", gray, width, height)))
    ocr.write_cache(
        tmp_path,
        1,
        "t",
        {"model": "fast", "dpi": 300, "strikeouts": 1},
        hocr=hocr.replace(f"bbox 0 0 {width} {height}", "bbox 0 0 10 10"),
    )
    assert ocr._strikeouts_again(tmp_path, 1, {"model": "fast", "dpi": 300}, None) is None


# ---------------------------------------------------------------------------
# Version 8: struck words read as dash-joined runs are read again.


def _dash_lines(strips: str):
    """21033:1132 (2018): four struck lines the first pass read as dash-joined runs, the second pass run with
    ``strips`` as what Tesseract reads in the strips."""
    gray, width, height, pars = _real("dash_joined_lines")
    dark = binarise(gray, 128)
    mark_struck(dark, width, height, pars)
    before = page_text(pars)
    got = recover_struck(dark, width, height, pars, lambda png: strips)
    assert page_text(pars) == before  # the page text never changes: old and new reading are both struck
    return pars, marked_text(pars), got


def test_real_dash_joined_struck_lines_are_read_again():
    pars, marked, got = _dash_lines((FIX / "dash_joined_lines.hocr").read_text(encoding="utf-8"))
    assert (got.added, got.reread, got.read, got.vocab) == (0, 7, 40, 0)
    assert marked == (
        "~~(b) A business entity organized under the laws of this state.~~\n"
        "~~{c) Authorized to do business in this state.~~\n"
        "~~{d) Doing business in this state pursuant to the securities act of 1933, 17 Code~~\n"
        "~~of Federal Regulations section 230.147 or 220.147A.~~\n"
    )  # "of" read the same: it stays
    assert all(w.reread for w in pars[0][0].words) and not pars[0][3].words[0].reread
    from azlex_tools.ocr import deletions

    assert deletions.parse_marked(page_text(pars), marked) is not None


def test_partial_rereading_leaves_the_dash_joined_reading():
    import re

    strips = (FIX / "dash_joined_lines.hocr").read_text(encoding="utf-8")
    # the strip loses "organized under the laws" of the first line: that line keeps its first reading
    lossy = re.sub(r"<span class='ocrx_word' id='word_1_[5-8]'[^>]*>[^<]*</span>", "", strips)
    _, marked, got = _dash_lines(lossy)
    assert got.reread == 5 and marked.startswith(
        "~~tby-A-business-entity-organized-under-the-laws-of thissiate~~\n~~{c) Authorized to do business in this state.~~\n"
    )
    _, marked, got = _dash_lines("")  # nothing read: nothing replaced
    assert got.reread == 0 and "Federal-Regulations-seetion" in marked


def test_dash_joined_needs_two_joins_letters_and_the_whole_word_struck():
    from azlex_tools.ocr.strikeout import dash_joined, needs_reread

    def word(text: str, **kw) -> Word:
        return Word(0, 0, 100, 20, text, 10, struck=True, **kw)

    assert dash_joined(word("unless-watved-by-written")) and dash_joined(word("of-the—federal"))
    assert not dash_joined(word("twenty-five")) and not dash_joined(word("20-537"))
    assert not dash_joined(word("33-531-61"))  # a section number, not words run together
    assert not dash_joined(word("of-the—federal", split=(2, "R"))) and not dash_joined(word("of-the—federal", added=True))
    assert not dash_joined(Word(0, 0, 100, 20, "of-the—federal", 10))  # not struck
    assert needs_reread("keep ~~gone~~ wind\n") and not needs_reread("keep ++added++ of-the-rest\n")


# Version 9: any run of struck words is read again and kept in the reading more like statute text.


def _misread(strips: str):
    """20908:809 (1980): "or regulations" struck and read "esreeulatiens", "or regulation" read
    "er—regelatien"; the second pass run with ``strips`` as the strip reading."""
    gray, width, height, pars = _real("misread_struck_words")
    dark = binarise(gray, 128)
    mark_struck(dark, width, height, pars)
    kept = [(w.text, w.x) for line in pars[0] for w in line.words if not w.struck]
    before = page_text(pars)
    got = recover_struck(dark, width, height, pars, lambda png: strips)
    assert page_text(pars) == before  # the page text never changes ...
    assert [(w.text, w.x) for line in pars[0] for w in line.words if not w.struck] == kept  # ... nor a kept word
    return pars, marked_text(pars), got


def test_real_misread_struck_words_are_read_again_as_statute_words():
    pars, marked, got = _misread((FIX / "misread_struck_words.hocr").read_text(encoding="utf-8"))
    assert (got.reread, got.vocab, got.read) == (0, 2, 4)
    lines = marked.splitlines()
    assert lines[0] == "and a copy of any proposed rules ~~or regulations~~ to be posted in each county"
    assert lines[3] == "and a copy of each proposed rule ~~or regulation~~ to be made available to any"
    assert "~~4-882~~ 41-1022" in lines[2]  # the struck section number reads the same: its first reading stays
    from azlex_tools.ocr import deletions

    assert deletions.parse_marked(page_text(pars), marked) is not None


def test_a_strip_reading_no_more_like_statute_words_leaves_the_first():
    strips = (FIX / "misread_struck_words.hocr").read_text(encoding="utf-8")
    worse = strips.replace(">or<", ">er<").replace(">regulations<", ">regnlatiens<").replace(">regulation<", ">regalatien<")
    _, marked, got = _misread(worse)
    assert got.vocab == 0 and "~~esreeulatiens~~" in marked and "~~er—regelatien~~" in marked


def test_vocab_score_counts_statute_words():
    from azlex_tools.ocr.strikeout import vocab_score

    assert vocab_score("the program") == 10 and vocab_score("the pregram") == -4
    assert vocab_score("calendar year") > vocab_score("ealendaryear")
    assert vocab_score("§ 1 A 20-537") == 0  # figures and lone letters count for nothing


def _cached_v7(tmp_path, monkeypatch, marked: str) -> Path:
    """The dash-joined fixture page cached by strikeout version 7 with its hOCR kept and ``marked`` as its
    marked page; Tesseract stubbed, the strips read as the fixture's."""
    import pymupdf

    from azlex_tools.ocr import ocr, strikeout

    hocr, gray, width, height = _hocr_of("dash_joined_lines")
    monkeypatch.setattr(ocr, "_DOC", pymupdf.open(_pdf_of(tmp_path / "vol.pdf", gray, width, height)))
    monkeypatch.setattr(ocr, "_STOP", None)
    monkeypatch.setattr(ocr, "run_tesseract", lambda *a, **k: pytest.fail("the page was read again"))
    strips = (FIX / "dash_joined_lines.hocr").read_text(encoding="utf-8")
    monkeypatch.setattr(strikeout, "_run_tesseract_hocr", lambda png, tessdata, lang="eng": strips)
    meta = {
        "engine": "tesseract 5.3.4",
        "lang": "eng",
        "dpi": 300,
        "psm": 3,
        "model": "fast",
        "confidence": 40.0,
        "strikeouts": strikeout.REREAD_FREE,
        "struck_words": 7,
        "recovered_words": 0,
    }
    ocr.write_cache(tmp_path / "c", 1, "\n", meta, None, "struck\n", marked, hocr)
    return tmp_path / "c"


def test_v7_page_with_dash_joined_struck_words_is_redone_from_its_hocr(tmp_path, monkeypatch):
    from azlex_tools.ocr import ocr, strikeout

    cache = _cached_v7(tmp_path, monkeypatch, "~~tby-A-business-entity-organized-under-the-laws-of thissiate~~\n")
    _, text, meta = ocr._ocr_one((1, 300, "eng", 3, str(cache), None, True, True, 2018))
    assert meta is not None
    assert meta["strikeouts"] == strikeout.VERSION == 9 and meta["reread_words"] == 7
    assert "~~(b) A business entity organized under the laws of this state.~~" in (ocr.read_marked(cache, 1) or "")
    assert ocr.up_to_date(meta, "fast", True, 2018)


def test_v7_page_without_struck_runs_only_gets_its_sidecar_updated(tmp_path, monkeypatch):
    from azlex_tools.ocr import ocr, strikeout

    cache = _cached_v7(tmp_path, monkeypatch, "keep ++added++ words\n")
    monkeypatch.setattr(ocr, "_strikeouts_again", lambda *a, **k: pytest.fail("the page was run again"))
    _, text, meta = ocr._ocr_one((1, 300, "eng", 3, str(cache), None, True, True, 2018))
    assert meta is not None
    assert meta["strikeouts"] == strikeout.VERSION and meta["reread_words"] == meta["vocab_reread_words"] == 0
    assert meta["struck_words"] == 7
    assert ocr.read_cached(cache, 1) == ("\n", meta)
    assert ocr.read_marked(cache, 1) == "keep ++added++ words\n" and (cache / "p0001.struck.txt").exists()
    # an older version, or one whose underline pass is stale in an underline year, takes the hOCR path
    assert ocr._nothing_to_reread(cache, 1, "\n", {**meta, "strikeouts": strikeout.REREAD_FREE - 1}, 2018) is None
    assert ocr._nothing_to_reread(cache, 1, "\n", {**meta, "strikeouts": strikeout.REREAD_FREE}, 1991) is None
