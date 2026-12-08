#!/bin/sh
# One run of the 2027 session's bill monitor (58th Legislature, 1st Regular Session): new bills, resolutions and
# memorials from www.azleg.gov at its 120 s Crawl-delay (scripts/spiders/session_bills_live.py), into
# data/research/legtext/files/58leg_1R/bills/ and legtext.jsonl, logged under data/research/legtext_live/.
# A run with nothing new takes about 10 hours (25 misses in each of 12 series, plus 60 rechecks); a lock keeps a slow
# run from overlapping the next day's.
#
# Extra arguments go to scrapy: scripts/monitor_2027.sh -a series=HB,SB   (the bills only: about 2 hours if none new)
#
# To run it daily (not installed by this script), either:
#   cron (crontab -e):   15 1 * * *  /path/to/azlex/scripts/monitor_2027.sh
#   launchd: a ~/Library/LaunchAgents/<label>.plist with ProgramArguments [/path/to/azlex/scripts/monitor_2027.sh],
#            StartCalendarInterval {Hour 1, Minute 15}; then launchctl bootstrap gui/$(id -u) <that plist>
#
# Then, for the index: uv run python -m azlex_tools.bill_status.bill_texts data/research/legtext --no-text
#   > data/research/legtext/versions.jsonl; ... --write data/research/legtext/versions.jsonl; uv run azlex-index
#   --refresh bill_versions (the azlex-resplit-rebuild runbook).
set -eu
cd "$(dirname "$0")/.."
LOGDIR=data/research/legtext_live
mkdir -p "$LOGDIR"
LOCK="$LOGDIR/monitor_58leg_1R.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
    echo "$(date '+%F %T') a run is still going ($LOCK): skipped" >>"$LOGDIR/monitor_58leg_1R.log"
    exit 0
fi
trap 'rmdir "$LOCK"' EXIT INT TERM
PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"  # cron's PATH has no uv
echo "$(date '+%F %T') start" >>"$LOGDIR/monitor_58leg_1R.log"
uv run scrapy runspider scripts/spiders/session_bills_live.py -a session=58leg/1R "$@" \
    >>"$LOGDIR/monitor_58leg_1R.log" 2>&1 || echo "$(date '+%F %T') exited $?" >>"$LOGDIR/monitor_58leg_1R.log"
echo "$(date '+%F %T') end" >>"$LOGDIR/monitor_58leg_1R.log"
