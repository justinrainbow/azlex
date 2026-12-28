"""The seed-1211 audit's replacement rule (scripts/verify/audit_replace.py) and its use on the audit pages: a withdrawn
human item gives way to the next undrawn item of its stratum, in a seeded order continuing the human draw's stream."""

import importlib.util
import json
import os
import random
import sys
from collections import defaultdict
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _load(name: str):
    (path,) = SCRIPTS.glob(f"*/{name}.py")
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rp = _load("audit_replace")


def _mark_human(rows_a: list[dict], rows_b: list[dict]) -> None:
    """draw_histories_audit.mark_human, as frozen with the draw."""
    rng = random.Random("1211-H")
    for rows, k in ((rows_a, 5), (rows_b, 2)):
        by: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            r["human"] = ""
            by[r["stratum"]].append(r)
        for stratum in sorted(by):
            for r in rng.sample(by[stratum], min(k, len(by[stratum]))):
                r["human"] = "yes"


def _draw(sizes_a=(60, 60, 60), sizes_b=(40, 40)) -> tuple[list[dict], list[dict]]:
    """A draw shaped like the real one, its ids shuffled so that an id does not tell its stratum."""
    rows_a = [{"stratum": f"cell {c}"} for c, n in enumerate(sizes_a) for _ in range(n)]
    ids = random.Random("ids").sample(range(1, len(rows_a) + 1), len(rows_a))
    for r, i in zip(rows_a, ids):
        r["item"] = f"A{i:03d}"
    rows_b = [{"stratum": f"decade {c}"} for c, n in enumerate(sizes_b) for _ in range(n)]
    for i, r in enumerate(rows_b, 1):
        r["item"] = f"B{i:03d}"
    _mark_human(rows_a, rows_b)
    return rows_a, rows_b


def _human(rows: list[dict]) -> list[str]:
    return [r["item"] for r in rows if r["human"] == "yes"]


def test_the_replay_gives_the_recorded_human_marks():
    a, b = _draw()
    drawn = {i for d, _ in rp.replay(a, b).values() for i in d}
    assert drawn == set(_human(a) + _human(b))
    rp.check(a, b)


def test_a_draw_whose_marks_the_replay_does_not_give_is_refused():
    a, b = _draw()
    (one,) = [r for r in b if r["human"] != "yes"][:1]
    one["human"] = "yes"
    with pytest.raises(ValueError):
        rp.replacements(a, b, [_human(b)[0]])


def test_a_replacement_is_the_first_of_its_strata_order_and_never_a_human_item():
    a, b = _draw()
    strata = rp.replay(a, b)
    for item in _human(a)[:3] + _human(b)[:2]:
        (stratum,) = [s for s, (d, _) in strata.items() if item in d]
        got = rp.replacements(a, b, [item])[item]
        assert got == strata[stratum][1][0]
        assert got not in set(_human(a) + _human(b))
        assert {r["stratum"] for r in a + b if r["item"] == got} == {stratum}


def test_two_withdrawals_in_one_stratum_take_the_next_two():
    a, b = _draw()
    strata = rp.replay(a, b)
    (stratum,) = {r["stratum"] for r in b if r["item"] in _human(b)[:1]}
    first, second = strata[stratum][0]
    got = rp.replacements(a, b, [first, second])
    assert [got[first], got[second]] == strata[stratum][1][:2]


def test_the_order_rests_only_on_the_draw_not_on_the_strata_after_it():
    a, b = _draw()
    item = _human(a)[0]
    before = rp.replacements(a, b, [item])
    a2, b2 = _draw(sizes_b=(40, 40, 25))  # another decade drawn after part A changes nothing in part A
    assert _human(a2) == _human(a)
    assert rp.replacements(a2, b2, [item]) == before


def test_an_item_not_in_the_human_subsample_cannot_be_withdrawn():
    a, b = _draw()
    with pytest.raises(ValueError):
        rp.replacements(a, b, [next(r["item"] for r in a if r["human"] != "yes")])


def _draw_dir() -> Path | None:
    d = os.environ.get("AZLEX_AUDIT_DRAW")
    return Path(d) if d and (Path(d) / "draw_a.tsv").exists() else None


@pytest.mark.skipif(_draw_dir() is None, reason="the whole draw is kept beside the packet; set AZLEX_AUDIT_DRAW to it")
def test_the_pages_replacements_are_the_rules_on_the_real_draw():
    d = _draw_dir()
    assert d is not None
    ap = _load("audit_pages")
    got = rp.replacements(rp.read(d / "draw_a.tsv"), rp.read(d / "draw_b.tsv"), list(ap.REPLACED))
    assert got == ap.REPLACED


@pytest.fixture
def ap(tmp_path, monkeypatch):
    mod = _load("audit_pages")
    human = tmp_path / "packet" / "human"
    human.mkdir(parents=True)
    for item, minutes in (("A901", 4), ("B902", 3), ("A903", 9), ("A904", 40)):
        (human / f"{item}.json").write_text(json.dumps({"item": item, "kind": item[0], "title": item, "minutes": minutes}))
    monkeypatch.setattr(mod, "AUDIT", tmp_path)
    monkeypatch.setattr(mod, "OPTIONAL", frozenset())
    monkeypatch.setattr(mod, "REPLACED", {"B902": "A904"})
    return mod


def test_a_withdrawn_item_is_listed_nowhere_and_its_page_is_not_served(ap, tmp_path):
    out = tmp_path / "verdicts-human"
    out.mkdir()
    (out / "B902.md").write_text("---\nitem: B902\nstage: verdicts\n---\n")  # a saved trial page stays on disk
    page = ap.front_html()
    assert "/audit/B902" not in page
    assert ap.item("B902") is None
    assert [d["item"] for d in ap.items()] == ["A901", "A903", "A904"]


def test_the_replacement_counts_among_the_required(ap):
    page = ap.front_html()
    assert "/audit/A904" in page and "/audit/A901" in page
    assert "3 items to read" in page
    assert "optional</span>" not in page


def test_no_replacement_is_an_optional_item():
    ap = _load("audit_pages")
    assert not set(ap.REPLACED.values()) & ap.OPTIONAL
    assert not set(ap.REPLACED) & set(ap.REPLACED.values())
