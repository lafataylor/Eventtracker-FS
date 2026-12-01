#!/bin/bash
# deploy_api.sh keeps the two newest db.sqlite3.predeploy-* copies, sorted
# by mtime. Plain cp stamps the new copy with the current time, so three
# backups of a database that was not rewritten still keep the newest two,
# including the one just made. cp -a would copy the database mtime onto
# every file; GNU ls -t then lists the newest name last and the rotation
# deletes it. Run: bash scripts/server/test_deploy_api_backup.sh
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)

FAILS=0
check() { # name expected actual
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1"; echo "     expected: [$2]"; echo "     actual:   [$3]"; FAILS=$((FAILS + 1)); fi
}

# Same keep-two pipeline as deploy_api.sh.
rotate() {
  ls -1t "$1"/db.sqlite3.predeploy-* 2>/dev/null | tail -n +3 | xargs -r rm -f
}

exists() { [ -f "$1" ] && echo yes || echo no; }

count_backups() {
  local n=0 f
  for f in "$1"/db.sqlite3.predeploy-*; do
    [ -f "$f" ] && n=$((n + 1))
  done
  echo "$n"
}

T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

backup_line=$(grep -F 'cp "$DST/db.sqlite3"' "$HERE/deploy_api.sh" || true)
check "database backup is plain cp" \
  '    cp "$DST/db.sqlite3" "/home/ubuntu/dbBackups/db.sqlite3.predeploy-$TS"' \
  "$backup_line"
check "rotation drops from the third newest" "yes" \
  "$(grep -F 'ls -1t /home/ubuntu/dbBackups/db.sqlite3.predeploy-* 2>/dev/null | tail -n +3 | xargs -r rm -f' "$HERE/deploy_api.sh" >/dev/null && echo yes || echo no)"

# One database file, never rewritten. Its mtime stays put for the whole run.
SRC="$T/db.sqlite3"
printf 'database\n' > "$SRC"
touch -d '2020-01-01 00:00:00 UTC' "$SRC"
cp -a "$SRC" "$T/src-stamp"

plain="$T/plain"
mkdir -p "$plain"
# A second apart, the way separate deploys are. Copies made in the same
# second can tie on a coarse filesystem and sort like the cp -a bug.
for n in 1 2 3; do
  cp "$SRC" "$plain/db.sqlite3.predeploy-20200101-00000$n"
  [ "$n" = 3 ] || sleep 1
done
oldest="$plain/db.sqlite3.predeploy-20200101-000001"
mid="$plain/db.sqlite3.predeploy-20200101-000002"
just="$plain/db.sqlite3.predeploy-20200101-000003"

if [ "$SRC" -nt "$T/src-stamp" ] || [ "$SRC" -ot "$T/src-stamp" ]; then
  unchanged=no
else
  unchanged=yes
fi
check "database mtime unchanged across the three backups" "yes" "$unchanged"
check "new backup is newer than the database file" "yes" "$([ "$just" -nt "$SRC" ] && echo yes || echo no)"
check "each later backup is newer than the one before" "yes" "$([ "$mid" -nt "$oldest" ] && [ "$just" -nt "$mid" ] && echo yes || echo no)"

rotate "$plain"
check "plain cp keeps two backups" "2" "$(count_backups "$plain")"
check "plain cp keeps the backup just made" "yes" "$(exists "$just")"
check "plain cp keeps the middle backup" "yes" "$(exists "$mid")"
check "plain cp drops the oldest backup" "no" "$(exists "$oldest")"

# GNU ls breaks an mtime tie by name, oldest name first. cp -a gives every
# copy the database mtime, so the name just written is listed last and deleted.
if ls --version 2>/dev/null | head -n 1 | grep -q 'GNU coreutils'; then
  preserved="$T/preserved"
  mkdir -p "$preserved"
  for n in 1 2 3; do
    cp -a "$SRC" "$preserved/db.sqlite3.predeploy-20200101-00000$n"
  done
  just_p="$preserved/db.sqlite3.predeploy-20200101-000003"
  same=yes
  for f in "$preserved"/db.sqlite3.predeploy-*; do
    if [ "$f" -nt "$SRC" ] || [ "$f" -ot "$SRC" ]; then
      same=no
    fi
  done
  check "cp -a copies share the database mtime" "yes" "$same"
  last=$(ls -1t "$preserved"/db.sqlite3.predeploy-* | tail -n 1)
  check "equal mtimes list the newest name last" "$just_p" "$last"
  rotate "$preserved"
  check "cp -a rotation deletes the backup just made" "no" "$(exists "$just_p")"
  check "cp -a rotation still leaves two" "2" "$(count_backups "$preserved")"
else
  echo "skip cp -a tie-break (ls is not GNU coreutils)"
fi

[ "$FAILS" -eq 0 ] && echo "ALL PASSED" || { echo "$FAILS FAILED"; exit 1; }
