#!/bin/bash
# The second preflight inside deploy_api.sh must agree with autodeploy.
# Ordinary code whose only preflight failures are a running scrape and/or a
# recent pipeline log is deployed with PREFLIGHT_SKIP_WINDOW=1 on the
# deploy_api.sh and deploy_fe.sh commands only. Low disk and a new migration
# do not pass it. A manual deploy_api.sh without the variable still aborts
# while a scrape is running. preflight.sh with the variable unset still
# refuses a scrape, a recent pipeline log, and low disk.
# Run: bash scripts/server/test_deploy_soft_preflight.sh
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
AUTODEPLOY_NO_MAIN=1 source "$HERE/autodeploy.sh"

FAILS=0
check() { # name expected actual
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1"; echo "     expected: [$2]"; echo "     actual:   [$3]"; FAILS=$((FAILS + 1)); fi
}

T=$(mktemp -d)
SCRAPE_PID=""
cleanup() {
  if [ -n "${SCRAPE_PID:-}" ]; then
    kill "$SCRAPE_PID" 2>/dev/null || true
    wait "$SCRAPE_PID" 2>/dev/null || true
  fi
  rm -rf "$T"
}
trap cleanup EXIT

mkdir -p "$T/bin" "$T/misc" "$T/api-dir" "$T/dfbin"
PY_STUB="$T/bin/preflight-py"
PY_LOG="$T/py.log"
PY_BODY="$T/py-body.txt"
DEPLOY_RECORD="$T/deploy-record"
API_DIR="$T/api-dir"
DF_BIN="$T/dfbin"
MANUAL_PRE="$T/manual-preflight.sh"
touch "$PY_LOG" "$DEPLOY_RECORD"

cat > "$T/bin/okpy" << 'EOF'
#!/bin/bash
echo OK
EOF
cat > "$T/bin/pm2" << 'EOF'
#!/bin/bash
exit 0
EOF
cat > "$DF_BIN/df" << 'EOF'
#!/bin/bash
printf 'Avail\n%sG\n' "${PREFLIGHT_DF_FREE:-10}"
EOF
cat > "$PY_STUB" << EOF
#!/bin/bash
printf 'called\n' >> "$PY_LOG"
cat "$PY_BODY"
exit "\${PY_RC:-0}"
EOF
cat > "$T/misc/preflight.sh" << 'EOF'
#!/bin/bash
case "${PREFLIGHT_MODE:-}" in
  scrape) echo "  FAIL: scrape running (pid 123) - deploy waits until it finishes"; exit 1 ;;
  pipeline) echo "  FAIL: pipeline wrote 3 min ago - too recent, may still be active"; exit 1 ;;
  both)
    printf '%s\n' "  FAIL: scrape running (pid 123) - deploy waits until it finishes" \
      "  FAIL: pipeline wrote 1 min ago - too recent, may still be active"
    exit 1 ;;
  disk) echo "  FAIL: only 1G free; backups need room"; exit 1 ;;
  disksoft)
    printf '%s\n' "  FAIL: scrape running (pid 123) - deploy waits until it finishes" \
      "  FAIL: only 1G free; backups need room"
    exit 1 ;;
  pass) echo "PREFLIGHT PASSED"; exit 0 ;;
  *) echo "  FAIL: test preflight mode missing"; exit 1 ;;
esac
EOF
cat > "$T/misc/deploy_api.sh" << EOF
#!/bin/bash
printf '%s\n' "api skip=\${PREFLIGHT_SKIP_WINDOW-unset}" >> "$DEPLOY_RECORD"
echo "API DEPLOY COMPLETE"
echo "/home/ubuntu/misc/api-code-predeploy-20990101-000000.tar.gz"
EOF
cat > "$T/misc/deploy_fe.sh" << EOF
#!/bin/bash
printf '%s\n' "fe skip=\${PREFLIGHT_SKIP_WINDOW-unset}" >> "$DEPLOY_RECORD"
exit 0
EOF
cat > "$MANUAL_PRE" << 'EOF'
#!/bin/bash
if [ "${STUB_DISK:-}" = "1" ]; then
  echo "  FAIL: only 1G free; backups need room"
  exit 1
fi
if [ "${PREFLIGHT_SKIP_WINDOW:-0}" != "1" ]; then
  echo "  FAIL: scrape running (pid 99) - deploy waits until it finishes"
  exit 1
fi
echo "PREFLIGHT PASSED"
exit 0
EOF
chmod +x "$T/bin/okpy" "$T/bin/pm2" "$DF_BIN/df" "$PY_STUB" \
  "$T/misc/preflight.sh" "$T/misc/deploy_api.sh" "$T/misc/deploy_fe.sh" "$MANUAL_PRE"

export DEPLOY_RECORD PREFLIGHT_MODE
PREFLIGHT_MODE=pass
PY="$T/bin/okpy"
NODE_BIN="$T/bin"
MISC="$T/misc"
export PREFLIGHT_DF_FREE=10

dump_main() {
  echo "----- main stderr -----"
  cat "$T/main.err" 2>/dev/null || true
  echo "----- main stdout -----"
  cat "$T/main.out" 2>/dev/null || true
  echo "----- status -----"
  cat "${STATUS_FILE:-}" 2>/dev/null || true
  echo "----- record -----"
  cat "$DEPLOY_RECORD" 2>/dev/null || true
}

build_tip() { # code | migration
  local kind=$1 work base_sha
  work=$T/src
  rm -rf "$work" "$T/origin.git" "$T/state"
  mkdir -p "$work/API/API/event/migrations" "$work/FE/pages" "$T/state"
  git init -q -b main "$work"
  git -C "$work" config user.email t@t
  git -C "$work" config user.name t
  printf 'x\n' > "$work/API/API/event/views.py"
  printf 'm\n' > "$work/API/API/event/migrations/0001_initial.py"
  printf 'Django==5.0.6\n' > "$work/API/API/requirements.txt"
  printf 'page\n' > "$work/FE/pages/index.tsx"
  git -C "$work" add -A
  git -C "$work" commit -qm base
  base_sha=$(git -C "$work" rev-parse HEAD)
  STATE=$T/state
  STATUS_FILE=$STATE/status.txt
  REPO_URL=$T/origin.git
  echo "$base_sha" > "$STATE/live_sha"
  git -C "$work" rev-parse HEAD:API/API > "$STATE/live_api_tree"
  git -C "$work" rev-parse HEAD:FE > "$STATE/live_fe_tree"
  echo "yesterday" > "$STATE/live_since"
  case "$kind" in
    code)
      printf 'y\n' > "$work/API/API/event/views.py"
      printf 'new\n' > "$work/FE/pages/index.tsx"
      git -C "$work" add -A
      git -C "$work" commit -qm code
      ;;
    api)
      printf 'y\n' > "$work/API/API/event/views.py"
      git -C "$work" add -A
      git -C "$work" commit -qm api
      ;;
    migration)
      printf 'm2\n' > "$work/API/API/event/migrations/0002_new.py"
      git -C "$work" add -A
      git -C "$work" commit -qm mig
      ;;
  esac
  git init -q --bare "$T/origin.git"
  git -C "$work" remote add origin "$T/origin.git"
  git -C "$work" push -q origin HEAD:production
  : > "$DEPLOY_RECORD"
}

invoke_main() {
  set +e
  (
    sleep() { :; }
    api_up() { return 0; }
    site_healthy() { return 0; }
    build_site() { return 0; }
    main
  ) >"$T/main.out" 2>"$T/main.err"
  LAST_RC=$?
  set -u
}

record() { cat "$DEPLOY_RECORD"; }

# --- autodeploy passes the variable only under the soft gate ---

build_tip code
PREFLIGHT_MODE=both
invoke_main
check "soft scrape and pipeline passes the variable to both deploys" "api skip=1
fe skip=1" "$(record)"
check "soft scrape and pipeline still deploys" "0" "$LAST_RC"
if [ "$LAST_RC" != 0 ]; then dump_main; fi

build_tip api
PREFLIGHT_MODE=pipeline
invoke_main
check "pipeline-idle alone passes the variable to deploy_api.sh" "api skip=1" "$(record)"
check "pipeline-idle alone still deploys" "0" "$LAST_RC"
if [ "$LAST_RC" != 0 ]; then dump_main; fi

build_tip code
PREFLIGHT_MODE=scrape
invoke_main
check "scrape running alone passes the variable" "api skip=1
fe skip=1" "$(record)"
check "scrape running alone still deploys" "0" "$LAST_RC"
if [ "$LAST_RC" != 0 ]; then dump_main; fi

build_tip code
PREFLIGHT_MODE=disk
invoke_main
check "low disk does not pass the variable" "" "$(record)"
check "low disk waits instead of deploying" "0" "$LAST_RC"
check "low disk status is waiting" "yes" "$(grep -q '^NOW: WAITING' "$STATUS_FILE" && echo yes || echo no)"
if [ "$LAST_RC" != 0 ]; then dump_main; fi

build_tip code
PREFLIGHT_MODE=disksoft
invoke_main
check "disk plus a soft fail does not pass the variable" "" "$(record)"
check "disk plus a soft fail waits" "0" "$LAST_RC"
if [ "$LAST_RC" != 0 ]; then dump_main; fi

build_tip migration
PREFLIGHT_MODE=scrape
invoke_main
check "migration during a scrape does not pass the variable" "" "$(record)"
check "migration during a scrape waits" "0" "$LAST_RC"
check "migration status is waiting" "yes" "$(grep -q '^NOW: WAITING' "$STATUS_FILE" && echo yes || echo no)"
if [ "$LAST_RC" != 0 ]; then dump_main; fi

build_tip code
PREFLIGHT_MODE=pass
invoke_main
check "a clean preflight does not pass the variable" "api skip=unset
fe skip=unset" "$(record)"
check "a clean preflight still deploys" "0" "$LAST_RC"
if [ "$LAST_RC" != 0 ]; then dump_main; fi

# --- manual deploy_api.sh ---

run_manual() {
  set +e
  MANUAL_OUT=$(env "$@" PREFLIGHT="$MANUAL_PRE" SRC="$T/no-such-src" bash "$HERE/deploy_api.sh" 2>&1)
  MANUAL_RC=$?
  set -u
}

run_manual -u PREFLIGHT_SKIP_WINDOW -u STUB_DISK
check "manual run without the variable aborts during a scrape" "1" "$MANUAL_RC"
check "manual abort names preflight" "yes" "$(printf '%s\n' "$MANUAL_OUT" | grep -q "ABORT: preflight failed" && echo yes || echo no)"
check "manual abort is the scrape failure" "yes" "$(printf '%s\n' "$MANUAL_OUT" | grep -q "scrape running" && echo yes || echo no)"

run_manual PREFLIGHT_SKIP_WINDOW=1 STUB_DISK=1
check "variable set does not hide low disk" "1" "$MANUAL_RC"
check "low disk on a manual run still aborts preflight" "yes" "$(printf '%s\n' "$MANUAL_OUT" | grep -q "ABORT: preflight failed" && echo yes || echo no)"

run_manual -u STUB_DISK PREFLIGHT_SKIP_WINDOW=1
check "variable set gets past a scrape-only preflight" "1" "$MANUAL_RC"
check "past preflight the missing clone aborts, not preflight" "yes" "$(
  printf '%s\n' "$MANUAL_OUT" | grep -q "rehearsed clone missing" \
    && ! printf '%s\n' "$MANUAL_OUT" | grep -q "ABORT: preflight failed" \
    && echo yes || echo no)"

# --- preflight.sh default vs the soft variable ---

check "default python path unchanged" "yes" "$(grep -q 'PREFLIGHT_PY:-/home/ubuntu/EventTracker-API/venv/bin/python' "$HERE/preflight.sh" && echo yes || echo no)"
check "default api dir unchanged" "yes" "$(grep -q 'PREFLIGHT_API_DIR:-/home/ubuntu/EventTracker-API/API' "$HERE/preflight.sh" && echo yes || echo no)"
check "manual deploy keeps the server preflight path" "yes" "$(grep -q 'PREFLIGHT:-/home/ubuntu/misc/preflight.sh' "$HERE/deploy_api.sh" && echo yes || echo no)"

write_py() { # body, exit code
  printf '%s\n' "$1" > "$PY_BODY"
  PY_RC=$2
  export PY_RC
  : > "$PY_LOG"
}

run_preflight() {
  set +e
  PRE_OUT=$(
    PATH="$DF_BIN:$PATH" \
    PREFLIGHT_API_DIR="$API_DIR" \
    PREFLIGHT_PY="$PY_STUB" \
    bash "$HERE/preflight.sh" 2>&1
  )
  PRE_RC=$?
  set -u
}
py_called() { [ -s "$PY_LOG" ] && echo yes || echo no; }
has_line() { printf '%s\n' "$PRE_OUT" | grep -q "$1" && echo yes || echo no; }

if ! command -v pgrep >/dev/null 2>&1 || [ ! -d /proc/self ]; then
  echo "skip live scrape stand-in (no pgrep or /proc)"
else
  bash -c 'exec -a "$1" sleep 60' _ "python3 manage.py run_scrape --exec-id 0" &
  SCRAPE_PID=$!
  seen=no
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
    if [ -r "/proc/$SCRAPE_PID/cmdline" ]; then
      cmd=$(tr '\0' ' ' < "/proc/$SCRAPE_PID/cmdline" 2>/dev/null || true)
      case "$cmd" in
        *"manage.py run_scrape"*) seen=yes; break ;;
      esac
    fi
    sleep 0.05
  done
  check "scrape stand-in is visible" "yes" "$seen"
  unset PREFLIGHT_SKIP_WINDOW
  export PREFLIGHT_DF_FREE=10
  write_py "  ok: pipeline idle for 1h0m" 0
  run_preflight
  check "default preflight still fails a live scrape" "1" "$PRE_RC"
  check "default preflight reports the scrape" "yes" "$(has_line "FAIL: scrape running")"
  check "default preflight stops before the pipeline check" "no" "$(py_called)"

  export PREFLIGHT_SKIP_WINDOW=1
  write_py "  ok: pipeline idle for 1h0m" 0
  run_preflight
  check "variable skips a live scrape and passes" "0" "$PRE_RC"
  check "variable says the scrape check was skipped" "yes" "$(has_line "scrape-running check bypassed")"
  check "variable does not fail the scrape" "no" "$(has_line "FAIL: scrape running")"
  kill "$SCRAPE_PID" 2>/dev/null || true
  wait "$SCRAPE_PID" 2>/dev/null || true
  SCRAPE_PID=""
fi

unset PREFLIGHT_SKIP_WINDOW
export PREFLIGHT_DF_FREE=10
write_py "  FAIL: pipeline wrote 3 min ago - too recent, may still be active" 1
run_preflight
check "default preflight still fails a recent pipeline log" "1" "$PRE_RC"
check "default preflight reports pipeline wrote" "yes" "$(has_line "FAIL: pipeline wrote")"
check "default preflight does not bypass pipeline-idle" "no" "$(has_line "pipeline-idle check bypassed")"

export PREFLIGHT_SKIP_WINDOW=1
write_py "  FAIL: pipeline wrote 3 min ago - too recent, may still be active" 1
run_preflight
check "variable does not fail a recent pipeline log" "0" "$PRE_RC"
check "variable says pipeline-idle was skipped" "yes" "$(has_line "pipeline-idle check bypassed")"
check "variable still passes preflight after a soft pipeline log" "yes" "$(has_line "PREFLIGHT PASSED")"

export PREFLIGHT_DF_FREE=1
write_py "  FAIL: pipeline wrote 1 min ago - too recent, may still be active" 1
run_preflight
check "variable does not hide low disk behind a soft pipeline log" "1" "$PRE_RC"
check "low disk still reported when the variable is set" "yes" "$(has_line "FAIL: only 1G free")"
check "low disk is not PREFLIGHT PASSED" "no" "$(has_line "PREFLIGHT PASSED")"

export PREFLIGHT_DF_FREE=10
write_py "  FAIL: cannot parse the timestamp; refusing to guess" 1
run_preflight
check "variable does not hide an unparseable pipeline timestamp" "1" "$PRE_RC"
check "unparseable timestamp is still a failure" "yes" "$(has_line "FAIL: cannot parse")"

write_py "  FAIL: something unexpected" 1
run_preflight
check "variable does not hide an unknown failure" "1" "$PRE_RC"

unset PREFLIGHT_SKIP_WINDOW
export PREFLIGHT_DF_FREE=1
write_py "  ok: pipeline idle for 2h0m" 0
run_preflight
check "default preflight still fails low disk" "1" "$PRE_RC"
check "default low disk is reported" "yes" "$(has_line "FAIL: only 1G free")"

unset PREFLIGHT_SKIP_WINDOW
export PREFLIGHT_DF_FREE=10
write_py "  ok: pipeline idle for 2h0m" 0
run_preflight
check "default preflight passes when idle with disk room" "0" "$PRE_RC"
check "default pass says PREFLIGHT PASSED" "yes" "$(has_line "PREFLIGHT PASSED")"

[ "$FAILS" -eq 0 ] && echo "ALL PASSED" || { echo "$FAILS FAILED"; exit 1; }
