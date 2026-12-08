"""The AFR's appropriation lines (``ars/finance/afr-fy<YYYY>.md``, written by ``azlex_tools.finance.afr``) loaded for the index,
and each line's link to the act section that made it (ADR 0013).

A link holds only where one section of an act of the fiscal year's sessions (the calendar year before it, when the
budget passes, and the year itself) prints the line's general or capital outlay amount, names its agency and is for
its fiscal year (``section_years``). A line
with no such section, or with two that cannot be told apart, stays unlinked: names alone never join."""

from __future__ import annotations

import collections
import functools
import re
import sqlite3
from pathlib import Path
from typing import Any

from azlex_tools import frontmatter
from azlex_tools.textkeys import unz

FIGURES = ("carry_in", "general", "capital", "supplemental", "net", "expended", "lapsed", "carry_out")
COLUMNS = ("statement", "function", "agency", "division", "agency_code", "bfy", "code", "name", *FIGURES, "page", "checks",
           "fund")  # fmt: skip
# words of an agency's name that every agency shares, not evidence of which one a section names
_STOP = {"department", "of", "the", "arizona", "state", "board", "commission", "office", "and", "for", "on", "agency",
         "dept", "law", "az", "fund", "funds"}  # fmt: skip
# words of a line's name that say nothing of which line it is
_NAME_STOP = {"appropriation", "appropriations", "lump", "operating", "sum", "fund", "program", "programs"}
_AMOUNT = re.compile(r"(?<![a-z\d,])\d{1,3}(?:,\d{3})+")  # not in an OCR slip, "625,h13,900"


def load(path: Path) -> tuple[dict, list[dict]]:
    """A file's front matter and its lines, the figures as integers."""
    meta, body = frontmatter.read(path)
    rows = []
    for line in body.splitlines():
        if not line.startswith("| ") or line.startswith("| statement ") or line.startswith("|---"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        if len(cells) == len(COLUMNS) - 1:  # a file written before the fund column
            cells.append("")
        if len(cells) != len(COLUMNS):
            continue
        r: dict[str, Any] = dict(zip(COLUMNS, cells))
        for c in (*FIGURES, "page"):
            r[c] = int(r[c])
        r["bfy"] = int(r["bfy"]) if r["bfy"] else None
        for c in ("function", "agency", "division", "agency_code", "code", "checks", "fund"):
            r[c] = r[c] or None
        rows.append(r)
    return meta, rows


def _words(text: str | None, stop: set[str]) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", (text or "").lower()) if w not in stop and len(w) > 2]


# the AFR's shortened words of an agency's name, as the acts print them in full ("AZ EXPO AND STATE FAIR", "BOARD OF
# EXAM NURSING CARE")
_ABBREVIATED = {"expo": "exposition", "exam": "examiners"}


@functools.cache
def _word(w: str) -> re.Pattern:
    """A whole word, or its plural or possessive ("pensions", "veterans’"): "land" is not in "island", "care" not in
    "career", "asu" not in "measures"."""
    alts = "|".join(re.escape(x) for x in (w, _ABBREVIATED.get(w)) if x)
    return re.compile(rf"(?<![a-z])(?:{alts})(?:e?s)?(?![a-z])")


def _has(text: str, w: str) -> bool:
    return _word(w).search(text) is not None


@functools.cache
def _prefix(w: str) -> re.Pattern:
    """A word's start: the AFR shortens a line's name ("PRIV POSTSECONDARY ED STU FIN" for "student financial"), and
    a word at a word's start still keeps "land" out of "island"."""
    return re.compile(rf"(?<![a-z]){re.escape(w)}")


@functools.cache
def _figure(amount: str) -> re.Pattern:
    """A printed amount on its own: "250,000" is not in "1,250,000" nor in "250,000,000"."""
    return re.compile(rf"(?<![\d,]){re.escape(amount)}(?!,?\d)")


# a budget table's column head, "2025-26" (the OCR can space it, "2025 - 26"), anywhere in the section: the OCR of a
# table reads its line names first and its year columns after them, often past the heading
_COLUMN_YEAR = re.compile(r"(?<![\d-])((?:19|20)\d\d) ?- ?(\d\d)(?![\d-])")
# "2023-2024" as a session law's heading prints it ("Fund balance transfers; fiscal years 2010-2011 and 2011-2012"),
# or its prose ("appropriated ... in fiscal year 2012-2013")
_FULL_YEAR = re.compile(r"(?<![\d-])((?:19|20)\d\d) ?- ?((?:19|20)\d\d)(?![\d-])")
# a column head the OCR misread by one character ("2020-2]", "2920-21", "5013-14", "2()23-24" with "()" for "0"):
# a short run of digits, brackets and the like around a hyphen, at the head of a section
_GARBLED_HEAD = re.compile(r"(?<![\w-])[\d()\[\]|!lIoO]{4,6} ?- ?[\d()\[\]|!lIoO]{1,3}(?![\w-])")
STRUCK = re.compile(r"~~.*?~~")  # words an amending act strikes out: no longer law


def unstruck(text: str) -> str:
    """The text without its struck words, where its strike marks pair up: an odd count is an OCR slip, and pairing
    them would drop the words between two struck runs."""
    return STRUCK.sub(" ", text) if text.count("~~") % 2 == 0 else text


def _years(pattern: re.Pattern, text: str) -> set[int]:
    """The fiscal years (by the year each ends) the pattern finds: a start year and the next year's end."""
    return {int(a) + 1 for a, b in pattern.findall(text) if (int(a) + 1) % 100 == int(b) % 100}


def _heading(text: str) -> str:
    """A section's heading: its first 250 characters and, where it amends a session law's section, the quoted
    section's first 200 ("... section 29, ... is amended to read: Sec. 29. DEPARTMENT OF ECONOMIC SECURITY")."""
    head = text[:250]
    if (i := text.find("amended to read:")) >= 0:
        head += " " + text[i + 16 : i + 216]
    return head


def section_years(text: str) -> set[int]:
    """The fiscal years (by the year each ends) a section is for, struck words aside. A budget table's year columns
    ("DEPARTMENT OF ADMINISTRATION 2025-26", "1999-00 2000-01" in a supplemental quoting a biennial budget's section)
    read anywhere in it, with the full years its heading names ("Fund balance transfers; fiscal years 2010-2011 and
    2011-2012", where the OCR read one column's head of two). Only where neither is printed, the full years its prose
    names ("appropriated ... for fiscal year 2012-2013"): a budget section's prose can name the next year ("shall not
    lapse until fiscal year 2003-2004") beside its columns. Empty where none is read."""
    text = unstruck(text)
    return head_years(text) or _years(_FULL_YEAR, text)


def head_years(text: str) -> set[int]:
    """The fiscal years a section's year columns and heading print (``section_years`` before its prose)."""
    return _years(_COLUMN_YEAR, text) | _years(_FULL_YEAR, _heading(text))


# an agency's budget table at a section's head whose year column the OCR lost or broke ("sec. 29. superintendent of
# public instruction 2020- 195.9 $ 13,296,900", "sec. 37. department of economic security fte positions operating
# lump sum appropriation"): its prose may name the year before and the year after, the table is the budget year's
_TABLE_HEAD = re.compile(r"\bfte positions\b|(?<![\d-])(?:19|20)\d\d ?-(?!\d)")


def _edit_le1(a: str, b: str) -> bool:
    """Whether two strings differ by at most one inserted, dropped or changed character."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i + (len(a) == len(b)) :] == b[i + 1 :]


def garbled_budget_year(text: str, act_year: int) -> int | None:
    """The fiscal year of a budget act's agency section whose column head the OCR misread by one character: the
    act's own budget year (``act_year`` + 1, "2020-21" in Laws 2020) as the head of the section, its first 160
    characters, one character off ("ARIZONA BOARD OF REGENTS 2020-2]", "DEPARTMENT OF JUVENILE CORRECTIONS 2920-21",
    "DEPARTMENT OF VETERANS' SERVICES 2()23-24"). Only for a section whose year cannot be read otherwise, and only
    where the act is the year's budget (``Linker`` checks that its other sections head that year)."""
    want = f"{act_year}-{(act_year + 1) % 100:02d}"
    for m in _GARBLED_HEAD.finditer(unstruck(text)[:160]):
        got = m.group(0).replace(" ", "").replace("()", "0")
        if _edit_le1(got, want) and sum(x.isdigit() for x in got) >= 5:
            return act_year + 1
    return None


# a section that moves money between funds ("Sec. 108. Fund balance transfers; fiscal years 2010-2011 and 2011-2012",
# "Sec. 2. Transfer of fund monies to the state general fund"): its heading names a transfer and no appropriation. Its
# long lists of round amounts beside agency names make no line but a transfer.
_TRANSFER_HEAD = re.compile(r"\btransfers?\b")
_TRANSFER_LINE = re.compile(r"(?i)transfer|xfe?r\b|\btrf\b|sweep|\btrans\s+(?:to|from)\b")  # "CASH TRANS TO ... FUND"


# a heading that names fund transfers whatever else it names ("Sec. 139. Appropriations; fund balance transfers; fiscal
# year 2017-2018; state general fund", whose list moves fund balances into the general fund)
_SWEEP_HEAD = re.compile(r"\bfund balance transfers?\b|\btransfers? of fund monies\b")


# a claims act's section ("Section 1. Appropriations for relief of named claimants; basis of claims"): the sums it pays
# named claimants ("amberly's place dcarb1701 fy14 $ 4,400.00") match a line's round figure by chance
_CLAIMS_HEAD = re.compile(r"\bclaimants?\b")
_CLAIMS_LINE = re.compile(r"(?i)claim")


# a section that amends a session law's section and prints it again ("sec. 90. laws 2001, chapter 236, section 64 is
# amended to read: sec. 64. naturopathic physicians board ...")
_AMENDS = re.compile(r"(?:sec\.|section) ?\d+\. (laws \d{4}\b.*?),? is amended to read")


def claims_section(text: str) -> bool:
    """Whether a section's heading (its first 160 characters) names claimants: only a claims line links to it."""
    return _CLAIMS_HEAD.search(text[:160]) is not None


def transfer_section(text: str) -> bool:
    """Whether a section (lower case, spaces folded) is a fund transfer by its heading: its first 160 characters, or,
    where it amends a session law's section ("... section 24, as amended by ..., is amended to read: Sec. 24.
    Transfer of fund monies ..."), the quoted section's."""
    heads = [text[:160]]
    if (i := text.find("amended to read:", 0, 400)) >= 0:
        heads.append(text[i + 16 : i + 176])
    return any(_TRANSFER_HEAD.search(h) is not None and "appropriat" not in h for h in heads)


def sweep_section(text: str) -> bool:
    """Whether a section's heading names fund balance transfers, whatever else it names (Laws 2018, ch. 276 sec. 139,
    "appropriations; fund balance transfers; fiscal year 2017-2018; state general fund"): its list of fund balances
    moved to the general fund appropriates none of them, and only a line that is itself a transfer or a sweep links
    to it. It stays a rival to the other sections printing the figure, as before."""
    heads = [text[:160]]
    if (i := text.find("amended to read:", 0, 400)) >= 0:
        heads.append(text[i + 16 : i + 176])
    return any(_SWEEP_HEAD.search(h) is not None for h in heads)


# an amount a section prints as a floor ("a commitment for at least $1,100,000 in matching monies"), not a sum it
# appropriates
_FLOOR = re.compile(r"\bat least \$? ?$")
# an amount a section takes away ("the appropriation to the department of economic security is reduced by $4,000,000",
# "a reduction of $500,000"): where a section reduces an amount it does not make a line of it, though it appropriates the
# same sum from another source in its next subsection (Laws 2015, ch. 8 sec. 117, a fund swap)
_REDUCED = re.compile(r"\b(?:reduced by|reductions? of)\s*\$? ?$")
# a line that is itself a reduction or an adjustment: the acts print its amount in parentheses, "(3,918,100)"
_NEGATIVE_LINE = re.compile(r"(?i)adjust|reduc")


def appropriated(text: str, amount: str, name: str | None) -> bool:
    """Whether a section prints the amount as a sum it appropriates at least once: not only as a floor, nor only in
    parentheses (a reduction, "lump sum reduction (98,000)", "$ (150,000)"), unless the line is itself a reduction
    or an adjustment ("RISK MANAGEMENT ADJUSTMENTS", "state general fund $ (3,918,100)"); and never in a section that
    reduces the amount ("is reduced by $500,000"), unless the line is itself a reduction or an adjustment."""
    reduced = (_REDUCED.search(text[max(0, m.start() - 30) : m.start()]) for m in _figure(amount).finditer(text))
    if any(reduced) and not _NEGATIVE_LINE.search(name or ""):
        return False
    for m in _figure(amount).finditer(text):
        before = text[max(0, m.start() - 20) : m.start()]
        if _FLOOR.search(before):
            continue
        if re.search(r"\( ?\$? ?$", before) and text[m.end() : m.end() + 2].lstrip().startswith(")"):
            if not _NEGATIVE_LINE.search(name or ""):
                continue
        return True
    return False


class Linker:
    """The act sections of a calendar year's sessions, by each amount they print."""

    def __init__(self, con: sqlite3.Connection):
        self.con = con
        self._years: dict[int, tuple[dict, dict, collections.Counter]] = {}
        self._heads: dict[tuple[int, str], set[int]] = {}
        self.double_loads: list[int] = []  # the links ``contested`` kept on a double load's transfer line

    def _year(self, year: int):
        if year not in self._years:
            by_amount: dict[str, list[tuple[int, str]]] = collections.defaultdict(list)
            text: dict[tuple[int, str], str] = {}
            size: collections.Counter = collections.Counter()
            for aid, number, body in self.con.execute(
                "SELECT a.id, u.number, u.body_z FROM acts a JOIN act_units u ON u.act_id = a.id WHERE a.year = ?", (year,)
            ):
                # struck words are no longer law: an amount struck for another ("~~952,627,700~~ 930,727,700")
                # or a deleted subsection's made no line
                t = unstruck(re.sub(r"\s+", " ", unz(body)).lower())
                text[(aid, number)] = t
                self._heads[(aid, number)] = section_years(t)
                size[aid] += 1
                for amt in set(_AMOUNT.findall(t)):
                    by_amount[amt].append((aid, number))
            # a budget act's section whose column head the OCR misread by one character takes the act's budget year,
            # where at least ten of the act's sections head that year legibly: the year's budget, not a stray figure
            budget = collections.Counter(aid for (aid, _), ys in self._heads.items() if year + 1 in ys and aid in size)
            for u, t in text.items():
                if budget[u[0]] < 10 or head_years(t):
                    continue
                if not self._heads[u] and (fy := garbled_budget_year(t, year)):
                    self._heads[u] = {fy}
                elif (m := _TABLE_HEAD.search(t[:100])) is not None and m.start() < 100:
                    # a budget table whose year column is unread: the act's budget year, before its prose's years
                    self._heads[u] = {year + 1}
            self._years[year] = (by_amount, text, size)
        return self._years[year]

    @staticmethod
    def _beside(text: str, amount: str, name: str, before: int = 90, prose: bool = False) -> bool:
        """Whether at least half of the line's name words (one at least) are printed in the `before` characters
        ahead of one of the amount's occurrences ("Kazakhstan studies program 250,000"), or, with ``prose``, in the
        clause the amount opens ("$750,000 to distribute to the Copper Canyon fire and medical district")."""
        words = [w for w in _words(name, _NAME_STOP) if len(w) > 3 and not re.fullmatch(r"fy\d*", w)]
        if not words:
            return False
        for m in _figure(amount).finditer(text):
            window = text[max(0, m.start() - before) : m.start()]
            if prose and re.match(r" (?:to|for) ", text[m.end() :]):
                window += text[m.end() : m.end() + 120].split(". ")[0]
            if sum(_prefix(w).search(window) is not None for w in words) * 2 >= len(words):
                return True
        return False

    def _headed_for(self, unit: tuple, fiscal_year: int, names: list[list[str]]) -> bool:
        """Whether a section's heading (its first 120 characters) names the line's agency and its fiscal year."""
        u, year = unit
        head = self._year(year)[1][u][:120]
        return fiscal_year in self._heads[u] and any(all(_has(head, w) for w in ws) for ws in names)

    def link(self, r: dict, fiscal_year: int) -> list[dict]:
        """The line's links, one per column (general, capital) whose amount one act section prints with the agency."""
        out = []
        if r["bfy"] is not None and r["bfy"] != fiscal_year:
            return out  # an earlier year's appropriation carried in: made by that year's acts
        # the agency's words, or (before FY2009) its division's: a budget section can name either ("Acute care")
        names = [w for w in (_words(r["agency"], _STOP)[:2], _words(r.get("division"), _STOP)[:2]) if w]
        agency = names[0] if names else []
        transfer_line = _TRANSFER_LINE.search(r.get("name") or "") is not None  # a transfer is made by a transfer section
        for col in ("general", "capital"):
            amt = r[col]
            if amt < 1000 or not agency:
                continue
            s = f"{amt:,}"
            named = []
            set_aside: list = []  # sections the fiscal-year guard took out of the running
            transfers: list = []  # fund-transfer sections, behind every other
            # the budget passed the calendar year before; the fiscal year's own acts (its supplementals, and the next
            # year's budget, which reprints figures) only where that year's acts do not print it
            for year in (fiscal_year - 1, fiscal_year):
                by_amount, text, size = self._year(year)
                found = [
                    (u, year)
                    for u in by_amount.get(s, [])
                    if any(all(_has(text[u], w) for w in ws) for ws in names) and appropriated(text[u], s, r["name"])
                ]
                # a section for other fiscal years ("2025-26" for an FY2025 line) made other lines. One whose year
                # cannot be read stays in the running, a rival to the others, but never links the line (below)
                named = [(u, y) for u, y in found if not self._heads[u] or fiscal_year in self._heads[u]]
                set_aside += [c for c in found if c not in named]
                if not transfer_line:
                    transfers += [c for c in named if transfer_section(text[c[0]])]
                    named = [c for c in named if c not in transfers]
                if named:
                    break
            if not named:
                # none, or only a fund transfer, prints the amount with the agency: a transfer list's round amounts
                # beside agency names match lines by chance, so the line stays unlinked
                continue
            basis = "amount and agency in the section"
            confidence = "high"
            if len({u for u, _ in named}) > 1:
                # several sections print the figure (a round one, often): only those printing the line's own name
                # just before it count, and when none does the line stays unlinked rather than guessed
                beside = [(u, y) for u, y in named if self._beside(self._year(y)[1][u], s, r["name"])]
                if not beside:
                    continue
                basis = f"amount beside the line's name in the section ({len(named)} sections print the amount)"
                named = beside
            if len({u for u, _ in named}) > 1:
                # the session's budget act (its most sections) over an act that repeats the figure
                sizes = {u: self._year(y)[2][u[0]] for u, y in named}
                best = max(sizes.values())
                named = [(u, y) for u, y in named if sizes[u] == best]
                basis += "; the largest act of those"
                confidence = "medium"
            if len({u for u, _ in named}) != 1:
                continue
            if not self._heads[named[0][0]]:
                continue  # the section's fiscal year cannot be read: it may be another year's line (unlinked, not guessed)
            if (set_aside or transfers) and confidence == "high" and not self._headed_for(named[0], fiscal_year, names):
                # a guard took a rival out (another fiscal year's section, or a fund transfer), and the section left
                # does not head itself with the line's agency and fiscal year ("DEPARTMENT OF HEALTH SERVICES 2022-23" for a Department of Transportation line): it won
                # by the rival's absence, not on its own evidence
                confidence = "medium"
            if set_aside:
                basis += f"; {len({u for u, _ in set_aside})} section(s) headed for another fiscal year set aside"
            if transfers:
                basis += f"; {len({u for u, _ in transfers})} fund-transfer section(s) passed over"
            if named[0][1] == fiscal_year and (m := _AMENDS.match(self._year(fiscal_year)[1][named[0][0]][:400])):
                # the fiscal year's own act amends the budget's section and prints it again, the figure among the
                # rest: the original act made it, this one reprints it
                basis += f"; as reprinted by this section, which amends {m.group(1)}: the original act made the figure"
            if not transfer_line and sweep_section(self._year(named[0][1])[1][named[0][0]]):
                continue  # a fund balance transfer list's figure: no appropriation of this line's
            if claims_section(self._year(named[0][1])[1][named[0][0]]) and not _CLAIMS_LINE.search(r.get("name") or ""):
                continue  # a claimant's sum: no line but a claims line
            (aid, number), _ = named[0]
            out.append({"column": col, "act_id": aid, "unit": number, "amount": amt, "basis": basis,
                        "confidence": confidence})  # fmt: skip
        return out

    def contested(self, links: list[tuple]) -> list[int]:
        """Of ``links`` (key, fiscal year, agency, line name, column, act id, unit, amount, basis), the keys of those
        whose figure another line of the same agency and year, under another name, takes from the same section: one
        printed figure is not two lines (2008 ch. 285 sec. 6's 2,000,000 for both DES "DERS Jobs" and "DCYF Substance
        Abuse Treatment (TANF)"), unless the section prints the figure as often as the lines claim it and one line's
        name beside it. Otherwise a line keeps its link only where the section prints its own name just before the
        figure; the rest are dropped, not guessed."""
        groups: dict[tuple, list[tuple]] = collections.defaultdict(list)
        for k, fy, agency, name, col, aid, unit, amount, _basis in links:
            groups[(fy, agency, col, aid, unit, amount)].append((k, name))
        out = []
        for (_fy, _agency, _col, aid, unit, amount), ls in groups.items():
            names = [set(_words(name, _NAME_STOP)) for _, name in ls]
            if all(len(a & b) * 2 >= min(len(a), len(b)) for a in names for b in names if a and b):
                continue  # one line under its names' variants ("Vehicle @ Heavy Equipment", "Vehicle and Heavy ...")
            year = self.con.execute("SELECT year FROM acts WHERE id = ?", (aid,)).fetchone()[0]
            text = self._year(year)[1].get((aid, unit), "")
            beside = {k for k, name in ls if self._beside(text, f"{amount:,}", name or "", prose=True)}
            if beside and len(_figure(f"{amount:,}").findall(text)) >= len(ls):
                continue  # printed as often as the lines claim it, one of them by its name: each its own figure
            out += [k for k, _ in ls if k not in beside]
        return out + self._across_agencies([x for x in links if x[0] not in set(out)])

    # a line the AFR prints twice, the second as a transfer of the same money ("HURF TO DPS TRANSFER - DOUBLE LOAD"
    # under the Department of Transportation, beside the Department of Public Safety's own line)
    DOUBLE_LOAD = re.compile(r"(?i)double load")
    DOUBLE_LOAD_NOTE = "one appropriation the AFR shows twice (the receiving agency's line and this transfer line): counted once"

    def _across_agencies(self, links: list[tuple]) -> list[int]:
        """Of ``links`` (as ``contested``'s), the keys of lines of other agencies claiming a figure their section prints
        fewer times than they claim it: one printed figure is one line (Laws 2003, ch. 262 sec. 29 prints 30,000 once,
        in the Department of Economic Security's table, and a Department of Health Services line of 30,000 had taken
        it too). The lines whose agency the section's heading names keep it ("sec. 29. department of economic
        security 2003-04"), or, where the heading names none, the line of the agency the figure's own clause
        appropriates to ("the sum of $19,369,400 is appropriated from the department of revenue subaccount in the
        automation projects fund ... to the department of revenue"); where neither settles it, all are dropped. The
        double load keeps both lines (``double_loads``, noted on the transfer line)."""
        groups: dict[tuple, list[tuple]] = collections.defaultdict(list)
        for k, _fy, agency, name, _col, aid, unit, amount, _basis in links:
            groups[(aid, unit, amount)].append((k, agency, name))
        out: list[int] = []
        self.double_loads = []
        for (aid, unit, amount), ls in groups.items():
            if len({a for _, a, _ in ls}) < 2:
                continue
            year = self.con.execute("SELECT year FROM acts WHERE id = ?", (aid,)).fetchone()[0]
            text = self._year(year)[1].get((aid, unit), "")
            printed = len(_figure(f"{amount:,}").findall(text))
            if printed >= len(ls):
                continue
            if any(self.DOUBLE_LOAD.search(n or "") for _, _, n in ls):
                self.double_loads += [k for k, _, n in ls if self.DOUBLE_LOAD.search(n or "")]
                continue
            h = _heading(text)
            head = h[:120] + " " + h[250:370]  # the section's head, and an amended section's
            names = {a: _words(a, _STOP)[:2] for _, a, _ in ls}
            # the agency the head names first: a budget table's program heads ("administration fte positions") come
            # after the agency's name, and are no agency's; of two ending on one word, the longer name ("department of
            # juvenile corrections" over "department of corrections")
            at = {a: (max(m.start() for m in (re.search(rf"\b{re.escape(w)}", head) for w in ws) if m), -len(ws))
                  for a, ws in names.items() if ws and all(_has(head, w) for w in ws)}  # fmt: skip
            keep = {a for a in at if at[a] == min(at.values())}
            if not keep:
                keep = {a for a, ws in names.items() if ws and self._appropriated_to(text, f"{amount:,}", ws)}
            kept = [k for k, a, _ in ls if a in keep]
            if not kept or len(kept) > printed:
                kept = []
            out += [k for k, _, _ in ls if k not in kept]
        return out

    @staticmethod
    def _appropriated_to(text: str, amount: str, words: list[str]) -> bool:
        """Whether the sentence an occurrence of the amount opens appropriates it to the agency of ``words`` ("$19,369,400
        is appropriated from the department of revenue subaccount ... to the department of revenue to implement")."""
        for m in _figure(amount).finditer(text):
            sentence = text[m.end() : m.end() + 400].split(". ")[0]
            if re.search(r"\bappropriated\b.*?\bto the (?:[a-z']+ ){0,3}?" + re.escape(words[0]) + r"\b", sentence):
                return True
        return False


def files(root: Path) -> list[Path]:
    return sorted((root / "finance").glob("afr-fy*.md"))


# names that must never be joined by their words alone (ADR 0014): a reviewed list, name -> the key it takes
# (each checked against the AFR's coded names, 2026-11-08; ambiguous ones, such as "Court of Appeals" (two divisions)
# and "Superior Court", are left unjoined)
ALIASES: dict[str, str] = {
    "ATTORNEY GENERAL DEPARTMENT OF LAW": "AGA",  # AFR: ATTORNEY GENERAL (DEPT OF LAW)
    "DEPARTMENT OF SECRETARY OF": "STA",  # Department of State - Secretary of State
    "SECRETARY OF DEPARTMENT OF": "STA",
    "AHCCCS": "HCA",  # AFR: ARIZONA HEALTH CARE COST CONTAINMENT SYSTEM
    "PARKS": "PRA",  # Arizona State Parks; AFR: ARIZONA STATE PARKS BOARD
    "FORESTRY AND FIRE MANAGEMENT": "FOA",  # AFR: DEPARTMENT OF FORESTRY AND FIRE MANAGEMENT
    "EXPOSITION AND FAIR": "CLA",  # AFR: ARIZONA EXPOSITION AND STATE FAIR BOARD
    "MASSAGE THERAPY": "MTA",
    "ECONOMIC OPPORTUNITY": "EOA",
    "LOTTERY": "LOA",  # AFR: ARIZONA STATE LOTTERY COMMISSION
    "DEPARTMENT OF REAL ESTATE": "REA",  # AFR: REAL ESTATE DEPARTMENT
}
# names printed in the Executive Budget books, each joined to the AFR agency of the same office (a renamed agency
# keeps its code: Corrections was "Corrections, Rehabilitation and Reentry" in the FY2022-FY2023 books). The
# universities' campuses are not: the books print each campus, the AFR one university, and a campus is not the whole.
_BOOK_NAMES = {
    "Department of Corrections, Rehabilitation, and Reentry": "DCA",
    "Department of Corrections, Rehabilitation and Reentry": "DCA",
    "Legislative - Auditor General": "AUA",
    "Legislative - Legislative Council": "LCA",
    "Governor's Office for Equal Opportunity": "AFA",
    "Governor's Office of Equal Opportunity": "AFA",
    "Governor’s Office on Tribal Relations": "IAA",
    "Tribal Relations": "IAA",
    "Prescott Historical Society": "PHA",
    "African-American Affairs": "AMA",
    "State Board For Private Post-Secondary Education": "PVA",
    "Board of Barber Examiners": "BBA",
    "Law Enforcement Merit System Council": "LWA",
    "Department of Insurance Financial Institutions": "IDA",
    "Message Therapy": "MTA",  # the FY2021 book's misprint of Massage Therapy
    "Radiation Regulatory Authority": "AEA",  # AFR: RADIATION REGULATORY AGENCY
    # one board under three printed names, with no AFR code: one key for it
    "Nursing Care Ins. Admin. Examiners": "name:BOARD OF EXAMINERS OF NURSING CARE INSTITUTION ADMINISTRATORS",
    "Board of Examiners of Nursing Care Institution Administrators and": "name:BOARD OF EXAMINERS OF NURSING CARE INSTITUTION ADMINISTRATORS",
}
_NAME_NOISE = re.compile(r"\b(?:THE|STATE|ARIZONA|AZ)\b|[^A-Z0-9 ]")


def name_key(name: str | None) -> str | None:
    """An agency's name folded for matching: capitals, without "Arizona", "State", "The" and punctuation ("STATE
    DEPARTMENT OF CORRECTIONS" and "Department of Corrections" alike)."""
    if not name:
        return None
    # an apostrophe in any of its printed forms ("Governor’s", "Governorʹs") is dropped, not made a space
    n = _NAME_NOISE.sub(" ", re.sub(r"['’‘ʹ`´]", "", name.upper().replace("&", " AND ")))
    return re.sub(r"\s+", " ", n).strip() or None


def agency_codes(con: sqlite3.Connection) -> dict[str, str]:
    """name_key -> agency code, from the AFR's coded lines: a name's code where at least three of its lines and
    three in five carry that code."""
    counts: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for agency, code in con.execute("SELECT agency, agency_code FROM appropriations WHERE agency_code IS NOT NULL"):
        if k := name_key(agency):
            counts[k][code] += 1
    out = {}
    for k, c in counts.items():
        code, n = c.most_common(1)[0]
        if n >= 3 and n * 5 >= sum(c.values()) * 3:
            out[k] = code
    return out


def _book_aliases() -> dict[str | None, str]:
    return {name_key(n): c for n, c in _BOOK_NAMES.items()}


def agency_key(name: str | None, code: str | None, codes: dict[str, str]) -> str | None:
    """A line's agency across the years: its code where printed, else the code its name carries in the coded years,
    else its folded name ("name:..."); a reviewed alias first."""
    k = name_key(name)
    if k in ALIASES:
        return ALIASES[k]
    if k in (books := _book_aliases()):
        return books[k]
    if code:
        return code
    if k in codes:
        return codes[k]
    return f"name:{k}" if k else None
