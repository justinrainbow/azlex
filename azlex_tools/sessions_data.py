"""Legislative sessions with their dates, from ``data/sessions.yaml``.

The general effective date for non-emergency legislation is 91 days after
the session adjourns sine die (Ariz. Const. art. IV, pt. 1, § 1(3)). The
Session Laws volumes print it; where the YAML carries the printed value it
wins (``source == "printed"``), otherwise it is computed.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

import yaml

from azlex.sessions import legislature_for_year

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "sessions.yaml"
GENERAL_EFFECTIVE_DAYS = 91
COUNCIL_FROM = 1989  # the first year of Legislative Council's "General Effective Dates" page
# the open end of a session not adjourned: no bound, with room for a window's margin past it (dt.date.max has none)
OPEN_END = dt.date(9998, 12, 31)


@dataclass(frozen=True)
class Session:
    slug: str
    year: int
    legislature: int
    session: str
    convened: dt.date
    # None for a session that has not adjourned (one under way, or not yet held): it has no sine die, and no general
    # effective date, until it does
    sine_die: dt.date | None
    general_effective_date: dt.date | None
    general_effective_date_source: str  # printed | computed | council | none (no Council date, or sine die unverified)
    volumes: tuple[str, ...]
    source_note: str | None = None
    # how each date is known: "volume" (the session law volume's printed line), "journal", "news" or "unverified"
    convened_source: str = "volume"
    # or "scheduled": a set day to adjourn, not yet come (``load``); None with no sine die
    sine_die_source: str | None = "volume"
    # Legislative Council's "General Effective Dates" page (1989 on): its date (a special session's measures that
    # all took effect on signing give that day) and its note ("No Legislation")
    council_effective_date: dt.date | None = None
    council_note: str | None = None
    # a long recess within the session ("Recessed March 13 to March 18, 1927"): (began, ended, note) each, in order;
    # ``recesses: [{from: 1927-03-13, to: 1927-03-18, note: ...}]`` in data/sessions.yaml (decided 2026-11-15)
    recesses: tuple[tuple[dt.date, dt.date, str | None], ...] = ()

    @property
    def is_regular(self) -> bool:
        return "Regular" in self.session

    @property
    def adjourned(self) -> bool:
        return self.sine_die is not None

    @property
    def last_day(self) -> dt.date:
        """The last day the session can have sat: its sine die, else (not adjourned) no bound, so that no date of a
        session under way is taken as outside it."""
        return self.sine_die or OPEN_END

    @property
    def met(self) -> str:
        """The session's days in words, for a check's message: "2025-01-13 to 2025-06-27", "from 2027-01-11, not
        adjourned"."""
        return f"{self.convened} to {self.sine_die}" if self.sine_die else f"from {self.convened}, not adjourned"


def _date(value) -> dt.date:
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(str(value))


def load(path: Path = DEFAULT_PATH, today: dt.date | None = None) -> dict[str, Session]:
    """Sessions keyed by slug, validated against the legislature arithmetic. A session with no ``sine_die`` has not
    adjourned. A sine die after ``today`` (the build day) is refused unless its ``sine_die_source`` is "scheduled": a
    day that has not come is not data (the 2027 session carried an invented one until 2026-12-12)."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    today = today or dt.date.today()
    out: dict[str, Session] = {}
    for row in raw["sessions"]:
        sine_die = _date(row["sine_die"]) if row.get("sine_die") else None
        if sine_die and sine_die > today and row.get("sine_die_source") != "scheduled":
            raise ValueError(f"{row['slug']}: sine die {sine_die} has not come; leave it out until the session adjourns")
        printed = row.get("general_effective_date_printed")
        council = _date(row["council_effective_date"]) if row.get("council_effective_date") else None
        corrected = row.get("council_date_corrected")
        if corrected and sine_die:
            # Council's printed date corrected to the constitution's day (1993's sixth special session, the user's
            # ruling of 2026-12-13): sine die + 91 days, the reason joining the session's source note
            ged, source = sine_die + dt.timedelta(days=GENERAL_EFFECTIVE_DAYS), "computed"
        elif int(row["year"]) >= COUNCIL_FROM and "Regular" not in row["session"]:
            # a special session from 1989 on: Legislative Council's date as its page prints it (decided 2026-11-06), the
            # signing day where every measure took effect on it; none where the page gives none ("No Legislation", a
            # measure referred to the ballot, or a blank)
            ged, source = (council, "council") if council else (None, "none")
        elif printed:
            ged, source = _date(printed), "printed"
        elif sine_die is None or (row.get("sine_die_source") in ("unverified", "scheduled") and not council):
            # not adjourned, or a day to adjourn not yet confirmed: 91 days from it is no date at all
            ged, source = None, "none"
        else:
            ged, source = sine_die + dt.timedelta(days=GENERAL_EFFECTIVE_DAYS), "computed"
        s = Session(
            slug=row["slug"],
            year=int(row["year"]),
            legislature=int(row["legislature"]),
            session=row["session"],
            convened=_date(row["convened"]),
            sine_die=sine_die,
            general_effective_date=ged,
            general_effective_date_source=source,
            volumes=tuple(str(v) for v in row.get("volumes", [])),
            source_note="; ".join(n for n in (row.get("source_note"), corrected) if n) or None,
            convened_source=row.get("convened_source") or "volume",
            sine_die_source=row.get("sine_die_source") or ("volume" if sine_die else None),
            council_effective_date=council,
            council_note=row.get("council_note"),
            recesses=tuple(
                (_date(r["from"]), _date(r["to"]), r.get("note"))
                for r in sorted(row.get("recesses") or [], key=lambda r: str(r["from"]))
            ),
        )
        for began, ended, _ in s.recesses:
            if not (s.convened <= began <= ended <= s.last_day):
                raise ValueError(f"{s.slug}: a recess {began} to {ended} outside the session or backwards")
        if s.slug in out:
            raise ValueError(f"duplicate session slug {s.slug}")
        if s.sine_die and s.convened > s.sine_die:
            raise ValueError(f"{s.slug}: convened after sine die")
        # a legislature sits for two calendar years; its special sessions may fall in either
        expected = max(1, legislature_for_year(s.year))  # the 1st Legislature first met in 1912, at statehood
        if s.legislature not in (expected, expected - 1) or (s.is_regular and s.legislature != expected):
            raise ValueError(f"{s.slug}: legislature {s.legislature} does not fit year {s.year}")
        if not s.slug.startswith(f"{s.legislature}"):
            raise ValueError(f"{s.slug}: slug does not name legislature {s.legislature}")
        out[s.slug] = s
    return out


def by_volume(sessions: dict[str, Session]) -> dict[str, Session]:
    return {node_id: s for s in sessions.values() for node_id in s.volumes}


def regular_session_for_year(sessions: dict[str, Session], year: int) -> Session | None:
    return next((s for s in sessions.values() if s.year == year and s.is_regular), None)
