#!/bin/bash
# Nightly retention purge for lafaslist (owner-approved 2026-09-03: gone from
# sight after 1 day, deleted 30 days after the event; 90 days for undated and
# Jan-1 sentinel rows). Installed at /home/ubuntu/EventTracker-API/API/run_purge.sh
# and scheduled at 20:40 UTC / 12:40 PM America/Los_Angeles (winter) — AFTER
# run_dedupe.sh (20:00 UTC / noon PT) and after the morning scrape (12:00 UTC /
# 4:00 AM PT, typically done ~9–10:30 AM PT). Older afternoon-era clocks were
# scrape 21:01, dedupe 03:37, purge 04:10 UTC. Never co-schedule with scrape or
# dedupe: the purge refuses while the pipeline wrote a log row in the last 15
# minutes, and its pre-purge copy cannot finish under a steady writer.
#
# OPENAI_API_KEY: c_admin/scraper.py builds an OpenAI client at import, so every
# manage.py command needs SOME value; nothing here calls OpenAI.
cd /home/ubuntu/EventTracker-API/API || exit 1

# Shared maintenance lock with run_dedupe.sh: the purge's idle guard sees the
# scraper's log rows but detect_duplicates writes none, so if dedupe overran
# into this slot its commit would die "database is locked" against the copy.
exec 9>/home/ubuntu/lafaslist-db-maint.lock
flock -n 9 || { echo "$(date -u '+%F %T') UTC skipped: another maintenance job holds the lock"; exit 1; }

LOG=/home/ubuntu/EventTracker-API/API/logs/purge.log
exec >> "$LOG" 2>&1
echo "===== $(date -u '+%Y-%m-%d %H:%M:%S') UTC purge starting ====="

OPENAI_API_KEY=not-used-by-this-command \
  /home/ubuntu/EventTracker-API/venv/bin/python manage.py purge_past_events \
  --apply --backup-dir /home/ubuntu/dbBackups 2>&1 \
  | grep -viE '^\s*$|warning'
# PIPESTATUS, not $?: $? here is grep's status (same bug run_dedupe.sh had).
STATUS=${PIPESTATUS[0]}
echo "exit=$STATUS"

# Poster files are needed only on the night they are scraped: every image is
# uploaded to Firebase before it is used, nothing serves or reads the local
# copy later (verified 2026-09-05: no reader in scraper.py, no nginx location,
# no orig_thumb pointing here). Without this the directory grew ~600 files a
# night to 204k files / 8.7 G. Best effort: it never changes the purge's exit.
POSTERS=/home/ubuntu/EventTracker-API/API/posters
if [ -d "$POSTERS" ]; then
    find "$POSTERS" -type f -mtime +30 -delete 2>/dev/null
    echo "posters pruned $(date -u '+%T') UTC; $(find "$POSTERS" -type f 2>/dev/null | wc -l) files remain"
else
    # Without this the find is a silent no-op and the line above still reads
    # "posters pruned ...; 0 files remain", which looks like a clean sweep.
    echo "posters NOT pruned: $POSTERS is missing (renamed or moved?)"
fi

# Keep this log bounded; it runs forever.
if [ -f "$LOG" ] && [ "$(stat -c%s "$LOG")" -gt 10485760 ]; then
    tail -c 2097152 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
fi
exit $STATUS
