"""School districts by legislative district, FY 1987-88 to 1999-2000, from the Arizona House's research volumes
"School Districts and Legislative Districts" (Arizona Memory Project nodes 331085, 331086, 331087, 331089, 331088;
public domain, "NO COPYRIGHT - UNITED STATES").

Each volume prints two tables: "Legislative Districts within School Districts" (one row per school district, the
legislative districts listed on it: table A) and "School Districts within Legislative Districts" (grouped by
legislative district, then county: table B). The file keeps table B, one row per (school district, legislative
district); table A is the check on it (and the tie-break where a district number or a CO-TY-DT code is misread).

Input: the Tesseract reading data/research/council_ocr/<node>/pNNNN.txt (psm 4, 300 dpi). Pages whose table lost
every code to the black binding marks at the left edge (1987-88, PDF pages 33, 34, 37, 38, 39) are read again from
the PDF with the left edge cropped (pdftoppm + tesseract; kept in data/research/council_ocr_fix/).

Run:  uv run python -I scripts/districts/school_districts.py [--no-write]
Writes data/districts/school_districts.tsv and prints the checks.
"""

from __future__ import annotations

import argparse
import difflib
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from azlex_tools import downloads

ROOT = Path(__file__).resolve().parents[2]
OCR = ROOT / "data/research/council_ocr"
OCR_FIX = ROOT / "data/research/council_ocr_fix"
# the copies made for OCR, else the user's downloads on the USB drive (same <node>.pdf names)
PDFS = next(
    (d for d in (ROOT / "data/research/council_pdf", downloads.files()) if d is not None and d.is_dir()),
    ROOT / "data/research/council_pdf",
)
OUT = ROOT / "data/districts/school_districts.tsv"
DB = ROOT / "dist/azlex.sqlite"

# fiscal year -> (node, table A pages, table B pages) as 1-based PDF pages
VOLUMES: dict[str, tuple[str, range, range]] = {
    "1987-88": ("331085", range(15, 23), range(25, 41)),
    "1992-93": ("331086", range(8, 16), range(18, 32)),
    "1994-95": ("331087", range(8, 16), range(18, 32)),
    "1995-96": ("331089", range(8, 16), range(18, 32)),
    "1999-2000": ("331088", range(10, 19), range(20, 36)),
}

# alphabetical, as the tables list them
COUNTIES = ["APACHE", "COCHISE", "COCONINO", "GILA", "GRAHAM", "GREENLEE", "LA PAZ", "MARICOPA", "MOHAVE", "NAVAJO",
            "PIMA", "PINAL", "SANTA CRUZ", "YAVAPAI", "YUMA"]  # fmt: skip
CODE_COUNTY = {"01": "APACHE", "02": "COCHISE", "03": "COCONINO", "04": "GILA", "05": "GRAHAM", "06": "GREENLEE",
                "07": "MARICOPA", "08": "MOHAVE", "09": "NAVAJO", "10": "PIMA", "11": "PINAL", "12": "SANTA CRUZ",
                "13": "YAVAPAI", "14": "YUMA", "15": "LA PAZ"}  # fmt: skip
# codes the OCR misread that the page image shows plainly (checked by eye): (year, code read) -> code printed
OCR_CODE_FIXES = {("1987-88", "13-02-23"): "13-02-28", ("1994-95", "12-02-02"): "12-02-01"}
TYPES = {"01", "02", "03", "04", "05", "08", "10"}

CTD_RE = re.compile(
    r"([0-9OolIL|]{2})\s?[-–—=~]+\s?([0-9OolIL|]{2})\s?[-–—=~]+\s?([0-9OolIbS|]{2})(?:\s*[^\w\s]{0,2}|\s+[A-Za-z]{1,2}[^\w\s]?)?\s*$"
)
NOISE_RE = re.compile(
    r"^\W*(leg\b|dist\b|district\b|d[ij]\b|tab\b|page\s+\d|co-ty|continued|az house|school districts|legislative|[-—\s0-9]*$)",
    re.I,
)


def fix_digits(s: str) -> str:
    return s.translate(str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "L": "1", "|": "1", "b": "6", "S": "5"}))


def page_text(node: str, page: int, table: bool) -> str:
    f = OCR / node / f"p{page:04d}.txt"
    text = f.read_text() if f.exists() else ""
    if table and len(re.findall(r"\d{2}-\d{2}-\d{2}", text)) < 3 and node == "331085":
        g = OCR_FIX / node / f"p{page:04d}.txt"
        if not g.exists():
            g.parent.mkdir(parents=True, exist_ok=True)
            img = g.with_suffix("")
            subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-r", "300", "-gray", "-x", "250", "-y", "0",
                            "-W", "2300", "-H", "3296", "-png", "-singlefile", str(PDFS / f"{node}.pdf"), str(img)], check=True)  # fmt: skip
            subprocess.run(["tesseract", str(img) + ".png", str(img), "--psm", "4"], check=True, capture_output=True)
            Path(str(img) + ".png").unlink()
        text = g.read_text()
    return text


def clean_name(s: str) -> str:
    s = re.sub(r"[|§]", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" .,:;-_'‘’`")
    s = re.sub(r"^(?:[A-Za-z|]\s+)+(?=[A-Z][a-z])", "", s)  # a binding mark read as a letter
    s = re.sub(r"\bJ\.\s?0\.", "J.O.", s).replace("-0ak", "-Oak").replace("/0ak", "/Oak")
    s = re.sub(r"\s*/\s*", "/", s).replace("high School", "High School")
    return s


def norm_name(s: str) -> str:
    return re.sub(r"\buhs\b", "union high school", s.lower())


def parse_ctd(tail: str) -> tuple[str | None, str]:
    """(ctd, rest of the line before it); ctd is None when no valid code is read."""
    m = CTD_RE.search(tail)
    if not m:  # a code too garbled to read: drop what looks like its remains, the name is looked up in table A
        return None, re.sub(r"(\s+\S*[0-9=]\S*)+\s*[\]\)|iJ§fIAx.]?\s*$", "", tail)
    co, ty, dt = (fix_digits(g) for g in m.groups())
    code = f"{co}-{ty}-{dt}"
    if co in CODE_COUNTY and ty in TYPES and dt.isdigit():
        return code, tail[: m.start()]
    return None, tail[: m.start()]


def county_at(tok: str) -> str | None:
    t = tok.strip(".,|")
    if len(t) < 3 or not t.isupper():
        return None
    best = difflib.get_close_matches(t.upper(), COUNTIES, n=1, cutoff=0.8)
    return best[0] if best else None


@dataclass
class RowB:
    ctd: str | None
    name: str
    county: str | None  # printed county of its group
    leg_raw: int | None  # printed number, at a group's first row
    group: int
    page: int


def parse_table_b(node: str, pages: range) -> list[RowB]:
    rows: list[RowB] = []
    group = -1
    cur_county: str | None = None
    for page in pages:
        for line in page_text(node, page, True).splitlines():
            line = line.strip()
            if (
                not line
                or NOISE_RE.match(line)
                or re.search(r"TY-D|CO-TY|con.t\b|\bFY\b|\d{2}\.\d{3}", line)
                or set(line) <= set(">}]|-—_ .:i")
            ):
                continue
            toks = line.split()
            county, leg_raw, rest = None, None, line
            for k in range(min(3, len(toks))):
                if k + 1 < len(toks) and toks[k] in ("SANTA", "LA"):
                    c2 = difflib.get_close_matches(f"{toks[k]} {toks[k + 1]}".upper(), COUNTIES, n=1, cutoff=0.8)
                    if c2:
                        county, rest = c2[0], " ".join(toks[k + 2 :])
                        break
                c = county_at(toks[k])
                if c and k + 1 < len(toks):
                    county, rest = c, " ".join(toks[k + 1 :])
                    break
            if county:
                for t in toks[: len(toks) - len(rest.split())]:
                    v = fix_digits(re.sub(r"\W", "", t))
                    if v.isdigit() and 1 <= int(v) <= 30:
                        leg_raw = int(v)
                group += 1
                cur_county = county
            ctd, name_part = parse_ctd(rest)
            name = clean_name(name_part)
            if not name or not re.search(r"[a-z]{3}", name) or group < 0 or name.startswith(("(", "con")):
                continue
            rows.append(RowB(ctd, name, cur_county, leg_raw if county else None, group, page))
    return rows


@dataclass
class RowA:
    ctd: str
    name: str
    legs: set[int]
    page: int


def parse_table_a(node: str, pages: range) -> list[RowA]:
    rows: list[RowA] = []
    for page in pages:
        for line in page_text(node, page, True).splitlines():
            m = re.match(r"^\W{0,3}([0-9OolI]{2})\s?[-–—=~]\s?([0-9OolI]{2})\s?[-–—=~]\s?([0-9OolIb]{2})\s+(.*)$", line.strip())
            if not m:
                continue
            code = "-".join(fix_digits(g) for g in m.groups()[:3])
            if code[:2] not in CODE_COUNTY or code[3:5] not in TYPES:
                continue
            body = m.group(4)
            lm = re.search(r"((?:\d{1,2}\s*[,.:;]?\s*){1,4})\s*[|iJ§]*\s*$", body)
            legs: set[int] = set()
            name = body
            if lm:
                name = body[: lm.start()]
                legs = {int(x) for x in re.findall(r"\d{1,2}", lm.group(1)) if 1 <= int(x) <= 30}
            rows.append(RowA(code, clean_name(name), legs, page))
    return rows


def parse_table_a_layer(node: str, pages: range) -> list[RowA]:
    """Table A from the PDF's own text layer (pdftotext -layout): its legislative-district column survives where the OCR lost it."""
    rows: list[RowA] = []
    for page in pages:
        text = subprocess.run(["pdftotext", "-layout", "-f", str(page), "-l", str(page), str(PDFS / f"{node}.pdf"), "-"],
                              capture_output=True, text=True, check=True).stdout  # fmt: skip
        for line in text.splitlines():
            m = re.match(
                r"^\W{0,3}([0-9oOIlr]\s?[0-9oOIlr])\s?-\s?([0-9oOIil]\s?[0-9oOIil])\s?-\s?([0-9oOIilsr]\s?[0-9oOIilsr])\s+(.*)$",
                line,
            )
            if not m:
                continue
            code = "-".join(fix_digits(re.sub(r"[ir]", "1", re.sub(r"s", "5", g)).replace(" ", "")) for g in m.groups()[:3])
            if code[:2] not in CODE_COUNTY or code[3:5] not in TYPES or not code[6:].isdigit():
                continue
            lm = re.search(r"\s((?:[0-9]{1,2}\s*[,.]?\s*){1,4})\s*$", m.group(4))
            if lm:
                legs = {int(x) for x in re.findall(r"\d{1,2}", lm.group(1)) if 1 <= int(x) <= 30}
                rows.append(RowA(code, clean_name(m.group(4)[: lm.start()]), legs, page))
    return rows


def assign_legs(rows: list[RowB], a_legs: dict[str, set[int]]) -> tuple[dict[int, int], list[str]]:
    """Legislative district of each group, from the printed number where it fits the order, else from table A."""
    notes: list[str] = []
    members: dict[int, list[RowB]] = defaultdict(list)
    for r in rows:
        members[r.group].append(r)
    legs: dict[int, int] = {}
    prev = 1
    for g in sorted(members):
        rs = members[g]
        raw = rs[0].leg_raw
        cands = [prev, prev + 1] if g else [1]

        def score(leg: int) -> int:
            return sum(1 for r in rs if r.ctd and leg in a_legs.get(r.ctd, set()))

        if raw is not None and raw in cands:
            leg = raw
        else:
            leg = max(cands, key=lambda c: (score(c), -c))
            notes.append(f"group {g} ({rs[0].county}, page {rs[0].page}): printed {raw}, took {leg} from the order and table A")
        legs[g] = leg
        prev = leg
    return legs, notes


def vote_names(names: dict[tuple[str, str], list[str]]) -> dict[tuple[str, str], str]:
    """One name per (year, ctd): the most frequent reading; ties go to the one nearest the other years' readings."""
    by_ctd: dict[str, Counter[str]] = defaultdict(Counter)
    for (_, ctd), lst in names.items():
        by_ctd[ctd].update(lst)
    out = {}
    for (year, ctd), lst in names.items():
        cnt = Counter(lst)
        top = max(cnt.values())
        tied = [n for n, c in cnt.items() if c == top]
        if len(tied) > 1:
            other = by_ctd[ctd]
            tied.sort(key=lambda n: (-sum(c * difflib.SequenceMatcher(None, n, o).ratio() for o, c in other.items()), n))
        out[(year, ctd)] = tied[0]
    return out


def build() -> tuple[list[dict[str, str]], dict[str, list[str]]]:
    report: dict[str, list[str]] = defaultdict(list)
    recs: list[dict[str, str]] = []
    names: dict[tuple[str, str], list[str]] = defaultdict(list)
    raw_rows: dict[str, list[tuple[RowB, int]]] = {}
    parsed: dict[str, tuple[list[RowA], list[RowB]]] = {}
    any_year: dict[str, Counter[str]] = defaultdict(Counter)  # a district's name (any year) -> its codes
    for year, (node, pa, pb) in VOLUMES.items():
        parsed[year] = (parse_table_a(node, pa) + parse_table_a_layer(node, pa), parse_table_b(node, pb))
        for r in parsed[year][1]:
            if r.ctd:
                any_year[norm_name(r.name)][r.ctd] += 1
    for year, (node, pa, pb) in VOLUMES.items():
        a, b = parsed[year]
        a_legs: dict[str, set[int]] = defaultdict(set)
        name2ctd: dict[str, Counter[str]] = defaultdict(Counter)
        for r in a:
            a_legs[r.ctd] |= r.legs
            names[(year, r.ctd)].append(r.name)
            name2ctd[norm_name(r.name)][r.ctd] += 1
        for r in b:  # a code lost to the OCR: the district's code from its name in table A
            if r.ctd is None:
                key = norm_name(r.name)
                for pool in (name2ctd, any_year):
                    cand = [key] if key in pool else difflib.get_close_matches(key, list(pool), n=1, cutoff=0.85)
                    # the name with its last word dropped, for the remains of a garbled code
                    cand = cand or (
                        difflib.get_close_matches(key.rsplit(" ", 1)[0], list(pool), n=1, cutoff=0.9) if " " in key else []
                    )
                    if cand:
                        r.ctd = pool[cand[0]].most_common(1)[0][0]
                        break
                if r.ctd:  # the name too may carry the remains of the code: take table A's name for the code
                    known = [n for n in dict.fromkeys(x.name for x in a if x.ctd == r.ctd)]
                    if known and r.name not in known:
                        r.name = max(known, key=lambda n: difflib.SequenceMatcher(None, n, r.name).ratio())
                if r.ctd is None:
                    report["unresolved"].append(f"{year} p{r.page}: {r.name!r} (no code read)")
        a_names: dict[str, set[str]] = defaultdict(set)  # a code's names in table A
        for r in a:
            a_names[r.ctd].add(norm_name(r.name))
        for r in b:  # a code misread as another valid code: the code table A gives that name
            if r.ctd and a_names.get(r.ctd) and norm_name(r.name) not in a_names[r.ctd]:
                key = norm_name(r.name)
                near = max((difflib.SequenceMatcher(None, key, n).ratio() for n in a_names[r.ctd]), default=0)
                other = name2ctd.get(key)
                if near < 0.75 and other and len(other) == 1:
                    new = next(iter(other))
                    report["ctd_corrected"].append(f"{year} p{r.page}: {r.name!r} read {r.ctd}, table A has it as {new}")
                    r.ctd = new
        for r in b:
            if (year, r.ctd or "") in OCR_CODE_FIXES:
                r.ctd = OCR_CODE_FIXES[(year, r.ctd or "")]
        legs, notes = assign_legs(b, a_legs)
        report["group_notes"] += [f"{year}: {n}" for n in notes]
        out: list[tuple[RowB, int]] = []
        for r in b:
            if r.ctd is None:
                continue
            names[(year, r.ctd)].append(r.name)
            out.append((r, legs[r.group]))
        raw_rows[year] = out
        # table A against table B
        by_ctd_b: dict[str, set[int]] = defaultdict(set)
        for r, leg in out:
            by_ctd_b[r.ctd or ""].add(leg)
        agree = 0
        for c, ls in sorted(a_legs.items()):
            bs = by_ctd_b.get(c, set())
            # a number of table A that table B lacks, unless it is a two-digit misreading of one B has (4,7 read "4,17")
            miss = {leg for leg in ls - bs if not (leg > 9 and (leg // 10 in bs or leg % 10 in bs))}
            if not bs:
                report["a_district_not_in_b"].append(f"{year}: {c} (table A legs {sorted(ls)})")
            elif miss:
                report["a_not_b"].append(f"{year}: {c} table A {sorted(ls)} vs B {sorted(bs)}")
            else:
                agree += 1
        report["a_agree"].append(f"{year}: {agree} of {len(a_legs)} table-A districts have no number that table B lacks")
        report["b_district_not_in_a"] += [f"{year}: {c}" for c in sorted(set(by_ctd_b) - set(a_legs))]
    chosen = vote_names(names)
    for year, out in raw_rows.items():
        seen: set[tuple[str, int]] = set()
        for r, leg in sorted(out, key=lambda t: (t[1], t[0].page)):
            assert r.ctd
            if (r.ctd, leg) in seen:
                report["duplicates"].append(f"{year}: {r.ctd} leg {leg} p{r.page}")
                continue
            seen.add((r.ctd, leg))
            county = CODE_COUNTY[r.ctd[:2]]
            if r.county and r.county != county:
                report["county_vs_code"].append(f"{year} p{r.page}: printed {r.county}, code {r.ctd} is {county}")
            recs.append({"fiscal_year": year, "county": county.title(), "school_district": chosen[(year, r.ctd)], "ctd": r.ctd,
                         "legislative_district": str(leg), "share": "", "node_id": VOLUMES[year][0], "page": str(r.page)})  # fmt: skip
    recs.sort(key=lambda d: (list(VOLUMES).index(d["fiscal_year"]), int(d["legislative_district"]), d["ctd"]))
    return recs, report


HEADER = """# School districts by legislative district, from the Arizona House of Representatives' research volumes
# "School Districts and Legislative Districts" (Arizona Memory Project; public domain, "NO COPYRIGHT - UNITED STATES").
# Nodes: 331085 (FY 1987-88), 331086 (1992-93), 331087 (1994-95), 331089 (1995-96), 331088 (1999-2000).
# Read from the volumes' table "School Districts within Legislative Districts" (Tesseract OCR, cleaned; the table
# "Legislative Districts within School Districts" settles misread numbers). One row per (fiscal_year, ctd, legislative_district).
# Columns, tab-separated:
#   fiscal_year           e.g. 1987-88
#   county                the county, from the CO of the code (checked against the county printed on the page)
#   school_district       name as printed, OCR cleaned (one reading per year and code)
#   ctd                   CO-TY-DT county-type-district code (type: 01 accommodation, 02 unified, 03 elementary not in a high
#                         school district, 04 elementary in one, 05 high school, 08 joint technological education, 10 juvenile corrections)
#   legislative_district  1-30, the lines of that year (the lines in force that year)
#   share                 a portion or note the volume prints for the district; blank (the volumes print none: a district
#                         in several legislative districts is simply listed under each)
#   node_id               Arizona Memory Project node of the volume
#   page                  1-based page of the volume's PDF
"""
FIELDS = ["fiscal_year", "county", "school_district", "ctd", "legislative_district", "share", "node_id", "page"]


def checks(recs: list[dict[str, str]], report: dict[str, list[str]]) -> None:
    print("\n== check 1: counties and districts")
    bad_c = [r for r in recs if r["county"].upper() not in COUNTIES]
    bad_l = [r for r in recs if not 1 <= int(r["legislative_district"]) <= 30]
    print(f"invalid counties: {len(bad_c)}; invalid legislative districts: {len(bad_l)}")
    print("\n== check 2: one name per code across years")
    by_ctd: dict[str, dict[str, str]] = defaultdict(dict)
    for r in recs:
        by_ctd[r["ctd"]][r["fiscal_year"]] = r["school_district"]
    for ctd, ys in sorted(by_ctd.items()):
        if len(set(ys.values())) > 1:
            print(ctd, " | ".join(f"{y}: {n}" for y, n in ys.items()))
    print("  (and one name under several codes:)")
    by_name: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for r in recs:
        by_name[(r["county"], norm_name(r["school_district"]))][r["ctd"]].add(r["fiscal_year"])
    for (county, name), codes in sorted(by_name.items()):
        if len(codes) > 1:
            print(f"  {county} {name}: " + "; ".join(f"{c} in {sorted(ys)}" for c, ys in sorted(codes.items())))
    print("\n== check 3: per year")
    for year in VOLUMES:
        rs = [r for r in recs if r["fiscal_year"] == year]
        per_leg = Counter(int(r["legislative_district"]) for r in rs)
        districts = {r["ctd"] for r in rs}
        print(f"{year}: {len(rs)} rows, {len(districts)} school districts; per legislative district:",
              " ".join(f"{d}:{per_leg.get(d, 0)}" for d in range(1, 31)))  # fmt: skip
        print("   none:", [d for d in range(1, 31) if d not in per_leg] or "-")
    print("\n== reconciliation with table A and other notes")
    for k, v in report.items():
        print(f"{k}: {len(v)}")
        for x in v[:60]:
            print("   ", x)


def check_2002(recs: list[dict[str, str]]) -> None:
    print("\n== check 4: FY 1999-2000 counties against the 2002 map")
    if not DB.exists():
        print("no index")
        return
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = con.execute("select district, counties from districts where map='tiger-2002' and kind='legislative'").fetchall()
    con.close()
    idx: dict[int, set[str]] = {}
    for d, c in rows:  # "COUNTY: people in the district" pairs
        idx[d] = {x.split(":")[0].strip().upper() for x in re.split(r"[;,|]", re.sub(r'[\[\]"{}]', "", c or "")) if x.strip()}
    ours: dict[int, set[str]] = defaultdict(set)
    for r in recs:
        if r["fiscal_year"] == "1999-2000":
            ours[int(r["legislative_district"])].add(r["county"].upper())
    gross = []
    for d in range(1, 31):
        a, b = ours.get(d, set()), idx.get(d, set())
        tag = "disjoint" if not a & b else ("same" if a == b else "overlap")
        if tag == "disjoint":
            gross.append(d)
        print(f"{d}: {tag}: 1999-2000 {sorted(a)} | 2002 {sorted(b)}")
    print("districts whose county sets share no county:", gross)
    print("(the districts are renumbered between the maps, so equal numbers are not the same place)")
    print("districts by county, 1999-2000 map vs 2002 map:")
    for c in COUNTIES:
        print(f"  {c}: {sorted(k for k, v in ours.items() if c in v)} | {sorted(k for k, v in idx.items() if c in v)}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()
    recs, report = build()
    if not args.no_write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        with OUT.open("w") as f:
            f.write(HEADER)
            f.write("\t".join(FIELDS) + "\n")
            for r in recs:
                f.write("\t".join(r[k] for k in FIELDS) + "\n")
    checks(recs, report)
    check_2002(recs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
