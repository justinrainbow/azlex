"""OCR cache atomicity and Ctrl-C handling (tests/test_azmemory_ingest.py covers the rest)."""

import json
import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from azlex_tools.ocr import ocr

pytestmark = pytest.mark.slow  # Tesseract on page images

FAKE_TESSERACT = textwrap.dedent("""\
    #!/bin/sh
    # Mimics `tesseract <img> <base> -l eng --psm 3 txt tsv`, half a second per page.
    if [ "$1" = "--version" ]; then echo "tesseract 5.3.4"; exit 0; fi
    sleep 0.5
    printf 'fake text for %s\\n' "$1" > "$2.txt"
    printf 'level\\tconf\\ttext\\n5\\t90\\tfake\\n' > "$2.tsv"
""")


def make_pdf(path: Path, n_pages: int) -> None:
    import pymupdf

    doc = pymupdf.open()
    for i in range(n_pages):
        doc.new_page().insert_text((72, 72), f"page {i + 1}", fontsize=11)
    doc.save(path)


def test_write_cache_is_atomic_and_tolerates_corrupt_json(tmp_path):
    ocr.write_cache(tmp_path, 7, "hello", {"engine": "t", "confidence": 1.0})
    assert sorted(p.name for p in tmp_path.iterdir()) == ["p0007.json", "p0007.txt"]  # no .tmp left behind
    assert ocr.read_cached(tmp_path, 7) == ("hello", {"engine": "t", "confidence": 1.0})
    assert ocr.cached(tmp_path, 7)

    (tmp_path / "p0007.json").write_text('{"engine": "t", "conf')  # truncated by an interrupt
    assert ocr.read_cached(tmp_path, 7) is None
    assert not ocr.cached(tmp_path, 7)

    (tmp_path / "p0007.json").unlink()
    assert not ocr.cached(tmp_path, 7)  # .txt alone is not a hit


def test_worker_init_ignores_sigint(tmp_path):
    pdf = tmp_path / "x.pdf"
    make_pdf(pdf, 1)
    previous = signal.getsignal(signal.SIGINT)
    try:
        ocr._init_worker(str(pdf), None)
        assert signal.getsignal(signal.SIGINT) is signal.SIG_IGN
        assert ocr._DOC.page_count == 1
    finally:
        signal.signal(signal.SIGINT, previous)
        ocr._DOC = None


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups")
def test_ctrl_c_finishes_pages_in_flight_and_exits_cleanly(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "tesseract"
    fake.write_text(FAKE_TESSERACT)
    fake.chmod(0o755)

    pdf_dir = tmp_path / "pdf"
    pdf_dir.mkdir()
    make_pdf(pdf_dir / "999.pdf", 40)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {"items": [{"node_id": "999", "title": "Session laws, State of Arizona, 1912, First Legislature, Regular Session"}]}
        )
    )
    cache = tmp_path / "cache"
    out = tmp_path / "ars"

    env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", OMP_THREAD_LIMIT="1")
    cmd = [
        sys.executable,
        "-m",
        "azlex_tools.ocr.azmemory_ingest",
        str(pdf_dir),
        "--manifest",
        str(manifest),
        "--out",
        str(out),
        "--ocr",
        "all",
        "--ocr-cache",
        str(cache),
        "--workers",
        "2",
        "--dpi",
        "40",
    ]
    proc = subprocess.Popen(
        cmd,
        env=env,
        cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        # Wait until both workers are clearly past their initializer and OCRing.
        deadline = time.monotonic() + 60
        while len(list(cache.glob("999/p*.json"))) < 3:
            assert proc.poll() is None, proc.communicate()[1]
            assert time.monotonic() < deadline, "workers never produced cached pages"
            time.sleep(0.1)
        before = len(list(cache.glob("999/p*.txt")))
        # A terminal Ctrl-C hits the whole foreground process group, workers and tesseract included.
        os.killpg(os.getpgid(proc.pid), signal.SIGINT)
        t0 = time.monotonic()
        stdout, stderr = proc.communicate(timeout=30)
        elapsed = time.monotonic() - t0
    finally:
        if proc.poll() is None:
            proc.kill()

    assert proc.returncode == 130, stderr
    assert "interrupted" in stderr and "letting workers finish" in stderr
    assert "Traceback" not in stderr and "BrokenPipe" not in stderr, stderr
    assert "leaked semaphore" not in stderr, stderr
    assert elapsed < 10, f"shutdown took {elapsed:.1f}s"

    txts = sorted(cache.glob("999/p*.txt"))
    after = len(txts)
    assert before <= after < 40, (before, after)  # in-flight pages landed, queued ones were dropped
    assert all(p.with_suffix(".json").exists() for p in txts)
    assert not list(cache.glob("999/*.tmp"))
    for p in txts:  # every cached page is complete and readable
        assert ocr.read_cached(cache / "999", int(p.stem[1:])) is not None
    assert not (out / "1912").exists()  # the interrupted volume was not rendered
