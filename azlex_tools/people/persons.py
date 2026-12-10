"""One row per person across the legislatures' rosters: each legislature's members collapsed to one entry per
person, then linked to the same person in the legislatures before.

A member's rows in one legislature (one per session that printed a roster, and two forms of one name such as
"Javan D. Mesnard" / "MESNARD, J.D" with the same home) are one entry. An entry is linked to its best match in the
four legislatures before (or in the other chamber of its own) when the names are compatible (initials, "Wm."
for William, a nickname or a quoted one, a surname a letter apart) and the evidence adds up: the same name in
full counts 3, the same home 2, the same county 1, the same district within one districting plan 2 in the same chamber, 1 across (numbers are
reassigned at each redistricting); at least 3, one more after a gap of over two legislatures, which a name no
one else bore in the years between supplies. Two different candidates equally good leave the entry unlinked.
"Mrs. W. G. Rosenbaum" (Polly Rosenbaum, in her late husband's seat under his name, 1949) is never linked to "W.
G. Rosenbaum", nor a "Jr." to a "Sr.".

Measured against Open States' people records (comparison only, 2009 on), every pair of one person's entries is
linked and one pair Open States holds as two people (its own two records of one senator); before 2009 the links
are this evidence alone (against Wikidata, 24 of a 97-link sample confirmed, none contradicted, the rest absent
from it).
"""

from __future__ import annotations

import collections
import difflib
import re
import sqlite3
import unicodedata
from pathlib import Path
from typing import cast

from azlex.sessions import ordinal as _ordinal

ABBR = {
    "wm": "william",
    "chas": "charles",
    "jas": "james",
    "geo": "george",
    "thos": "thomas",
    "jos": "joseph",
    "benj": "benjamin",
    "robt": "robert",
    "saml": "samuel",
    "danl": "daniel",
    "edw": "edward",
    "jno": "john",
    "alex": "alexander",
    "fredk": "frederick",
    "wml": "william",
}
NICK = {
    "bill": "william",
    "will": "william",
    "billy": "william",
    "bob": "robert",
    "rob": "robert",
    "bobby": "robert",
    "jim": "james",
    "jimmy": "james",
    "tom": "thomas",
    "tommy": "thomas",
    "dick": "richard",
    "rick": "richard",
    "rich": "richard",
    "mike": "michael",
    "dave": "david",
    "dan": "daniel",
    "danny": "daniel",
    "joe": "joseph",
    "ed": "edward",
    "eddie": "edward",
    "ted": "edward",
    "chuck": "charles",
    "charlie": "charles",
    "ken": "kenneth",
    "kenny": "kenneth",
    "steve": "steven",
    "stephen": "steven",
    "tony": "anthony",
    "andy": "andrew",
    "pat": "patrick",
    "larry": "lawrence",
    "jerry": "gerald",
    "don": "donald",
    "ron": "ronald",
    "ray": "raymond",
    "sam": "samuel",
    "al": "albert",
    "fred": "frederick",
    "frank": "francis",
    "hank": "henry",
    "harry": "henry",
    "jack": "john",
    "johnny": "john",
    "jon": "john",
    "matt": "matthew",
    "chris": "christopher",
    "nick": "nicholas",
    "greg": "gregory",
    "jeff": "jeffrey",
    "doug": "douglas",
    "phil": "phillip",
    "philip": "phillip",
    "kate": "katherine",
    "kathy": "katherine",
    "cathy": "catherine",
    "debbie": "deborah",
    "deb": "deborah",
    "sue": "susan",
    "liz": "elizabeth",
    "beth": "elizabeth",
    "betty": "elizabeth",
    "becky": "rebecca",
    "vicki": "victoria",
    "vince": "vincent",
}
DROP = {
    "mrs",
    "miss",
    "mr",
    "dr",
    "judge",
    "jr",
    "sr",
    "ii",
    "iii",
    "iv",
    "hon",
    "rev",
    "ir",
    "ji",
    "jt",
}  # "Ir", "Ji", "Jt": Jr as read


def fold(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'")  # "O’Connor" is O'Connor
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ,'-]|(?<![a-z])'|'(?![a-z])", " ", s)  # an apostrophe within a name ("O'Connor"), not a stray quote


def nicknames(printed: str) -> tuple[str, ...]:
    """The quoted nicknames of a printed name ('Denise "Mitzi" Epstein', 'Javen "J.D." Mesnard'): "jd" for "J.D."."""
    return tuple(re.sub(r"[^a-z]", "", fold(q)) for q in re.findall(r"[\"“”]([^\"“”]+)[\"“”]", printed) if q.strip())


def bracketed(printed: str) -> set[str]:
    """One word in brackets ("W. I. (Ike) Lowry"), not an office or a note ("(Speaker)", "(Resigned)"): a nickname,
    though not one to read as a given name ("J. H. (Hubert) Smith" is not "A. H." going by his middle name)."""
    skip = {"Speaker", "President", "Mrs", "Resigned", "Deceased", "Appointed", "Elected", "Replacing"}
    return {q.lower() for q in re.findall(r"\(([A-Z][a-z]+)\)", printed) if q not in skip}


def formers(printed: str) -> set[str]:
    """A surname the member went by before, as the roster notes it ("Rachel Keshel (formerly Jones)", 2025)."""
    return {fold(x).strip("'-") for x in re.findall(r"\(\s*(?:formerly|n[ée]e)\s+([A-Za-z'\-]+)\s*\)", printed, re.I)}


def parse_name(printed: str) -> tuple[str, tuple[str, ...]] | None:
    """(surname, given names) of a printed name in either order ("Ableser, Eddie", "Don C. Babbitt")."""
    n = re.sub(r"[\"“”][^\"“”]*[\"“”]|\([^)]*\)", " ", printed)
    n = re.sub(r"\b([A-Z])\1\.", r"\1.", n)  # "WW. B. Mattice", "HH. J. Valentine": an initial read twice
    n = re.sub(r"\b([A-Z]) ([a-z]{3,})\b", r"\1\2", n)  # "W arner B. Mattice": a name read apart
    n = fold(n)
    sur, given = n.split(",", 1) if "," in n else (n, "")
    if len(sur.split()) > 1 and not [w for w in re.split(r"[\s.,]+", given) if w and w.strip("'-") not in DROP]:
        n = sur  # "Joe Haldiman, Jr", "Bridgie M. Porter, Mrs": only a suffix or a title after the comma
    if "," in n:
        sur, given = n.split(",", 1)
        words = [w for w in re.split(r"[\s.,]+", given) if w and w.strip("'-") not in DROP]
        sur_words = [w for w in sur.split() if w not in DROP]
        if not sur_words:
            return None
        sur = sur_words[-1]
    else:
        words = [w for w in re.split(r"[\s.]+", n) if w and w.strip("'-") not in DROP]
        if len(words) < 2:
            return None
        sur, words = words[-1], words[:-1]
    given = tuple(ABBR.get(w, w) for w in words)
    return sur.strip("'-"), given


def given_ok(a: tuple[str, ...], b: tuple[str, ...]) -> bool:
    """Given names compatible: the first agree (as names, nicknames or initials), and any later ones don't clash."""
    if not a or not b:
        return True
    canon = lambda w: NICK.get(w, w)

    def same(x: str, y: str) -> bool:
        if len(x) == 1 or len(y) == 1:
            return x[0] == y[0]
        return canon(x) == canon(y) or x.startswith(y) or y.startswith(x) or misread(x, y)

    if same(a[0], b[0]):
        # a middle initial the OCR misread for another ("Hubert O."/"Hubert D." Merryweather, "Philemon C."/"G."
        # Steinel, "W. I."/"W. L." Lowry); never the first
        rest = all(same(x, y) or (len(x) == len(y) == 1 and frozenset(x + y) in INITIALS) for x, y in zip(a[1:], b[1:]))
        return rest
    # one side goes by the middle name ("J. Breck Richardson" / "Breck Richardson"), or the name it goes by is
    # printed after the initials ("Rosenbaum, E. C. Polly" / "Rosenbaum, Polly")
    # but a middle initial is not a spelled-out first name on the other side: "Sandra D." is not "Donald"
    by_middle = lambda x, y: len(x) > 1 and same(x[1], y[0]) and (len(x[1]) > 1 or len(x[0]) == 1 or len(y[0]) == 1)
    if by_middle(a, b) or by_middle(b, a):
        return True
    return (len(b[0]) > 1 and b[0] in a[1:]) or (len(a[0]) > 1 and a[0] in b[1:])


INITIALS = {frozenset(p) for p in ("od", "cg", "il")}  # initials the OCR takes for one another
# letters the OCR takes for one another ("Willlam" for William, 1955)
CONFUSED = {frozenset(p) for p in ("il", "lt", "it", "ce", "nu", "nr", "hb")}


def misread(x: str, y: str) -> bool:
    """A spelled-out given name with one letter misread: the same length, five letters or more, one letter apart,
    and that letter one the OCR confuses. (Not "Louise" for "Louis", nor "Marie" for "Mario".)"""
    if len(x) != len(y) or len(x) < 5:
        return False
    diff = [frozenset((p, q)) for p, q in zip(x, y) if p != q]
    return len(diff) == 1 and diff[0] in CONFUSED


def edit1(a: str, b: str) -> bool:
    """Surnames the same, or a letter apart in a long one (an OCR misreading), or two letters next to each other
    swapped ("LIGOURI" in the 2024 volume's roster for Sarah Liguori)."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1 or min(len(a), len(b)) < 6:
        return False
    diff = [i for i, (p, q) in enumerate(zip(a, b)) if p != q]
    if len(a) == len(b) and len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]:
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.9


def legislature(slug: str) -> int | None:
    m = re.match(r"(\d+)(?:st|nd|rd|th)-legislature-", slug)
    return int(m.group(1)) if m else None


# redistricting plans: a district number means the same seat only within one plan
PLANS = [(1, 27), (28, 30), (31, 35), (36, 40), (41, 45), (46, 50), (51, 55), (56, 99)]


def plan(leg: int) -> int:
    return next(i for i, (a, b) in enumerate(PLANS) if a <= leg <= b)


def load(con: sqlite3.Connection) -> list[dict]:
    """One entry per (legislature, chamber, person as named), its member rows collapsed."""
    ents: dict[tuple, dict] = {}
    for mid, slug, ch, name, district, counties, home in con.execute(
        "SELECT id, session_slug, chamber, name, district, counties, home FROM members"
    ):
        leg = legislature(slug)
        pn = parse_name(name)
        if leg is None or not pn:
            continue
        # namesakes in one chamber (two "J. Smith"s) are apart by home or county
        key = (leg, ch, pn[0], pn[1], fold(home or counties or "").strip())
        e = ents.setdefault(
            key,
            {
                "leg": leg,
                "chamber": ch,
                "sur": pn[0],
                "given": pn[1],
                "names": set(),
                "rows": [],
                "homes": set(),
                "counties": set(),
                "districts": set(),
            },
        )
        e["names"].add(name)
        e.setdefault("nicks", set()).update(nicknames(name))
        e.setdefault("bracketed", set()).update(bracketed(name))
        e.setdefault("formers", set()).update(formers(name))
        e.setdefault("forms", set()).add(pn[1])  # each form of the name, kept when two entries are joined as one
        e["mrs"] = e.get("mrs", False) or bool(re.search(r"\bMrs\b\.?", name))
        if suf := re.search(r"\b(Jr|Sr|II|III|IV)\b\.?", name):
            e.setdefault("suffix", set()).add(suf.group(1).lower())
        e["rows"].append(mid)
        e.setdefault("slugs", set()).add(slug)
        if home:
            e["homes"].add(home_key(home))
        for c in (counties or "").split(","):
            if c.strip():
                e["counties"].add(c.strip().lower())
        if district is not None:
            e["districts"].add(district)
    apart = changed_pairs(con)
    for e in ents.values():
        e["apart"] = {x for r in e["rows"] for x in apart.get(r, ())}
    # one legislature, one chamber: two forms of one name ("Javan D. Mesnard" / "MESNARD, J.D") with the same home
    out: list[dict] = []
    for e in sorted(ents.values(), key=lambda e: (e["leg"], e["chamber"], e["sur"])):
        twin = next(
            (
                o
                for o in out[::-1][:12]
                if o["leg"] == e["leg"]
                and o["chamber"] == e["chamber"]
                and not kept_apart(o, e)
                and names_ok(o, e)
                and (
                    same_home(o, e)
                    or o["districts"] & e["districts"]  # "Ahwatukee" in one session's roster, "Phoenix" in the other's
                    or (o["counties"] & e["counties"] and not o["homes"] and not e["homes"])
                    # the whole name alike and spelled out, one session's roster without the home ("Bert J. Colter",
                    # "Springerville" in one session of 1961-1962 and none in the other)
                    or (
                        (o["sur"], o["given"]) == (e["sur"], e["given"])
                        and any(len(g) > 1 for g in e["given"])
                        and (
                            (not o["homes"] or not e["homes"])
                            # or one session's roster with the home misread ("Stan Turley", Mesa, "MESE", "VS",
                            # 1965-1966): that entry is a single row
                            or (o["counties"] & e["counties"] and min(len(o["rows"]), len(e["rows"])) == 1)
                        )
                        and (o["counties"] & e["counties"] or not o["counties"] or not e["counties"])
                    )
                )
            ),
            None,
        )
        if twin:
            for k in (
                "names",
                "rows",
                "homes",
                "counties",
                "districts",
                "nicks",
                "bracketed",
                "forms",
                "formers",
                "apart",
                "slugs",
            ):
                twin.setdefault(k, set() if k != "rows" else [])
                twin[k] = twin[k] | e.get(k, set()) if k != "rows" else twin[k] + e["rows"]
            if len(e["given"]) > len(twin["given"]):
                twin["given"] = e["given"]
        else:
            out.append(e)
    return join_misread(out)


def misread_twin(a: dict, b: dict) -> bool:
    """Two entries of one legislature and chamber that are one member, the first given name of one misread past what
    ``names_ok`` allows ("LT A ROSOK" for I. A. Rosok, 1948 7th special session; "Bhrier T. Burson" for Elmer T.
    Burson, 1963 1st special session): the same seat in the legislature's other sessions, so the surname spelled
    alike, the later given names alike, the same county and home, never in the same session (a member is listed
    once a session), and not two people a recorded change names. ``join_misread`` also wants no other entry of the
    surname in that legislature's chamber."""
    return (
        a["leg"] == b["leg"]
        and a["chamber"] == b["chamber"]
        and a["sur"] == b["sur"]
        and len(a["given"]) == len(b["given"]) >= 2
        and a["given"][1:] == b["given"][1:]
        and bool(a["counties"])
        and a["counties"] == b["counties"]
        and bool(same_home(a, b))
        and not (a.get("slugs", set()) & b.get("slugs", set()))
        and (a.get("suffix") or set()) == (b.get("suffix") or set())
        and a.get("mrs", False) == b.get("mrs", False)
        and not kept_apart(a, b)
    )


def join_misread(ents: list[dict]) -> list[dict]:
    """Each pair of entries that are one member read two ways (``misread_twin``), where they are the only two entries of
    the surname in that legislature's chamber, joined as one: the rows, homes and seats together; the names, given names,
    nicknames and forms the other entry's (a misread name is neither the person's shown name nor a form to link others
    by; the row keeps its printed name)."""
    by = collections.defaultdict(list)
    for e in ents:
        by[(e["leg"], e["chamber"], e["sur"])].append(e)
    gone: set[int] = set()
    for group in by.values():
        if len(group) != 2 or not misread_twin(*group):
            continue
        # the entry of more sessions keeps its names (the one the other sessions print alike)
        keep, other = sorted(group, key=lambda e: (-len(e.get("slugs", ())), -len(e["rows"])))
        why = (
            f"one member read two ways: {' / '.join(sorted(other['names']))} in the seat"
            f" {', '.join(sorted(c.title() for c in keep['counties']))}, {', '.join(sorted(h.title() for h in same_home(keep, other)))}"
            f" that {' / '.join(sorted(keep['names']))} holds in the legislature's other sessions"
        )
        keep["misread"] = {**keep.get("misread", {}), **dict.fromkeys(other["rows"], why)}
        for k in ("homes", "counties", "districts", "apart", "slugs"):
            keep[k] = keep.get(k, set()) | other.get(k, set())
        keep["rows"] = keep["rows"] + other["rows"]
        gone.add(id(other))
    return [e for e in ents if id(e) not in gone]


def changed_pairs(con: sqlite3.Connection) -> dict[int, set[int]]:
    """Member rows a recorded change (``member_changes``) names as the one who left a seat and the one who succeeded:
    two people, whatever their names ("M. J. Francis", died 1931, and "Mrs. Mary Francis", his widow, in his seat).
    Each row's other side; none where the index has no member_changes yet (a test's)."""
    out: dict[int, set[int]] = collections.defaultdict(set)
    try:
        rows = con.execute(
            "SELECT left_member_id, successor_member_id FROM member_changes"
            " WHERE left_member_id IS NOT NULL AND successor_member_id IS NOT NULL"
        ).fetchall()
    except sqlite3.OperationalError:
        return out
    for a, b in rows:
        if a != b:
            out[a].add(b)
            out[b].add(a)
    return out


def kept_apart(a: dict, b: dict) -> bool:
    """Two entries a recorded change names as the leaver and the successor (``changed_pairs``): never one person."""
    return bool(a.get("apart", set()) & set(b["rows"]) or b.get("apart", set()) & set(a["rows"]))


def givens(e: dict) -> list[tuple[str, ...]]:
    """An entry's given names, and each nickname as a given name ("Mitzi" for Denise; "J.D." as "j", "d")."""
    out = [e["given"], *sorted(e.get("forms", set()) - {e["given"]})]  # "M. A. (Moe)" joined with "M. O. (Moe)"
    for n in e.get("nicks") or ():
        out.append((n,) if len(n) > 2 else tuple(n))
    return out


def home_key(home: str) -> str:
    """A home as compared: its letters, the OCR's stray marks and leading scraps dropped ("Co Phoenix", "Ji Phoenix",
    "Box Yuma", "zGlendale" as Phoenix, Yuma, glendale)."""
    words = [re.sub(r"[^a-z]", "", w) for w in fold(home).split()]
    words = [w for w in words if w]
    while len(words) > 1 and (len(words[0]) <= 2 or words[0] == "box"):
        words = words[1:]
    return " ".join(words)


def _home_like(x: str, y: str) -> bool:
    if x == y:
        return True
    if min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x)):
        return True  # cut short: "scot" for Scottsdale
    if min(len(x), len(y)) >= 5 and difflib.SequenceMatcher(None, x, y).ratio() >= 0.8:
        return True  # a letter misread: "lucson", "gloobe", "zglendale"
    return False


def same_home(a: dict, b: dict) -> set[str]:
    """The homes two entries share, a home the OCR cut short or misread a letter of counting as the same."""
    return {max(x, y, key=len) for x in a["homes"] for y in b["homes"] if _home_like(x, y)}


def names_ok(a: dict, b: dict) -> bool:
    # "Mrs. W. G. Rosenbaum" (Polly Rosenbaum, 1949) is not "W. G. Rosenbaum": a widow in her husband's seat, under his name
    # (by initials only: "Mrs. Edwynne C. Rosenbaum", her own name, is the "Edwynne C. Rosenbaum" of 1953)
    if a.get("mrs", False) != b.get("mrs", False):
        wife = a if a.get("mrs") else b
        if all(len(g) == 1 for g in wife["given"]):
            return False
    # a father and son: "Jr." against "Sr." (or "II" against none is allowed: the suffix is often left off)
    sa, sb = a.get("suffix") or set(), b.get("suffix") or set()
    if sa and sb and not sa & sb:
        return False
    # the surname, or one the member went by before ("Rachel Keshel (formerly Jones)")
    # a short surname a letter misread ("Leski" for Lesko, 2009) where the first name, spelled out, is the same
    short = (
        len(a["sur"]) == len(b["sur"]) == 5
        and sum(p != q for p, q in zip(a["sur"], b["sur"])) == 1
        and a["given"][:1] == b["given"][:1]
        and len(a["given"][0] if a["given"] else "") >= 4
    )
    if (
        not edit1(a["sur"], b["sur"])
        and not short
        and b["sur"] not in a.get("formers", ())
        and a["sur"] not in b.get("formers", ())
    ):
        return False
    # the same nickname and first initial outweigh a middle initial misread ("W. I. (Ike) Lowry", "W. L (Ike) Lowry")
    nick = (set(a.get("nicks", ())) | a.get("bracketed", set())) & (set(b.get("nicks", ())) | b.get("bracketed", set()))
    if nick and a["given"] and b["given"] and a["given"][0][0] == b["given"][0][0]:
        return True
    return any(given_ok(x, y) for x in givens(a) for y in givens(b))


def same_initials(a: tuple[str, ...], b: tuple[str, ...]) -> bool:
    """Two or more given names on each side, initial for initial alike: "Chas. T." and "C. T." (Francis, 1915-1917),
    "J. B." and "John B." (Wylie). Nearly the whole name."""
    return len(a) >= 2 and len(a) == len(b) and [w[0] for w in a] == [w[0] for w in b]


def score(a: dict, b: dict) -> int | None:
    if not names_ok(a, b):
        return None
    s = 3 if (a["sur"], a["given"]) == (b["sur"], b["given"]) else 2 if same_initials(a["given"], b["given"]) else 1
    if same_home(a, b):
        s += 2
    if a["counties"] & b["counties"]:
        s += 1
    if a["districts"] & b["districts"] and plan(a["leg"]) == plan(b["leg"]):
        s += 2 if a["chamber"] == b["chamber"] else 1  # the same seat
    # homes and counties both printed and none shared: the name is all there is, and it points elsewhere (C. J. Carreon:
    # Pima and Tucson in 1939, Maricopa and Phoenix in 1941, "the same name (score 3)")
    initials = all(len(g) == 1 for g in a["given"]) and all(len(g) == 1 for g in b["given"])
    # ... unless both print the same nickname, which is the person's own ("R. T. (Bob) Jones", 1931 and 1937)
    shared_nick = (set(a.get("nicks", ())) | a.get("bracketed", set())) & (set(b.get("nicks", ())) | b.get("bracketed", set()))
    initials = initials and not shared_nick
    if (
        initials  # a name spelled out is the member's own, moved (Mark Finchem, Tucson and Prescott); initials are many people's
        and a["homes"]
        and b["homes"]
        and not same_home(a, b)
        and a["counties"]
        and b["counties"]
        and not a["counties"] & b["counties"]
    ):
        s -= 2
    return s


def link(ents: list[dict], gap: int = 4, need: int = 3) -> list[tuple[int, int, int]]:
    """(i, j, score) for each entry j's best earlier entry i within ``gap`` legislatures, when unambiguous."""
    by_sur = collections.defaultdict(list)
    for i, e in enumerate(ents):
        by_sur[e["sur"][:3]].append(i)

    def rare_ok(a, b):
        """No one else bore the name: no entry of it in the legislatures between, and never two members of one
        legislature with it."""
        same = [ents[k] for k in by_sur[b["sur"][:3]] if names_ok(ents[k], b)]
        between = any(a["leg"] < e["leg"] < b["leg"] for e in same)
        legs = collections.Counter((e["leg"], e["chamber"]) for e in same)
        return not between and max(legs.values()) == 1

    def namesake_beside(a, b):
        """Two people of one name at once, either way round: an entry with ``a``'s suffix beside ``b`` in ``b``'s
        legislature, or one with ``b``'s beside ``a`` in ``a``'s (the father's 46th Senate seat beside the son's House one
        keeps the father from the son's later "Jr" entries)."""

        def beside(x, y):
            sx = x.get("suffix") or set()
            return any(
                e["leg"] == y["leg"] and e["chamber"] != y["chamber"] and (e.get("suffix") or set()) == sx and names_ok(e, y)
                for e in (ents[k] for k in by_sur[y["sur"][:3]])
            )

        return beside(a, b) or beside(b, a)

    links, linked_to = [], {}
    for j, b in enumerate(ents):
        cands = []
        for i in dict.fromkeys(k for sur in (b["sur"], *sorted(b.get("formers", ()))) for k in by_sur[sur[:3]]):
            a = ents[i]
            if kept_apart(a, b):
                continue
            s = score(a, b)
            # a member back after years away (Clara Osborne Botzum, 1943-1950 and 1959-1962): the whole name spelled
            # out and alike, the same home, and no one else of the name in the years between
            back = (
                gap < b["leg"] - a["leg"] <= 12
                and s is not None
                and (a["sur"], a["given"]) == (b["sur"], b["given"])
                and any(len(g) > 1 for g in a["given"])
                and same_home(a, b)
                and (a.get("suffix") or set()) == (b.get("suffix") or set())  # not a son of the name: "Jack C. Jackson, Jr"
                and rare_ok(a, b)
            )
            if not (1 <= b["leg"] - a["leg"] <= gap) and not (a["leg"] == b["leg"] and a["chamber"] != b["chamber"]) and not back:
                continue
            # a father and son of one name: not where a namesake with the other's suffix sits in the same legislature
            # (Jack C. Jackson in the 46th Legislature's Senate, Jack C. Jackson, Jr in its House)
            if (a.get("suffix") or set()) != (b.get("suffix") or set()) and namesake_beside(a, b):
                continue
            far = b["leg"] - a["leg"] > 2
            if s is not None and far and s == 3 and rare_ok(a, b):
                s += 1
            if s is not None and s >= need + (1 if far else 0):
                cands.append((s, -(b["leg"] - a["leg"]), i))
        if not cands:
            continue
        cands.sort(reverse=True)
        # the nearest legislature's best; a tie between two different people there is ambiguous
        top = [c for c in cands if c[1] == cands[0][1]]
        one = (x := linked_to.get(top[0][2])) is not None and x == linked_to.get(top[1][2]) if len(top) > 1 else False
        # ... unless both are one member already: two sessions' entries linked to the same earlier one (W. B. Barkley,
        # 1961: "Glendale" in one session's roster, no home in the other's)
        if len(top) > 1 and top[0][0] == top[1][0] and not same_person(ents[top[0][2]], ents[top[1][2]]) and not one:
            continue
        links.append((cands[0][2], j, cands[0][0]))
        linked_to[j] = cands[0][2]
    return links


def same_person(a, b) -> bool:
    """Two entries of one legislature that are one member who changed chambers in it (Raquel Terán, 2021-2022): the
    same home, or with no home printed the same county and district (John B. Conlan, 1969-1970)."""
    if a["leg"] != b["leg"] or a["chamber"] == b["chamber"] or not names_ok(a, b):
        return False
    if a["homes"] or b["homes"]:
        return bool(same_home(a, b))
    return bool(a["counties"] & b["counties"] and a["districts"] & b["districts"])


def persons(ents: list[dict], links: list[tuple[int, int, int]]) -> list[list[int]]:
    """The entries joined by the links, as groups (one per person)."""
    parent = list(range(len(ents)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, j, _ in links:
        parent[find(j)] = find(i)
    groups = collections.defaultdict(list)
    for i in range(len(ents)):
        groups[find(i)].append(i)
    return list(groups.values())


def basis(a: dict, b: dict, score_: int) -> str:
    """Why entry b is linked to a: the evidence the score counted."""
    parts = ["the same name" if (a["sur"], a["given"]) == (b["sur"], b["given"]) else "a compatible name"]
    if same_home(a, b):
        parts.append("home " + ", ".join(sorted(h.title() for h in same_home(a, b))))
    if a["counties"] & b["counties"]:
        parts.append("county " + ", ".join(sorted(c.title() for c in a["counties"] & b["counties"])))
    if a["districts"] & b["districts"] and plan(a["leg"]) == plan(b["leg"]):
        parts.append("district " + ", ".join(str(d) for d in sorted(a["districts"] & b["districts"])))
    where = f"the {a['chamber']} of the {_ordinal(a['leg'])} Legislature"
    return f"{'; '.join(parts)} as in {where} (score {score_})"


def person_key(ent: dict, taken: set[str], sur: str | None = None) -> str:
    """A person's lasting id, from their first roster entry: surname, given names as printed, legislature and
    chamber ("hull-jane-dee-35-house"), then the home where two people share that ("-globe"), then a number. The
    surname is ``sur`` where given: the spelling most of the person's legislatures print, so a first roster's
    misspelling ("Alfredo Guteirrez", 1973) does not name them. The row ids are not kept from one build to the next;
    this changes only when the first entry does, and then the old key finds no one rather than someone else."""
    slug = lambda *parts: re.sub(r"[^a-z0-9]+", "-", " ".join(parts)).strip("-")
    key = slug(sur or ent["sur"], *ent["given"], str(ent["leg"]), ent["chamber"])
    if key in taken and ent["homes"]:
        key = slug(key, sorted(ent["homes"])[0])
    base, n = key, 2
    while key in taken:
        key, n = f"{base}-{n}", n + 1
    taken.add(key)
    return key


def usual_surname(group: list[dict], first: dict) -> str:
    """The surname most of a person's legislatures print (each legislature once); the first entry's on a tie."""
    counts = collections.Counter(s for s in {(e["leg"], e["sur"]) for e in group})
    by_sur = collections.Counter(sur for _, sur in counts)
    best = max(by_sur.values())
    return first["sur"] if by_sur[first["sur"]] == best else sorted(s for s, n in by_sur.items() if n == best)[0]


PAGES = Path("data/azlibrary/people")  # the State Library's legislator pages, <library_id>.html (a build input outside git)
_WIFE_FORM = re.compile(r"\bMrs\b\.?")
_HONORIFIC = re.compile(r"\s*\((?:Mrs|Miss|Mr|Ms|Dr|Hon)\.?\)")
_LEADING_HONORIFIC = re.compile(r"^(?:Mrs|Miss|Mr|Ms)\b\.?\s+(?=\S)")


def wife_form(name: str) -> bool:
    """A wife printed under her husband's name: "Mrs." and his initials ("Mrs. W. G. Rosenbaum", "Mrs. H. C.
    Caveness"), not her own ("Mrs. Edwynne C. Rosenbaum")."""
    pn = parse_name(name)
    return bool(_WIFE_FORM.search(name)) and bool(pn) and all(len(g) == 1 for g in pn[1])  # type: ignore[index]


def session_ties(ents: list[dict], export: list[dict], pages_dir: Path | None) -> list | None:
    """Each entry's tie to a State Library legislator (``name_match``), or None where the pages are not on disk."""
    from azlex_tools.people import name_match

    if pages_dir is None or not pages_dir.is_dir() or not export:
        return None
    gaz = name_match.load_gazetteer(pages_dir, export)
    if not gaz:
        return None
    return name_match.match_all(ents, gaz)


def regroup(groups: list[list[int]], ties: list, ents: list[dict]) -> tuple[list[list[int]], dict[str, int]]:
    """The persons the rosters' links make, set right by the session matcher's ties: a person whose entries tie to two
    or more library legislators is split (a widow and her husband, a father and son, two namesakes), each untied entry
    going with the legislator whose entries are nearest in legislature; persons whose entries all tie to one
    legislator are joined (one legislator the rosters spelled two ways)."""
    counts = collections.Counter()
    out: list[list[int]] = []
    for g in groups:
        by_lid: dict[int, list[int]] = collections.defaultdict(list)
        loose = []
        for i in g:
            (by_lid[ties[i].library_id] if ties[i].library_id is not None else loose).append(i)
        if len(by_lid) <= 1:
            out.append(g)
            continue
        counts["split"] += 1
        for i in loose:
            # not with an entry a recorded change says is another person (M. J. Francis, untied in 1931, beside his
            # widow, who succeeded him: with his own earlier entries)
            fits = [lid for lid in by_lid if not any(kept_apart(ents[i], ents[j]) for j in by_lid[lid])] or list(by_lid)
            near = min(fits, key=lambda lid: min(abs(ents[i]["leg"] - ents[j]["leg"]) for j in by_lid[lid]))
            by_lid[near].append(i)
        out += [sorted(v) for v in by_lid.values()]
    owner: dict[int, list[int]] = collections.defaultdict(list)
    for n, g in enumerate(out):
        lids = {ties[i].library_id for i in g if ties[i].library_id is not None}
        if len(lids) == 1:
            owner[next(iter(lids))].append(n)
    merged = set()
    for lid, ns in owner.items():
        if len(ns) > 1:
            counts["joined"] += len(ns) - 1
            keep = ns[0]
            for n in ns[1:]:
                out[keep] = sorted(out[keep] + out[n])
                merged.add(n)
    return [g for n, g in enumerate(out) if n not in merged], dict(counts)


PERSON_KEYS = Path("data/person_keys")  # each release's person keys, <version>.tsv (key ... members)


def _keys_order(f: Path) -> tuple:
    """A key file's place in time: the builds before the first release ("pre-2026-11-25"), then the releases by
    version ("0.1.0", "0.10.0" after "0.9.0")."""
    if f.stem.startswith("pre-"):
        return (0, f.stem)
    return (1, tuple(int(x) if x.isdigit() else 0 for x in f.stem.split(".")))


def published_keys(folder: Path = PERSON_KEYS) -> tuple[dict[tuple[str, str, str], str], set[str]]:
    """The keys the published builds gave (``data/person_keys/*.tsv``): each key's first roster entry (session,
    chamber, and the name's letters: the entry the key was made from, ``origin_entry``, so a name read again with a
    space or a stop moved, 'C.W. "Bill" Lewis' / 'C. W. "Bill" Lewis', is the same entry) -> the key, the latest file's where files differ; and
    every key any file gave. A person holding a key's first entry keeps that key (``index_persons``), so a join of two
    persons keeps the older one's key and the other's redirects (``index_key_aliases``); a new key is never one a
    build gave before, which would send an old link to someone else."""
    latest: dict[str, tuple[int, tuple[str, str, str]]] = {}  # key -> (its latest file's rank, its first entry there)
    for rank, f in enumerate(sorted(folder.glob("*.tsv"), key=_keys_order) if folder.is_dir() else []):
        lines = f.read_text(encoding="utf-8").splitlines()
        cols = lines[0].split("\t")
        for line in lines[1:]:
            r = dict(zip(cols, line.split("\t")))
            key, first = r.get("key", ""), r.get("members", "").split(";")[0]
            if key and first.count("|") == 2:
                latest[key] = (rank, cast(tuple[str, str, str], tuple(first.split("|", 2))))
    origin: dict[tuple[str, str, str], str] = {}
    for key, (_, first) in sorted(latest.items(), key=lambda kv: (kv[1][0], kv[0])):  # a later file's key last
        origin[origin_entry(*_as_printed(*first))] = key
    return origin, set(latest)


KEY_COLUMNS = ("key", "library_id", "name", "first_year", "last_year", "members")


def write_published_keys(con: sqlite3.Connection, path: Path) -> int:
    """Write the person keys an index gives, in ``data/person_keys``'s form (``published_keys`` reads it): one line a key,
    by key, with its library id, name, years and roster entries (session|chamber|name as printed, by year, then the
    roster's order). Written for each published index once it is out, so a later build keeps or redirects every key it
    gave. Returns the number of keys."""
    members: dict[int, list[str]] = {}
    for pid, slug, chamber, name in con.execute(
        "SELECT pm.person_id, m.session_slug, m.chamber, m.name FROM person_members pm JOIN members m ON m.id = pm.member_id"
        " ORDER BY pm.person_id, m.year, m.id"
    ):
        members.setdefault(pid, []).append(f"{slug}|{chamber}|{name}")
    lines = ["\t".join(KEY_COLUMNS)]
    for pid, key, lib, name, first, last in con.execute(
        "SELECT id, key, library_id, name, first_year, last_year FROM persons ORDER BY key"
    ):
        cells = [key, lib, name, first, last, ";".join(members.get(pid, []))]
        lines.append("\t".join("" if c is None else str(c).replace("\t", " ").replace("\n", " ") for c in cells))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(lines) - 1


def _as_printed(slug: str, chamber: str, name: str) -> tuple[str, str, str]:
    """A key file's roster entry with its name as the index now gives it: a reading put right (``rosters.READ_SLIPS``,
    "Rlijah Allen" now "Elijah Allen") is the same entry."""
    from azlex_tools.people import rosters

    return slug, chamber, rosters.read_slip(slug, chamber, name)[0]


def origin_entry(slug: str, chamber: str, name: str) -> tuple[str, str, str]:
    """A roster entry as ``published_keys`` compares them: session, chamber, the printed name's letters."""
    return slug, chamber, _letters(name)


def index_key_aliases(con: sqlite3.Connection, folder: Path = PERSON_KEYS, since: str | None = None, log=print) -> dict:
    """person_key_aliases (old_key, new_key, since): each key a published build gave (``data/person_keys/*.tsv``, the
    releases' and the builds' before the first) that no person carries now, mapped to the person holding most of the
    roster entries it named (session, chamber and name as printed, its ``members`` column) in any of the files; its
    ``since`` is the latest file that gave it (``since`` given, that instead). A key still in use is not redirected;
    one whose entries no person holds now is left out. ``get_person`` follows a redirect and says so
    (``redirected_from``)."""
    con.execute(
        "CREATE TABLE IF NOT EXISTS person_key_aliases (old_key TEXT PRIMARY KEY, new_key TEXT NOT NULL, since TEXT NOT NULL)"
    )
    keys_now = {k for (k,) in con.execute("SELECT key FROM persons")}
    holder: dict[tuple[str, str, str], str] = {}
    for slug, ch, name, key in con.execute(
        "SELECT m.session_slug, m.chamber, m.name, p.key FROM members m JOIN person_members pm ON pm.member_id = m.id"
        " JOIN persons p ON p.id = pm.person_id"
    ):
        holder.setdefault((slug, ch, name), key)
    # a roster footnote read as a member and dropped (``index.drop_footnote_rows``): its key goes to the member the
    # footnote is about
    try:
        moved = con.execute(
            "SELECT f.session_slug, f.chamber, f.name, p.key FROM temp.footnote_rows f"
            " JOIN person_members pm ON pm.member_id = f.member_id JOIN persons p ON p.id = pm.person_id"
        ).fetchall()
    except sqlite3.OperationalError:
        moved = []
    for slug, ch, name, key in moved:
        holder.setdefault((slug, ch, name), key)
    # each old key's roster entries, the union over the files (one entry once), and the latest file naming it
    entries: dict[str, dict[tuple, None]] = {}
    latest: dict[str, str] = {}
    for f in sorted(folder.glob("*.tsv"), key=_keys_order) if folder.is_dir() else []:
        lines = f.read_text(encoding="utf-8").splitlines()
        cols = lines[0].split("\t")
        for line in lines[1:]:
            r = dict(zip(cols, line.split("\t")))
            old = r.get("key", "")
            if not old or old in keys_now:
                continue
            got = entries.setdefault(old, {})
            for m in r.get("members", "").split(";"):
                if m.count("|") == 2:
                    got[_as_printed(*m.split("|", 2))] = None
            latest[old] = f.stem
    counts = collections.Counter()
    for old, ms in entries.items():
        held = collections.Counter(holder[m] for m in ms if m in holder)
        if not held:
            counts["no entries held"] += 1
            continue
        new = min(held, key=lambda k: (-held[k], k))  # the most entries; of a tie, the first key
        con.execute("INSERT OR IGNORE INTO person_key_aliases VALUES (?, ?, ?)", (old, new, since or latest[old]))
        counts["redirected"] += 1
    log(f"person key aliases: {dict(counts)}")
    return dict(counts)


def library_name(row: dict) -> str:
    """The list's name as a display name: given names, surname, suffix ("Clara Josephine Bailey", "Frank Arthur
    Celaya, Jr.")."""
    # a "/" offers the list's two spellings ("Francois/Francis", "Micheal/Michael"): the later one, as the pages head it
    pick = lambda text: " ".join(w.split("/")[-1] for w in text.split())  # noqa: E731
    name = f"{pick(row['given'].strip())} {pick(row['surname'].strip())}".strip()
    return f"{name}, {row['suffix'].strip()}" if row.get("suffix", "").strip() else name


def _letters(s: str) -> str:
    return re.sub(r"[^a-z]", "", fold(s))


def library_spelled(name: str, printed: collections.Counter, row: dict) -> str | None:
    """Of a person's printed names, the one the State Library's list spells alike, where the name picked
    (``name``) is a misreading of it: its surname or spelled-out first name a letter or two off the list's
    ("Lillhan Retzloff" for Lillian, "Ruth I. Humt" for Hunt, "Rlijah Allen" for Elijah), and another of the
    person's own roster rows prints it as the list does. A period roster's own spelling is kept where no row of the
    person's prints the list's (none is made up), and so is a name that differs otherwise: a married name ("Ugenti-
    Rita"), a nickname ("Jake Flake"), a space ("De Long")."""
    lib = parse_name(f"{row['surname']}, {row['given']}")
    cur = parse_name(name)
    if not lib or not cur or not lib[1] or not cur[1]:
        return None
    lib_sur, lib_first = _letters(lib[0]), _letters(lib[1][0])
    firsts = {lib_first} | {_letters(row.get("nickname") or "")} - {""}  # "Bridgie" for Bridget Maher Porter

    def agrees(pn: tuple[str, tuple[str, ...]]) -> bool:
        first = _letters(pn[1][0]) if pn[1] else ""
        return _letters(pn[0]) == lib_sur and (len(first) <= 1 and first[:1] == lib_first[:1] or first in firsts)

    if agrees(cur):
        return None
    # the name with a scrap the OCR read beside it ("Arnold Elias (D) ccccrinrc...", "Santa-Cruz R. G. Michelena",
    # "Co Evan Mecham"): another printed name of the person's, the list's, whose letters it holds; not the name in
    # full with its nickname ('Venden "Vince" Leach' is no scrap round "Vince Leach")
    inside = [
        n
        for n in printed
        if n != name
        and (pn := parse_name(n))
        and pn[1]
        and agrees(pn)
        and _letters(n) in _letters(name)
        and _letters(pn[1][0]) not in nicknames(name)
    ]
    if inside:
        return max(inside, key=lambda n: (printed[n], len(n), [-ord(c) for c in n]))
    off = [
        (a, b, given)
        for a, b, given in ((_letters(cur[0]), lib_sur, False), (_letters(cur[1][0]), lib_first, True))
        if a != b and len(a) > 1 and len(b) > 1
    ]
    # each difference a misreading: the same length or a letter more or less, most letters alike; not a given name
    # and its short form ("Pete" Rios, "Steve" Yarbrough: the name the member went by)
    if not off or any(
        abs(len(a) - len(b)) > 1
        or difflib.SequenceMatcher(None, a, b).ratio() < 0.75
        or given
        and (a.startswith(b) or b.startswith(a) or NICK.get(a, a) == NICK.get(b, b))
        for a, b, given in off
    ):
        return None
    if _letters(cur[0]) != lib_sur and _letters(cur[0])[:1] != lib_sur[:1]:
        return None
    ok = [n for n in printed if n != name and (pn := parse_name(n)) and pn[1] and agrees(pn)]
    # the given names as the picked name has them, then the most printed, then the longest
    same_given = lambda n: len(cast(tuple, parse_name(n))[1]) == len(cur[1])  # noqa: E731
    return max(ok, key=lambda n: (same_given(n), printed[n], len(n), [-ord(c) for c in n])) if ok else None


def index_persons(
    con: sqlite3.Connection,
    log=print,
    library: list[dict] | None = None,
    export: list[dict] | None = None,
    pages_dir: Path | None = None,
    keys_dir: Path | None = None,
) -> dict:
    """The persons and person_members tables from the members table, and the State Library's legislators
    (``azlex_tools.people.azlibrary``) joining the entries each one names; then, where the library's pages are on disk
    (``pages_dir``), the session matcher (``name_match``) ties each roster entry to a legislator of its session: a
    person whose entries tie to two legislators is split and persons tied to one are joined (``regroup``), each member
    row carries its tie (person_members.library_id, match_level), and a person's library id is the one its entries
    agree on, else the list's one-to-one match (``azlibrary.index_library_ids``). A person's name is the common
    printed one, as the rosters most often print it ("Bob Denny"); the library's form is ``full_name`` (with its
    ``full_name_key`` for find_person), where the entries tie to one legislator. A wife the rosters print only under
    her husband's name ("Mrs. W. G. Rosenbaum", ``wife_form``) takes her own name from another of her entries, else
    the library's. The build passes ``PAGES``; without a pages folder (a test's default) the persons are the rosters'
    and the list's alone, as before. Given ``keys_dir`` (the build's ``PERSON_KEYS``), a person keeps the key a
    published build made from one of its entries (``published_keys``): two persons joined keep the older's key.
    Given ``library`` (a test's), the list is ``export`` alone, not the local file."""
    from azlex_tools.people import azlibrary

    if export is None:
        export = azlibrary.read_export() if library is None else []

    ents = load(con)
    links = link(ents)
    by_j: dict[int, tuple[int, int | tuple[str, int]]] = {j: (i, s) for i, j, s in links}
    library = azlibrary.load() if library is None else library
    pages = {leg["id"]: leg for leg in library}
    same = persons(ents, links)
    group_of = {i: n for n, g in enumerate(same) for i in g}
    lib_links = [(i, j, lid) for i, j, lid in azlibrary.links(ents, library) if group_of[i] != group_of[j]]
    for i, j, lid in lib_links:
        if j not in by_j:
            by_j[j] = (i, ("library", lid))
    groups = persons(ents, links + lib_links)
    ties = session_ties(ents, export, pages_dir)
    regrouped: dict[str, int] = {}
    if ties is not None:
        groups, regrouped = regroup(groups, ties, ents)
    export_by_id = {int(r["library_id"]): r for r in export}
    person_lid: dict[int, int] = {}
    origin, published = published_keys(keys_dir) if keys_dir is not None else ({}, set())
    n_links, taken, kept, used, respelled = 0, set(published), 0, set(), 0
    first = lambda g: min(
        g, key=lambda i: (ents[i]["leg"], ents[i]["chamber"], ents[i]["sur"], ents[i]["given"], sorted(ents[i]["homes"]))
    )
    for g in sorted(
        groups,
        key=lambda g: (
            ents[first(g)]["leg"],
            ents[first(g)]["chamber"],
            ents[first(g)]["sur"],
            ents[first(g)]["given"],
            sorted(ents[first(g)]["homes"]),
        ),
    ):
        legs = sorted({ents[i]["leg"] for i in g})
        rows = [r for i in g for r in ents[i]["rows"]]
        years = [y for (y,) in con.execute(f"SELECT year FROM members WHERE id IN ({','.join('?' * len(rows))})", rows)]
        last = max(g, key=lambda i: (ents[i]["leg"], ents[i]["chamber"] == "senate"))
        # the longest of the latest roster's spellings; of two as long, the one the person's rows print most (an OCR
        # slip such as "Harry ¥. Sutherland" is printed once), then the first in order, so every build picks the same
        printed = collections.Counter(
            n for (n,) in con.execute(f"SELECT name FROM members WHERE id IN ({','.join('?' * len(rows))})", rows)
        )
        name = max(ents[last]["names"], key=lambda n: (len(n), printed[n], [-ord(c) for c in n]))
        lid = full_name = None
        if ties is not None:
            lids = {ties[i].library_id for i in g if ties[i].library_id is not None}
            lid = next(iter(lids)) if len(lids) == 1 else None
            if lid in export_by_id:
                full_name = library_name(export_by_id[lid])
        if lid in export_by_id and (spelled := library_spelled(name, printed, export_by_id[lid])):
            name = spelled
            respelled += 1
        # her husband's name: "Mrs." and his initials, or a "Mrs." the session matcher tied to a woman of another given
        # name ("Mrs. Weldon Bailey", Clara Josephine Bailey)
        husbands = {n for n in printed if wife_form(n)}
        if lid in export_by_id:
            hers = parse_name(f"{export_by_id[lid]['surname']}, {export_by_id[lid]['given']}")
            for n in printed:
                pn = parse_name(n)
                if _WIFE_FORM.search(n) and pn and hers and pn[1] and hers[1] and not given_ok(pn[1], hers[1]):
                    husbands.add(n)
        if name in husbands:
            # her own name where another of her entries prints it, else the library's
            own = [n for n in printed if n not in husbands]
            if own:
                name = max(own, key=lambda n: (printed[n], len(n), [-ord(c) for c in n]))
            elif full_name:
                name = full_name
        from azlex_mcp.store import display_name
        from azlex_tools.index import name_keys

        # shown given name first ("Moore, Gerald F. \"Jerry\"" -> "Gerald F. \"Jerry\" Moore", suffixes last); the
        # roster's form kept as name_printed where it differs
        # an honorific the roster prints in brackets after the name ("Mary Francis (Mrs.)", 1933) is not shown; the
        # printed form keeps it (a wife printed under her husband's name took her own above)
        shown = _HONORIFIC.sub("", display_name(name) or name).strip() or name
        # and one printed before it ("Mrs. Nellie Hayward", "Miss C. Louise Boehringer"), alike; not a wife's printed
        # under her husband's name, which stays as printed ("Mrs. W. G. Rosenbaum" is not W. G. Rosenbaum)
        if name not in husbands:
            shown = _LEADING_HONORIFIC.sub("", shown) or shown
        # the key a published build made from one of the person's entries, the earliest's; else a new one
        entries = con.execute(
            f"SELECT session_slug, chamber, name FROM members WHERE id IN ({','.join('?' * len(rows))}) ORDER BY year, id",
            rows,
        ).fetchall()
        held = [k for e in entries if (k := origin.get(origin_entry(*e))) and k not in used]
        sur = usual_surname([ents[i] for i in g], ents[first(g)])
        # the one the rules would make now where a build gave it (its spelling the person's usual one: not "Carsen"
        # for Carson, the 1957 roster's misreading), else the earliest entry's
        made = person_key(ents[first(g)], set(), sur)
        old = made if made in held else held[0] if held else None
        if old:
            used.add(old)
            kept += 1
        pid = con.execute(
            "INSERT INTO persons (key, name, first_year, last_year, legislatures, full_name, full_name_key, name_printed)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (
                old or person_key(ents[first(g)], taken, sur),
                shown,
                min(years),
                max(years),
                len(legs),
                full_name,
                name_keys(full_name)[1] if full_name else None,
                name if shown != name else None,
            ),
        ).lastrowid
        if lid is not None and pid is not None:
            person_lid[pid] = lid
        for i in g:
            linked = by_j.get(i)
            if linked and isinstance(linked[1], tuple):  # the State Library names both
                cap = linked[1][1]
                why = f"the State Library's legislators database, legislator {cap} ({pages[cap].get('url') or 'no capture'})"
            else:
                why = basis(ents[linked[0]], ents[i], cast(int, linked[1])) if linked else None
            t = ties[i] if ties is not None else None
            if t is not None and t.library_id is not None and not why and len(g) > 1:
                why = f"the session matcher: State Library legislator {t.library_id} ({t.level})"
            n_links += bool(linked)
            con.executemany(
                "INSERT INTO person_members (member_id, person_id, legislature, linked_by, library_id, match_level)"
                " VALUES (?,?,?,?,?,?)",
                [
                    (
                        r,
                        pid,
                        ents[i]["leg"],
                        ents[i].get("misread", {}).get(r, why),
                        t.library_id if t else None,
                        t.level if t else None,
                    )
                    for r in ents[i]["rows"]
                ],
            )
    stats = {"entries": len(ents), "links": n_links, "library_links": len(lib_links), "persons": len(groups)}
    if keys_dir is not None:
        stats["published_keys_kept"] = kept
    if ties is not None:
        stats["names_as_library_spells"] = respelled
    stats["library_ids"] = azlibrary.index_library_ids(con, library, export)
    if ties is not None:
        # the session matcher's id over the list's: a list id another person's entries hold is dropped
        held = set(person_lid.values())
        if held:
            marks = ",".join("?" * len(held))
            con.execute(f"UPDATE persons SET library_id = NULL WHERE library_id IN ({marks})", sorted(held))
        con.executemany("UPDATE persons SET library_id = ? WHERE id = ?", [(lid, pid) for pid, lid in person_lid.items()])
        stats["library_ids"] = con.execute("SELECT COUNT(*) FROM persons WHERE library_id IS NOT NULL").fetchone()[0]
        stats["entries_tied"] = sum(1 for t in ties if t.library_id is not None)
        stats.update(regrouped)
    log(f"persons: {stats}")
    return stats
