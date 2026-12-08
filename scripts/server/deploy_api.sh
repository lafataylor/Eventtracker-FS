#!/bin/bash
# Phase 3 API deploy. Run with --dry-run first; no args = real deploy.
#
# Deploys by file sync from the pre-rehearsed clone rather than by git
# checkout, because the server repo (Steed-Solutions, branch "purification")
# has a different root layout and 8 untracked production migration files that
# a checkout would clobber.
#
# The helpers below are sourced by scripts/server/test_deploy_api_tarball.sh
# (DEPLOY_API_NO_MAIN=1). A normal run falls through and deploys.

# How many api-code-predeploy-* and fe-code-predeploy-* files to keep in
# /home/ubuntu/misc after a code tarball is written. 2026-12-08: nothing
# deleted these. About 200 of them filled 7.7GB on a 32GB disk, and
# preflight's 3GB free floor started refusing deploys.
KEEP_CODE_TARBALLS=${KEEP_CODE_TARBALLS:-3}

# Excludes for the code rollback tarball. GNU tar matches these against the
# file name. 2026-12-08: --exclude=db.sqlite3 matched only that exact name,
# so db.sqlite3.bak-* (one file was ~670MB) was copied into every archive
# and each one grew from ~1MB to 100-200MB. posters/ is scraped images
# uploaded to Firebase; nothing serves the local copies. Rollback is
# `tar xzf` over the live API tree, so a file left out of the archive is
# left alone on disk. That is what we want for the live database (its own
# copy is the dbBackups file), its backups, sqlite sidecars, and posters.
CODE_TARBALL_EXCLUDES=(
  --exclude='db.sqlite3*'
  --exclude='*.sqlite3*'
  --exclude='*.bak*'
  --exclude='*-wal'
  --exclude='*-shm'
  --exclude='*-journal'
  --exclude=logs
  --exclude=posters
  --exclude='*.pyc'
  --exclude=__pycache__
)

write_api_code_tarball() { # source_dir archive_path
  tar czf "$2" -C "$1" "${CODE_TARBALL_EXCLUDES[@]}" .
}

# Delete older code-rollback tarballs in DIR, keeping the newest
# KEEP_CODE_TARBALLS of each prefix. Only regular files sitting in DIR
# itself whose names start with api-code-predeploy- or fe-code-predeploy-.
# The website archives are written by deploy_fe.sh on the server (that
# script is not in this repo); an API deploy still caps that pile.
# Newest is mtime. Equal mtimes sort by filename, highest first: these
# names end in YYYYMMDD-HHMMSS, and ls -t alone lists a tie oldest-name
# first, which once deleted the database copy a deploy had just made.
prune_code_tarballs() { # dir
  local dir=${1:-}
  local keep=${KEEP_CODE_TARBALLS:-3}
  local prefix f name listing resolved
  local -a found newest victims

  # Reject root before stripping a trailing slash. "${dir%/}" turns "/"
  # into the empty string, and a glob from there would name files in /.
  if [ -z "$dir" ] || [ "$dir" = "/" ]; then
    echo "ABORT: refusing to prune code tarballs in '$dir'" >&2
    return 1
  fi
  dir=${dir%/}
  if [ -z "$dir" ]; then
    echo "ABORT: refusing to prune code tarballs in '${1:-}'" >&2
    return 1
  fi
  # "//", "/.", and a symlink to / all land on the root. Refuse those too.
  # CDPATH would make cd print the path and confuse the root check.
  resolved=$(CDPATH= cd "$dir" 2>/dev/null && pwd -P) || {
    echo "ABORT: code tarball directory '$dir' does not exist" >&2
    return 1
  }
  if [ "$resolved" = "/" ]; then
    echo "ABORT: refusing to prune code tarballs in '${1:-}'" >&2
    return 1
  fi
  if ! [ "$keep" -ge 1 ] 2>/dev/null; then
    echo "ABORT: KEEP_CODE_TARBALLS must be at least 1 (got '$keep')" >&2
    return 1
  fi

  victims=()
  for prefix in api-code-predeploy- fe-code-predeploy-; do
    found=()
    for f in "$dir"/${prefix}*; do
      # Symlinks are left alone. rm would remove the link, not the target,
      # but a link is not one of these archives and must not count.
      [ -f "$f" ] && [ ! -L "$f" ] || continue
      name=$(basename -- "$f")
      case "$name" in
        ${prefix}*) ;;
        *) continue ;;
      esac
      case "$f" in
        "$dir"/${prefix}*) ;;
        *) continue ;;
      esac
      found+=("$f")
    done
    [ ${#found[@]} -eq 0 ] && continue
    if ! listing=$(stat -c '%Y %n' -- "${found[@]}" | sort -k1,1nr -k2,2r); then
      echo "ABORT: could not list $prefix tarballs in $dir" >&2
      return 1
    fi
    newest=()
    mapfile -t newest < <(printf '%s\n' "$listing" | cut -d' ' -f2-)
    if [ "${#newest[@]}" -gt "$keep" ]; then
      victims+=("${newest[@]:$keep}")
    fi
  done

  [ ${#victims[@]} -eq 0 ] && return 0
  for f in "${victims[@]}"; do
    name=$(basename -- "$f")
    case "$name" in
      api-code-predeploy-*|fe-code-predeploy-*) ;;
      *) continue ;;
    esac
    case "$f" in
      "$dir"/api-code-predeploy-*|"$dir"/fe-code-predeploy-*) ;;
      *) continue ;;
    esac
    [ -f "$f" ] && [ ! -L "$f" ] || continue
    rm -f -- "$f"
  done
}

if [ -n "${DEPLOY_API_NO_MAIN:-}" ]; then
  return 0 2>/dev/null || exit 0
fi

set -euo pipefail

DRY=""
[ "${1:-}" = "--dry-run" ] && DRY="--dry-run"

SRC=${SRC:-/home/ubuntu/deploy-rehearsal/api}   # autodeploy.sh passes its own build folder
DST=/home/ubuntu/EventTracker-API/API
TS=$(date -u +%Y%m%d-%H%M%S)

# ---------- preconditions ----------
# A manual run leaves PREFLIGHT_SKIP_WINDOW unset, so a live scrape still
# aborts here. autodeploy.sh puts PREFLIGHT_SKIP_WINDOW=1 on this command
# (and on deploy_fe.sh) only after it has already decided to ship ordinary
# code under the soft gate: scrape-running and/or a recent pipeline log, and
# no new migration. preflight then skips those two checks and still refuses
# low disk. On 2026-12-01 this second check did not know about the soft
# gate, so PR #107 (sha 133a221) aborted with "ABORT: preflight failed" on
# all 3 retries in about a minute. PREFLIGHT overrides the path in tests.
PREFLIGHT=${PREFLIGHT:-/home/ubuntu/misc/preflight.sh}
"$PREFLIGHT" || { echo "ABORT: preflight failed."; exit 1; }
[ -d "$SRC" ] || { echo "ABORT: rehearsed clone missing at $SRC"; exit 1; }

# ---------- backups (skipped on dry run) ----------
if [ -z "$DRY" ]; then
    echo "backing up database..."
    # Plain cp, not cp -a. -a preserves the source mtime, so when the
    # database has not been written between deploys every predeploy copy
    # shares that mtime. ls -1t then sorts the brand-new file last (equal
    # times fall back to name, oldest name first) and the rotation below
    # deletes it. The ls -la of that path fails under set -euo pipefail and
    # aborts the deploy before any code sync ("the server part did not
    # start").
    cp "$DST/db.sqlite3" "/home/ubuntu/dbBackups/db.sqlite3.predeploy-$TS"
    # Keep only the two newest rollback copies made by this script (tail -n +3).
    # Each is ~580MB; four deploys in two days once ate 7% of the disk. The
    # DLM daily EBS snapshots are the real backup; these are deploy insurance.
    ls -1t /home/ubuntu/dbBackups/db.sqlite3.predeploy-* 2>/dev/null | tail -n +3 | xargs -r rm -f
    echo "backing up code..."
    # See CODE_TARBALL_EXCLUDES. touch so this archive is strictly newest
    # before the rotation; the file just written is the one autodeploy
    # restores if the deploy fails, and the ls below aborts the deploy
    # (before any code sync) if that path has disappeared.
    code_archive="/home/ubuntu/misc/api-code-predeploy-$TS.tar.gz"
    write_api_code_tarball "$DST" "$code_archive" 2>/dev/null
    touch "$code_archive"
    prune_code_tarballs /home/ubuntu/misc
    echo "backups written:"
    ls -la "/home/ubuntu/dbBackups/db.sqlite3.predeploy-$TS" "/home/ubuntu/misc/api-code-predeploy-$TS.tar.gz" | awk '{print "  " $9 " (" $5 " bytes)"}'
fi

# ---------- sync ----------
# Runtime state, secrets and prod-only artifacts are preserved.
# The 8 pre-existing migration files are EXCLUDED: they are already applied on
# prod and differ from our copies only by a header comment. Overwriting them
# would gain nothing and risk the migration ledger.
echo "syncing code..."
rsync -a $DRY --itemize-changes \
  --exclude='.git' \
  --exclude='.env' --exclude='.env.local' --exclude='.env.local.bak-*' \
  --exclude='firebase-service-account.json' \
  --exclude='db.sqlite3*' \
  --exclude='logs/' --exclude='posters/' --exclude='cronRun.log' \
  --exclude='gunicorn.sock' --exclude='run_cron.sh' --exclude='config.json' \
  --exclude='__pycache__/' --exclude='*.pyc' \
  --exclude='c_admin/migrations/0008_feedback.py' \
  --exclude='c_admin/migrations/0009_rename_feedback_userfeedback.py' \
  --exclude='c_admin/migrations/0010_account_forlocation.py' \
  --exclude='c_admin/migrations/0011_geocodingcache.py' \
  --exclude='c_auth/migrations/0006_user_linked_accounts.py' \
  --exclude='c_auth/migrations/0007_rename_linked_accounts_user_linkedaccounts.py' \
  --exclude='event/migrations/0007_event_duplicate_link_event_is_duplicate_and_more.py' \
  --exclude='event/migrations/0008_event_forlocation.py' \
  "$SRC/" "$DST/" | grep -vE '^\.d|^>f\.\.t' || true

if [ -n "$DRY" ]; then
    echo ""
    echo "DRY RUN complete - nothing was changed."
    exit 0
fi

# ---------- migrate ----------
PY=/home/ubuntu/EventTracker-API/venv/bin/python
cd "$DST"
echo "migration plan:"
OPENAI_API_KEY=unused-for-migrate "$PY" manage.py migrate --plan
echo "applying..."
OPENAI_API_KEY=unused-for-migrate "$PY" manage.py migrate

# ---------- restart ----------
echo "restarting gunicorn..."
sudo systemctl restart gunicorn
sleep 5
systemctl is-active gunicorn

# ---------- verify ----------
echo "verifying..."
curl -s -o /dev/null -w "  locations endpoint: %{http_code}\n" https://eventtrackerapi.lafaslist.com/v1/event/locations/
OPENAI_API_KEY=unused-for-check "$PY" -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE','event_tracker_api.settings')
django.setup()
from django.conf import settings
from event.models import Event, EventMatch
print('  DEBUG =', settings.DEBUG, '(must be False)')
print('  events:', Event.objects.count())
print('  suppressed:', Event.objects.filter(suppressed=True).count(), '(hidden duplicates; compare with the pre-deploy value)')
print('  EventMatch:', EventMatch.objects.count(), '(pairs; compare with the pre-deploy value)')
"
echo "API DEPLOY COMPLETE. Rollback: restore /home/ubuntu/misc/api-code-predeploy-$TS.tar.gz"
