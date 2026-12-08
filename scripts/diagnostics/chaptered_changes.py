"""The ARS sections that chaptered acts change, for sessions the Session Laws volumes do not reach yet.

Reads the items of the ``laws_wayback``/``laws_live`` spiders (each act's text from azleg.gov's legtext page or its
PDF), splits each act into its heading and its sections ("Section 1.", "Sec. 2."), runs the act parser
(``azlex_tools.session_laws.acts.parse_act``) and prints one line per change: session, chapter, act section, action, ARS section,
new number. The bill-form PDFs carry their line numbers and page marks as lines of their own; those are dropped.

The struck wording of an amended section is still in this text (``<strike>`` in the HTML, a drawn line in the PDF),
so the acts are read here only for which sections they change, not for their text.

    uv run python scripts/diagnostics/chaptered_changes.py data/research/laws/57leg.jsonl [more.jsonl ...] > changes.tsv
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from azlex_tools.session_laws import acts  # noqa: E402

_NOISE = re.compile(
    r"^\s*(?:\d{1,2}|-\s*[ivx\d]+\s*-|[HS]\.\s?[BCJMR]\.?\s?[RM]?\.?\s?\d{1,4}|START_STATUTE|END_STATUTE)\s*$", re.I
)
_HEAD = re.compile(r"^\s*(?:Section|Sec\.)\s+(\d{1,3}[A-Z]?)\.\s", re.M)


def clean(text: str) -> str:
    lines = [l for l in text.splitlines() if not _NOISE.match(l)]
    return re.sub(r"[ \t]+", " ", "\n".join(lines))


def units_of(text: str) -> tuple[str, list[acts.Unit]]:
    """The act's heading (all before its first section) and its sections."""
    body = clean(text)
    heads = list(_HEAD.finditer(body))
    if not heads:
        return body, []
    units = [
        acts.Unit(number=m.group(1), text=body[m.start() : heads[i + 1].start() if i + 1 < len(heads) else len(body)].strip())
        for i, m in enumerate(heads)
    ]
    return body[: heads[0].start()], units


def changes(item: dict) -> list[acts.Change]:
    heading, units = units_of(item["text"])
    return acts.parse_act(heading, units).changes


def main(argv: list[str]) -> int:
    print("session\tchapter\tact_section\taction\tsection\tnew_number\tconfidence")
    for path in argv:
        for line in open(path, encoding="utf-8"):
            item = json.loads(line)
            if item.get("kind") != "law":
                continue
            for c in changes(item):
                if c.action == "mention" or not c.section:
                    continue
                print(
                    f"{item['session']}\t{item['chapter']}\t{c.act_section}\t{c.action}\t{c.section}\t{c.new_number or ''}\t{c.confidence}"
                )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
