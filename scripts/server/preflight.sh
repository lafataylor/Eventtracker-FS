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

# PREFLIGHT_PY and PREFLIGHT_API_DIR let tests run this script without the
# server tree. Unset, these are the production paths.
PY=${PREFLIGHT_PY:-/home/ubuntu/EventTracker-API/venv/bin/python}
cd "${PREFLIGHT_API_DIR:-/home/ubuntu/EventTracker-API/API}" || exit 1

NOW=$(date -u +%H%M)
echo "preflight at $(date -u +%H:%M:%S) UTC"

# 1. Live scrape check (replaced the fixed clock window on 2026-11-28, per Blake).
#    Fails while a scrape is actually running, whatever started it:
#      - nightly cron: run_scrape.sh -> manage.py run_scrape
#      - admin Run button: manage.py run_scrape --exec-id ... (no run_scrape.sh, no lock)
#    The hourly "run_scrape.sh --reap-only" cleanup is ignored.
#    PREFLIGHT_SKIP_WINDOW=1 skips this check and, below, a recent pipeline
#    log ("pipeline wrote"). Low disk, a timestamp that cannot be parsed,
#    and any other FAIL still refuse. Unset, every check runs: that is what
#    a manual deploy_api.sh / deploy_fe.sh sees.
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

# True when every FAIL line is the pipeline-idle soft gate. A timestamp we
# cannot parse, and any other FAIL, stay hard (same rule autodeploy uses).
pipeline_idle_soft_only() { # output file
    local fails line
    fails=$(grep "FAIL" "$1" 2>/dev/null || true)
    [ -n "$fails" ] || return 1
    while IFS= read -r line; do
        [ -n "$line" ] || continue
        echo "$line" | grep -q "pipeline wrote" && continue
        return 1
    done <<< "$fails"
    return 0
}

# 2. Authoritative pipeline state.
#    Output is captured so a soft "pipeline wrote" failure can be ignored
#    when PREFLIGHT_SKIP_WINDOW=1 without hiding a hard failure, and so the
#    disk check below still runs. The python itself is unchanged.
pipeline_log=$(mktemp)
OPENAI_API_KEY=unused-for-preflight "$PY" - <<'PYEOF' >"$pipeline_log" 2>&1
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
pipeline_rc=$?
cat "$pipeline_log"
if [ "$pipeline_rc" -ne 0 ]; then
    if [ "${PREFLIGHT_SKIP_WINDOW:-0}" = "1" ] && pipeline_idle_soft_only "$pipeline_log"; then
        echo "  skip: pipeline-idle check bypassed (PREFLIGHT_SKIP_WINDOW=1)"
    else
        rm -f "$pipeline_log"
        exit 1
    fi
fi
rm -f "$pipeline_log"

# 3. Disk headroom for backups.
FREE_GB=$(df -BG --output=avail / | tail -1 | tr -dc '0-9')
if [ "$FREE_GB" -lt 3 ]; then
    echo "  FAIL: only ${FREE_GB}G free; backups need room"
    exit 1
fi
echo "  ok: ${FREE_GB}G disk free"
echo "PREFLIGHT PASSED"
