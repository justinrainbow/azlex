"""Citations for what the index returns: each statute snapshot, act and printed page names where it came from.

``SOURCES`` is the collection-level list (the README's "Sources and how to cite", ``MANIFEST.json`` and the
``coverage`` tool); the functions build one citation for one result from the provenance the index stores.
"""

from __future__ import annotations

import re

SOURCES = [
    {
        "name": "Arizona Revised Statutes, azleg.gov",
        "publisher": "Arizona State Legislature",
        "url": "https://www.azleg.gov/arstitle/",
        "provides": "The current compilation of the statutes, crawled at the rate robots.txt asks.",
        "cite_as": "A.R.S. § <section> (<year> compilation), Arizona State Legislature, azleg.gov, retrieved <date>, <url>",
        "note": "Not the official edition: the official A.R.S. is published commercially.",
    },
    {
        "name": "Internet Archive Wayback Machine",
        "publisher": "Internet Archive",
        "url": "https://web.archive.org/",
        "provides": "Earlier compilations, as azleg.gov pages the Wayback Machine captured (1998 on), and committee rosters "
        "from its committee pages (2003-2016) and members' pages (2017-2026), and acts' chaptered versions: 1997-2002 "
        "used only to correct the index's reading of the printed acts, and the 2025-2026 acts' text, their volumes not "
        "yet printed.",
        "cite_as": "A.R.S. § <section> (<year> compilation), Arizona State Legislature web page captured <date> "
        "by the Internet Archive Wayback Machine, https://web.archive.org/web/<timestamp>/<original url>",
    },
    {
        "name": "Arizona Session Laws, 1912-present (Arizona Memory Project)",
        "publisher": "Arizona Legislature; digitized by the State of Arizona Research Library, Arizona State Library, "
        "Archives and Public Records",
        "url": "https://azmemory.azlibrary.gov/nodes/view/64",
        "provides": "Scanned Session Laws volumes, read by OCR: the acts, vetoes, governor's messages, election results, "
        "rosters and officials.",
        "cite_as": "Laws <year>, ch. <chapter>. Arizona Legislature, <volume title>, PDF p. <page>. Arizona Memory Project, "
        "<item url>",
        "rights": "Every volume's rights statement is No Copyright - United States "
        "(http://rightsstatements.org/vocab/NoC-US/1.0/), checked 2026-10-23; see docs/azmemory-rights.tsv.",
    },
    {
        "name": "Arizona State Legislators: Then & Now (Arizona State Library)",
        "publisher": "State of Arizona Research Library, Arizona State Library, Archives and Public Records",
        "url": "https://apps.azlibrary.gov/officials",
        "provides": "Legislators' names and service, as the Wayback Machine captured 241 of its pages: they join a "
        "legislator's roster entries in the persons table where the rosters alone can't.",
        "cite_as": "<name>, Arizona State Legislators: Then & Now, Arizona State Library, page captured <date> by the "
        "Internet Archive Wayback Machine, https://web.archive.org/web/<timestamp>/<original url>",
    },
    {
        "name": "Open States",
        "publisher": "Plural Policy (Open States project)",
        "url": "https://open.pluralpolicy.com/data/",
        "provides": "A check of the 57th Legislature's rosters and committees (an April 2026 snapshot); none of its data is in the index.",
    },
    {
        "name": "civicAPI",
        "publisher": "civicAPI (civicapi.org)",
        "url": "https://civicapi.org/",
        "provides": "A check of the canvasses read from print (not in the data; until 2026-11-20 a later unofficial "
        "count, since replaced by the Secretary of State's own results export).",
    },
]


def snapshot(section: str, year: int, capture: dict) -> str | None:
    """One statute snapshot: the azleg.gov page it was crawled from, or the Wayback capture of it."""
    url = capture.get("source_url")
    if not url:
        return None
    if capture.get("source") == "wayback":
        ts = capture.get("wayback_timestamp") or ""
        when = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}" if len(ts) >= 8 else "an unknown date"
        return (
            f"A.R.S. § {section} ({year} compilation), Arizona State Legislature web page captured {when} by the "
            f"Internet Archive Wayback Machine, {_reader_url(url)}"
        )
    retrieved = (capture.get("fetched_at") or "")[:10]
    return (
        f"A.R.S. § {section} ({year} compilation), Arizona State Legislature, azleg.gov"
        + (f", retrieved {retrieved}" if retrieved else "")
        + f", {url}"
    )


def _reader_url(url: str) -> str:
    """The capture as a reader sees it, over https, not the raw ("id_") copy the crawler fetched."""
    return re.sub(r"^http://web\.archive\.org/", "https://web.archive.org/", re.sub(r"/web/(\d+)id_/", r"/web/\1/", url))


def _pages(first, last=None) -> str:
    if first is None:
        return ""
    return f", PDF p. {first}" if last in (None, first) else f", PDF pp. {first}-{last}"


def _page_list(pages: list[int]) -> str:
    """Scattered pages as runs: ", PDF pp. 5, 7-10" (a roster and an officials list in one volume are not pp. 5-40)."""
    nums = sorted(set(pages))
    if not nums:
        return ""
    runs = []
    for n in nums:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    runs = [str(a) if a == b else f"{a}-{b}" for a, b in runs]
    return f", PDF p. {runs[0]}" if len(nums) == 1 else f", PDF pp. {', '.join(runs)}"


def volume(vol: dict | None, first=None, last=None, pages: list[int] | None = None) -> str | None:
    """A Session Laws volume (and pages of it: a range, or a list of scattered ``pages``) as Arizona Memory cites
    its items."""
    if not vol or not vol.get("source_url"):
        return None
    title = vol.get("title") or f"Session laws, State of Arizona, {vol.get('year')}"
    where = _page_list(pages) if pages else _pages(first, last)
    if "azmemory.azlibrary.gov" not in vol["source_url"]:  # a journal the chamber posts (azlex_tools.journals.journal_members)
        return f"Arizona Legislature, {title}{where}. {vol['source_url']}"
    return f"Arizona Legislature, {title}{where}. Arizona Memory Project, {vol['source_url']}"


def message_item(item: dict | None, pages: list[int] | None = None) -> str | None:
    """A governor's message the Arizona Memory Project holds as an item of its own (azlex_tools.governor.message_pdf), by the
    item's title in the manifest it was listed in."""
    if not item or not item.get("source_url"):
        return None
    where = _page_list(pages) if pages else ""
    return f"Governor of Arizona, {item.get('title') or 'Message to the Legislature'}{where}. Arizona Memory Project, {item['source_url']}"


def chaptered(label: str, url: str | None) -> str | None:
    """An act read from its chaptered version on azleg.gov, before the volume is printed."""
    return f"{label}. Arizona State Legislature, chaptered version, {url}" if url else None


def member_roster(wayback_url: str, captured: str) -> str:
    """azleg.gov's member roster as a Wayback Machine capture shows it (``azlex_tools.people.member_roster``)."""
    m = re.fullmatch(r"https?://web\.archive\.org/web/\d+/(.+)", wayback_url)
    page = m.group(1) if m else wayback_url
    return f"Arizona State Legislature, Member Roster, {page} (as captured {captured}, archived at {wayback_url})"


def veto_letter(url: str) -> str:
    """A veto letter as azleg.gov posts it, before the volume prints it (``url`` may be its Wayback Machine capture)."""
    m = re.fullmatch(r"https?://web\.archive\.org/web/\d+/(.+)", url)
    where = f"{m.group(1)} (archived at {url})" if m else url
    return f"Office of the Governor, veto letter. Arizona State Legislature, {where}"


def act(label: str, vol: dict | None, first=None, last=None) -> str | None:
    """One act: its legal citation ("Laws 2023, ch. 130 (HB2689)"), then the volume and pages it is printed on."""
    where = volume(vol, first, last)
    return f"{label}. {where}" if where else None
