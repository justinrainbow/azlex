"""The promise the floor votes caveat makes about the journals before 1997: each journal kept (one chamber's roll calls
of one session) has fewer than 15 percent of its roll calls failing their checks (the user's bar, 2026-11-22).
Checked against the local ars/ tree, which the release is built from; skipped in a checkout without it."""

from pathlib import Path

import pytest

from azlex_tools.journals import journal_votes as jv

ARS = Path(__file__).resolve().parent.parent / "ars"
FILES = sorted(f for f in ARS.glob("*/*/floor-votes.md") if f.parent.parent.name.isdigit() and int(f.parent.parent.name) <= 1996)


@pytest.mark.slow
@pytest.mark.skipif(not FILES, reason="no ars/ tree with pre-1997 floor votes")
def test_every_kept_pre_1997_journal_is_under_the_15_percent_bar():
    over = []
    for f in FILES:
        _, votes = jv.load_session(f)
        for chamber in ("house", "senate"):
            these = [v for v in votes if v.get("chamber") == chamber]
            flagged = sum(1 for v in these if v.get("checks"))
            if these and 100 * flagged >= 15 * len(these):
                over.append(f"{f.parent.name} {chamber}: {flagged} of {len(these)}")
    assert not over, over
