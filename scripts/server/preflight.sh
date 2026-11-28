#!/bin/bash
# Shared deploy precondition check. Exits 0 = safe to deploy, 1 = do not.
#
# NOTE on scrape detection: cronRun.py only TRIGGERS the run over HTTP and
# exits within seconds - the actual scrape executes inside the gunicorn
# workers. So `pgrep cronRun.py` is NOT evidence that no scrape is running.
# The authoritative signal is the c_admin_logs table, which the pipeline
# writes to at every step and closes with a Completed row.
#
# The python below is fed by a QUOTED heredoc, never `-c "..."`. A double
# quote inside a -c string silently terminates it, which on 2026-09-01
# truncated this check so it passed without ever testing the age - the
# opposite of what a guard is for. A quoted heredoc has no such hazard.
set -uo pipefail

PY=/home/ubuntu/EventTracker-API/venv/bin/python
cd /home/ubuntu/EventTracker-API/API || exit 1

NOW=$(date -u +%H%M)
echo "preflight at $(date -u +%H:%M:%S) UTC"

# 1. Live scrape check (replaced the fixed clock window on 2026-11-28, per Blake).
#    Fails while a scrape is actually running, whatever started it:
#      - nightly cron: run_scrape.sh -> manage.py run_scrape
#      - admin Run button: manage.py run_scrape --exec-id ... (no run_scrape.sh, no lock)
#    The hourly "run_scrape.sh --reap-only" cleanup is ignored.
#    PREFLIGHT_SKIP_WINDOW=1 skips ONLY this check.
scrape_pids() {
    local p cmd
    for p in $(pgrep -f "run_scrape" 2>/dev/null); do
        [ "$p" = "$$" ] && continue
        cmd=$(tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null) || continue
        case "$cmd" in
            *--reap-only*) continue ;;
            *run_scrape.sh*|*"manage.py run_scrape"*) echo "$p" ;;
        esac
    done
}
if [ "${PREFLIGHT_SKIP_WINDOW:-0}" = "1" ]; then
    echo "  skip: scrape-running check bypassed (PREFLIGHT_SKIP_WINDOW=1)"
else
    PIDS=$(scrape_pids | tr '\n' ' ' | sed 's/ *$//')
    if [ -n "$PIDS" ]; then
        echo "  FAIL: scrape running (pid $PIDS) - deploy waits until it finishes"
        exit 1
    fi
fi
echo "  ok: no scrape running"

# 2. Authoritative pipeline state.
OPENAI_API_KEY=unused-for-preflight "$PY" - <<'PYEOF'
import os, django, sys
from datetime import datetime, timedelta
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'event_tracker_api.settings')
django.setup()
from c_admin.models import Logs

IDLE_MINUTES = 15

last = Logs.objects.order_by('-id').first()
if last is None:
    print('  ok: no pipeline logs at all')
    sys.exit(0)

status = (last.status or '').strip()
stamp = (last.scraped_at or '').strip()
print(f'  last log: id={last.id} status={status!r} at={stamp}')

try:
    when = datetime.strptime(stamp, '%Y-%m-%d %H:%M:%S')
except ValueError:
    print('  FAIL: cannot parse the timestamp; refusing to guess')
    sys.exit(1)

age = datetime.utcnow() - when
# AGE is the authority, not the status word. The pipeline writes a row at
# every step, so anything genuinely in flight has written within minutes.
# Demanding that the newest row read Completed blocked every deploy for a
# whole day after any MANUAL add, whose final row is Step Completed - it did
# exactly that during the 2026-09-01 outage, holding up the hotfix while the
# nightly scrape had in fact been finished for 12 hours.
if age < timedelta(minutes=IDLE_MINUTES):
    mins = int(age.total_seconds() / 60)
    print(f'  FAIL: pipeline wrote {mins} min ago - too recent, may still be active')
    sys.exit(1)

idle = f'{int(age.total_seconds() // 3600)}h{int(age.total_seconds() % 3600 // 60)}m'
if status == 'Completed':
    print(f'  ok: pipeline idle for {idle}')
else:
    print(f'  ok: newest row is {status!r} but {idle} old - stale, not in flight')
sys.exit(0)
PYEOF
[ $? -eq 0 ] || exit 1

# 3. Disk headroom for backups.
FREE_GB=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
if [ "$FREE_GB" -lt 3 ]; then
    echo "  FAIL: only ${FREE_GB}G free; backups need room"
    exit 1
fi
echo "  ok: ${FREE_GB}G disk free"
echo "PREFLIGHT PASSED"
