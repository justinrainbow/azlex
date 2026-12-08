"""Read-only status of the pipeline: the crawls, the feeds, the OCR cache and the builds, as the
crawl-monitor agent checks them (``.claude/agents/crawl-monitor.md``), in one JSON document.

    azlex-status --root PATH [--json] [--deep]

``--root`` is the main checkout that holds the logs, ``data/``, ``ars/`` and ``dist/`` (a worktree has
none of them). Nothing is started, stopped or written. The big feeds (the Wayback feed is ~580 MB) are
only stat'ed unless ``--deep``; the live feed is scanned, since the crawl's progress is read from it.
Totals are recomputed every run: sections from the live feed's title-index lines, volumes from the
Arizona Memory manifest, pages from each volume's ``pages/`` tree.
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

LIVE_PACE = 720  # pages a day at robots.txt's 120 s Crawl-delay (ADR 0004)
STALL_AFTER = dt.timedelta(minutes=10)
_TS = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
_CRAWLED = re.compile(r"Crawled (\d+) pages \(at (\d+) pages/min\), scraped (\d+) items")
_CLOSED = re.compile(r"Spider closed \((\w+)\)")
_PROBE = re.compile(r"^_probe_(\d{12})\.txt$")


def _now() -> dt.datetime:
    return dt.datetime.now().replace(microsecond=0)


def _iso(t: float | dt.datetime | None) -> str | None:
    if t is None:
        return None
    if isinstance(t, (int, float)):
        t = dt.datetime.fromtimestamp(t)
    return t.replace(microsecond=0).isoformat()


# ---- processes ---------------------------------------------------------------


def ps_rows(ps_text: str | None = None) -> list[dict]:
    """(pid, elapsed, argv) of every process, from ``ps`` (or the text given, for tests)."""
    if ps_text is None:
        ps_text = subprocess.run(["ps", "-eo", "pid=,etime=,args="], capture_output=True, text=True, check=False).stdout
    rows = []
    for line in ps_text.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit():
            continue
        try:
            argv = shlex.split(parts[2])
        except ValueError:
            argv = parts[2].split()
        rows.append({"pid": int(parts[0]), "elapsed": parts[1], "argv": argv})
    return rows


def _spider_of(argv: list[str]) -> tuple[str, str] | None:
    """("crawl", name) or ("runspider", script) when argv runs scrapy."""
    for i, a in enumerate(argv):
        if a in ("crawl", "runspider") and i > 0 and argv[i - 1].endswith("scrapy") and i + 1 < len(argv):
            return a, argv[i + 1]
    return None


def _options(argv: list[str]) -> dict:
    """The spider's -a arguments, -s settings and -o/-O outputs."""
    out: dict = {"args": {}, "settings": {}, "output": None}
    for i, a in enumerate(argv[:-1]):
        nxt = argv[i + 1]
        if a == "-a" and "=" in nxt:
            k, v = nxt.split("=", 1)
            out["args"][k] = v
        elif a == "-s" and "=" in nxt:
            k, v = nxt.split("=", 1)
            out["settings"][k] = v
        elif a in ("-o", "-O"):
            out["output"] = nxt
    return out


def spiders(rows: list[dict]) -> list[dict]:
    """Running spiders, one per ``uv run`` parent (each shows as uv plus its python child)."""
    found = []
    for r in rows:
        sp = _spider_of(r["argv"])
        if not sp:
            continue
        via_uv = Path(r["argv"][0]).name == "uv"
        found.append({**r, "kind": sp[0], "name": sp[1], "via_uv": via_uv, **_options(r["argv"])})
    parents = [s for s in found if s["via_uv"]]
    # a spider started without uv has only the python process; keep it when no uv parent matches it
    keyed = {(s["kind"], s["name"], json.dumps(s["args"], sort_keys=True)) for s in parents}
    lone = [s for s in found if not s["via_uv"] and (s["kind"], s["name"], json.dumps(s["args"], sort_keys=True)) not in keyed]
    return [{k: s[k] for k in ("pid", "elapsed", "kind", "name", "args", "settings", "output")} for s in parents + lone]


def watchers(rows: list[dict]) -> list[dict]:
    """The chained-fetch watchers that start a crawl when the one before it finishes."""
    return [
        {"pid": r["pid"], "elapsed": r["elapsed"], "argv": r["argv"]}
        for r in rows
        if any(re.search(r"after_(refresh|legtext)", a) for a in r["argv"]) and Path(r["argv"][0]).name != "grep"
    ]


# ---- logs ----------------------------------------------------------------------


def _tail_lines(path: Path, max_bytes: int = 256_000) -> list[str]:
    with path.open("rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - max_bytes))
        data = f.read().decode("utf-8", "replace")
    lines = data.splitlines()
    return lines[1:] if size > max_bytes else lines  # the first line of a tail is partial


def log_status(path: Path, running: bool, now: dt.datetime) -> dict | None:
    """Progress, close reason and trouble signs of one Scrapy log."""
    if not path.exists():
        return None
    st = path.stat()
    lines = _tail_lines(path)
    crawled = []  # (time, pages, rate, items)
    for line in lines:
        m, t = _CRAWLED.search(line), _TS.match(line)
        if m and t:
            crawled.append((dt.datetime.fromisoformat(t.group(1)), int(m.group(1)), int(m.group(2)), int(m.group(3))))
    closed = next((m.group(1) for line in reversed(lines) if (m := _CLOSED.search(line))), None)
    last = next((line for line in reversed(lines) if _TS.match(line)), lines[-1] if lines else "")
    text = "\n".join(lines)
    out = {
        "path": str(path),
        "bytes": st.st_size,
        "modified": _iso(st.st_mtime),
        "last_line": last[:300],
        "pages": crawled[-1][1] if crawled else None,
        "pages_per_min": crawled[-1][2] if crawled else None,
        "items": crawled[-1][3] if crawled else None,
        "progress_at": _iso(crawled[-1][0]) if crawled else None,
        "closed": closed,
        "retries": text.count("Retrying <"),
        "unhandled_status": text.count("HTTP status code is not handled or not allowed"),
        "disk_queue_errors": text.count("OSError: [Errno 22] Invalid argument"),
        "tracebacks": text.count("Traceback (most recent call last)"),
    }
    if running:
        # stalled: the page count has not moved for STALL_AFTER (logstats still prints every minute)
        same = [c for c in crawled if c[1] == crawled[-1][1]] if crawled else []
        stuck_since = same[0][0] if same else None
        out["state"] = "stalled" if stuck_since and now - stuck_since > STALL_AFTER else "running"
        out["unchanged_since"] = _iso(stuck_since)
    else:
        out["state"] = {"finished": "finished", "shutdown": "interrupted"}.get(closed or "", closed or "stopped")
    return out


# ---- feeds -------------------------------------------------------------------


def _jsonl(path: Path):
    with path.open("rb") as f:
        for raw in f:
            try:
                yield json.loads(raw)
            except ValueError:  # a line the exporter is still writing
                continue


def _listed_sections(node) -> list[str]:
    """Every section number in a title-index line (chapters > articles > sections, at whatever depth)."""
    out = []
    if isinstance(node, dict):
        for s in node.get("sections") or []:
            if isinstance(s, dict) and s.get("number"):
                out.append(str(s["number"]))
        for k, v in node.items():
            if k != "sections" and isinstance(v, (list, dict)):
                out += _listed_sections(v)
    elif isinstance(node, list):
        for v in node:
            out += _listed_sections(v)
    return out


def live_feed(path: Path, only: set[str] | None = None, since: str | None = None) -> dict | None:
    """Sections fetched by the live crawl against the title listings, and a targeted refresh's progress."""
    if not path.exists():
        return None
    listed: dict[int, list[str]] = {}
    done: dict[int, set[str]] = {}
    newest = None
    refreshed: set[str] = set()
    for row in _jsonl(path):
        if row.get("kind") == "index":  # a title's listing; the newest line for a title wins
            if str(row.get("title")).isdigit():
                listed[int(row["title"])] = _listed_sections(row)
            continue
        if row.get("kind") != "section":
            continue
        title, sec = row.get("title"), str(row.get("section") or "")
        done.setdefault(int(title) if str(title).isdigit() else -1, set()).add(sec)
        at = row.get("fetched_at")
        if at and (newest is None or at > newest["fetched_at"]):
            newest = {"fetched_at": at, "title": title, "section": sec}
        if only is not None and sec in only and since and at and at >= since:
            refreshed.add(sec)
    total = sum(len(v) for v in listed.values())
    fetched = sum(len(v) for v in done.values())
    complete = sorted(t for t, secs in listed.items() if set(secs) <= done.get(t, set()))
    out = {
        "titles_listed": len(listed),
        "sections_listed": total,
        "sections_fetched": fetched,
        "titles_complete": len(complete),
        "remaining": max(total - fetched, 0),
        "days_remaining": round(max(total - fetched, 0) / LIVE_PACE, 1),
        "newest": newest,
    }
    if only is not None:
        out["refresh"] = {"listed": len(only), "fetched": len(refreshed), "since": since}
    return out


def feeds(root: Path, deep: bool) -> list[dict]:
    out = []
    for p in sorted((root / "data" / "feeds").glob("*.jsonl")):
        st = p.stat()
        row = {"name": p.stem, "bytes": st.st_size, "modified": _iso(st.st_mtime)}
        if deep:
            with p.open("rb") as f:
                row["lines"] = sum(1 for _ in f)
        out.append(row)
    return out


def wayback_feed(path: Path) -> dict | None:
    """Section items and titles in the Wayback feed (one line per section and year): only with --deep."""
    if not path.exists():
        return None
    items, titles = 0, set()
    for row in _jsonl(path):
        if row.get("kind") == "section":
            items += 1
            titles.add(row.get("title"))
    return {"section_items": items, "titles": len(titles - {None})}


# ---- OCR cache ---------------------------------------------------------------

_PAGE_MD = re.compile(r"^p\d+\.md$")
_PAGE_JSON = re.compile(r"^p\d+\.json$")  # not p0001.prev.json, .block.json or .table.json: earlier or partial readings


def _count(d: Path, name: re.Pattern, newest_by_file: bool = False) -> tuple[int, float]:
    """Files in `d` whose name matches, and when the newest arrived: the directory's mtime (adding a file
    updates it), or with `newest_by_file` the newest file's (an rsync that keeps directory times hides arrivals)."""
    n, newest = 0, 0.0
    try:
        with os.scandir(d) as it:
            for e in it:
                if name.match(e.name):
                    n += 1
                    if newest_by_file:
                        newest = max(newest, e.stat().st_mtime)
        if not newest_by_file:
            newest = d.stat().st_mtime
    except FileNotFoundError:
        pass
    return n, newest


def ocr_cache(root: Path, deep: bool = False) -> dict | None:
    """Volumes whose OCR cache covers every page, pages cached, volumes not yet split."""
    manifest = root / "data" / "azmemory" / "manifest.json"
    if not manifest.exists():
        return None
    from azlex_tools.ocr.azmemory_ingest import classify_all, load_manifest

    vols = classify_all(load_manifest(manifest))
    complete, not_split, pages_total, cached_total, newest = 0, [], 0, 0, 0.0
    for nid, v in vols.items():
        vol_dir = root / "ars" / v.rel_dir
        pages, _ = _count(vol_dir / "pages", _PAGE_MD)
        cached, latest = _count(root / "data" / "azmemory" / "ocr" / nid, _PAGE_JSON, deep)
        pages_total += pages
        cached_total += min(cached, pages) if pages else cached
        newest = max(newest, latest)
        if pages and cached >= pages:
            complete += 1
            # split: its own sections/ tree, or a numbering run's under a sibling session (cached_volumes.split_trees)
            if not (vol_dir / "sections").exists() and not any(vol_dir.parent.parent.glob(f"*/{vol_dir.name}/sections")):
                not_split.append(nid)
    return {
        "volumes": len(vols),
        "volumes_complete": complete,
        "pages": pages_total,
        "pages_cached": cached_total,
        "not_split": not_split,
        "newest_page_at": _iso(newest or None),
        "newest_from": "page files" if deep else "cache directory times",
    }


# ---- builds ------------------------------------------------------------------


def builds(root: Path, keep: int = 20) -> dict | None:
    dist = root / "dist"
    if not dist.is_dir():
        return None
    logs = sorted(dist.glob("_build_*.log"), key=lambda p: p.stat().st_mtime)  # three naming formats: sort by time
    latest = None
    if logs:
        p = logs[-1]
        tail = _tail_lines(p, 16_000)
        latest = {
            "name": p.name,
            "modified": _iso(p.stat().st_mtime),
            "tail": tail[-6:],
            "failed": any("Traceback" in line or line.startswith("Error") for line in tail),
        }
    probes = []
    for p in dist.iterdir():
        m = _PROBE.match(p.name)  # only full probes; _probe_control_*, _probe1 ... are partial runs
        if not m:
            continue
        total = next((line for line in reversed(_tail_lines(p, 4_000)) if line.startswith("TOTAL ")), None)
        try:
            counts = ast.literal_eval(total[6:]) if total else None
        except (ValueError, SyntaxError):
            counts = None
        probes.append({"name": p.name, "at": _iso(dt.datetime.strptime(m.group(1), "%Y%m%d%H%M")), "total": counts})
    probes.sort(key=lambda r: r["at"])
    manifest = dist / "MANIFEST.json"
    built_at = None
    if manifest.exists():
        try:
            built_at = json.loads(manifest.read_text()).get("stats", {}).get("built_at")
        except ValueError:
            pass
    return {"latest_log": latest, "probes": probes[-keep:], "index_built_at": built_at}


# ---- the report --------------------------------------------------------------

CRAWLS = {  # name: (spider matcher, default log)
    "ars_live": (lambda s: s["kind"] == "crawl" and s["name"] == "ars_live" and "only" not in s["args"], "ars_live.log"),
    "ars_refresh": (
        lambda s: s["kind"] == "crawl" and s["name"] == "ars_live" and "only" in s["args"],
        "data/research/ars_refresh/refresh.log",
    ),
    "ars_wayback": (lambda s: s["kind"] == "crawl" and s["name"] == "ars_wayback", "ars_wayback.log"),
}


def status(root: Path, deep: bool = False, ps_text: str | None = None, now: dt.datetime | None = None) -> dict:
    root = Path(root).resolve()
    now = now or _now()
    rows = ps_rows(ps_text)
    running = spiders(rows)
    crawls, alerts = {}, []
    for name, (match, default_log) in CRAWLS.items():
        procs = [s for s in running if match(s)]
        log = Path(procs[0]["settings"].get("LOG_FILE", default_log)) if procs else Path(default_log)
        st = log_status(log if log.is_absolute() else root / log, bool(procs), now)
        crawls[name] = {"running": bool(procs), "processes": procs, "log": st}
        if st and st.get("disk_queue_errors") and procs:
            alerts.append(
                {"level": "error", "crawl": name, "text": f"{st['disk_queue_errors']} disk-queue errors (Errno 22) in the log"}
            )
        if st and st.get("state") == "stalled":
            alerts.append({"level": "error", "crawl": name, "text": f"page count unchanged since {st['unchanged_since']}"})
        if st and st.get("state") == "interrupted":
            alerts.append(
                {"level": "warn", "crawl": name, "text": f"stopped before finishing (closed: {st['closed']}) at {st['modified']}"}
            )
    # live feed progress, and the refresh's list if one is running
    refresh = crawls["ars_refresh"]["processes"]
    only = None
    since = None
    if refresh:
        lst = refresh[0]["args"]["only"]
        p = Path(lst) if Path(lst).is_absolute() else root / lst
        only = set(p.read_text().split()) if p.exists() else set(lst.split(","))
        log = crawls["ars_refresh"]["log"]
        since = _first_timestamp(Path(log["path"])) if log else None
    crawls["ars_live"]["feed"] = live_feed(root / "data" / "feeds" / "ars_live.jsonl", only, since)
    if deep:
        crawls["ars_wayback"]["feed"] = wayback_feed(root / "data" / "feeds" / "ars_wayback.jsonl")
    others = [s for s in running if not any(m(s) for m, _ in CRAWLS.values())]
    b = builds(root)
    if b and b["latest_log"] and b["latest_log"]["failed"]:
        alerts.append({"level": "error", "text": f"the latest build log ({b['latest_log']['name']}) has an error"})
    return {
        "generated_at": _iso(now),
        "root": str(root),
        "alerts": alerts,
        "processes": {"spiders": others, "watchers": watchers(rows)},
        "crawls": crawls,
        "feeds": feeds(root, deep),
        "ocr": ocr_cache(root, deep),
        "builds": b,
    }


def _first_timestamp(path: Path) -> str | None:
    """The log's first timestamp as UTC ISO (feed `fetched_at` is UTC), assuming the log is in local time."""
    try:
        with path.open(encoding="utf-8", errors="replace") as f:
            for line in f:
                if m := _TS.match(line):
                    local = dt.datetime.fromisoformat(m.group(1)).astimezone()
                    return local.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except FileNotFoundError:
        pass
    return None


def _text(r: dict) -> str:
    out = [f"azlex pipeline status, {r['generated_at']} ({r['root']})"]
    for a in r["alerts"]:
        out.append(f"  {a['level'].upper()}: {a.get('crawl', 'build')}: {a['text']}")
    for name, c in r["crawls"].items():
        log = c["log"] or {}
        line = f"{name}: {log.get('state', 'no log')}"
        if log.get("pages") is not None:
            line += f", {log['pages']} pages ({log['pages_per_min']}/min) at {log.get('progress_at')}"
        out.append(line)
        if f := c.get("feed"):
            if "sections_listed" in f:
                out.append(
                    f"  feed: {f['sections_fetched']} of {f['sections_listed']} sections, {f['titles_complete']} of "
                    f"{f['titles_listed']} titles complete, ~{f['days_remaining']} days left"
                )
            if f.get("refresh"):
                out.append(f"  refresh: {f['refresh']['fetched']} of {f['refresh']['listed']} listed sections fetched")
    if o := r["ocr"]:
        out.append(
            f"ocr: {o['volumes_complete']} of {o['volumes']} volumes complete, {o['pages_cached']} of {o['pages']} pages,"
            f" {len(o['not_split'])} not split, newest {o['newest_page_at']}"
        )
    if b := r["builds"]:
        if b["latest_log"]:
            out.append(
                f"build: {b['latest_log']['name']} at {b['latest_log']['modified']}"
                f"{' (FAILED)' if b['latest_log']['failed'] else ''}; index built {b['index_built_at']}"
            )
        if b["probes"]:
            t = b["probes"][-1]["total"] or {}
            out.append(f"probe: {b['probes'][-1]['name']}: gaps {t.get('gaps')}, dups {t.get('dups')}")
    for s in r["processes"]["spiders"]:
        out.append(f"also running: {s['kind']} {s['name']} {s['args']} ({s['elapsed']})")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, required=True, help="the main checkout (logs, data/, ars/, dist/)")
    ap.add_argument("--json", action="store_true", help="print JSON")
    ap.add_argument("--deep", action="store_true", help="also scan the big feeds (slow)")
    args = ap.parse_args(argv)
    if not args.root.is_dir():
        print(f"no such directory: {args.root}", file=sys.stderr)
        return 2
    r = status(args.root, args.deep)
    print(json.dumps(r, indent=1, default=str) if args.json else _text(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
