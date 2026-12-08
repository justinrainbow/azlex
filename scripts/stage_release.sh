#!/usr/bin/env bash
# Collect the files a data release ships into dist/release/<tag>/, and nothing else (no build logs or probes).
# usage: scripts/stage_release.sh [--allow-invariants] <tag>        e.g. scripts/stage_release.sh v2026.10.23
#   --allow-invariants  a dry run: stage though consistency rules are over their thresholds, naming each one let through
# Then, once the release is approved (see .claude/skills/azlex-release):
#   gh release create <tag> --repo justinrainbow/azlex-data dist/release/<tag>/*
set -euo pipefail
cd "$(dirname "$0")/.."
ALLOW_INVARIANTS=0
TAG=""
for a in "$@"; do
  case "$a" in
    --allow-invariants) ALLOW_INVARIANTS=1 ;;
    -*) echo "unknown option $a" >&2; exit 2 ;;
    *) [ -z "$TAG" ] || { echo "one tag only" >&2; exit 2; }; TAG="$a" ;;
  esac
done
[ -n "$TAG" ] || { echo "usage: scripts/stage_release.sh [--allow-invariants] <tag>" >&2; exit 2; }
# the tag names a folder that is deleted below: refuse anything but vYYYY.MM.DD[suffix]
[[ "$TAG" =~ ^v[0-9]{4}\.[0-9]{2}\.[0-9]{2}[a-z0-9.-]*$ ]] && [[ "$TAG" != *..* ]] || { echo "bad tag $TAG (want e.g. v2026.10.23)" >&2; exit 2; }
OUT="dist/release/$TAG"
for f in dist/azlex.sqlite dist/MANIFEST.json dist/skill/azlex-statutes/SKILL.md; do
  [ -e "$f" ] || { echo "missing $f: run scripts/build_dist.sh first" >&2; exit 1; }
done
# the release criteria (ADR 0016, docs/release-checklist.md): every register fact passes; AZLEX_STAGE_UNVERIFIED=1
# stages anyway (a dry run), saying so
uv run python - <<'PY' || [ "${AZLEX_STAGE_UNVERIFIED:-}" = 1 ] || { echo "set AZLEX_STAGE_UNVERIFIED=1 to stage anyway" >&2; exit 1; }
import json, sys
v = json.load(open("dist/MANIFEST.json")).get("verification")
if not v:
    sys.exit("MANIFEST.json has no verification: build with scripts/build_dist.sh, which verifies")
f, over = v["facts"], v["invariants"]["over_threshold"]
print(f"verification: {f['pass']} of {f['rows']} facts pass; consistency rules over threshold: {', '.join(over) or 'none'}")
if f["fail"] or f["unresolved"] or f["invalid"]:
    sys.exit(f"verification: {f['fail']} facts fail, {f['unresolved']} unresolved, {f['invalid']} invalid: {f['failed_ids'][:10]}")
PY
# and every consistency rule is at or under its threshold; --allow-invariants stages anyway, naming each rule over
uv run python - "$ALLOW_INVARIANTS" <<'PY' || exit 1
import json, sys
allow = sys.argv[1] == "1"
v = json.load(open("dist/MANIFEST.json"))["verification"]["invariants"]
over = list(v["over_threshold"])
try:
    rules = {r["name"]: r for r in json.load(open("dist/verify_invariants.json"))["rules"]}
except (OSError, ValueError, KeyError):
    rules = {}
for name in over:
    r = rules.get(name, {})
    print(f"{'allowed' if allow else 'over'}: {name} {r.get('count', '?')} over its threshold of {r.get('threshold', '?')}",
          file=sys.stderr)
if over and not allow:
    sys.exit(f"{len(over)} consistency rule(s) over threshold: fix or explain them (docs/release-checklist.md), "
             "or pass --allow-invariants for a dry run")
PY
# the manifest is one fetch-data takes: under its cap, of the right shape, naming this artifact (azlex_mcp/fetch.py)
uv run python - <<'PY' || exit 1
import sys
from azlex_mcp import fetch
try:
    name, sha, size = fetch.check_manifest_bytes(open("dist/MANIFEST.json", "rb").read())
except ValueError as e:
    sys.exit(f"MANIFEST.json would be refused by fetch-data: {e}")
if name != fetch.ARTIFACT or not size:
    sys.exit(f"MANIFEST.json names {name!r} with bytes {size!r}: fetch-data wants {fetch.ARTIFACT} and its size")
PY
rm -rf "$OUT" && mkdir -p "$OUT"
# hard links: the 1 GB index is not copied
ln dist/azlex.sqlite "$OUT/azlex.sqlite"
cp dist/MANIFEST.json "$OUT/MANIFEST.json"
# the terms a LicenseRef in the manifest names ship beside it (civicAPI's election rows)
if grep -q 'LicenseRef-civicAPI' dist/MANIFEST.json; then cp LICENSES/LicenseRef-civicAPI.txt "$OUT/"; fi
(cd dist/skill && zip -qr "../../$OUT/azlex-statutes-skill.zip" azlex-statutes -x '*.DS_Store')
uv run python - "$OUT" <<'PY'
import hashlib, json, sys
out = sys.argv[1]
m = json.load(open(f"{out}/MANIFEST.json"))
h = hashlib.sha256()
with open(f"{out}/{m['artifact']}", "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
assert h.hexdigest() == m["sha256"], "azlex.sqlite does not match MANIFEST.json: rebuild before staging"
print(f"{out}: {m['artifact']} {m['bytes'] / 1e6:.0f} MB (sha256 {m['sha256'][:12]}… matches), MANIFEST.json, azlex-statutes-skill.zip")
PY
