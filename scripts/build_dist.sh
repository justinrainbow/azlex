#!/usr/bin/env bash
# Build the release artifact: dist/azlex.sqlite and dist/MANIFEST.json (ADR 0006).
# usage: scripts/build_dist.sh [--root ars] [--db dist/azlex.sqlite]
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=ars
DB=dist/azlex.sqlite
while [ $# -gt 0 ]; do
  case "$1" in
    --root) ROOT="$2"; shift 2 ;;
    --db) DB="$2"; shift 2 ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
done
mkdir -p "$(dirname "$DB")"
# the index's build lock for the whole run, on a descriptor this script keeps open: a refresh or a reviewed pass started
# meanwhile is refused, also between the index's own step and the manifest's sha256 (flock holds while fd 9 is open)
exec 9>"$DB.lock"
# exit 3 is a held lock; any other failure (uv, python) is said as itself
set +e
uv run python -c "import fcntl, sys
try:
    fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit(3)"
rc=$?
set -e
if [ $rc -eq 3 ]; then
  echo "$DB: another build or refresh is running (its lock is $DB.lock)" >&2
  exit 1
elif [ $rc -ne 0 ]; then
  echo "could not take the build lock on $DB.lock (exit $rc)" >&2
  exit $rc
fi
# the maintainer's downloads and their OCR, kept outside git: Arizona Memory's AG opinions (node 41's manifest and
# Tesseract readings, text included since 2026-11-30) come from there. Set AZLEX_DOWNLOADS and AZLEX_OCR (and
# AZLEX_BILL_FILES_OCR for the steps that read the bill files' readings), or AZLEX_DRIVE, a folder holding
# azleg-downloads/ and azleg-offload/bill_files_ocr/, from which any of them not set is taken. A build without them
# would hold no Arizona Memory AG opinions and no check would catch it, so it stops here; AZLEX_ALLOW_NO_DOWNLOADS=1
# builds anyway (a trial, never a release)
if [ -n "${AZLEX_DRIVE:-}" ]; then
  if [ -z "${AZLEX_DOWNLOADS:-}" ] && [ -d "$AZLEX_DRIVE/azleg-downloads" ]; then
    export AZLEX_DOWNLOADS="$AZLEX_DRIVE/azleg-downloads"
  fi
  if [ -z "${AZLEX_OCR:-}" ] && [ -d "$AZLEX_DRIVE/azleg-offload/bill_files_ocr/ocr" ]; then
    export AZLEX_OCR="$AZLEX_DRIVE/azleg-offload/bill_files_ocr/ocr"
  fi
  if [ -z "${AZLEX_BILL_FILES_OCR:-}" ] && [ -d "$AZLEX_DRIVE/azleg-offload/bill_files_ocr" ]; then
    export AZLEX_BILL_FILES_OCR="$AZLEX_DRIVE/azleg-offload/bill_files_ocr"
  fi
fi
missing=""
for v in AZLEX_DOWNLOADS AZLEX_OCR; do
  if [ -z "${!v:-}" ] || [ ! -d "${!v}" ]; then missing="$missing $v"; fi
done
if [ -n "$missing" ]; then
  if [ "${AZLEX_ALLOW_NO_DOWNLOADS:-}" = 1 ]; then
    echo "WARNING:$missing not set to a folder: this build holds no Arizona Memory AG opinions (azag.gov's only)" >&2
  else
    echo "stopped:$missing not set to a folder. Set AZLEX_DOWNLOADS and AZLEX_OCR (or AZLEX_DRIVE, the folder holding" \
      "azleg-downloads/ and azleg-offload/), or AZLEX_ALLOW_NO_DOWNLOADS=1 for a trial build without the AG opinions." >&2
    exit 2
  fi
fi
echo "inputs: AZLEX_DOWNLOADS=${AZLEX_DOWNLOADS:-unset} AZLEX_OCR=${AZLEX_OCR:-unset} AZLEX_BILL_FILES_OCR=${AZLEX_BILL_FILES_OCR:-unset}"
# the steps below skip the lock for this database only (the path as index._lock resolves it)
export AZLEX_BUILD_LOCK_HELD="$(uv run python -c "import pathlib, sys; print(pathlib.Path(sys.argv[1]).resolve())" "$DB")"
# the commit the build reads, taken before it starts, and whether tracked files differ from it then (the build reads
# the working tree, so a dirty tree is not that commit)
GIT_SHA=$(git rev-parse --short HEAD 2>/dev/null || echo unknown)
# the code and tracked data the build reads, changed or untracked (not every file in the tree: data/strikeout_labels/
# is no input); the inputs kept outside git (districts, filings, the State Library, readings, corrections) are
# recorded by sha256 in the manifest's "inputs" instead
INPUTS="azlex azlex_tools azlex_mcp scripts skills data/sessions.yaml data/review pyproject.toml uv.lock"
if git diff --quiet HEAD -- $INPUTS 2>/dev/null && [ -z "$(git status --porcelain --untracked-files=all -- $INPUTS 2>/dev/null | grep '^??')" ]; then
  export GIT_DIRTY=false
else
  export GIT_DIRTY=true
fi
STATS=$(uv run azlex-index --root "$ROOT" --db "$DB" --quiet | sed -n '/^{/,/^}/p')
uv run python - "$DB" "$GIT_SHA" "$STATS" <<'EOF'
import hashlib, json, os, sys, sqlite3
from azlex_mcp.citations import SOURCES  # the same list the README and the coverage tool give
from azlex_tools import release
db, sha, stats = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
from pathlib import Path
from azlex_tools.index import _lock
lock = _lock(Path(db))  # no refresh or reviewed pass may change the index while its sha256 is taken
con = sqlite3.connect(db)
coverage = [dict(zip(("year", "section_files", "titles"), r)) for r in con.execute("SELECT year, section_files, titles FROM compilations ORDER BY year")]
sessions = [dict(zip(("slug", "acts_indexed", "recall"), r)) for r in con.execute(
    "SELECT s.slug, s.acts_indexed, (SELECT ROUND(1.0*SUM(units_classified)/NULLIF(SUM(units_total),0),3) FROM acts a WHERE a.session_slug=s.slug)"
    " FROM sessions s WHERE s.acts_indexed > 0 ORDER BY s.year, s.slug")]
# the vision-model readings the build used (azlex_tools.ocr.vlm): an input beside the OCR cache, by reader and revision
import collections, glob
from azlex_tools import frontmatter
readings = collections.Counter()
for f in glob.glob("data/azmemory/vlm/*/*.md"):
    fm = frontmatter.read(f)[0]
    readings[(fm.get("reader"), fm.get("model"), fm.get("revision"))] += 1
cols = {r[1] for r in con.execute("PRAGMA table_info(ballot_measures)")}
vlm_votes = con.execute("SELECT COUNT(*) FROM ballot_measures WHERE votes_source IS NOT NULL AND votes_source <> 'page OCR'").fetchone()[0] \
    if "votes_source" in cols else 0
second_readings = {"pages": [{"reader": r, "model": m, "revision": v, "images": n} for (r, m, v), n in sorted(readings.items(), key=str)],
                   "ballot_measures_with_votes_from_them": vlm_votes}
# the State Library's legislators (azlex_tools.people.azlibrary, from Wayback): the pages read and the links they made
from azlex_tools.people import azlibrary
lib_links = con.execute("SELECT COUNT(*) FROM person_members WHERE linked_by LIKE 'the State Library%'").fetchone()[0]
state_library = {"legislators": len(azlibrary.load()), "member_rows_linked": lib_links}
h = hashlib.sha256(open(db, "rb").read()).hexdigest()
# the inputs the build read from outside git, by content (missing_inputs' list): a build is traced to them by sha256
from azlex_tools.elections import districts, sos_candidates
from azlex_tools.session_laws import reviewed
inputs = {}
for name, path in (("districts", districts.OUT), ("candidate filings", sos_candidates.OUT),
                   ("State Library legislators", azlibrary.LIBRARY), ("reviewed corrections", reviewed.PATH)):
    q = Path(path)
    inputs[name] = {"path": str(q), "sha256": hashlib.sha256(q.read_bytes()).hexdigest()} if q.is_file() else {"path": str(q), "missing": True}
inputs["vision-model readings"] = {"path": "data/azmemory/vlm", "files": sum(n for n in readings.values())}
manifest = {"artifact": os.path.basename(db), "sha256": h, "bytes": os.path.getsize(db), "git_sha": sha,
            "git_dirty": os.environ.get("GIT_DIRTY") == "true",
            "inputs": inputs,
            # the sources are public domain in the US; azlex's own additions are dedicated with CC0; civicAPI's election
            # rows (read "civicAPI") stay under civicAPI's terms, which ask attribution (README, sources)
            **release.license_fields(con),
            "sources": SOURCES, "second_readings": second_readings, "state_library_legislators": state_library,
            "stats": stats, "compilations": coverage, "sessions_with_acts": sessions}
out = os.path.join(os.path.dirname(db), "MANIFEST.json")
json.dump(manifest, open(out, "w"), indent=1)
print(f"{out}: {h[:12]}… {os.path.getsize(db)/1e6:.0f} MB, {len(coverage)} compilations, {len(sessions)} sessions with acts")

# Publish the consumer skill next to the artifact with its coverage block filled in (ADR 0011).
import datetime, re, shutil
src, dst = "skills/azlex-statutes", os.path.join(os.path.dirname(db), "skill", "azlex-statutes")
shutil.rmtree(dst, ignore_errors=True); shutil.copytree(src, dst)
titles = {}
for year, title, archived, listed in con.execute("SELECT compilation_year, title, archived, listed FROM coverage"):
    cur = titles.get(title, (0, 0))
    if listed and archived / listed > (cur[0] / cur[1] if cur[1] else -1):
        titles[title] = (archived, listed)
full = sorted(t for t, (a, l) in titles.items() if l and a / l >= 0.85)
partial = sorted(t for t, (a, l) in titles.items() if l and 0 < a / l < 0.85)
years = [c["year"] for c in coverage]
val = stats.get("validation", {})
block = "\n".join([
    f"Built {datetime.date.today().isoformat()} from commit `{sha}`" + (" (with changes not yet committed)" if os.environ.get("GIT_DIRTY") == "true" else "") + f"; artifact `{manifest['artifact']}` ({manifest['bytes']/1e6:.0f} MB).",
    "",
    f"- Compilation snapshots: {len(years)} years, {min(years)} to {max(years)}. A year is a bucket of captures, not one instant; `coverage.capture` on each result is the evidence date.",
    f"- Titles with a snapshot covering at least 85% of listed sections in some year: {', '.join(map(str, full)) or 'none'}."
    + (f" Partial only: {', '.join(map(str, partial))}." if partial else "")
    + " Titles not listed have no snapshot yet; absence there is not evidence.",
    f"- Session laws: {len(sessions)} sessions with acts indexed, {stats.get('acts', '?')} acts and {stats.get('act_sections', '?')} section changes; the act parser classified {int(min((s['recall'] or 1) for s in sessions) * 1000) / 10:.1f}% or more of units in every session.",
    f"- Cited section numbers were checked against the snapshots in titles {val.get('eligible_titles', [])}: {val.get('checked', 0)} checked, {val.get('corrected', 0)} corrected (both readings kept in `basis`), {val.get('unknown', 0)} unknown to every snapshot and left as read.",
    "- These figures are from the build this skill was published with; call `coverage()` for the figures of the index you have.",
])
p = os.path.join(dst, "SKILL.md"); text = open(p).read()
text = re.sub(r"<!-- coverage:start -->.*?<!-- coverage:end -->", "<!-- coverage:start -->\n" + block + "\n<!-- coverage:end -->", text, flags=re.S)
open(p, "w").write(text)
print(f"{dst}/SKILL.md: coverage block rendered")
EOF

# Verify the build (ADR 0016): every fact of the register (data/verify/facts.tsv) against the index, and the
# consistency rules; the summary goes into MANIFEST.json as "verification", the reports beside the index. Run after
# the manifest is written, so a failing fact still leaves the artifact and its manifest to look at; a failing or
# unresolved fact makes the build exit 1 at the end. The rules only report here: holding them to their thresholds is
# a release criterion (docs/release-checklist.md)
VRC=0
uv run python scripts/verify/verify_build.py --db "$DB" --manifest "$(dirname "$DB")/MANIFEST.json" || VRC=$?
if [ "$VRC" -ne 0 ]; then
  echo "verification: register facts fail against $DB (see $(dirname "$DB")/verify_facts.json); not releasable" >&2
fi
exit "$VRC"
