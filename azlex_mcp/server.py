"""MCP server exposing the azlex index (ADR 0008).

    azlex-mcp [--db PATH]          # stdio transport
    azlex-mcp fetch-data           # download the index from the data repository's latest release

The index is the first of: ``--db``, ``$AZLEX_DB``, ``dist/azlex.sqlite`` in a
checkout that built it, and the fetched copy in the data folder
(``$AZLEX_DATA_DIR`` or the per-user one, see ``fetch.py``).
Every tool returns ``{"result", "coverage", "caveats"}``; see
``skills/azlex-statutes/`` for how an agent should read them.
"""

from __future__ import annotations

import argparse
import functools
import os
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from azlex_mcp import fetch, store


def _version() -> str:
    """The installed package's version, for the server's handshake (empty when run from an uninstalled tree)."""
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("azlex-mcp")
    except PackageNotFoundError:
        return ""


class _Server(MCPServer):
    """MCPServer whose tools say so when given an argument they do not take. The SDK's argument models drop an unknown
    name silently (get_act(year=2025, chapter="1") answered as if no year were given), so every call passes here: the
    answer is the same as without that argument, with an argument_ignored caveat naming it (store.ignored_arguments);
    a call the arguments fail anyway (a required one missing) keeps its error with the same sentence added."""

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Context | None = None):
        tool = self._tool_manager.get_tool(name)
        if tool and isinstance(arguments, dict) and (large := store.too_large(tool.parameters.get("properties", {}), arguments)):
            raise ToolError(large)  # before the query, which would fail with an overflow the client sees as an error
        note = tool and store.ignored_arguments(tool.parameters.get("properties", {}), arguments)
        if not tool or not note:
            return await super().call_tool(name, arguments, context)
        if context is None:
            context = Context(mcp_server=self, subscriptions=self._subscriptions)
        try:
            result = await tool.run(arguments, context, convert_result=False)
        except ToolError as e:
            failed = store.ignored_arguments(tool.parameters.get("properties", {}), arguments, failed=True)
            raise ToolError(f"{e}\n{failed['text'] if failed else ''}") from e.__cause__
        if isinstance(result, dict) and isinstance(result.get("caveats", []), list):
            result = {**result, "caveats": [*result.get("caveats", []), note]}
        return tool.fn_metadata.convert_result(result)


mcp = _Server(
    "azlex",
    version=_version(),
    instructions=(
        "The Arizona Revised Statutes as compiled year by year (1997 on, partial), joined with the session laws that "
        "changed them (1912 on) and the Legislature's bills, votes, members, elections and budgets. "
        "Always relay the `coverage` and `caveats` of a result: a snapshot year is evidence only for that year, "
        "and `snapshot_gap` means the text as of the requested date is not known."
    ),
)

_DB: Path | None = None
_CON = None


def configure(db: str | Path | None = None, *, con=None) -> None:
    """Point the server at an index: a path (default: see ``default_db``) or an open connection.

    Drops any connection opened earlier, so tests can swap databases between calls."""
    global _DB, _CON, _CON_KEY
    _DB = Path(db) if db is not None else None
    _CON = con
    _CON_KEY = _GIVEN if con is not None else None  # a connection handed in is kept as it is, never reopened


def default_db() -> Path:
    """$AZLEX_DB, else dist/azlex.sqlite in a checkout that built it, else the fetched copy in the data folder."""
    if env := os.environ.get("AZLEX_DB"):
        return Path(env).expanduser()
    # dist/ of the checkout this package runs from, not of whatever directory the client started the server in
    checkout = Path(__file__).resolve().parents[1]
    built = checkout / "dist" / fetch.ARTIFACT
    if (checkout / "pyproject.toml").exists() and built.exists():
        return built
    return fetch.data_dir() / fetch.ARTIFACT


_CON_KEY = None  # the open file's (device, inode, size, mtime): another file there (fetch-data's) is opened anew
_GIVEN = ("given",)  # _CON_KEY for a connection configure() was handed: no file of ours to watch


_CON_LOCK = threading.Lock()


def close() -> None:
    """Close the index the server opened (not one configure() was handed): at exit, so Python 3.13 and later do not
    warn of an unclosed database."""
    global _CON, _CON_KEY
    with _CON_LOCK:
        if _CON is not None and _CON_KEY is not _GIVEN:
            _CON.close()
        _CON = _CON_KEY = None


def _con():
    global _CON, _CON_KEY
    with _CON_LOCK:  # tools run on worker threads: one of them swaps the connection, the others see old or new
        return _con_locked()


def _con_locked():
    global _CON, _CON_KEY
    path = _DB or default_db()
    if _CON is not None and _CON_KEY is not _GIVEN:
        try:
            st = Path(path).stat()
            key = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
        except OSError:
            key = None
        if key != _CON_KEY:
            # not closed: a request on another thread may still be reading it; it goes when the last one lets it go
            _CON = None
    if _CON is None:
        if not Path(path).is_file():  # missing, or a directory given as the index
            # ToolError's message reaches the client; any other exception is reported as "Error executing tool"
            # "index not found" is what the web app (web/server/mcp.ts) and the tests match on: keep those words first
            raise ToolError(
                f"index not found at {path}. Download it with `azlex-mcp fetch-data` (or `uvx azlex-mcp fetch-data`), "
                "or point --db or AZLEX_DB at an index you have; in a checkout of the repository, "
                "`scripts/build_dist.sh` builds one"
            )
        # the key comes from before the open: a file replaced in between gives a stale key, so the next call opens
        # again (a key taken after the open could name the new file while the connection holds the old one)
        st = Path(path).stat()
        key = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
        try:
            con = store.open_db(path)
            con.execute("SELECT 1 FROM meta LIMIT 1").fetchall()  # an unreadable, corrupt or non-azlex file fails here
        except sqlite3.DatabaseError as e:
            raise ToolError(
                f"can't read the index at {path} ({e}): it may be damaged or not an azlex index. Download it again "
                "with `azlex-mcp fetch-data` (or `uvx azlex-mcp fetch-data`), or check --db and AZLEX_DB"
            ) from e
        _CON, _CON_KEY = con, key
    return _CON


_CALL_LOCK = threading.RLock()


def _serial(fn):
    """``fn`` run while holding the index's lock. The SDK runs each sync tool on a worker thread, and all of them read
    the one connection _con() keeps: eight calls sent at once answered one and failed the rest with "Error executing
    tool" (sqlite3.InterfaceError), about one in twenty of the answers that came back was silently wrong (a section
    not found, two sections under one number merged), and a search beside another call stopped the server for good (a
    worker inside SQLite's word_start callback waiting for the GIL while it held the connection, another holding the
    GIL and waiting for the connection). One call at a time is as fast as calls in parallel here (they
    hold the GIL while reading), where a connection per thread was four times slower."""

    @functools.wraps(fn)
    def serial(*args, **kwargs):
        with _CALL_LOCK:
            return fn(*args, **kwargs)

    return serial


def _tool():
    """mcp.tool(), the tool run one call at a time (_serial); the module keeps the plain function."""

    def register(fn):
        mcp.tool()(_serial(fn))
        return fn

    return register


def _resource(uri: str, **kwargs):
    """mcp.resource(), read one call at a time (_serial)."""

    def register(fn):
        mcp.resource(uri, **kwargs)(_serial(fn))
        return fn

    return register


@_tool()
def get_section(
    section: str,
    as_of: str | int | None = None,
    version: int | None = None,
    max_chars: int = store.DEFAULT_MAX_CHARS,
    compilation_year: int | None = None,
) -> dict:
    """Text of an ARS section from the newest compilation snapshot at or before `as_of`.

    `section`: e.g. "13-3601" or "A.R.S. § 13-3601.01". `as_of`: a year ("2003" = as compiled after the
    2003 regular session) or an ISO date (resolved by the sessions' general effective dates); omitted = newest.
    All alternate versions in that year are returned unless `version` is given. Read `caveats`: `snapshot_gap`
    lists acts that touched the section after the chosen snapshot. `compilation_year` (e.g. 2003) picks that
    compilation's snapshot exactly, answering not_found when it does not hold the section (get_title's `year` is
    instead the newest compilation at or before it)."""
    return store.get_section(_con(), section, as_of, version, max_chars, compilation_year)


@_tool()
def get_section_history(
    section: str,
    year_from: int | None = None,
    year_to: int | None = None,
    counts_only: bool = False,
    include_opinions: bool = False,
) -> dict:
    """Every snapshot of an ARS section and every indexed act that amended, added, repealed or renumbered it,
    with effective dates (and `uncertain` flags) and the bill number behind each act. A section of a code before the
    A.R.S. is asked for by its label ("RC1928 2158", "RS1913 Civil 2498", "RS1901 Penal 944", "AC1939 38-502"): the
    acts that changed it, with no text. year_from and year_to keep only the acts of those years and the snapshots of
    those compilation years. counts_only=True returns the number of events per year and per action, and the snapshot
    years, without the events. include_opinions=True adds `opinions`: the Attorney General's opinions whose text cites
    the section (number, date, title, status, link; any year), as get_opinions(section=...) finds them. An event a
    later act amended and made again with another date keeps its `effective` (the date as enacted) and adds
    `amended_by` (that act section) and `effective_as_amended` ({date, kind}); the later act's event carries
    `restates` (Laws 1997, ch. 220, sec. 59, made again from July 1, 1998 by 1997 2nd S.S., ch. 4, sec. 44). A delayed
    repeal whose session-law section a later act amended before its date gives the date as amended in `effective` and
    the date first enacted in `effective_as_enacted`, with `amended_by` and `effective_as_amended` as above (where the
    amendment's text states no date that is read: its date and `effective` null, the event `uncertain`, and
    `effective_last_read` the date before that amendment); one a later act repealed or struck before its date carries `never_took_effect`, as does a chapter's or article's delayed repeal so cancelled. A number
    repealed or renumbered away and later added again: the earlier sections' events and snapshots are under
    `reused_number_eras` (each with `until`, `note` and `reuse_shown_by`, how the split is known; "event order only"
    rests on the order of events alone, no heading to compare, so it may be wrong), and the history's own events and
    snapshots are the current section's. A number reached by renumbering (`predecessor`) keeps the earlier section's
    acts under `earlier_section_with_this_number`. An event's `effective` is its act's date where it has none of its
    own, except a change on a condition with no date of its own: its `effective` is null and its condition is in
    `clause` where the index holds its words, unless something dates it, named in `effective_source` (a date the clause
    prints, a bill of the session that became law, Legislative Council's table, or the voters' approval of the measure
    it waited on). `condition_met` says how a condition was met; `condition_failed` marks a change whose condition
    failed (the voters rejected the measure, or a bill it required not to become law did). An event whose
    `effective_kind` is "rejected" (a referred act or a ballot measure the voters rejected, initiatives included) never
    took effect, and the `referendum_rejected` caveat names its measure. An event still `uncertain`
    with `effective_kind` "conditional" that has a date gives the earliest it could take effect, not the day it did.
    An act that repealed one version of the section ("as amended by Laws ...") carries `version_only` and a `note`."""
    return store.get_section_history(_con(), section, year_from, year_to, counts_only, include_opinions)


@_tool()
def get_act(
    year_or_slug: str | int | None = None,
    chapter: str | int | None = None,
    bill: str | None = None,
    include_text: bool = False,
    act_section: str | None = None,
    max_chars: int = store.DEFAULT_MAX_CHARS,
    offset: int = 0,
    lists: bool = True,
    act_id: int | None = None,
) -> dict:
    """A session law (act, resolution or ballot measure) by year (or session slug) plus chapter or bill
    (e.g. year_or_slug="2023", chapter="130" or bill="HB2689"; a ballot measure as chapter="PROP-207", held with the
    volume after its November election and found under the election's year too, a caveat saying so). Returns heading, bill, signature and effective
    dates, the ARS sections it changes (and the earlier session laws it amends: `target_*`), the later acts that
    amended or repealed its sections (`amended_by`), and an index of its units; the OCR text only with `include_text=True`
    or for one `act_section`, paged by `offset`/`max_chars`. From 1978 the text shows wording the bill struck
    as `~~deleted~~` (rough OCR), and where marked, wording it added (underlined in 1978-82 and 1990-95) as
    `++added++`. Without chapter or bill, lists the year's acts, 200 at a time from `offset`. lists=False returns
    the act's dates, title and counts without the lists of units, changes, summaries, later amendments and item
    vetoes. `act_id` (the id on other tools' rows: a floor or committee vote's, a bill's, an amendment's) gives that
    act alone, without year_or_slug; given with a year, chapter or bill that name another act, the act id decides and
    an argument_ignored caveat names the others. A change's own `eff_kind`, `eff_date`, `eff_clause` and `eff_uncertain` hold where
    it differs from the act's dates (null: the act's apply); `eff_kind` "conditional" with no date waits on the
    clause."""
    return store.get_act(_con(), year_or_slug, chapter, bill, include_text, act_section, max_chars, offset, lists, act_id)


@_tool()
def search(
    query: str,
    kind: str = "all",
    year_from: int | None = None,
    year_to: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict:
    """Full-text search (SQLite FTS5; plain words are matched as exact terms, or write FTS syntax yourself: a quoted
    phrase, query='"open container"', finds the words together, where open container finds sections holding both).
    `kind`: "sections" (newest text of each ARS section), "acts" (session-law units from 1997 on), "messages"
    (the governor's messages, 1912 on), "bills" (bills whose short title holds every term, passed or not, 1997 on,
    newest first, each with the act it became where it did) or "all"; `offset` pages each kind's results.
    Year bounds apply to the snapshot year for sections and the session year for acts and bills."""
    return store.search(_con(), query, kind, year_from, year_to, limit, offset)


@_tool()
def diff_section(
    section: str,
    year_a: int,
    year_b: int,
    version_a: int | None = None,
    version_b: int | None = None,
    max_chars: int = store.DEFAULT_MAX_CHARS,
) -> dict:
    """Unified diff of an ARS section's text between two compilation years that both have a snapshot."""
    return store.diff_section(_con(), section, year_a, year_b, version_a, version_b, max_chars)


@_tool()
def get_citations(
    section: str,
    kind: str = "all",
    limit: int = 200,
    year_from: int | None = None,
    year_to: int | None = None,
    changes_only: bool = False,
    counts_only: bool = False,
) -> dict:
    """Everything that refers to an ARS section, whether or not it changes it: act units that cite it (with
    `changes_it` telling you which ones amend, add, repeal or renumber it) and compiled sections that
    cross-reference it. Any citation form is matched ("A.R.S. § 13-1401", "section 13-1401, Arizona Revised
    Statutes", a bare number). `kind`: "acts", "sections" or "all". year_from and year_to keep only the acts of
    those years and the citing sections' snapshots of those compilation years. changes_only=True keeps only the act
    units that change the section. counts_only=True returns the counts, and the act units per year, without the
    rows."""
    return store.get_citations(_con(), section, kind, limit, year_from, year_to, changes_only, counts_only)


@_tool()
def get_legislature(
    year_or_slug: str | int,
    chamber: str | None = None,
    district: int | None = None,
    party: str | None = None,
    include_officials: bool = True,
) -> dict:
    """Who served: the members of the Senate and House (name, party, district, home, and a note where one resigned
    or was appointed), the elected state officials (Governor, Secretary of State, Attorney General, Treasurer,
    Superintendent, Mine Inspector, Corporation Commission, Supreme Court, members of Congress) and the governor,
    for a session slug or each session of a year, as the Session Laws list them. Filter members by `chamber`
    ("senate"/"house"), `district` or `party`. Rosters cover 1912 on (one a legislature to 1947; 1975's from the journals, the Session Laws printing none; `roster_gaps` says what the index lacks); districts from 1967. Each member
    carries a `person_id` for get_person. `counts` is everyone listed; `seats` the chambers' size (30 and 60 from
    1967); `serving` those listed less any who left mid-term. A member replaced mid-term carries
    partial_term.left_mid_term and `replaced_by`, the successor `replaced` (inferred where the legislature's later
    rosters no longer name the predecessor: 2006, David Burnell Smith by Nancy Barto; a recall's from the canvass: 2011,
    Pearce by Lewis). An official filled from a
    journal's officers page (the chambers' officers and staff, 1923-1996, where the Session Laws list none) carries
    `journal_page` ("38778 p3"), its Arizona Memory item and page; others carry null. `governor` is the governor
    of the session's opening message (`governor_from` says so, or "officials list"; where neither names one, "veto
    letters" for the one governor who signed them, or "signatures" for the one whose signature the session's volume
    prints, with `governor_note` saying so, and null with a note where none is read), who may not have held the office
    all session: `veto_signers` gives the governors who signed its veto letters (name, letters, first and last date),
    and `governor_note` says where the officials list or the letters name another (2009: Napolitano gave the message,
    Brewer signed the vetoes). include_officials=False
    returns the members only, without the officials, the volumes, the page citations and the governor's message
    heading. A session not yet adjourned carries `sine_die_note` in its session row."""
    return store.get_legislature(_con(), year_or_slug, chamber, district, party, include_officials)


@_tool()
def find_person(name: str, limit: int = 200, near: bool = False) -> dict:
    """Every session in which a legislator or elected state official is listed, by name: each word given must
    appear in the printed name, in any order, ignoring case and accents ("fann", "Karen Fann", "Bolin"); a nickname
    the roster prints beside the name counts ("Rusty Bowers" for Russell "Rusty" Bowers).
    Returns their roster rows (chamber, district, party) and offices held, and the governor's messages they gave.
    A `person_id` (get_person) is on each roster row, and on an office where the name fits one legislator's roster
    names, first name spelled out (Jane Dee Hull, Secretary of State); otherwise null. Committee seats carry the
    printed `name` and a `person_id` where one member of that legislature and chamber fits it. `candidacies` lists
    every race the name ran in on the Secretary of State's statewide canvasses (state, legislative and congressional
    offices; winners and losers), with votes, `winner`, and a `person_id` where the candidate is linked to a roster.
    Opt-in `near`=True: where nothing matches, `near` lists the people whose surname a word of the name contains
    ("AKUNASEK" holds Kunasek) or is one letter from (a stray letter before or after, one more, missing or
    different), each with `person_id` (or null for an official no roster names) and the `reason`; empty where
    something matched, and then `also_near` lists the people whose surname is one letter from a word of the name
    ("Burgess" finds Judy Burges there)."""
    return store.find_person(_con(), name, limit, near)


@_tool()
def get_person(person_id: str, include_committees: bool = True, include_citations: bool = True) -> dict:
    """One legislator's whole career in the rosters, by the `person_id` find_person gives ("hull-jane-d-34-house": built from their
    first roster entry, so it changes when that entry's reading or linking changes; a key an earlier release published
    for entries since joined to or split from another person is redirected where the index records it, and the answer
    then says so; any other old key is not found, so look the name up again with find_person): each legislature and
    chamber they sat in, with party, district and home, and how each term was linked to the one before
    (`linked_by`). The links are inferred from names and homes; read `linked_by` before relying on one.
    `committees` lists the committee seats and `offices` the state offices tied to the person by name (a seat or
    office that could be another's is left out). include_committees=False and include_citations=False leave out the
    committee seats and the roster pages' citations."""
    return store.get_person(_con(), person_id, include_committees, include_citations)


@_tool()
def get_governor_message(year_or_slug: str | int, max_chars: int = store.DEFAULT_MAX_CHARS, offset: int = 0) -> dict:
    """The governor's message to the legislature as the Session Laws print it: the opening address (from the
    1980s "The State of the State"), and special-session and budget messages, 1912 on (1912-1982 from Arizona Memory's message volumes, later ones from the Session Laws). OCR text, paged by
    `offset`/`max_chars`, with the governor, the date as printed (`date`) and as a day (`day`, YYYY-MM-DD) and the
    source pages."""
    return store.get_governor_message(_con(), year_or_slug, max_chars, offset)


@_tool()
def get_committees(
    year_or_slug: str | int | None = None,
    committee: str | None = None,
    name: str | None = None,
    names_only: bool = False,
    year_from: int | None = None,
    year_to: int | None = None,
    person_id: str | None = None,
    role: str | None = None,
) -> dict:
    """Committee assignments for a session or year: each standing and joint committee with its chair, vice chair
    and members, as a dated snapshot (`as_of`, `source`). Filter by `committee` (words of its name) or a
    member's `name`. Held for 1996, 2000 and 2002 (a few committees each, azleg.gov via the Wayback Machine), 2003-2016 (azleg.gov via the Wayback Machine) and 2017-2026 (members' pages via the Wayback Machine,
    partial), with the journals' printed rosters; `members_without_seats` names the session's members no seat is held for; a seat
    marked `carried_from` is the member's in the legislature's first session, with none captured for the second.
    `sources` gives each session's source once. `names_only` lists the committees (name, chamber, seat count) without
    their members: a year's whole roster runs to tens of kilobytes, so list the names first and ask for one.
    `year_from` and `year_to` bound the years (with or without `year_or_slug`), `person_id` (get_person) keeps one
    person's seats across every session, and `role` ("chair", "vice chair", "member") the seats of that role."""
    return store.get_committees(_con(), year_or_slug, committee, name, names_only, year_from, year_to, person_id, role)


@_tool()
def get_committee_votes(
    year_or_slug: str | int | None = None, bill: str | None = None, committee: str | None = None, limit: int = 200
) -> dict:
    """Committee roll calls from the chambers' committee minutes on azleg.gov (captured live or through the Wayback
    Machine) and azleg.gov's bill-status pages: for a session or year, one `bill` ("HB2078") or one `committee` (words of its
    name), each vote's date (the meeting's; azleg.gov's bill pages give the report's, often a day later), chamber,
    committee, motion, recommendation, outcome, counts (House: ayes-nays-present-absent; Senate: ayes-nays-not voting)
    and mover, with `act_id` (get_act) where the session enacted the bill. `recommendation` is what the motion proposed,
    in the clerks' abbreviations (DP, DPA, DPA/SE, DNP, C&P, AMEND C&P, or 'confirm' for a governor's nominee, with
    `nominee` and `office`); with `outcome` "failed" the committee voted it down, which azleg.gov's bill pages print
    as FAILED. The minutes give only the counts; a roll call from the bill-status pages lists each member's vote
    (`votes`). Coverage differs by chamber and year: `coverage.years_by_chamber`, `few_votes` and
    `member_votes_years` say what is held, and no vote in a year a chamber is not covered is no evidence that no
    committee voted."""
    return store.get_committee_votes(_con(), year_or_slug, bill, committee, limit)


@_tool()
def get_floor_votes(
    year_or_slug: str | int | None = None,
    bill: str | None = None,
    name: str | None = None,
    motion: str | None = None,
    person_id: str | None = None,
    outcome: str | None = None,
    limit: int = 200,
    offset: int = 0,
    with_majority: bool | None = None,
    order: str | None = None,
    question: str | None = None,
    by_party: bool = False,
    compact: bool = False,
) -> dict:
    """Floor roll calls from the chambers' journals (Senate 2007-2025, House 2009 and 2014-2025; the Arizona Memory
    Project's scans for 1947-1996 (a journal kept where under 15 percent of its roll calls fail its checks) and
    2003-2013, checked only against the journal itself before 1997) and azleg.gov's
    bill status roll calls and overviews of 1997-2002 (some counts only, no names), for a year, a range of years
    ("2019-2024") or a session: every vote on one `bill` ("SB1227") with the names on each side (each with
    `member_id` and `person_id` where linked), one member's votes (`name`) or one person's across every term
    (`person_id`, get_person; `year_or_slug` then optional), each with how they voted (`member_vote`) and whether
    with the side the vote went to (`with_majority`: the yes side where its outcome is passed, the no side where failed,
    so the ayes of a vote that fell short of a majority of the members lost; the larger count where no outcome is
    recorded); with none of these, the session's votes. `motion` ("third reading",
    "final reading", "committee of the whole", "conference report", "concur", "reconsider", "confirmation") and
    `outcome` ("passed", "failed") narrow the list; `limit` and `offset` page it (`total` counts all). A member's or
    person's lookup is newest first (`order="asc"` for oldest), gives `counts` over all their matched votes (yes, no,
    not_voting, with_majority, against_majority, years) and takes `with_majority` (true/false) to keep only the votes
    with or against the winning side. Each vote's `question` says what it decided: "measure" (the bill's passage),
    "amendment" (with the floor amendment's author, else its mover, `amendment_by`, where printed), "procedure" or "nomination"; null where the
    journal's text does not say. A failed amendment is not a failed bill. `question` also filters the list. Each vote has
    its date (null where the journal gives none: the 1975-1989 Senate's list of bills failed in Committee of the
    Whole), journal page, tallies, outcome and how it is known (`outcome_basis`), `emergency` (true where the vote
    carried the emergency clause: the journal's "(Emergency)", or for 2003-2008 the act's clause; false otherwise,
    and for a vote the journal marks "Without Emergency", whose note keeps the words), `vacant` (the seats vacant at
    the vote, where the journal counts them), and `act_id` (get_act) where the session enacted the measure. `by_party=True` adds to each vote that names its members `by_party`, each
    party's yes, no and not_voting (the roster's party that session; an unlinked name or a member with no party under
    "unknown"; not voting includes excused and absent), and on a member's or person's lookup `with_party` on each
    vote (true where their yes or no went with most of their own party's yes and no votes, false against, null on an
    even split or no yes or no) and `counts.with_party` (with, against, ties, party_unknown). `compact=True` leaves
    each vote's title and context out of a member's or person's lookup."""
    return store.get_floor_votes(
        _con(),
        year_or_slug,
        bill,
        name,
        motion,
        person_id,
        outcome,
        limit,
        offset,
        with_majority,
        order,
        question,
        by_party=by_party,
        compact=compact,
    )


@_tool()
def get_sponsors(
    year_or_slug: str | int | None = None,
    bill: str | None = None,
    name: str | None = None,
    person_id: str | None = None,
    limit: int = 500,
    offset: int = 0,
    bill_files: bool = False,
) -> dict:
    """A bill's sponsors in both chambers, each with its `chamber` and `source`: the Senate journal's history of bills
    (2007-2025) and the House journal's (2015-2025), the Senate journal's index of senators (2007-2022), and for
    1997-2006 azleg.gov's bill status overviews and introduced bill texts; a House bill of 2007-2014 that never reached
    the Senate has none. One `bill`'s prime sponsors and co-sponsors, one member's measures (`name`), or one person's
    across every term (`person_id`; `year_or_slug` then optional, else a year, range "2019-2024" or session), each
    with its role, chapter if enacted, veto, short title, `member_id` and `person_id`. `limit` (500 unless given, at most 3000) and
    `offset` page a long list; a `truncated` caveat gives the `next_offset`. `bill_files=True` adds
    `bill_file_sponsors`: the sponsors Arizona Memory's bill files print for 1969-1996 (names as printed, prime
    first, each with its `confidence` and `source`), the same filters applied."""
    return store.get_sponsors(_con(), year_or_slug, bill, name, person_id, limit, offset, bill_files)


@_tool()
def get_officeholders(office: str, year_from: int | None = None, year_to: int | None = None) -> dict:
    """Everyone who held a statewide office, in order, with the first and last session each is seen in: Governor,
    Secretary of State, Attorney General, Treasurer, Superintendent, Mine Inspector, Corporation Commissioner, the
    Supreme Court, and members of Congress. For the governor the governor's messages are read with the officials
    lists, and a governor first seen in a year no term began is flagged `partial_term` (inferred). Each holder
    carries the sessions and pages behind it, and a `person_id` (get_person) where the name fits one legislator's. A
    Corporation Commissioner or Supreme Court justice is listed under every title the lists print (chairman, chief
    justice, vice chief justice), with `roles` giving each title held and its years. `variants` are the other spellings
    printed; a name the lists print one letter from the canvass's winner of an election that seated the holder is
    given as the canvass spells it, with `name_from` saying so (the Treasurer the 2015-2018 volumes print DeWitt)."""
    return store.get_officeholders(_con(), office, year_from, year_to)


@_tool()
def get_vetoes(
    year_or_slug: str | int,
    bill: str | None = None,
    include_text: bool | None = None,
    include_summaries: bool = True,
    counts_only: bool = False,
) -> dict:
    """The governor's vetoes as the Session Laws print them (veto letters 1939 on, and until 1971 the vetoed bills
    themselves): for a year or session, optionally one `bill` ("HB2162"). Each row has the bill, the letter's date
    (`date` as printed, "April 25 2000"; `day` as 2000-04-25, null where no date is read), its addressee, whether it vetoes items of an appropriation (`line_item`) and the governor who signed the letter
    (`signer`, as read under it; null where the signature is not read); `include_text` adds the letter, which
    comes by default when one `bill` is asked for. A row of kind `journal` is a veto only the journal's history of
    bills records (no letter names the bill). A letter row's `subject` notes a check of its bill number against the
    session's other records (a misread number put right, or an act of the bill held). include_summaries=False leaves
    the staff summaries off each row.
    counts_only=True returns the totals and the number of vetoes by month of the letter, without the rows."""
    return store.get_vetoes(
        _con(), year_or_slug, bill, include_text, include_summaries=include_summaries, counts_only=counts_only
    )


@_tool()
def get_ballot_measures(
    year_or_slug: str | int | None = None,
    number: int | None = None,
    include_pamphlet: bool = False,
    max_chars: int = 2000,
) -> dict:
    """Ballot propositions and their statewide yes and no votes, as the Session Laws print the election results
    (the 1914 election on; the first volume that prints one is 1915's): by the year or session whose volume prints them (a session's volume prints the election before it)
    and/or by proposition `number`. A measure of an election not yet canvassed has the Secretary of State's
    unofficial count so far (`status` "unofficial", `as_of`, `passed` null): say it is unofficial when quoting it.
    A measure numbered but kept off the ballot has no votes and `not_on_ballot`, the reason as Council's memo or the
    pamphlet prints it ("Ruled off ballot"): say it was not on the ballot, not that its count is missing.
    include_pamphlet=True adds each measure's `pamphlet` from the Secretary of State's publicity pamphlet (1912-2024):
    its official and descriptive titles, Legislative Council's analysis summary, the number of arguments for and
    against, the pages of each part and the link, and the measure's own text (`text`, cut at `max_chars`): it is
    the law put to the voters, so it is given though Arizona Memory labels the scans in copyright; the analysis and
    arguments are not (`text_released_parts` names what is given). get_pamphlet gives the parts in full."""
    return store.get_ballot_measures(_con(), year_or_slug, number, include_pamphlet, max_chars)


@_tool()
def get_pamphlet(
    year: str | int,
    number: int | None = None,
    part: str | None = None,
    max_chars: int = 8000,
    language: str = "en",
) -> dict:
    """The Secretary of State's initiative and referendum publicity pamphlets (1912-2024, English; Spanish 1980 on,
    `language="es"`), from the Arizona Memory Project's scans. `year` is the election's ("2006", or "1950 Special"
    where a year had a special election too). Without `number`, each pamphlet of the election and the measures it
    presents (number, titles, pages, arguments for and against). With `number`, that measure: its titles, Legislative
    Council's analysis summary, its parts with their pages (`part` one of official_title, descriptive_title, text,
    analysis, fiscal_impact, council_arguments_for, council_arguments_against, arguments_for, arguments_against,
    ballot_format, or "sections"), the A.R.S. sections its printed text adds, amends or repeals (`sections`, read from
    the pamphlet, not the Session Laws, each with its text), and its ballot measure and act. Text is cut at
    `max_chars` a part or section. The scans are labelled in copyright, but the measure's own text is the law put to
    the voters, so the English pamphlet's text part and its sections' text are given (`text_released_parts`
    ["text"]); Council's analysis, the fiscal impact statement, the arguments, the ballot format and the whole of a
    Spanish pamphlet (a translation) are not, and the link opens the scan."""
    return store.get_pamphlet(_con(), year, number, part, max_chars, language)


@_tool()
def get_election_results(
    year: int | None = None,
    office: str | None = None,
    district: int | None = None,
    candidate: str | None = None,
    election: str | None = None,
    person_id: str | None = None,
    offset: int = 0,
    election_exact: bool = False,
    year_from: int | None = None,
    year_to: int | None = None,
    office_group: str | None = None,
    include_coverage: bool = True,
) -> dict:
    """Candidates' votes in every race, from the Secretary of State's official statewide canvasses (generals from 1974, primaries from 1992;
    `coverage.elections` lists each election held; one not yet canvassed is the unofficial count so far: rows with
    `status` "unofficial" and `as_of`, no winner marked, no county figures): by election `year`, `office` ("State Senator", "Governor", a word
    of it), `district`, a `candidate`'s name, or `election` ("primary", "general", "special"). Each row has the party,
    votes, the counties' figures, the winner mark and where it comes from (`winner_by`: the canvass, or filled from
    the roster, the general, the votes, or the votes and the officials list; a general left with no winner carries
    `race_note`, why, where known: the top candidate read is then not the winner), whether the counties sum to the total (`checked`),
    `read_note` on a scanned row (1974-1996, and some 2012-2024 PDF pages) settled by a looser check than two readings laid out alike (a county's figure
    may be a digit off or under the wrong county; the total stands; `coverage.election_parts` counts them as
    `read_loosely`; there `complete` says whether every legislative district's Senate and House races were read,
    `complete_covers` that it does not cover the U.S. House or statewide races, and `districts_lacking` names each
    district race the index holds no candidates for); a county figure with `read` "ocr" rests on one reading of a
    scan: rely on the total. `seats` is the seats the race fills (a primary: each party's nominees), `write_in` marks a
    write-in, `candidate_printed` the name as read where the roster's spelling replaced a misread one, and `checks`
    the checks a row failed. For a legislator the
    roster member (`member_id`) and the person (`person_id`, for get_person). Pass `person_id` (from find_person or
    get_legislature) for every race that person ran in as a legislative candidate. At most 500 rows a call: `offset` pages past them. Each row's `party` is as printed; `party_code` gives the party as one code (REP, DEM, LBT, GRN, IND,
    NONE ...), null where none is known. `election_exact`, `year_from`, `year_to` and `office_group` ("legislature" or "congress") narrow the rows, and
    the caveats with them. include_coverage=False gives the coverage of the rows' own elections only, not of every
    election held."""
    return store.get_election_results(_con(), year, office, district, candidate, election, person_id, offset,
                                      election_exact, year_from, year_to, office_group, include_coverage)  # fmt: skip


@_tool()
def get_appropriations(
    agency: str | None = None,
    fiscal_year: int | None = None,
    year: int | None = None,
    chapter: str | None = None,
    name: str | None = None,
    code: str | None = None,
    linked_only: bool = False,
    limit: int = 200,
    session: str | None = None,
    act_id: int | None = None,
    agency_key: str | None = None,
    by_year: bool = False,
    offset: int = 0,
) -> dict:
    """What the Legislature appropriated and what was spent: the lines of the State's Annual Financial Report (GAO,
    Legal Budgetary Basis; FY2002-FY2025 held), each with its carry-in, general and capital outlay
    appropriations, supplementals and adjustments, net appropriation, expenditures, lapsed authority and carry-out,
    as printed in whole dollars (get_executive_budget's figures are in thousands, with decimals), and the act section
    that made it where one is linked. Filter by `agency` (a word of its name, or its
    three-letter code), `fiscal_year` (the year ending June 30), the line's `name` (a word of it) or APCAT `code`, or
    the act that made it (`year` and `chapter`, e.g. 2022 and "313", with `session` (its slug) where two sessions of
    a year share a chapter number, or `act_id`); `linked_only` for linked lines only. Before FY2009 a line's `agency`
    is its department and `division` the heading under it ("ACUTE CARE"). Each line's `agency_key` is one agency
    across the years (its three-letter code where printed or known, else "name:..."); pass `agency_key` with
    `by_year=True` for that agency's lines summed by fiscal year, with OSPB's actual beside them (separately) where
    the Executive Budget prints it. `offset` pages a long list; a `truncated` caveat gives `next_offset`."""
    return store.get_appropriations(
        _con(), agency, fiscal_year, year, chapter, name, code, linked_only, limit, session, act_id, agency_key, by_year, offset
    )


@_tool()
def get_executive_budget(
    agency: str | None = None,
    fiscal_year: int | None = None,
    table: str | None = None,
    kind: str | None = None,
    name: str | None = None,
    limit: int = 300,
    agency_key: str | None = None,
    offset: int = 0,
) -> dict:
    """The Governor's Executive Budget agency tables (OSPB's agency detail books, FY2008-FY2027 with gaps), in
    thousands of dollars: for an `agency` (a word of its name) and `fiscal_year`, each program, appropriated fund,
    expenditure object or special line item (`table`: "PROGRAM", "FUND", "EXPENDITURE", "Special Line") with, under
    `thousands`, the Governor's `recommendation`, the `appropriation` (or `expenditure_plan`) and the `actual`
    spending, and under `from` the book, column label and page each came from. `kind` filters to one of them. OSPB's
    actual is per agency, program and fund, never the AFR's line (get_appropriations). `agency` matches any agency
    whose name holds the words (an `ambiguous` caveat lists the agency keys when it matches several: "Education" is
    both the Department and the Board); `agency_key` (as in get_appropriations: "EDA", "DCA") picks one agency
    across the books, whatever each printed its name as. Figures are thousands with decimals (get_appropriations's are
    whole dollars). The FY2008-FY2013 books print performance measures beside the money tables: a caveat says so
    where an answer draws on them. `offset` pages a long list; a `truncated` caveat gives `next_offset`."""
    return store.get_executive_budget(_con(), agency, fiscal_year, table, kind, name, limit, agency_key, offset)


@_tool()
def get_candidate_filings(
    year: int | None = None,
    election: str | None = None,
    office: str | None = None,
    district: int | None = None,
    party: str | None = None,
    kind: str | None = None,
    person_id: str | None = None,
    limit: int = 500,
    office_group: str | None = None,
) -> dict:
    """Who filed to run, wrote in or withdrew, by race: the Secretary of State's candidate lists (1998-2026, none for
    2016). Filter by `year`, `election` ("primary", "general", "special_primary", "special_general", "ppe"), `office` (a word of it: "State Senator",
    "Representative"), `district`, `party` ("Republican", "Democratic", ...), `kind` ("nomination", "write-in",
    "withdrawn") or `person_id`. Each row has the office as printed, party, candidate, kind, status (active,
    withdrawn, withdrawn late, removed, deceased) and its date, the date filed where printed, the source list and the person where linked.
    For who won, use get_election_results. Each row's `party` is as printed; `party_code` gives the party as one code (REP, DEM, LBT, GRN, IND,
    NONE ...), null where none is known. A `district` alone matches both legislative and congressional districts of
    that number; `office_group` ("legislature" or "congress") keeps one."""
    return store.get_candidate_filings(_con(), year, election, office, district, party, kind, person_id, limit, office_group)


@_tool()
def get_fiscal_notes(
    bill: str | None = None,
    year_or_slug: str | int | None = None,
    text: bool = True,
    max_chars: int = 8000,
    limit: int = 50,
) -> dict:
    """The Joint Legislative Budget Committee's fiscal notes for a bill (1997 on, as azleg.gov posted them): its
    title, sponsor, the stage the note costs (`status`: "As Introduced", "As Amended by Senate APPROP"), who asked
    for and prepared it, whether its header says revised (`revised`), whether it costs an amended version (`amended`),
    the file's later-version mark (`version`: "a", "r"; null for a bill's first note; a bill's notes come in their
    files' order), the act the bill became (`act_id`) and the text with the estimated impact (`text=False` for the
    list only). By `bill` (HB2035) with `year_or_slug`, or every note of a session."""
    return store.get_fiscal_notes(_con(), bill, year_or_slug, text, max_chars, limit)


@_tool()
def get_amendments(
    bill: str | None = None,
    year_or_slug: str | int | None = None,
    chamber: str | None = None,
    strike_everything: bool | None = None,
    section: str | None = None,
    text: bool = True,
    max_chars: int = 6000,
    limit: int = 50,
    newest_first: bool = False,
    offset: int = 0,
    status: str | None = None,
    changes_only: bool = False,
) -> dict:
    """The amendments azleg.gov posted for a bill (1997 on), each `status` "adopted" or "proposed" (offered, not
    necessarily adopted; filter with `status`), a conference committee's as committee "CONFERENCE COMMITTEE" (2001 on, as
    azleg.gov lists them; its minority reports are not read): the chamber, the committee (as coded, "APPROP",
    "GOVREF"; `committee_name` where a heading prints its name, "Natural Resources, Energy & Water") or a floor
    amendment's sponsor (`floor_sponsor`, a surname; `floor_sponsor_person_id` for get_person
    where the session's roster has one member of that name), whether it struck everything after the enacting clause, the A.R.S.
    sections it names (`cites`), the act the bill became (`act_id`) and the text (`text=False` for the list only).
    By `bill` (SB1012) with `year_or_slug`, every strike-everything amendment of a session
    (`strike_everything=True`), or the amendments naming a `section` ("15-203"). Oldest first; `newest_first=True`
    for the latest sessions first, `offset` to page past `limit` (500 at most). Adopted is not enacted.
    changes_only=True keeps only the cites the amendment's own text says it amends, adds or repeals (with `section`,
    only the amendments that change that section)."""
    return store.get_amendments(_con(), bill, year_or_slug, chamber, strike_everything, section, text, max_chars, limit,
                                newest_first, offset, status, changes_only)  # fmt: skip


@_tool()
def get_bill_summaries(
    bill: str | None = None,
    year_or_slug: str | int | None = None,
    chamber: str | None = None,
    text: bool = True,
    max_chars: int = 6000,
    limit: int = 50,
) -> dict:
    """The legislative staff's fact sheets of a bill (1997-2006, as azleg.gov posted them): one for each stage it
    reached in each chamber (a committee, Caucus and COW, as passed, as transmitted to the Governor), with its date
    where printed, the bill's title where the sheet prints one under the bill's heading (else null), the act it became
    (`act_id`) and the text (`text=False` for the list only). By `bill` (HB2001) with `year_or_slug` (a year, or a
    session slug where a bill number recurs), or every sheet of a session. Staff's words, not the bill's."""
    return store.get_bill_summaries(_con(), bill, year_or_slug, chamber, text, max_chars, limit)


@_tool()
def get_opinions(
    number: str | None = None,
    section: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    query: str | None = None,
    limit: int = 50,
    include_text: bool = False,
    max_chars: int = 8000,
) -> dict:
    """The Arizona Attorney General's opinions: azag.gov's (1998 on, its pending requests too) and the Arizona Memory
    Project's scans (read by OCR; dated from 1894, some territorial ones undated: `coverage` gives the years held), one row each, an opinion in both sources once (azag.gov's text kept). By
    `number` ("I24-013", "24-013", "62-1-L"; before 1980 the opinions print no "I"; a request "R24-020"), by an A.R.S.
    `section` the text cites ("41-1001"; "AC1939 38-502" for the 1939 Code's, which opinions before 1956 cite), by
    `year_from`/`year_to`, or by words of the title and text (`query`); filters combine. Each row has the number as
    printed, request number, date, Attorney General, title, `status` (issued, withdrawn, pending), the text's `source`
    and how it was read (`text_from`: pdf text layer, ocr, page), the mean OCR `confidence`, pages, links (azag.gov,
    Wayback, Arizona Memory), a `citation`, the source's `rights` label (a fact; Arizona Memory's says in copyright),
    `rights_basis` (why the text is given all the same: an official's legal opinion is public domain under the
    government edicts doctrine) and `cites` (the A.R.S. sections the text names). The text, both sources', only with
    include_text=True, cut at `max_chars` each; `query` searches every opinion's title and text. Text read by machine
    (Tesseract OCR) has an `ocr_text` caveat with its confidence, and names the pages read under 70: check the scan
    before quoting. Oldest first, or with `query` the best matches first; `limit` up to 500. Opinions advise; they are
    not law, and a cite is a mention, not a holding."""
    return store.get_opinions(_con(), number, section, year_from, year_to, query, limit, include_text, max_chars)


@_tool()
def get_scheduled_repeals(
    date_from: str | None = None, date_to: str | None = None, title: int | None = None, limit: int = 200
) -> dict:
    """The sections set to be repealed, by date: Legislative Council's Statutory Delayed Repeals (each section it
    lists, and each section of a chapter or article it lists), and the sections whose newest compiled text prints
    "(Rpld. 1/1/27)" or "(Conditionally Rpld.)" under its heading with no Council row (`source` "printed in the
    heading", `compilation_year` the snapshot it was read from, `not_listed_in` a later whole-title compilation
    without it). `date_from`/`date_to` are years ("2027") or dates ("2027-07-01"); a span leaves out conditional
    repeals with no date. `title` keeps one A.R.S. title. Each row has the section, its heading, the date, `kind`
    (repeal, conditional_repeal), the condition, Council's citation and the repealing act, `changed_since` (later
    acts that amended the session-law section setting it, which may have moved the date), `date_changed_by` (those
    that leave Council's date in doubt), `undone_by`, `passed`, `added_again` (adds of the number after the repeal took
    effect: a new section, not the repealed one) and `printed` (the heading's own note).
    A repeal a later act cancelled before its date is left out and named in `coverage.cancelled_left_out` (`citation`,
    `date`, `undone_by`). Council's list is as of its edition: check the act."""
    return store.get_scheduled_repeals(_con(), date_from, date_to, title, limit)


@_tool()
def get_district(
    district: int | None = None,
    kind: str = "legislative",
    year: int | None = None,
    geometry: bool = False,
    election_year: int | None = None,
    include_figures: bool = True,
    place: str | None = None,
    include_places: bool = False,
) -> dict:
    """A legislative district (or `kind="congressional"`) of a redistricting map: the map the Legislature sitting in
    `year` was elected under (in November of the even year before; so 2022 gives the 2011 map, and its 55th
    Legislature), or the map an `election_year`'s election used (2022 gives the 2022 map, and the 56th Legislature it
    elected), else the newest. Held: the commission's 2022-2030 map, and the Census Bureau's outlines of the maps
    drawn in 2011 (elections 2012-2020) and 2002 (legislative 2004-2010, congressional 2002-2010). Returns the
    counties it covers with each one's population inside it, and its members (sitting in `year`, elected in
    `election_year`, else the newest session under the map). For the 2022 map also the Independent Redistricting
    Commission's figures (population and deviation, demographics; and, under `recounted_on_2022_lines`, its
    competitiveness and the 2016-2020 statewide races recounted inside the 2022 lines, which are not how the district
    with that number voted then). The earlier maps carry the same keys in `figures`, all null (the recounted block's
    key names the map's own lines). Without `district`, every district of the map. `geometry=True` adds the outline as
    GeoJSON. Each member carries the roster's note, and partial_term where they resigned or took the seat mid-term,
    as get_legislature gives them. include_figures=False leaves out an earlier map's figures, whose keys are all null.
    `place` (a city, town or census-designated place, "Flagstaff") returns instead
    the place (its 2020 population, kind, counties) and the district or districts of the map holding it, each with
    the place's population inside it, its share (`share_pct`) and, for legislative districts, the members.
    `include_places=True` adds to each district `places`: the cities, towns and CDPs inside it with the population of
    each inside the district and its share of the place. Both count the 2020 census block groups by their centre
    point, so a place's split is approximate."""
    return store.get_district(
        _con(), district, kind, year, geometry, election_year, include_figures, place=place, include_places=include_places
    )


@_tool()
def get_voter_protected(
    measure_year: int | None = None,
    measure_number: int | None = None,
    section: str | None = None,
    amended_since: int | None = None,
    limit: int = 200,
) -> dict:
    """The statutes the voters protected (Ariz. Const. art. IV, pt. 1, sec. 1: the Legislature may amend them only to
    further the measure's purpose, by three-fourths of each house, and may not repeal them), as Legislative Council's
    Proposition 105 table lists them: each section with the measure that enacted, amended or repealed it (`election`
    year, `proposition`, `kind` initiative or referendum, `subject`, `fund` where the measure set up one in the
    section) and `later_action`, Council's list of the acts (or later measures) that changed it since, each with its
    session law citation, what it did and `act_id` (get_act) where the index holds the act. `unit` says whether a
    row protects a section or a whole "article", "chapter" or "title" (then with its `title`, `chapter`, `article`
    and a plain `label`; `section` stays as Council printed it, "T38, C38, A4"), and `version` which of a section's
    versions a row is (13-1204's 1 and 2). `measure_year` and `measure_number` (2020, 207) give one measure's
    sections, `section` one section; `amended_since` (a year) keeps the later actions from that year on and only the
    sections that have one. Council's list as of its date: an
    amendment may have changed parts of a section the voters did not enact, so it needed no three-fourths vote."""
    return store.get_voter_protected(_con(), measure_year, measure_number, section, amended_since, limit)


@_tool()
def get_bills(
    year_or_slug: str | int,
    limit: int = 500,
    offset: int = 0,
    outcome: str | None = None,
    sponsor: str | None = None,
    counts_only: bool = False,
    flag: str | None = None,
    bill_files: bool = False,
) -> dict:
    """Every bill, resolution and memorial of a session ("56th-legislature-2nd-regular-session") or a year, one row
    each, House then Senate: reference title (a strike-everything amendment's new subject after it, "(now: ...)"), prime sponsor (with `person_id` for get_person), outcome (`enacted`
    with `act_id`/`chapter` for get_act, `filed` for a resolution sent to the Secretary of State, `vetoed` whole,
    else none known), `line_item_veto`, and whether versions, floor votes or a fiscal note are held. Page with
    `offset`; `limit` up to 3000. outcome keeps only the measures with that outcome: "enacted", "vetoed", "filed" or
    "none". sponsor keeps only the measures whose prime sponsor is that person_id, or whose name holds every word
    given ("Kavanagh"). counts_only=True returns the counts by outcome and by prime sponsor (introduced, enacted,
    vetoed), without the rows. flag keeps only the measures whose act is flagged: "emergency_disputed" (its emergency
    clause may have failed, as get_act says) or "without_signature" (law without the Governor's signature); each row
    then carries the act's without_signature and signed_date. bill_files=True adds Arizona Memory's bill files of 1969-1996: each row's `bill_file`
    (the file's title, sponsors, outcome as read: signed, law without signature, vetoed, filed, failed, held or
    unknown; chapter, signed date, each with its confidence, and `act_check` against the session law), a row for
    each measure only a file names, and coverage by year; get_bill_file gives one file's events."""
    return store.get_bills(_con(), year_or_slug, limit, offset, outcome, sponsor, counts_only, flag, bill_files)


@_tool()
def get_bill_file(bill: str, year_or_slug: str | int) -> dict:
    """One measure's bill file of 1969-1996 (Arizona Memory's Legislative Bill Files, each chamber's file of it):
    title and amended title, sponsors as printed (prime first, each with `member_id`/`person_id` where one roster
    member fits), outcome (signed, law without signature, vetoed, filed, failed, held or unknown) with chapter and
    signed date, and its events (first and second reading, referred, committee report with the committee's code,
    action and vote, committee of the whole, third and final reading with ayes, nays, not voting and excused,
    transmitted, the Governor's action), each with its `confidence` (high, medium, low) and `source` (file, page,
    form, reader). `act_check` compares the outcome and chapter with the act, `signed_check` the signed date with the
    act's, `journal_check` the bill with the one the journals' history of bills names for the chapter, and an event's
    `floor_vote_check` a tally with the journal's roll call that day. Each file links to its Arizona Memory page."""
    return store.get_bill_file(_con(), bill, year_or_slug)


@_tool()
def get_bill_versions(
    bill: str | None = None, year_or_slug: str | int | None = None, section: str | None = None, limit: int = 200
) -> dict:
    """A bill's versions as azleg.gov posted them (introduced, House, Senate, conference engrossed), from the Wayback
    Machine's captures: by `bill` ("HB2070") and `year_or_slug`, or by an A.R.S. `section` to list the bills whose
    act head proposed to change it, enacted or not. Each has the reference title, the act head (a strike-everything
    amendment's new subject shows here), the sections named, its capture, and the act it became (`act_id`), in the order
    the bill passed the chambers (a Senate bill's Senate engrossed version before its House one). The chaptered version azleg.gov lists last is that act: get_act gives its text. `label` is the version's own heading
    ("House Engrossed Senate Bill"), which azleg.gov lists as "House Engrossed Version"."""
    return store.get_bill_versions(_con(), bill, year_or_slug, section, limit)


@_tool()
def get_title(title: int, year: int | None = None) -> dict:
    """A title's table of contents as one compilation holds it: its chapters and articles with their names, and
    each section number and heading (link to get_section). Without `year`, the newest compilation holding at least
    90 percent of as many of the title's sections as the fullest one does (not one still being collected or one that
    archived a few sections only); with it, the newest at or before `year`; `years` lists every compilation holding
    the title. A partial title says how many sections it lacks."""
    return store.get_title(_con(), title, year)


@_tool()
def coverage(
    detail: bool = False,
    year: int | None = None,
    session: str | None = None,
    recesses: bool = False,
    timeline: bool = False,
    summary: bool = True,
) -> dict:
    """What the index holds, as a summary of about 20 KB: each compilation year's sections archived and listed,
    the sessions (with only the exceptions listed: parser recall under 1, no acts, unusual date sources), and
    counts of legislators, officials, messages, vetoes, ballot measures and committees; `spans` gives each part of
    the record's first and last year (`from`, `to`, `unit`) and its few missing years (`gaps`); `build` the build's
    counts in brief (its date, each part's headline count, the act parser's checks as counts, the staff summaries';
    `election_race_gaps` counts the races known held whose rows the index lacks).
    Pass `year` for that compilation's per-title detail, `session` (a slug or a year) for full session rows,
    `detail=True` for all, the build's every stat with them (each part's breakdown, the reviewed act-bill
    settlements, the phases' timings).
    `recesses=True` adds to each full session row its long recesses (`began`, `ended`, `note`): an empty list where
    none is recorded, with a caveat that none recorded is not none held.
    A session that has convened and not adjourned has no `sine_die` or `general_effective_date` and carries
    `sine_die_note`: its acts' general effective date is not known yet.
    `timeline=True` (with `session`) adds `timeline`: per session, each date's floor roll calls by chamber, vetoes and
    acts signed, with `held` saying which of the three the index holds for that session at all. `summary=False` (with
    `session`) returns only the session rows (and their timeline), without the index-wide summary."""
    return store.coverage(_con(), detail, year, session, recesses, timeline, summary)


@_resource("azlex://coverage", mime_type="application/json")
def coverage_resource() -> str:
    import json

    return json.dumps(store.coverage(_con()), indent=1, default=str)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["fetch-data"]:
        return fetch.main(argv[1:])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--db", type=Path, default=None, help="SQLite index (default: $AZLEX_DB, dist/azlex.sqlite, or the fetched copy)"
    )
    args = ap.parse_args(argv)
    configure(args.db)
    try:
        _con()
    except ToolError as e:
        print(e, file=sys.stderr)
        if args.db is not None:
            return 1
        # no index yet (a fresh plugin install): serve anyway, so each tool call tells the client how to get one
    try:
        mcp.run()
    finally:
        close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
