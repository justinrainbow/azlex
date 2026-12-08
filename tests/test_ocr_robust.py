"""OCR robustness: hOCR read whatever its attributes, the cache never left with a
sidecar newer than its text, one failed page never the volume."""

import json
import subprocess

import pytest

from azlex_tools.ocr import ocr, strikeout

_HOCR = """<div class='ocr_page' title='bbox 0 0 100 100'><p class='ocr_par' title="bbox 0 0 90 20">
<span class='ocr_line' title="bbox 0 0 90 20; baseline 0 -2; x_size 20; x_descenders 4; x_ascenders 5">
<span class='ocrx_word' title='bbox 0 0 40 20; x_wconf 95{extra}'>Section</span>
<span class='ocrx_word' title='bbox 50 0 90 20; x_wconf 90{extra}'>one</span>
</span>
</p></div>"""


@pytest.mark.parametrize("extra", ["", "; x_font Times; x_fsize 10"])
def test_hocr_words_read_with_or_without_font_info(extra):
    words = [w.text for ls in strikeout.parse_hocr(_HOCR.format(extra=extra)) for ln in ls for w in ln.words]
    assert words == ["Section", "one"]


def test_double_quoted_word_titles_read_too():
    h = _HOCR.format(extra="").replace("title='bbox 0 0 40 20; x_wconf 95'", 'title="x_wconf 95; bbox 0 0 40 20"')
    words = [(w.text, w.conf) for ls in strikeout.parse_hocr(h) for ln in ls for w in ln.words]
    assert words == [("Section", 95), ("one", 90)]


def test_an_hocr_with_no_words_against_tesseract_s_text_is_refused():
    with pytest.raises(strikeout.HocrUnread):
        strikeout.mark_page(b"\xff" * 100, 10, 10, "<div class='ocr_page'></div>", "Section one of the act", recover=False)
    # a blank page, both readings empty, is no error
    assert strikeout.mark_page(b"\xff" * 100, 10, 10, "<div class='ocr_page'></div>", "", recover=False).text == ""


def test_a_write_stopped_part_way_leaves_no_sidecar(tmp_path, monkeypatch):
    ocr.write_cache(tmp_path, 1, "old text", {"model": "fast", "n": 1})
    assert ocr.read_cached(tmp_path, 1) == ("old text", {"model": "fast", "n": 1})

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(ocr.gzip, "open", boom)
    with pytest.raises(OSError):
        ocr.write_cache(tmp_path, 1, "new text", {"model": "fast", "n": 2}, tsv="t")
    assert ocr.read_cached(tmp_path, 1) is None  # read again, not the old sidecar over new text
    assert not (tmp_path / "p0001.json").exists()


def test_a_failed_tesseract_fails_its_page_only(monkeypatch):
    def fail(job):
        raise subprocess.CalledProcessError(1, ["tesseract"], stderr=b"Error in pixReadMem")

    monkeypatch.setattr(ocr, "_ocr_one_page", fail)
    page, text, meta = ocr._ocr_one((7, 300, "eng", 3, "x", None, False, False, None))
    assert meta is not None
    assert (page, text) == (7, None) and "exited 1" in meta["failed"] and "pixReadMem" in meta["failed"]

    def slow(job):
        raise subprocess.TimeoutExpired(["tesseract"], ocr.TESSERACT_TIMEOUT)

    monkeypatch.setattr(ocr, "_ocr_one_page", slow)
    slow_meta = ocr._ocr_one((8, 300, "eng", 3, "x", None, False, False, None))[2]
    assert slow_meta is not None and "timed out" in slow_meta["failed"]
    json.dumps(meta)


def test_an_unread_hocr_leaves_the_cache_as_it_was(tmp_path, monkeypatch):
    ocr.write_cache(tmp_path, 1, "kept text", {"model": "fast"}, struck="old struck", marked="old ~~marked~~")

    def unread(job):
        raise ocr.PageUnread("page 1: the hOCR gives 6 letters; Tesseract's text has 120")

    monkeypatch.setattr(ocr, "_ocr_one_page", unread)
    page, text, meta = ocr._ocr_one((1, 300, "eng", 3, str(tmp_path), None, True, True, None))
    # the run keeps the cached reading for its split (--ocr all once left the page out), said as not read again
    assert text == "kept text" and meta is not None and "6 letters" in meta["failed"] and meta["kept"]
    # a page with no cached reading has none to keep
    _, none, meta2 = ocr._ocr_one((2, 300, "eng", 3, str(tmp_path), None, True, True, None))
    assert none is None and meta2 is not None and "failed" in meta2 and "kept" not in meta2
    kept = ocr.read_cached(tmp_path, 1)
    assert kept is not None and kept[0] == "kept text" and ocr.read_marked(tmp_path, 1) == "old ~~marked~~"


def test_char_boxes_read_as_whole_words():
    h = _HOCR.format(extra="").replace(
        ">Section</span>",
        "><span class='ocrx_cinfo' title='x_bboxes 0 0 5 20'>S</span>\n  <span class='ocrx_cinfo'>ection</span></span>",
    )
    assert [w.text for ls in strikeout.parse_hocr(h) for ln in ls for w in ln.words] == ["Section", "one"]
    # a page whose hOCR gives a letter a word is refused, not cached as letters
    short = _HOCR.format(extra="").replace(">Section<", ">S<").replace(">one<", ">o<")
    with pytest.raises(strikeout.HocrUnread):
        strikeout.mark_page(b"\xff" * 100, 10, 10, short, "Section one of the act was read in full", recover=False)
