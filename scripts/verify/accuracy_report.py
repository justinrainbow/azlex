"""Write the accuracy page, docs/data-release/ACCURACY.md, from the sampled audits (ADR 0016).

    uv run python scripts/verify/accuracy_report.py              # write the page
    uv run python scripts/verify/accuracy_report.py --stdout     # print it instead

An audit's facts are the register's rows whose sample starts "audit-" (``data/verify/facts.tsv``: the index agreed),
its known errors (``data/verify/known_errors.tsv``, fixed or not: the index was wrong when audited) and its unsettled
rows (``data/verify/audit_unsettled.tsv``). A fact id in the known errors counts as an error even after the fix
joined it to the register. Each stratum (the row's ``stratum``, else its table and the era of its key's year) gets n
(agreeing + wrong), the errors, the rate and its Wilson 95% interval; ambiguous and unverifiable facts are counted
beside it, not in n. Missing facts (index-missing) are counted as completeness, apart from n. Each audit's design
(random, targeted, fixed-number), sources and caveats come from ``data/verify/audit_samples.tsv``; only random audits
give rates for the index and are held to the 5% bar.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import register  # noqa: E402

OUT = register.ROOT / "docs" / "data-release" / "ACCURACY.md"
BAR = 0.05  # an upper bound over this asks for a caveat (docs/release-checklist.md)
# the eras the project's sources divide at: statehood to the 1966 redistricting; the 30/60 Legislature before the full
# join; the join horizon of 1997 on (ADR 0003)
ERAS = ((1912, 1966, "1912-1966"), (1967, 1996, "1967-1996"), (1997, 9999, "1997-"))
# strata pooled under another: the seed1208 audit's officer facts are roles (a presiding officer's office), and the
# role audit drew the eras' roles since; the officers strata are not drawn again
STRATUM_INTO = {
    "members, 1912-1966, officers": "members, 1912-1966, role",
    "members, 1997-, officers": "members, 1997-, role",
}
_OFFICERS = (
    "Pooled with the seed1208 audit's one officer fact of this era (a presiding officer's office is a role); the "
    "officers strata are retired into the role strata and not drawn again."
)
# a note printed under the pooled table for a stratum, and whether the stratum is held to the 5% bar (a census, every
# row of its table checked, has no sampling bound)
STRATUM_NOTES: dict[str, tuple[str, bool]] = {
    "members, 1912-1966, role": (_OFFICERS, True),
    "members, 1997-, role": (_OFFICERS, True),
    "members, 1997-, person service history": (
        "Drawn on until the pooled upper bound came under 5% (110 facts in audit-2026-12-seed1207-service, after one "
        "error in seed1208): a sample extended until it passes is not one of fixed size, so read its bound as weaker "
        "than the same figure from one fixed-size draw.",
        True,
    ),
    "member_changes, 1967-1996": (
        "A census: every row of the table in this era was checked (36 rows, 59 facts, none wrong), so its counts are "
        "the table's own and no sampling bound applies; it is not held to the bar.",
        False,
    ),
}


def era(key: str) -> str:
    try:
        k = json.loads(key)
    except json.JSONDecodeError:
        return "era unknown"
    year = k.get("year") if isinstance(k, dict) else None
    if year is None and isinstance(k, dict):
        for v in k.values():  # a session slug's year is not in the slug; an election's is ("2022 General")
            if isinstance(v, str) and v[:4].isdigit():
                year = int(v[:4])
                break
    try:
        y = int(year) if year is not None else None
    except (TypeError, ValueError):
        y = None
    return next((name for lo, hi, name in ERAS if y is not None and lo <= y <= hi), "era unknown")


def stratum(r: dict[str, str]) -> str:
    return r.get("stratum") or f"{r['table']}, {era(r['key'])}"


def tally(facts: list[dict], known: list[dict], unsettled: list[dict]) -> dict[str, dict[str, dict[str, int]]]:
    """{sample: {stratum: {agrees, wrong, ambiguous, unverifiable, missing}}}."""
    not_agreeing = {r["id"] for r in known if r["sample"].startswith("audit-")}
    # a fact the index lacked when audited and holds since (marked fixed) is in the register too: counted missing only
    not_agreeing |= {r["id"] for r in unsettled if r["sample"].startswith("audit-") and r.get("verdict") == "index-missing"}
    out: dict[str, dict[str, dict[str, int]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for r in facts:
        if r["sample"].startswith("audit-") and r["id"] not in not_agreeing:
            out[r["sample"]][stratum(r)]["agrees"] += 1
    for r in known:
        if r["sample"].startswith("audit-"):
            out[r["sample"]][stratum(r)]["wrong"] += 1
    for r in unsettled:
        if r["sample"].startswith("audit-"):
            v = r.get("verdict") or "unverifiable"
            out[r["sample"]][stratum(r)]["missing" if v == "index-missing" else v] += 1
    return out


def designs(path: Path = register.AUDIT_SAMPLES) -> dict[str, dict[str, str]]:
    """Each audit's design row (``data/verify/audit_samples.tsv``): design, title, checked_against, caveats."""
    if not path.exists():
        return {}
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    rows = csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE)
    return {r["sample"]: {k: (v or "").strip() for k, v in r.items() if k} for r in rows}


METHOD = """## Method

- **Sample.** A random audit draws facts from the release's index with a fixed seed, never from the index's own lists
  of what it holds, so it can be drawn again. It is named by its date and seed (`audit-2026-12-seed1208`). Strata (a
  table and an era) are drawn apart where one would swamp another. A targeted audit (well-known facts chosen by hand)
  or a fixed-number one (bills chosen by number) is not random: its counts describe the facts checked, not the index.
- **Evidence.** Each fact is checked against a primary or reputable source, and the source's URL and page are
  recorded: the session-law volume, the journal, the Secretary of State's canvass, azleg.gov. A model's memory
  never verifies anything. apps.azleg.gov, seen in a browser, may confirm a fact, but nothing is imported from it.
- **Verdicts.** *agrees*: the source shows the index's value. *index-wrong*: the source shows another value.
  *ambiguous*: the source can be read both ways. *unverifiable*: the source does not say. *index-missing*: the
  source has a row, or a value, that the index lacks. n counts agrees plus index-wrong. Ambiguous and unverifiable
  facts are listed beside n, not in it.
- **Completeness.** Missing facts are a gap in coverage, not a wrong value, so they are kept out of n and out of the
  error rate. Completeness is the facts the index holds over the facts looked for (held + missing), with its own
  Wilson interval.
- **Interval.** The error rate is errors / n, given with its Wilson score interval at 95% (z = 1.96). It holds
  only for the stratum sampled. With n small, the upper bound stays high even with no errors: 0 in 30 is 0% to 11.4%.
- **After the audit.** Agreeing facts join the verified-facts register (`data/verify/facts.tsv`), which every
  build is checked against. Wrong ones are recorded as known errors (`data/verify/known_errors.tsv`) until they are
  fixed, then join the register. They still count as errors here.
- **Facts and rows.** Where several facts are checked on one row (an election row, its votes and its winner mark),
  each counts as a fact, though they come from one row and one page. They are not independent, so the interval is
  somewhat narrower than the same number of rows drawn singly would give. The pooled table gives the rows behind each
  stratum: 75 facts from 25 rows are 25 rows checked, not 75 independent checks.
- **The bar.** Any stratum whose upper bound, over the facts of every random audit pooled, is over 5% is caveated in
  the tools' output, or named above as needing one. Targeted and fixed-number audits are not held to the bar: their counts are not rates.
  Nor is a census (every row of a table or era checked): its counts are the table's own, with no sampling bound."""


def render(facts: list[dict], known: list[dict], unsettled: list[dict], meta: dict[str, dict[str, str]] | None = None) -> str:
    t = tally(facts, known, unsettled)
    meta = meta or {}
    lines = [
        "# Accuracy of the index",
        "",
        "How often the index is wrong, measured by sampled audits against the sources (ADR 0016). Generated by",
        "`scripts/verify/accuracy_report.py` from `data/verify/`; do not edit by hand. The paths named here (the",
        "script, and the files under `data/verify/`) are in the code repository, not the data release.",
        "",
    ]
    if not t:
        lines += [
            "**No audit has been loaded yet.** The register's facts so far are the ones a human reviewer or the journals",
            "settled (`data/verify/facts.tsv`, sample `reviewed` or `targeted`). They guard against regressions but were",
            "not drawn at random, so they give no error rate. This page fills in once an audit's findings are loaded with",
            "`scripts/verify/import_audit.py`.",
            "",
        ]
        return "\n".join([*lines, METHOD, ""])

    def is_random(sample: str) -> bool:  # an audit with no design row is held to the bar, to be safe
        return meta.get(sample, {}).get("design", "random") == "random"

    def total(sample: str) -> dict[str, int]:
        tot: dict[str, int] = defaultdict(int)
        for c in t[sample].values():
            for k, v in c.items():
                tot[k] += v
        return tot

    lines += ["## In brief", ""]
    for sample in sorted(t, key=lambda s: (not is_random(s), s)):
        tot = total(sample)
        n, e = tot["agrees"] + tot["wrong"], tot["wrong"]
        design = meta.get(sample, {}).get("design", "design not recorded")
        if is_random(sample):
            lo, hi = register.wilson(e, n)
            line = f"- `{sample}` ({design}): {_n(e, 'error')} in {n} facts, {e / n if n else 0:.1%} (95%: {lo:.1%} to {hi:.1%})"
        else:
            line = f"- `{sample}` ({design}, not a rate): {_n(e, 'error')} in {n} facts checked"
        held = n + tot["ambiguous"] + tot["unverifiable"]
        if tot["missing"]:
            line += f"; {tot['missing']} missing of {held + tot['missing']} looked for"
        lines.append(line + ".")
    lines += ["", *settled_dates()]
    lines += [
        "Several facts are often checked on one row (a candidate's votes and winner mark), and they are not",
        "independent, so an interval over facts is narrower than one over rows. Each audit's caveats give the",
        "row-level figures where they differ.",
        "",
    ]

    for sample in sorted(t, key=lambda s: (not is_random(s), s)):
        m = meta.get(sample, {})
        rnd = is_random(sample)
        lines += [f"## {sample}", ""]
        if m:
            lines += [f"**{m.get('design', '?').capitalize()}{'' if rnd else ', not random'}.** {m.get('title', '')}", ""]
            if m.get("checked_against"):
                lines += [f"Checked against: {m['checked_against']}.", ""]
            cav = [c.strip() for c in m.get("caveats", "").split(" | ") if c.strip()]
            if cav:
                lines += ["Caveats:", "", *[f"- {c}" for c in cav], ""]
            if m.get("findings"):
                lines += [f"Findings: `{m['findings']}`.", ""]
        else:
            lines += ["*No design recorded in `data/verify/audit_samples.tsv`; read as random.*", ""]
        lines += ["| stratum | n | errors | rate | Wilson 95% | ambiguous | unverifiable | missing | completeness |",
                  "|---|---:|---:|---:|---|---:|---:|---:|---|"]  # fmt: skip
        for s in sorted(t[sample]):
            c = t[sample][s]
            n, e = c["agrees"] + c["wrong"], c["wrong"]
            held = n + c["ambiguous"] + c["unverifiable"]
            lines.append(_row(s, n, e, c["ambiguous"], c["unverifiable"], c["missing"], held))
        tot = total(sample)
        n, e = tot["agrees"] + tot["wrong"], tot["wrong"]
        held = n + tot["ambiguous"] + tot["unverifiable"]
        lines += [_row("**all**", n, e, tot["ambiguous"], tot["unverifiable"], tot["missing"], held, rate=rnd), ""]
        if not rnd:
            lines += ["Not a random sample: the rates above describe only the facts checked, and the total gives none.", ""]
    # the random audits draw from the same index without repeating a fact, so a stratum's facts are pooled across them
    pooled: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    drawn: dict[str, list[str]] = defaultdict(list)
    for sample in sorted(s for s in t if is_random(s)):
        for st, c in t[sample].items():
            st = STRATUM_INTO.get(st, st)
            for k, v in c.items():
                pooled[st][k] += v
            if sample not in drawn[st]:
                drawn[st].append(sample)
    # the rows behind a stratum's facts: several facts of one row (its votes and its winner) share a key
    not_agreeing = {r["id"] for r in known} | {r["id"] for r in unsettled if r.get("verdict") == "index-missing"}
    rows: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for r in [*facts, *known]:
        if r["sample"].startswith("audit-") and is_random(r["sample"]) and (r in known or r["id"] not in not_agreeing):
            rows[STRATUM_INTO.get(stratum(r), stratum(r))].add((r["table"], r["key"]))
    over = []
    if any(len(v) > 1 for v in drawn.values()):
        lines += ["## Random audits pooled by stratum", "",
                  "Each random audit draws facts the earlier ones did not, so their facts are counted together by stratum.", "",
                  "| stratum | n | errors | rate | Wilson 95% | ambiguous | unverifiable | missing | completeness | audits | rows |",
                  "|---|---:|---:|---:|---|---:|---:|---:|---|---:|---:|"]  # fmt: skip
        for st in sorted(pooled):
            c = pooled[st]
            n = c["agrees"] + c["wrong"]
            lines.append(
                _row(st, n, c["wrong"], c["ambiguous"], c["unverifiable"], c["missing"], n + c["ambiguous"] + c["unverifiable"])
                + f" {len(drawn[st])} | {len(rows[st])} |"
            )
        lines.append("")
        noted = [st for st in sorted(pooled) if st in STRATUM_NOTES]
        if noted:
            lines += ["Notes on strata:", "", *[f"- {st}: {STRATUM_NOTES[st][0]}" for st in noted], ""]
    census = []
    for st in sorted(pooled):
        c = pooled[st]
        n, e = c["agrees"] + c["wrong"], c["wrong"]
        if n and register.wilson(e, n)[1] > BAR:
            if st in STRATUM_NOTES and not STRATUM_NOTES[st][1]:
                census.append(st)
            else:
                over.append((st, n, e, drawn[st], len(rows[st])))
    lines += ["## Strata over the 5% bar", "", "Random audits only, pooled by stratum."]
    lines += [f"- {st} ({e} of {n} facts from {r} rows, {', '.join(ss)}; upper bound {register.wilson(e, n)[1]:.1%}): needs a caveat in the tools' output"
              for st, n, e, ss, r in over] or ["None."]  # fmt: skip
    if census:
        lines += ["", "Not held to the bar (a census, not a sample): " + "; ".join(census) + "."]
    lines.append("")
    return "\n".join([*lines, METHOD, ""])


def _n(k: int, word: str) -> str:
    return f"{k} {word}" + ("" if k == 1 else "s")


def _row(s: str, n: int, e: int, amb: int, unv: int, missing: int = 0, held: int = 0, rate: bool = True) -> str:
    lo, hi = register.wilson(e, n)
    r = f"{e / n:.1%}" if n and rate else "-"
    ci = f"{lo:.1%} to {hi:.1%}" if n and rate else "-"
    comp = "-"
    if missing:
        clo, chi = register.wilson(held, held + missing)
        comp = f"{held} of {held + missing}" + (f" ({clo:.0%} to {chi:.0%})" if rate else "")
    return f"| {s} | {n} | {e} | {r} | {ci} | {amb} | {unv} | {missing} | {comp} |"


SETTLEMENTS = register.ROOT / "data" / "review" / "date_settlements.tsv"


def settled_dates(path: Path = SETTLEMENTS) -> list[str]:
    """The paragraph on effective dates settled from the acts' words (ADR 0017): not measured by any audit here."""
    if not path.exists():
        return []
    rows = [r for r in csv.reader((x for x in path.read_text().splitlines() if x and not x.startswith("#")), delimiter="\t")]
    kinds = defaultdict(int)
    for r in rows[1:]:
        kinds["dated" if r[6].startswith("date ") else r[6]] += 1
    names = {"never in force": "never in force", "dated": "dated", "uncertain": "marked uncertain", "note": "noted"}
    split = ", ".join(f"{kinds[k]} {v}" for k, v in names.items() if kinds[k])
    return [
        f"Effective dates settled from the acts' words are not measured here: {len(rows) - 1} rows of",
        f"`data/review/date_settlements.tsv` ({split}) set or mark the dates of the changes",
        "they name (ADR 0017; the build's manifest counts the change rows, `validation.date_settlements`). Each is a",
        "machine reading with the act's words quoted, not checked by a person and not part of any audit above; the",
        "change's `basis` says so.",
        "",
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--facts", type=Path, default=register.FACTS)
    ap.add_argument("--known", type=Path, default=register.KNOWN_ERRORS)
    ap.add_argument("--unsettled", type=Path, default=register.UNSETTLED)
    ap.add_argument("--samples", type=Path, default=register.AUDIT_SAMPLES)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--stdout", action="store_true")
    a = ap.parse_args(argv)
    text = render(
        register.read(a.facts),
        register.read(a.known, register.KNOWN_ERROR_COLUMNS),
        register.read(a.unsettled, register.UNSETTLED_COLUMNS),
        designs(a.samples),
    )
    if a.stdout:
        print(text)
    else:
        a.out.write_text(text, encoding="utf-8")
        print(f"{a.out}: written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
