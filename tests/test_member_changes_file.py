"""data/member_changes/richards.tsv: mid-legislature member changes read from Richards' session volumes.

The volumes are in copyright, so the file keeps facts and page numbers only; these tests hold that line."""

import csv
import datetime as dt
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHANGES = ROOT / "data" / "member_changes" / "richards.tsv"
SESSIONS = ROOT / "data" / "sessions.yaml"

COLUMNS = [
    "session_slug",
    "chamber",
    "county",
    "left",
    "how",
    "left_date",
    "successor",
    "seated_date",
    "node_id",
    "pages",
    "certainty",
]
HOW = {"resigned", "died", "expelled", "contest", "other"}
LEGISLATURE_ONLY = re.compile(r"^\d+(st|nd|rd|th)-legislature$")
MAX_FIELD = 120


def _lines() -> list[str]:
    return [line for line in CHANGES.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]


def _rows() -> list[dict[str, str]]:
    return list(csv.DictReader(_lines(), delimiter="\t"))


def _slugs() -> set[str]:
    data = yaml.safe_load(SESSIONS.read_text(encoding="utf-8"))
    return {str(s["slug"]) for s in data["sessions"]}


def test_file_parses_with_expected_header() -> None:
    lines = _lines()
    assert lines[0].split("\t") == COLUMNS
    assert "quote" not in lines[0].split("\t")
    assert len(_rows()) > 0


def test_every_row_has_eleven_fields() -> None:
    for n, line in enumerate(_lines()[1:], start=2):
        assert len(line.split("\t")) == len(COLUMNS), f"line {n}: {line!r}"


def test_dates_are_iso_or_blank() -> None:
    for row in _rows():
        for key in ("left_date", "seated_date"):
            value = row[key]
            if value:
                assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", value), (key, value)
                dt.date.fromisoformat(value)


def test_how_is_one_of_five() -> None:
    for row in _rows():
        assert row["how"] in HOW, row


def test_session_slug_is_known() -> None:
    slugs = _slugs()
    for row in _rows():
        slug = row["session_slug"]
        assert slug in slugs or LEGISLATURE_ONLY.match(slug), slug


def test_no_long_text() -> None:
    for line in _lines():
        for field in line.split("\t"):
            assert len(field) <= MAX_FIELD, field
