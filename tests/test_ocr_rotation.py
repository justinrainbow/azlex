import json
import shutil
import signal
from pathlib import Path

import pytest

from azlex_tools.ocr import ocr

pytestmark = pytest.mark.slow  # Tesseract on page images

# confident words upright and turned, from pages of the session laws read all three ways
SIDEWAYS = [
    (0, {90: 5, 270: 65}),  # 1990 3rd s.s. p119: a tax table printed sideways, read as nothing
    (81, {90: 81, 270: 565}),  # 2024 p90: Ch. 18 scanned landscape
    (14, {90: 161, 270: 30}),  # 2021 vol. 3 p1172: a canvass table printed sideways
]
UPRIGHT = [
    (14, {90: 32, 270: 7}),  # 1990 3rd s.s. p110: an upright table of figures
    (103, {90: 71, 270: 1}),  # 1990 3rd s.s. p111: the same
    (142, {90: 29, 270: 227}),  # 2021 vol. 3 p1177: a canvass page with upright and sideways parts
    (138, {90: 164, 270: 47}),  # 2021 vol. 2 p652: an act page scanned tilted, not turned
    (0, {90: 0, 270: 0}),  # a blank page
]


@pytest.mark.parametrize("upright,turned", SIDEWAYS)
def test_a_page_reading_clearly_better_turned_is_turned(upright, turned):
    assert ocr.pick_rotation(upright, turned) == max(turned, key=turned.get)


@pytest.mark.parametrize("upright,turned", UPRIGHT)
def test_tables_tilted_and_mixed_pages_stay_upright(upright, turned):
    assert ocr.pick_rotation(upright, turned) == 0


def test_rotation_checked():
    page = "word " * 40
    assert ocr.rotation_checked(page, {"confidence": 91.0})
    assert ocr.rotation_checked("", {"confidence": None, "rotate": 0, "rotation_check": ocr.ROTATION_CHECK})
    assert not ocr.rotation_checked("", {"confidence": None, "rotate": 0})  # quarter turns only: try the angles too
    assert not ocr.rotation_checked("", {"confidence": None})
    assert not ocr.rotation_checked(page, {"confidence": 60.0})
    # 1990 3rd s.s. p123: a sideways tax table read as three confident words
    assert not ocr.rotation_checked("Ch. 3 2361", {"confidence": 93.4})
    # 1995 vol. 2 p1003: struck through but for 19 words, 543 of them read again by the strikeout pass
    assert ocr.rotation_checked("word " * 19, {"confidence": 93.8, "struck_words": 1, "recovered_words": 543})


PARAGRAPH = (
    "Section one of the act provides that the department of revenue shall prescribe the tables "
    "of income tax for each taxable year and shall publish them before the first day of January. "
) * 6


@pytest.fixture
def sideways_pdf(tmp_path):
    if not shutil.which("tesseract"):
        pytest.skip("tesseract not installed")
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_textbox(pymupdf.Rect(72, 72, 540, 720), PARAGRAPH, fontsize=12, rotate=90)
    pdf = tmp_path / "sideways.pdf"
    doc.save(pdf)
    previous = signal.getsignal(signal.SIGINT)
    ocr._init_worker(str(pdf), None)  # also ignores SIGINT, which later tests' children would inherit
    try:
        yield pdf
    finally:
        signal.signal(signal.SIGINT, previous)
        ocr._DOC = None


def _job(cache, strikeouts=False, year=None):
    return (1, 300, "eng", 3, str(cache), None, False, strikeouts, year)


def _read(job: tuple) -> tuple[str, dict]:
    """``ocr._ocr_one`` on a page it reads: the text and the meta."""
    _, text, meta = ocr._ocr_one(job)
    assert text is not None and meta is not None
    return text, meta


def test_a_sideways_page_is_read_turned_and_the_turn_recorded(sideways_pdf, tmp_path):
    cache = tmp_path / "cache"
    text, meta = _read(_job(cache))
    assert meta["rotate"] in (90, 270)
    assert "department of revenue" in text
    assert json.loads((cache / "p0001.json").read_text())["rotate"] == meta["rotate"]


def test_a_cached_sideways_page_not_yet_checked_is_read_again_turned(sideways_pdf, tmp_path):
    cache = tmp_path / "cache"
    ocr.write_cache(
        cache, 1, "", {"engine": "tesseract", "lang": "eng", "dpi": 300, "psm": 3, "model": "fast", "confidence": None}
    )
    text, meta = _read(_job(cache))
    assert meta["rotate"] in (90, 270)
    assert "department of revenue" in text


def test_a_turned_page_gets_its_strikeout_and_underline_passes(sideways_pdf, tmp_path):
    # 1990 3rd s.s. pp110-124: a sideways tax table struck through row by row, deleted wording to mark
    from azlex_tools.ocr import strikeout

    cache = tmp_path / "cache"
    text, meta = _read(_job(cache, strikeouts=True, year=1990))
    assert meta["rotate"] in (90, 270) and "department of revenue" in text
    assert meta["strikeouts"] == strikeout.VERSION and "struck_words" in meta and "added_words" in meta
    assert (cache / "p0001.hocr.gz").exists()
    assert ocr.up_to_date(meta, "fast", True, 1990)


def test_words_on_vertical_lines_do_not_count():
    head = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    rows = [
        "4\t1\t1\t1\t1\t0\t0\t0\t900\t40\t-1\t",
        "5\t1\t1\t1\t1\t1\t0\t0\t200\t40\t91\tSection",
        "5\t1\t1\t1\t1\t2\t220\t0\t60\t40\t88\tone",
        # 1993 7th s.s. p78 turned: an upright struck list read down its columns
        "4\t1\t2\t1\t1\t0\t2533\t195\t47\t235\t-1\t",
        "5\t1\t2\t1\t1\t1\t2533\t195\t47\t100\t95\tBNA",
        "5\t1\t2\t1\t1\t2\t2533\t310\t47\t120\t93\t9911",
    ]
    assert ocr.good_words("\n".join([head, *rows]) + "\n") == 2


@pytest.fixture
def tilted_pdf(tmp_path):
    """2021 vol. 2 p651 (Ch. 320, § 6) at 100 dpi: scanned a few degrees off, read as almost nothing."""
    if not shutil.which("tesseract"):
        pytest.skip("tesseract not installed")
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    rect = pymupdf.Rect(0, 0, 462.6, 701.64)
    doc.new_page(width=rect.width, height=rect.height).insert_image(
        rect, filename=str(Path(__file__).parent / "fixtures" / "rotation" / "tilted_scan.png")
    )
    pdf = tmp_path / "tilted.pdf"
    doc.save(pdf)
    previous = signal.getsignal(signal.SIGINT)
    ocr._init_worker(str(pdf), None)
    try:
        yield pdf
    finally:
        signal.signal(signal.SIGINT, previous)
        ocr._DOC = None


def test_a_tilted_page_is_read_straightened(tilted_pdf, tmp_path):
    cache = tmp_path / "cache"
    text, meta = _read(_job(cache))
    assert meta["rotate"] in ocr.SKEW_ANGLES and meta["rotation_check"] == ocr.ROTATION_CHECK
    assert len(text.split()) > 400 and "doctor of medicine" in " ".join(text.split())


def test_a_resplit_leaves_a_cached_page_unchecked_unless_asked(sideways_pdf, tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    ocr.write_cache(
        cache, 1, "", {"engine": "tesseract", "lang": "eng", "dpi": 300, "psm": 3, "model": "fast", "confidence": None}
    )
    monkeypatch.setattr(ocr, "run_tesseract", lambda *a, **k: pytest.fail("a re-split read the page"))
    text, meta = _read((*_job(cache), False))
    assert text == "" and "rotate" not in meta
