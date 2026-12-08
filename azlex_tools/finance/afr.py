"""GAO's Annual Financial Report (Legal Budgetary Basis): each Statement of Expenditures - Appropriation to Actual read
into one row per appropriation line (ADR 0013), written as ``ars/finance/afr-fy<YYYY>.md``.

A statement is printed in page pairs. The left page holds the agency code, budget fiscal year, appropriation code and
name, with the July 1 continuing authority (carry-in) and the general appropriations; the capital outlay statement
adds a capital appropriations column. The facing page holds the same rows, line for line: supplementals, reversions
and adjustments; net appropriations; expenditures; lapsed authority; and the June 30 continuing authority
(carry-out). Each agency ends in a "TOTAL AGENCY" line, which also takes a line on both pages.

Figures are kept as printed. A line is checked by the report's own sums: net appropriations are the carry-in, general,
capital and supplemental together, and are spent, lapsed or carried out; an agency's lines add to its total. A failure is marked, never adjusted.
A page pair whose two sides hold different numbers of rows is left out and listed.

    uv run python -m azlex_tools.finance.afr "data/research/gao/files/2023-11/AFR23 COMBINED with Transmittal Letter.pdf" \\
        --fiscal-year 2023 --out ars/finance
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import subprocess
import sys
from pathlib import Path

from azlex_tools import frontmatter

OUT_DIR = Path("ars/finance")
_FIG = r"\(?-?[\d,]+\)?|-"
# AGY, BFY, a fund number some statements print (Transportation's capital "1000"), the APCAT, the rest
_ROW = re.compile(r"^\s*([A-Z]{3})\s+(\d{4})\s+(?:(\d{4})\s+)?([A-Z][A-Z0-9]{2,7})\s+(.+?)\s*$")
# the reports before APCAT columns (FY2002-FY2017's at least): AGY, a fund number in the other funds' statements, the
# appropriation's name, its figures
_ROW_OLD = re.compile(r"^\s*([A-Z]{3})\s+(?:(\d{4})\s+)?([A-Z].+?)\s*$")
_FIG_RE = re.compile(rf"^(?:{_FIG})$")
_TOTAL = re.compile(rf"^\s*(TOTAL [A-Z][A-Z &/,.'()-]*?)\s+((?:(?:{_FIG})\s+)*(?:{_FIG}))\s*$")
_FIGS_ONLY = re.compile(rf"^\s*((?:(?:{_FIG})\s+)+(?:{_FIG}))\s*$")
RIGHT = ("supplemental", "net", "expended", "lapsed", "carry_out")
# a line's checks that are no failure: the report's own rounding, or a note on how the line was read
PASSING = ("rounding", "note:")
# the report's functions, the headings above its agencies
_FUNCTION = re.compile(
    r"^(?:GENERAL GOVERNMENT|HEALTH AND WELFARE|EDUCATION|PROTECTION AND SAFETY|TRANSPORTATION|NATURAL RESOURCES|"
    r"INSPECTION AND REGULATION|ECONOMIC DEVELOPMENT|CAPITAL OUTLAY|DEBT SERVICE)$"
)


def _num(s: str) -> int:
    if s == "-":
        return 0
    neg = s.startswith("(") or s.startswith("-")
    v = int(re.sub(r"[^\d]", "", s) or 0)
    return -v if neg else v


def pages(pdf: Path) -> list[str]:
    """Each page's text with its layout (poppler's pdftotext), its dashes plain ("‐" in the 2010s' reports) and the
    "$" printed beside an agency's first figures dropped. A file pdftotext cannot open (a broken cross-reference table,
    FY2019's and FY2021's captures) is first re-saved by PyMuPDF."""
    run = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True)
    if run.returncode != 0:
        import tempfile

        import pymupdf

        with tempfile.TemporaryDirectory() as tmp, pymupdf.open(pdf) as doc:
            fixed = Path(tmp) / "fixed.pdf"
            doc.save(fixed, garbage=3, clean=True)
            run = subprocess.run(["pdftotext", "-layout", str(fixed), "-"], capture_output=True, text=True, check=True)
    text = re.sub(r"[\u2010\u2011\u2012\u2013\u2014\u2212]", "-", run.stdout)
    text = re.sub(r"(?<=\s)\$(?=\s)", " ", text)
    return text.split("\f")


def _statement(text: str) -> str | None:
    """The fund a statement page covers: the line after STATE OF ARIZONA ("GENERAL FUND", "CAPITAL OUTLAY ...")."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for i, l in enumerate(lines[:4]):
        if l == "STATE OF ARIZONA" and i + 1 < len(lines):
            return lines[i + 1]
    return None


def known_agencies(out: Path = OUT_DIR, skip: int | None = None) -> set[str]:
    """The agency names of the years whose lines carry agency codes, from the files already written: what an agency's
    heading looks like where a year's pages print no codes."""
    files: dict[str, set[str]] = {}
    for path in sorted(out.glob("afr-fy*.md")):
        if skip is not None and path.name == f"afr-fy{skip}.md":
            continue
        for line in path.read_text().splitlines():
            cells = line.split(" | ")
            if line.startswith("| ") and len(cells) > 5 and cells[2] and cells[4].strip() and not line.startswith("| statement"):
                files.setdefault(cells[2].strip(), set()).add(path.name)
    # a name with codes in two years at least: one year's misread heading (FY2009's "ADMINISTRATION") is not an agency
    return {n for n, f in files.items() if len(f) >= 2}


# a statement's left-hand page: "STATEMENT OF EXPENDITURES - APPROPRIATION TO ACTUAL", or "... - APPROPRIATIONS" as
# FY2004's and FY2005's Special Revenue Funds statements are headed (about 500 lines a year, all left out before)
_LEFT_HEAD = re.compile(r"STATEMENT OF EXPENDITURES\s*-\s*APPROPRIATION(?:\s+TO\s+ACTUAL|S\b)")


_FUND_HEAD = re.compile(r"\bFUNDS?$")


def _bare(words: list[str]) -> list[str]:
    """Words without their apostrophes: a heading and its total print them differently ("MANAGERS'", "MANAGERS")."""
    return [w.replace("'", "") for w in words]


def _part_of(name: str, fund: str) -> bool:
    """Whether a row's name is the start or the end of a fund's name, at a word's edge."""
    return fund.startswith(name + " ") or fund.endswith(" " + name)


class _FundGroups:
    """The labels of the lines in the other funds' statements of FY2002-FY2008 (no agency codes). Each group of lines
    is headed by its agency's name over its fund's ("DEPARTMENT OF ENVIRONMENTAL QUALITY" / "EMISSIONS INSPECTION
    FUND"), then maybe a division's ("ACUTE CARE"), another division heading later lines; and it is closed by a total
    naming the agency and the fund ("TOTAL DEPARTMENT OF ENVIRONMENTAL QUALITY" / "EMISSIONS INSPECTION FUND   0
    35,740,900   0"), any of them wrapped onto more lines. The enterprise funds' statements print the fund over its
    agencies instead ("HEALTHCARE GROUP FUND" / "ARIZONA HEALTH CARE COST CONTAINMENT SYSTEM"), each agency closed by
    its own total and the fund by the fund's.

    The total is the check: a group whose headings do not give the agency and fund its total names takes them from
    the total where the total settles them (its agency before the fund the headings gave, or after the agency they
    gave), and is left with no agency where it does not. An agency is never carried over from an earlier group."""

    def __init__(self, known: set[str] | None):
        self.known = known or set()
        self.heads: list[str] = []  # the headings since the last row
        self.total: list[str] | None = None  # a total's lines until its figures
        self.after_total: str | None = (
            None  # the name of the total just read: it may wrap past its figures ("... COLLECTIONS" / "FUND")
        )
        self.closed: tuple = ()  # the names that total closed
        self.fund_over: str | None = None  # an enterprise fund over its agencies
        self.agency = self.fund = self.division = None
        self.group: list[dict] = []  # the lines since the group's headings
        self.group_heads: list[str] = []  # the headings over the group's first line
        self.head_division: str | None = None  # the division those headings gave
        self.open = False
        self.relabelled = 0  # groups whose labels the total changed
        self.enterprise = False  # the enterprise funds' statement, whose funds head their agencies

    def function(self) -> None:
        """A function's heading ("HEALTH AND WELFARE"): nothing carries over it."""
        relabelled, enterprise = self.relabelled, self.enterprise
        self.__init__(self.known)
        self.relabelled, self.enterprise = relabelled, enterprise

    def heading(self, head: str, was_head: bool) -> None:
        if head.startswith("TOTAL "):
            self.total, self.heads, self.after_total = [head[6:]], [], None
            return
        if self.total is not None and was_head:
            self.total.append(head)  # "TOTAL COMMISSION FOR THE DEAF AND THE HARD" / "OF HEARING"
            return
        self.total = None
        if self.after_total and not was_head:
            joined = f"{self.after_total} {head}"
            if any(x and (x == joined or x.startswith(joined + " ")) for x in self.closed):
                self.after_total, self.heads = (
                    joined,
                    [],
                )  # "TOTAL ARIZONA STATE UNIVERSITY COLLECTIONS   0   265,841,400" / "FUND"
                return
        self.after_total = None
        if self.open and self.group:
            # under the group's lines: a division's heading, or the second line of one wrapped
            self.division = f"{self.division} {head}" if was_head and self.division else head
            return
        self.heads = [*self.heads, head] if was_head else [head]
        h = self.heads
        if self.enterprise and _FUND_HEAD.search(h[0]) and h[0] not in self.known:
            self.fund_over = h[0]  # the fund over its agencies
            self.agency, self.fund, self.division = " ".join(h[1:]) or None, h[0], None
        elif self.fund_over:
            self.agency, self.fund, self.division = " ".join(h), self.fund_over, None
        else:
            self.agency, self.fund, self.division = self._split(h)
        self.open, self.group = True, []

    def _split(self, h: list[str]) -> tuple[str, str | None, str | None]:
        """Headings into the agency's name (its first line, and the next where that continues it, "... SCHOOLS FOR THE
        DEAF" / "AND THE BLIND", or makes a name the coded years print), the fund's (to its line ending "FUND", or all
        the rest: "FEDERAL CHILD CARE AND DEVELOPMENT BLOCK" / "GRANT") and a division's (any after the fund's)."""
        n = 1
        while n < len(h) - 1:
            joined = " ".join(h[: n + 1])
            known = not _FUND_HEAD.search(joined) and any(k == joined or k.startswith(joined + " ") for k in self.known)
            if not (re.match(r"(?:AND|OF|&|FOR|THE)\b", h[n]) or known):
                break
            n += 1
        f = next((k + 1 for k in range(n, len(h)) if _FUND_HEAD.search(h[k])), len(h))
        return " ".join(h[:n]), " ".join(h[n:f]) or None, " ".join(h[f:]) or None

    def line(self, d: dict) -> None:
        self.after_total, self.total = None, None
        if not self.group:
            self.group_heads, self.head_division = list(self.heads), self.division
        d.update(agency=self.agency, division=self.division, fund_name=self.fund)
        self.group.append(d)

    def labels(self) -> tuple[str | None, str | None]:
        return self.agency, self.division

    def figures(self, row: dict | None, name: str | None, was_head: bool) -> None:
        """A row of figures in capitals, not a line: a total's (its name maybe the last of its lines, or none: its figures
        on a line of their own), or another."""
        if self.total is not None and was_head:
            total_lines = [*self.total, name] if name else self.total
        elif name is None:
            return
        elif name.startswith("TOTAL "):
            total_lines = [name[6:]]
        elif self.open and self.group and self.fund and (name == self.fund or _part_of(name, self.fund)):
            # a total whose first lines the text layer lacks ("EXAMINERS" / "BOARD OF ... FUND   0   74,800", "BOARD FOR
            # PRIVATE POSTSECONDARY   12,805   254,600" for the "... EDUCATION FUND")
            self.total = self.after_total = None
            self.open, self.group, self.heads = False, [], []  # the group closes, its labels as the headings gave them
            return
        else:
            self.total = self.after_total = None
            return
        t = " ".join(total_lines)
        self.total, self.heads = None, []
        if _FUNCTION.match(t) or t in ("AGENCY", "FUND") or t.startswith("ALL "):
            if _FUNCTION.match(t):
                self.function()
            self.open, self.group, self.after_total = False, [], None
            return
        if row is not None:
            row["total_of"] = t
        self.closed = (self.agency, self.fund, self.fund_over, f"{self.agency} {self.fund}")
        self.after_total = t
        if self.fund_over and (t == self.fund_over or self.fund_over.startswith(t + " ")):
            self.fund_over = None  # the enterprise fund's own total
        else:
            check = self._settle(t, total_lines)
            if check and row is not None:
                row["agency_check"] = check
        self.open, self.group = False, []

    def _settle(self, t: str, total_lines: list[str]) -> str | None:
        """The group's labels against its total ``t``, printed on ``total_lines``; what the check found, where the two
        differ. Where the group's own heading names one agency and the total another ("ATTORNEY GENERAL" over the
        Consumer Fraud Revolving Fund, "TOTAL DEPARTMENT OF ADMINISTRATION" under it, FY2008 p. 123: a total copied
        from the group before), the heading printed over the lines is kept and the difference said."""
        lines, agency, fund = self.group, self.agency, self.fund
        if not lines:
            return None
        new: dict | None = None
        words, heads = t.split(), self.group_heads
        head_words = " ".join(heads).split()
        breaks = set(itertools.accumulate(len(h.split()) for h in heads))
        # the agency is the group's own heading (under an enterprise fund's, the heading after it)
        own = bool(agency) and (" ".join(heads).endswith if self.fund_over else " ".join(heads).startswith)(str(agency))
        if self.fund_over:
            if t != agency and own:
                return f"heading kept: the total names {t!r}"
            if t != agency:
                new = {"agency": t, "label_basis": "agency from the total"}
        elif head_words[: len(words)] == words and len(words) in breaks:
            # the headings print the total's words: the agency ends where both break a line (the first such break, or
            # the one making a name the coded years print), and any heading after the total's words is a division's
            ends = set(itertools.accumulate(len(x.split()) for x in total_lines))
            cuts = [c for c in sorted(breaks & ends) if 0 < c < len(words) and words[c] not in ("AND", "OF", "&", "FOR", "THE")]
            if cuts:
                c = next(
                    (c for c in cuts if " ".join(words[:c]) in self.known and not _FUND_HEAD.search(" ".join(words[:c]))), cuts[0]
                )
                a, f, d = " ".join(words[:c]), " ".join(words[c:]), " ".join(head_words[len(words) :]) or None
                if (a, f, d) != (agency, fund, self.head_division):
                    new = {
                        "agency": a,
                        "fund_name": f,
                        "label_basis": "agency and fund where the headings and the total both break",
                    }
                    if d != self.head_division:
                        for x in lines:
                            if x["division"] == self.head_division:
                                x["division"] = d
        elif t in (f"{agency} {fund}" if fund else agency, agency) or (fund and fund.startswith(t + " ")):
            pass  # as the headings say (the agency's total under an enterprise fund names it alone), or the start of the fund's name
        elif fund and _bare(fund.split()[-len(words) :]) == _bare(words):
            # the total names the fund only ("TOTAL NURSING CARE INSTITUTION ADMINISTRATORS LICENSING ... FUND", its
            # apostrophes maybe not the headings'): the headings before the fund's are the agency's
            new = {"agency": " ".join([*(agency or "").split(), *fund.split()[: -len(words)]]) or None, "fund_name": t,
                   "label_basis": "fund from the total, agency from the headings before it"}  # fmt: skip
        elif agency and t.startswith(agency + " ") and not re.match(r"(?:AND|OF|&|FOR|THE)\b", t[len(agency) + 1 :]):
            # the total names the agency the headings do, and then the fund: its name in full where a heading's line
            # is missing from the text layer ("PROGRAM FUND" for the "CHILDREN AND FAMILY SERVICES TRAINING PROGRAM FUND")
            f = t[len(agency) + 1 :]
            new = {"fund_name": f, "label_basis": "fund from the total"}
            if fund and fund.startswith(f + " ") and not self.division:
                new["division"] = fund[len(f) + 1 :]
        elif fund and t.endswith(" " + fund) and own:
            return f"heading kept: the total names {t[: -len(fund) - 1]!r}"
        elif fund and t.endswith(" " + fund):
            new = {"agency": t[: -len(fund) - 1], "label_basis": "agency from the total"}
        else:
            new = {"agency": None, "division": None, "fund_name": None, "label_basis": f"no agency: the total names {t!r}"}
        if new:
            self.relabelled += 1
            for x in lines:
                x.update(new)
            return new["label_basis"]
        return None


def read(pdf: Path, known: set[str] | None = None) -> tuple[list[dict], list[dict]]:
    """The appropriation lines of every statement, and the page pairs left out (their rows did not pair)."""
    texts = pages(pdf)
    rows: list[dict] = []
    skipped: list[dict] = []
    agency = function = division = None
    open_agency = False
    # a heading naming a fund under an open agency whose lines carry agency codes ("STATE EDUCATION FUND FOR CORRECTIONAL
    # EDUCATION" above Corrections' DCA lines, FY2025): held until the next line, whose agency code says whether it is
    # the agency's fund (the code its lines carry) or a new agency's heading
    pending_fund: str | None = None
    agency_codes: tuple[str | None, set[str]] = (None, set())  # the open agency and the codes its lines carry
    groups = _FundGroups(known)  # the other funds' statements of FY2002-FY2008
    last_head = False
    # FY2002-FY2008 print no agency codes: their appropriations' names are in mixed case, an agency's heading is
    # followed by its divisions' headings ("ACUTE CARE") until its TOTAL AGENCY, and a row in capitals is a fund's
    lines_ = [l for t in texts for l in t.splitlines()]
    uncoded = (
        sum(bool(re.match(r"^\s*[A-Z][a-z].*\d\s*$", l)) for l in lines_) > 200
        and sum(bool(re.match(r"^\s*[A-Z]{3}\s+\d{4}\s+\S", l)) for l in lines_) < 50  # FY2009's "DEA 1000 ..."
    )
    for i, left in enumerate(texts[:-1]):
        if not _LEFT_HEAD.search(left):
            continue
        right = texts[i + 1]
        if "EXPENDITURES" not in right or "APCAT" in right or _LEFT_HEAD.search(right):
            continue
        coded = "APCAT" in left
        if not coded and "AUTHORITY" not in left:
            continue
        statement = _statement(left) or ""
        fund_statement = uncoded and statement != "GENERAL FUND" and not statement.startswith("CAPITAL OUTLAY")
        groups.enterprise = statement.startswith("ENTERPRISE")
        # the capital outlay statements of FY2002-FY2009 or so print their capital column on the left page
        left_cols = (
            ["carry_in", "general", "capital"] if re.search(r"GENERAL\s+CAPITAL OUTLAY", left) else ["carry_in", "general"]
        )
        lefts: list[dict] = []
        prev_head = None
        col_ends = _column_ends(left, len(left_cols))
        # FY2010's General Fund pages print neither agency codes nor mixed case: an appropriation's name in capitals
        # under its agency's heading, told from a fund's subtotal by the subtotal's closing "FUND"
        figure_rows = [l for l in left.splitlines() if re.search(r"\d\s*$", l) and re.match(r"^\s*[A-Z]", l)]
        code_rows = [l for l in figure_rows if re.match(r"^\s*[A-Z]{3}\s+(?:\d{4}\s+)?[A-Z]", l)]
        # a few names that open with an agency's initials ("DOA DATA CENTER CHARGES") do not make a page coded
        plain = not coded and not uncoded and len(code_rows) * 2 < len(figure_rows)
        for line in left[left.index("AGY" if coded else "AUTHORITY") :].splitlines()[1:]:
            m = _ROW.match(line) if coded else None
            if not line.strip() or (fund_statement and re.match(r"\s*(?:See accompanying notes|\d+\s*$)", line)):
                continue  # the page's foot: a group's headings run on over it
            was_head, last_head = last_head, False
            o = None if coded else _ROW_OLD.match(line)
            if o and _FIG_RE.match(line.split()[-1]) and (o[2] or not (uncoded or plain)):
                # the same groups as a coded row: no BFY or APCAT
                m = [None, o[1], None, o[2], None, o[3]]
            if m:
                # the figures are the line's last two cells, set apart by wide gaps; a name may end in a number ("IMPROVE
                # SR 90", "SR 347-")
                cells = re.split(r"\s{3,}", m[5].strip())
                figs = [c for c in cells[-len(left_cols) :] if _FIG_RE.match(c.replace(" ", ""))]
                placed = _placed(line, col_ends) if len(figs) != len(left_cols) else None
                if placed:
                    # a cell left blank ("DFA 2047 INTERPRETER-CERT AND LICENSURE FY04-05   305,935   -", no capital
                    # figure, FY2012): each figure is under the column its right edge is under, and the name is the
                    # text before the first figure (not "FY04-05" read as one)
                    figs, first = placed
                    name = line[line.index(m[5]) : first].strip()
                else:
                    if len(figs) != len(left_cols):
                        figs = m[5].split()[-len(left_cols) :]
                    name = (
                        m[5].strip()[: m[5].strip().rfind(cells[-len(left_cols)])].strip()
                        if len(cells) > len(left_cols)
                        else " ".join(m[5].split()[: -len(left_cols)])
                    )
                name = re.sub(r"\s{3,}.*$", "", name)  # a figure cell the split left on the name
                if m[1]:  # a line with its agency code (FY2009 on)
                    if agency_codes[0] != agency:
                        agency_codes = (agency, set())
                    if pending_fund is not None and agency_codes[1] and m[1] not in agency_codes[1]:
                        agency, division, open_agency = pending_fund, None, True  # another agency's heading after all
                        agency_codes = (agency, set())
                    pending_fund = None
                    agency_codes[1].add(m[1])
                lefts.append({"kind": "line", "agency_code": m[1], "bfy": int(m[2]) if m[2] else None, "fund": m[3], "code": m[4], "name": name,
                              "figs": figs, "agency": agency, "division": division, "function": function})  # fmt: skip
                if fund_statement:
                    groups.line(lefts[-1])
            elif (
                (cells := re.split(r"\s{3,}", line.strip()))
                and len(cells) > len(left_cols)
                and all(_FIG_RE.match(c) for c in cells[-len(left_cols) :])
                and not cells[0].isdigit()
            ):
                # a subtotal: an agency's ("TOTAL AGENCY"), a fund's ("CYBER RISK INSURANCE FUND", "TOTAL SCHOOL SAFETY -
                # PROP 301 FUND"), a function's; it takes a line on the facing page too
                name = " ".join(cells[: -len(left_cols)])
                # "TOTAL AGENCY", and a fund's subtotal in FY2009's mixed case ("2030 Total State Highway Fund")
                kind = "total" if name.startswith("TOTAL") else "fund"
                subtotal = re.match(r"(?:\d{4}\s+)?Total\b", name)
                if (
                    kind == "fund"
                    and not coded
                    and not subtotal
                    and (not name.isupper() or (plain and not re.search(r"\bFUNDS?$", name)))
                ):
                    # FY2002-FY2008 print no agency code: an appropriation's name is in mixed case under its agency's
                    # heading, a fund's subtotal in capitals
                    lefts.append({"kind": "line", "agency_code": None, "bfy": None, "fund": None, "code": None,
                                  "name": name, "figs": cells[-len(left_cols) :], "agency": agency,
                                  "division": division, "function": function})  # fmt: skip
                    if fund_statement:
                        groups.line(lefts[-1])
                    continue
                if kind == "total" and (name == "TOTAL AGENCY" or name == f"TOTAL {agency}" or _FUNCTION.match(name[6:])):
                    open_agency, division = False, None
                lefts.append({"kind": kind, "name": name, "figs": cells[-len(left_cols) :], "agency": agency,
                              "division": division, "function": function})  # fmt: skip
                if fund_statement:
                    groups.figures(lefts[-1], name, was_head)
            elif (
                not coded
                and (placed := _placed(line, col_ends))
                and (name := line[: placed[1]].strip())
                and re.search(r"[a-z]{3}", name)
                and not name.startswith("TOTAL")
            ):
                # FY2002-FY2008, an appropriation's line with a cell left blank ("Sierra Vista Campus Building   0   0",
                # no capital figure, FY2002): its figures under their columns; left out, its facing line went to the next
                lefts.append({"kind": "line", "agency_code": None, "bfy": None, "fund": None, "code": None,
                              "name": name, "figs": placed[0], "agency": agency,
                              "division": division, "function": function, "blank_cell": True})  # fmt: skip
                if fund_statement:
                    groups.line(lefts[-1])
            elif line.strip() and not re.search(r"\d", line) and line.strip().isupper():
                # a heading: a function ("GENERAL GOVERNMENT") above its agencies, else an agency's name above its lines
                head = line.strip()
                last_head = True
                if fund_statement:
                    # a function's name ("EDUCATION") may be the last line of a heading wrapped ("STATE EDUCATION FUND FOR
                    # CORRECTIONAL" / "EDUCATION")
                    if _FUNCTION.match(head) and not (was_head and (groups.heads or groups.total is not None)):
                        groups.function()
                    else:
                        groups.heading(head, was_head)
                        agency, division = groups.labels()
                        prev_head = None
                        continue
                state = (agency, division, open_agency)
                if (
                    not (uncoded or plain)
                    and agency
                    and open_agency
                    and (re.search(r"\bFUNDS?\b", head) or pending_fund is not None)
                ):
                    # a fund's heading (or the second line of one wrapped), decided at the agency's next line
                    if not (_FUNCTION.match(head) or head.startswith("TOTAL ")):
                        pending_fund = head
                        prev_head = state
                        continue
                pending_fund = None
                if _FUNCTION.match(head):
                    function, agency, division, open_agency = head, None, None, False
                    state = None  # nothing to undo or extend
                elif head.startswith("TOTAL "):
                    # a total whose figures print on the next line: an agency's ends it, a division's only the division
                    if head == "TOTAL AGENCY" or (agency and head.startswith(f"TOTAL {agency}")) or not division:
                        open_agency = False
                    division = None
                    state = None
                elif (uncoded or plain) and re.search(r"\bFUNDS?$", head):
                    # a fund's heading above its lines, not an agency or a division; one wrapped onto two lines
                    # ("AUGMENTATION AND CONSERVATION" / "ASSISTANCE FUND") makes a division set by the heading just
                    # before it the fund's too, so that is undone (an agency's heading above its fund stays)
                    if prev_head is not None and prev_head[0] == agency:
                        division = prev_head[1]
                elif (uncoded or plain) and re.match(r"(?:AND|OF|&|FOR)\b", head) and prev_head is not None:
                    # the second line of a wrapped name ("SCHOOLS FOR THE DEAF" / "AND THE BLIND")
                    if division:
                        division += " " + head
                    elif agency:
                        agency += " " + head
                elif head == agency:
                    pass  # a fund named for its agency, its first line
                elif uncoded and open_agency:
                    division = head
                elif plain and known:
                    # FY2010: an agency's name as the coded years print it starts that agency (or ends one wrapped
                    # onto two lines, "ARIZONA HEALTH CARE COST" / "CONTAINMENT SYSTEM"); any other heading under an
                    # agency is its division ("FORMULA PROGRAMS")
                    if head in known or any(k.startswith(head + " ") for k in known):
                        agency, division, open_agency = head, None, True  # or the first line of one wrapped
                    elif agency and prev_head is not None and f"{agency} {head}" in known:
                        agency = f"{agency} {head}"
                    elif agency and open_agency:
                        division = head
                    else:
                        agency, division, open_agency = head, None, True
                else:
                    agency, division, open_agency = head, None, True
                prev_head = state
                continue
            elif fund_statement and _FIGS_ONLY.match(line):
                groups.figures(None, None, was_head)  # a total's figures on a line of their own
            prev_head = None  # a row between two headings: the second is not the first's second line
        rights = [m[1].split() for line in right.splitlines() if (m := _FIGS_ONLY.match(line))]
        # the header's own "$" marks and a page number are not rows
        # five columns, or six where the capital outlay appropriations column leads them (capital, other funds)
        width = max((len(r) for r in rights), default=0)
        right_cols = ("capital", *RIGHT) if width == len(RIGHT) + 1 and "capital" not in left_cols else RIGHT
        rights = [r for r in rights if len(r) == len(right_cols)]
        if any(lf.get("blank_cell") for lf in lefts):
            # where a left line has a blank cell its facing row may too ("   2,500,000   2,500,000   0   0", no
            # supplemental figure, FY2002 p. 98): the right page's rows again, each figure under its column
            rights = _right_rows(right, len(right_cols)) or rights
        full = [lf for lf in lefts if not lf.get("blank_cell")]
        if len(full) != len(lefts) and _holding(lefts, rights, left_cols, right_cols) <= _holding(
            full, rights, left_cols, right_cols
        ):
            # a line with a blank cell is read only where more of the page's rows then add up (FY2002 p. 97: the
            # facing page's row for "Sierra Vista Campus Building" had gone to the line below it)
            lefts = full
        for lf in lefts:
            lf.pop("blank_cell", None)
        if len(lefts) != len(rights):
            paired = _realign(lefts, rights, left_cols, right_cols)
            if paired is None:
                skipped.append({"page": i + 1, "statement": statement, "left_rows": len(lefts), "right_rows": len(rights)})
                continue
            lefts, rights, dropped = paired
            # a row one page prints and the other does not (a wrapped name read as a row, a blank line's figures):
            # left out, and said so, where every other row's sums then hold
            skipped.append({"page": i + 1, "statement": statement, "realigned": True, "left_out_of": dropped[0],
                            "left_out": dropped[1]})  # fmt: skip
        for lf, rt in zip(lefts, rights):
            if len(lf["figs"]) != len(left_cols):
                skipped.append({"page": i + 1, "statement": statement, "row": lf["name"], "figures": len(lf["figs"])})
                continue
            fig = {c: _num(v) for c, v in zip(left_cols, lf["figs"])} | {c: _num(v) for c, v in zip(right_cols, rt)}
            fig.setdefault("capital", 0)
            row = {k: v for k, v in lf.items() if k != "figs"} | {"statement": statement, "page": i + 1, **fig}
            row["checks"] = _checks(row)
            rows.append(row)
    _agency_checks(rows)
    _fund_checks(rows)
    _fund_names(rows)
    _fund_headings(rows)
    return rows, skipped


_FUND_TOTAL = re.compile(r"^(?:TOTAL\s+)?(?:\d{4}\s+)?(?P<name>.+?\bFUNDS?)(?:\s+TOTAL)?$", re.I)


_FIG_CELL = re.compile(rf"(?:(?<=\s{{3}})|(?<=^))(?:{_FIG})(?=\s|$)")


def _right_rows(page: str, n: int) -> list[list[str]] | None:
    """A right page's rows of ``n`` figures, a row with one cell blank given "-" there: the columns' right edges are
    the commonest of the rows with all ``n``. None where no column can be found."""
    from collections import Counter

    full = [list(_FIG_CELL.finditer(line)) for line in page.splitlines() if _FIGS_ONLY.match(line)]
    seen: list[Counter] = [Counter() for _ in range(n)]
    for cells in full:
        if len(cells) == n:
            for k, c in enumerate(cells):
                seen[k][c.end()] += 1
    if not all(seen):
        return None
    ends = [c.most_common(1)[0][0] for c in seen]
    out = []
    for cells in full:
        if len(cells) == n:
            out.append([c.group() for c in cells])
        elif len(cells) == n - 1 and all(min(abs(c.end() - e) for e in ends) <= 2 for c in cells):
            row = ["-"] * n
            for c in cells:
                k = min(range(n), key=lambda k: abs(c.end() - ends[k]))
                if row[k] != "-":
                    break
                row[k] = c.group()
            else:
                out.append(row)
    return out


def _holding(lefts: list[dict], rights: list[list[str]], left_cols, right_cols) -> int:
    """How many of a page's lines add up when its left and right rows are paired in order; -1 where the counts differ."""
    if len(lefts) != len(rights):
        return -1
    n = 0
    for lf, rt in zip(lefts, rights):
        if lf["kind"] != "line" or len(lf["figs"]) != len(left_cols):
            continue
        fig = {c: _num(v) for c, v in zip(left_cols, lf["figs"])} | {c: _num(v) for c, v in zip(right_cols, rt)}
        fig.setdefault("capital", 0)
        n += _checks(fig) is None
    return n


def _column_ends(page: str, n: int) -> list[int] | None:
    """Where each of a left page's ``n`` figure columns ends (the figures are set flush right): the commonest right
    edges of the page's lines whose last ``n`` cells are all figures."""
    from collections import Counter

    seen: list[Counter] = [Counter() for _ in range(n)]
    for line in page.splitlines():
        cells = list(_FIG_CELL.finditer(line))
        if len(cells) >= n and re.match(r"^\s*[A-Z]", line) and line[: cells[-n].start()].strip():
            for k, c in enumerate(cells[-n:]):
                seen[k][c.end()] += 1
    if not all(seen):
        return None
    return [c.most_common(1)[0][0] for c in seen]


def _placed(line: str, ends: list[int] | None) -> tuple[list[str], int] | None:
    """A line's figures where one cell is left blank: each under the column whose right edge its own is nearest (two
    characters at most), a blank cell counted as none ("-"); and where the first of them starts. None where a figure
    is under no column, or two under one."""
    if not ends:
        return None
    cells = [c for c in _FIG_CELL.finditer(line) if c.start() > 0 and line[: c.start()].strip()]
    cells = [c for c in cells if min(abs(c.end() - e) for e in ends) <= 2]
    if not cells or len(cells) >= len(ends):
        return None
    figs = ["-"] * len(ends)
    for c in cells:
        k = min(range(len(ends)), key=lambda k: abs(c.end() - ends[k]))
        if figs[k] != "-":
            return None
        figs[k] = c.group()
    return figs, cells[0].start()


def _fund_names(rows: list[dict]) -> None:
    """Each line's fund, where the statement prints its number: the number, with the name of the fund's subtotal that
    follows its lines when every line since the last subtotal has that one number ("1107" + "PERSONNEL DIVISION FUND
    TOTAL" -> "1107 PERSONNEL DIVISION FUND"). Lines with no number (most reports to FY2008) get none: their subtotals
    cannot be told from an appropriation named for a fund ("CASH TRANSFER TO GENERAL FUND")."""
    pending: list[dict] = []
    for r in rows:
        if r["kind"] == "line":
            pending.append(r)
            if r.get("fund"):
                r["fund_name"] = r["fund"]
            continue
        nums = {p.get("fund") for p in pending}
        m = _FUND_TOTAL.match(r["name"].strip())
        name = m.group("name").upper() if m else None
        if (
            name
            and len(nums) == 1
            and None not in nums
            and not re.match(r"(?:TOTAL|CASH|TRANSFER)\b", name)
            and re.search(r"\bFUNDS?\s+TOTAL$|^TOTAL\b", r["name"].strip(), re.I)
        ):
            num = next(iter(nums))
            name = re.sub(rf"^{num}\s+", "", name)
            for p in pending:
                p["fund_name"] = f"{num} {name}"
        pending = []


def _fund_headings(rows: list[dict]) -> None:
    """A coded line whose agency heading is its own fund's name ("STATE LOTTERY FUND" over "LOA 2122 ..." lines, FY2013's
    enterprise funds, which print no agency's name): no agency, rather than the fund as one. Its agency code still
    says which agency it is."""
    for r in rows:
        if r["kind"] == "line" and r.get("agency_code") and r.get("fund_name") and r["agency"]:
            if re.sub(r"^\d{4}\s+", "", r["fund_name"]) == r["agency"]:
                r["agency"] = r["division"] = None
                r["label_basis"] = "the heading names the line's fund, not its agency"


def _realign(lefts, rights, left_cols, right_cols):
    """Two pages up to four rows apart: the pairing that leaves out rows of the longer page only, in order, and under
    which the most rows' own sums hold (carry-in + general + capital + supplemental = net = expended + lapsed +
    carry-out), taken only where all but at most one of the paired lines then hold. Returns (lefts, rights,
    ("left" or "right", what was left out, "; "-joined)) or None."""
    gap = len(lefts) - len(rights)
    if gap == 0 or abs(gap) > 4:
        return None

    def holds(lf, rt):
        if len(lf["figs"]) != len(left_cols) or len(rt) != len(right_cols):
            return False
        f = {c: _num(v) for c, v in zip(left_cols, lf["figs"])} | {c: _num(v) for c, v in zip(right_cols, rt)}
        f.setdefault("capital", 0)
        parts = f["carry_in"] + f["general"] + f["capital"] + f["supplemental"]
        return abs(parts - f["net"]) <= 1 and abs(f["expended"] + f["lapsed"] + f["carry_out"] - f["net"]) <= 1

    longer, shorter = (lefts, rights) if gap > 0 else (rights, lefts)
    n, m, k = len(longer), len(shorter), abs(gap)
    pair = (lambda a, b: holds(longer[a], shorter[b])) if gap > 0 else (lambda a, b: holds(shorter[b], longer[a]))
    # best[a][b]: the most holding pairs over longer[:a] and shorter[:b], every shorter row paired
    neg = -1
    best = [[neg] * (m + 1) for _ in range(n + 1)]
    best[0][0] = 0
    for a in range(n + 1):
        for b in range(m + 1):
            if best[a][b] == neg:
                continue
            if a < n and a - b < k:  # leave out longer[a]
                best[a + 1][b] = max(best[a + 1][b], best[a][b])
            if a < n and b < m:
                v = best[a][b] + pair(a, b)
                best[a + 1][b + 1] = max(best[a + 1][b + 1], v)
    if best[n][m] < m - 1:
        return None
    # walk back for the rows left out
    a, b, out = n, m, []
    while a > 0:
        if b > 0 and best[a][b] == best[a - 1][b - 1] + pair(a - 1, b - 1) and best[a - 1][b - 1] != neg:
            a, b = a - 1, b - 1
        else:
            out.append(a - 1)
            a -= 1
    keep = [x for idx, x in enumerate(longer) if idx not in out]
    gone = "; ".join((longer[x]["name"] if gap > 0 else " ".join(longer[x])) for x in sorted(out))
    return (keep, rights, ("left", gone)) if gap > 0 else (lefts, keep, ("right", gone))


def _checks(r: dict) -> str | None:
    """The report's own sums on one line: net appropriations are the carry-in, general, capital and supplemental
    together; and they are spent, lapsed or carried out."""
    parts = r["carry_in"] + r["general"] + r["capital"] + r["supplemental"]
    used = r["expended"] + r["lapsed"] + r["carry_out"]
    off = []
    if parts != r["net"]:
        off.append(f"carry-in + general + capital + supplemental {parts:,} is not net {r['net']:,}")
    if used != r["net"]:
        off.append(f"expended + lapsed + carry-out {used:,} is not net {r['net']:,}")
    # a dollar's difference is the printed report's own rounding (its figures are rounded from cents)
    if off and abs(parts - r["net"]) <= 1 and abs(used - r["net"]) <= 1:
        return "rounding: " + "; ".join(off)
    return "; ".join(off) or None


def _capitals_lines(total: dict, lines: list[dict], capitals: list[dict], cols: tuple) -> list[dict]:
    """The rows in capitals under an agency, read as fund subtotals, that are its appropriations ("G.I.T.E.M.",
    "ENSCO", "DERS JOBS" in FY2002-FY2008, which print no agency codes; "GENERAL FUND TRANSFER TO AGENCY FUND", "MILITARY
    FAMILY RELIEF FUND" in FY2010's capitals): the fewest of them, three at most, with which
    the agency's lines add to its total exactly in every column. A fund's subtotal counted so would count its lines
    twice; the wrapped second line of a fund's name ("FAMILIES BLOCK GRANT") is no appropriation either."""
    from itertools import combinations

    want = {c: total[c] - sum(x[c] for x in lines) for c in cols}
    for n in range(1, min(3, len(capitals)) + 1):
        for pick in combinations(capitals, n):
            if all(sum(x[c] for x in pick) == want[c] for c in cols):
                return list(pick)
    return []


def _as_printed(lines: list[dict], total: str) -> None:
    """Lines that add to their printed total column by column, each as read: a line whose own sums do not hold is
    printed so (FY2009 Game and Fish, "Facility Improvements 02/03": net 5, nothing spent, lapsed or carried out, the
    fund's subtotal 15 apart the same way), not misread."""
    for x in lines:
        if x["checks"] and not x["checks"].startswith(PASSING):
            x["checks"] = f"note: as printed, {total} holding with it: {x['checks']}"


def _fund_checks(rows: list[dict]) -> None:
    """A fund's subtotal ("2027 Total Game And Fish Fund", "TOTAL CAPITAL IMPROVEMENT FUND") that its lines since the
    last subtotal add to, column by column: those lines are as printed (``_as_printed``)."""
    cols = ("carry_in", "general", "capital", *RIGHT)
    lines: list[dict] = []
    for r in rows:
        if lines and (r["agency"], r["statement"]) != (lines[-1]["agency"], lines[-1]["statement"]):
            lines = []
        if r["kind"] == "line":
            lines.append(r)
            continue
        # each line is rounded from cents: a dollar a line at most apart is the report's rounding
        if r["kind"] in ("fund", "total") and lines and all(abs(sum(x[c] for x in lines) - r[c]) <= len(lines) for c in cols):
            _as_printed(lines, "the fund's subtotal")
        lines = []


def _agency_checks(rows: list[dict]) -> None:
    """Each agency total equals its lines' sums, column by column; a total that does not is marked."""
    cols = ("carry_in", "general", "capital", *RIGHT)
    lines: list[dict] = []
    capitals: list[dict] = []  # rows read as a fund's subtotal since the agency's first line: maybe its lines
    for r in rows:
        # another agency's lines start a new sum: a total the page realignment left out (FY2008 p. 45, Corrections') must
        # not count its agency's lines against the next agency's total
        if lines and (r["agency"], r["statement"]) != (lines[-1]["agency"], lines[-1]["statement"]):
            lines, capitals = [], []
        if r["kind"] == "line":
            lines.append(r)
            continue
        if r["kind"] == "fund" and not r.get("agency_code"):
            capitals.append(r)
        if r["name"] == "TOTAL AGENCY" and lines:
            if any(sum(x[c] for x in lines) != r[c] for c in cols) and (found := _capitals_lines(r, lines, capitals, cols)):
                for x in found:
                    x["kind"] = "line"
                    for k in ("agency_code", "bfy", "fund", "code"):  # a line's keys, which a subtotal's row lacks
                        x.setdefault(k, None)
                    x["checks"] = "; ".join(
                        filter(
                            None,
                            [
                                x["checks"],
                                "note: a row in capitals read as an appropriation, the agency's total holding only with it",
                            ],
                        )
                    )
                lines = lines + found
            diff = {c: r[c] - sum(x[c] for x in lines) for c in cols if sum(x[c] for x in lines) != r[c]}
            if not diff:
                _as_printed(lines, "the agency's total")
            if diff:
                # each line is rounded from cents: a dollar a line at most is the report's rounding, not a misread
                said = ", ".join(f"{c} by {d:+,}" for c, d in diff.items())
                note = (f"rounding: lines differ from the total in {said}" if all(abs(d) <= len(lines) for d in diff.values())
                        else f"lines do not add to the total in {said}")  # fmt: skip
                r["checks"] = "; ".join(filter(None, [r["checks"], note]))
            lines, capitals = [], []


def _failing(rows: list[dict], skipped: list[dict]) -> list[dict]:
    """The agency totals its lines do not add to, each marked ``reader_limit`` where one of the agency's pages is one
    the reader left out or realigned (the lines it lacks are the reader's, not the report's)."""
    # a page that dropped money: what it left out is a line (its name, its figures), not a row of zeros ("0 0 0 0 0":
    # nothing missing from the sums, FY2008 DES p23)
    off = {s["page"] for s in skipped if not re.fullmatch(r"[0\s,.-]+", str(s.get("left_out") or "x"))}
    pages: dict[tuple, set] = {}
    for r in rows:
        pages.setdefault((r["agency"], r["statement"]), set()).add(r["page"])
    return [
        {"agency": r["agency"], "statement": r["statement"], "page": r["page"], "checks": r["checks"],
         "reader_limit": bool(pages.get((r["agency"], r["statement"]), {r["page"]}) & off)}
        for r in rows
        if r["kind"] == "total" and r["name"] == "TOTAL AGENCY" and r["checks"] and "lines do not add" in r["checks"]
    ]  # fmt: skip


def render(rows: list[dict], skipped: list[dict], fiscal_year: int, source: dict) -> str:
    failing = _failing(rows, skipped)
    fm = {
        "kind": "afr",
        "fiscal_year": fiscal_year,
        "lines": sum(r["kind"] == "line" for r in rows),
        "checked": sum(r["kind"] == "line" and (not r["checks"] or r["checks"].startswith(PASSING)) for r in rows),
        "statements": sorted({r["statement"] for r in rows}),
        "skipped_pages": json.dumps(skipped),
        # an agency total its lines do not add to: kept here, the table holding lines only; those on a page the reader
        # left out or realigned are its own limit, counted apart from the report's real misses
        "agency_totals_failing": json.dumps(failing),
        "agency_totals_failing_real": sum(not f["reader_limit"] for f in failing),
        "agency_totals_failing_reader_limit": sum(f["reader_limit"] for f in failing),
        # the other funds' groups of FY2002-FY2008 whose total differs from their headings, and what was kept
        "agency_checks": json.dumps(
            [{"page": r["page"], "total": r.get("total_of"), "check": r["agency_check"]} for r in rows if r.get("agency_check")]
        ),  # fmt: skip
        **source,
    }
    out = [
        frontmatter.dump(fm),
        f"The appropriation lines of the State of Arizona's Annual Financial Report for the fiscal year ended June 30, "
        f"{fiscal_year} (Legal Budgetary Basis), as the General Accounting Office printed its Statements of "
        "Expenditures - Appropriation to Actual (`azlex_tools.finance.afr`). Figures are as printed; `checks` says where a "
        "line's own sums or an agency total do not hold.",
        "",
        "| statement | function | agency | division | agency code | bfy | code | name | carry in | general | capital | "
        "supplemental | net | expended | lapsed | carry out | page | checks | fund |",
        "|---|---|---|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for r in rows:
        if r["kind"] != "line":
            continue
        cells = [r["statement"], r["function"] or "", r["agency"] or "", r.get("division") or "", r["agency_code"] or "", str(r["bfy"] or ""), r["code"] or "",
                 r["name"].replace("|", "/"), *(str(r[c]) for c in ("carry_in", "general", "capital", *RIGHT)),
                 str(r["page"]), r["checks"] or "", (r.get("fund_name") or "").replace("|", "/")]  # fmt: skip
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--fiscal-year", type=int, required=True)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--log", type=Path, default=Path("data/research/gao/files.jsonl"))
    args = ap.parse_args(argv)
    source = {}
    if args.log.exists():
        for line in args.log.read_text().splitlines():
            r = json.loads(line) if line.strip() else {}
            if r.get("file") and Path(r["file"]) == args.pdf:
                source = {"source_url": r["url"], "wayback_url": r["wayback_url"], "sha256": r["sha256"]}
    rows, skipped = read(args.pdf, known_agencies(args.out, skip=args.fiscal_year))
    lines = [r for r in rows if r["kind"] == "line"]
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"afr-fy{args.fiscal_year}.md").write_text(render(rows, skipped, args.fiscal_year, source), encoding="utf-8")
    bad = [r for r in rows if r["checks"]]
    totals = sum(r["kind"] == "total" and "lines do not add" in (r["checks"] or "") for r in rows)
    print(f"FY{args.fiscal_year}: {len(lines)} lines, {sum(not r['checks'] for r in lines)} checked, "
          f"{len(bad)} rows failing a check ({totals} agency totals), {len(skipped)} pages or rows skipped",
          file=sys.stderr)  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
