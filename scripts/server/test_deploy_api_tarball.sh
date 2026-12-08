#!/bin/bash
# The API code rollback tarball must not contain the live database, database
# backups, sqlite sidecars, or scraped posters. After that tarball is written,
# only the newest KEEP_CODE_TARBALLS api-code-predeploy-* and the newest
# KEEP_CODE_TARBALLS fe-code-predeploy-* files in that directory remain.
# Rollback extracts the archive over the live tree, so files left out of it
# stay as they are. Run: bash scripts/server/test_deploy_api_tarball.sh
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DEPLOY_API_NO_MAIN=1 source "$HERE/deploy_api.sh"

FAILS=0
check() { # name expected actual
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1"; echo "     expected: [$2]"; echo "     actual:   [$3]"; FAILS=$((FAILS + 1)); fi
}

T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

member() { # archive relative-path -> yes/no
  tar tzf "$1" | sed 's|^\./||' | grep -Fx -- "$2" >/dev/null && echo yes || echo no
}

count_prefix() { # dir prefix
  local n=0 f
  for f in "$1"/${2}*; do
    [ -f "$f" ] && [ ! -L "$f" ] || continue
    n=$((n + 1))
  done
  echo "$n"
}

# --- what the deploy script still promises autodeploy ---
check "default keep is 3" "3" "$KEEP_CODE_TARBALLS"
check "rollback log line names the tarball just written" "yes" \
  "$(grep -F 'Rollback: restore /home/ubuntu/misc/api-code-predeploy-$TS.tar.gz' "$HERE/deploy_api.sh" >/dev/null && echo yes || echo no)"
check "autodeploy reads that tarball path from the deploy log" "yes" \
  "$(grep -F "grep -o '/home/ubuntu/misc/api-code-predeploy-[0-9-]*\\.tar\\.gz'" "$HERE/autodeploy.sh" >/dev/null && echo yes || echo no)"

logline="API DEPLOY COMPLETE. Rollback: restore /home/ubuntu/misc/api-code-predeploy-20261208-150000.tar.gz"
got=$(printf '%s\n' "$logline" | grep -o '/home/ubuntu/misc/api-code-predeploy-[0-9-]*\.tar\.gz' | head -1)
check "a deploy log yields the rollback path" \
  "/home/ubuntu/misc/api-code-predeploy-20261208-150000.tar.gz" "$got"

# Prune runs only after the archive is written, and only on a real deploy.
# A dry run skips the whole backup block, so it must not delete tarballs.
block=$(awk '/echo "backing up code\.\.\."/,/echo "backups written:"/' "$HERE/deploy_api.sh")
write_at=$(printf '%s\n' "$block" | awk '/write_api_code_tarball/{print NR; exit}')
prune_at=$(printf '%s\n' "$block" | awk '/prune_code_tarballs/{print NR; exit}')
check "prune runs after the tarball is written" "yes" \
  "$([ -n "$write_at" ] && [ -n "$prune_at" ] && [ "$write_at" -lt "$prune_at" ] && echo yes || echo no)"

# --- archive contents, and a restore that puts code back ---
src="$T/src"
mkdir -p "$src/event" "$src/posters/acct" "$src/logs" "$src/__pycache__"
printf 'v1\n' > "$src/event/views.py"
printf 'models-v1\n' > "$src/event/models.py"
printf 'not a database\n' > "$src/event/sqlite3_notes.py"
printf 'backup plan\n' > "$src/event/backup_plan.py"
printf 'env-v1\n' > "$src/.env"
printf 'DB\n' > "$src/db.sqlite3"
# The file that blew the archives up: a backup sitting next to the database.
head -c 65536 /dev/zero > "$src/db.sqlite3.bak-2026-11-28-044530-pre-stuck-log-fix"
printf 'OTHER\n' > "$src/other.sqlite3"
printf 'NESTED\n' > "$src/event/scratch.sqlite3"
printf 'WAL\n' > "$src/db.sqlite3-wal"
printf 'SHM\n' > "$src/db.sqlite3-shm"
printf 'JNL\n' > "$src/db.sqlite3-journal"
printf 'J2\n' > "$src/cache.sqlite-journal"
printf 'ENVBAK\n' > "$src/.env.local.bak-old"
printf 'notes bak\n' > "$src/event/notes.bak"
printf 'PYC\n' > "$src/event/views.pyc"
printf 'cached\n' > "$src/__pycache__/x.pyc"
printf 'poster\n' > "$src/posters/acct/a.jpeg"
printf 'log\n' > "$src/logs/django.log"

misc="$T/misc"
mkdir -p "$misc" "$misc/subdir" "$T/elsewhere"
archive="$misc/api-code-predeploy-20261208-150000.tar.gz"
write_api_code_tarball "$src" "$archive"
rc=$?
check "tarball command succeeded" "0" "$rc"
check "archive exists" "yes" "$([ -f "$archive" ] && echo yes || echo no)"
bytes=$(wc -c < "$archive")
check "archive stays small with a 64KB database backup beside the code" "yes" \
  "$([ "$bytes" -lt 20000 ] && echo yes || echo no)"

check "code file is in the archive" "yes" "$(member "$archive" event/views.py)"
check "second code file is in the archive" "yes" "$(member "$archive" event/models.py)"
check "env file is in the archive" "yes" "$(member "$archive" .env)"
check "a py file whose name mentions sqlite3 is still code" "yes" \
  "$(member "$archive" event/sqlite3_notes.py)"
check "backup_plan.py is code, not a .bak file" "yes" \
  "$(member "$archive" event/backup_plan.py)"

for dropped in \
  db.sqlite3 \
  db.sqlite3.bak-2026-11-28-044530-pre-stuck-log-fix \
  other.sqlite3 \
  event/scratch.sqlite3 \
  db.sqlite3-wal \
  db.sqlite3-shm \
  db.sqlite3-journal \
  cache.sqlite-journal \
  .env.local.bak-old \
  event/notes.bak \
  event/views.pyc \
  __pycache__/x.pyc \
  posters/acct/a.jpeg \
  logs/django.log
do
  check "archive omits $dropped" "no" "$(member "$archive" "$dropped")"
done

# Live tree: a later deploy has changed code and the database. Extracting
# the pre-deploy archive is what rollback_api does (tar xzf -C live).
live="$T/live"
mkdir -p "$live/event" "$live/posters/acct" "$live/logs"
printf 'v2\n' > "$live/event/views.py"
printf 'models-v2\n' > "$live/event/models.py"
printf 'env-live\n' > "$live/.env"
printf 'live-db\n' > "$live/db.sqlite3"
printf 'live-bak\n' > "$live/db.sqlite3.bak-2026-11-28-044530-pre-stuck-log-fix"
printf 'live-wal\n' > "$live/db.sqlite3-wal"
printf 'live-poster\n' > "$live/posters/acct/a.jpeg"
printf 'only-live\n' > "$live/event/added_by_failed_deploy.py"
tar xzf "$archive" -C "$live"
check "rollback restores the code" "v1" "$(cat "$live/event/views.py")"
check "rollback restores the other code file" "models-v1" "$(cat "$live/event/models.py")"
check "rollback restores the env file" "env-v1" "$(cat "$live/.env")"
check "rollback leaves the live database" "live-db" "$(cat "$live/db.sqlite3")"
check "rollback leaves the database backup" "live-bak" \
  "$(cat "$live/db.sqlite3.bak-2026-11-28-044530-pre-stuck-log-fix")"
check "rollback leaves the wal sidecar" "live-wal" "$(cat "$live/db.sqlite3-wal")"
check "rollback leaves scraped posters" "live-poster" "$(cat "$live/posters/acct/a.jpeg")"
check "rollback does not delete a file the old archive never had" "only-live" \
  "$(cat "$live/event/added_by_failed_deploy.py")"

# --- rotation: newest 3 of each prefix, nothing else ---
# Name order and mtime order disagree on purpose. Newest by mtime is the
# lowest name. A sort by name would keep the wrong files.
for pair in \
  "20200105-000000 2020-01-01" \
  "20200104-000000 2020-01-02" \
  "20200103-000000 2020-01-03" \
  "20200102-000000 2020-01-04" \
  "20200101-000000 2020-01-05"
do
  stamp=${pair%% *}
  when=${pair#* }
  f="$misc/api-code-predeploy-$stamp.tar.gz"
  printf 'old\n' > "$f"
  touch -d "$when 00:00:00 UTC" "$f"
done
# The archive we just built is the one rollback must still find. Make it
# newer than the five above.
touch -d '2026-12-08 15:00:00 UTC' "$archive"

for pair in \
  "20200204-000000 2020-02-04" \
  "20200203-000000 2020-02-03" \
  "20200202-000000 2020-02-02" \
  "20200201-000000 2020-02-01"
do
  stamp=${pair%% *}
  when=${pair#* }
  f="$misc/fe-code-predeploy-$stamp.tar.gz"
  printf 'fe\n' > "$f"
  touch -d "$when 00:00:00 UTC" "$f"
done

# Must survive: wrong prefix, a prefix with no trailing hyphen-and-rest,
# a subdirectory, another directory, a symlink and its target, a directory
# whose name happens to match.
printf 'notes\n' > "$misc/notes.txt"
printf 'almost\n' > "$misc/api-code-predeploy.tar.gz"
printf 'contains\n' > "$misc/my-api-code-predeploy-20200101.tar.gz"
printf 'other\n' > "$misc/api-code-other.tar.gz"
printf 'nested\n' > "$misc/subdir/api-code-predeploy-19990101-000000.tar.gz"
printf 'elsewhere\n' > "$T/elsewhere/api-code-predeploy-19990101-000000.tar.gz"
printf 'target-body\n' > "$misc/notes-target.txt"
ln -s notes-target.txt "$misc/api-code-predeploy-19990101-000000.tar.gz"
# The link is created "now". Pin its mtime so it cannot sort ahead of the
# rollback archive when this test runs later on the same calendar day.
touch -h -d '1999-01-01 00:00:00 UTC' "$misc/api-code-predeploy-19990101-000000.tar.gz"
mkdir "$misc/api-code-predeploy-not-a-file"

prune_code_tarballs "$misc"

check "three api tarballs kept" "3" "$(count_prefix "$misc" api-code-predeploy-)"
check "three fe tarballs kept" "3" "$(count_prefix "$misc" fe-code-predeploy-)"
check "rollback archive is still on disk" "yes" "$([ -f "$archive" ] && echo yes || echo no)"
check "newest-mtime api tarball kept" "yes" \
  "$([ -f "$misc/api-code-predeploy-20200101-000000.tar.gz" ] && echo yes || echo no)"
check "middle api tarball kept" "yes" \
  "$([ -f "$misc/api-code-predeploy-20200102-000000.tar.gz" ] && echo yes || echo no)"
check "older api tarball dropped" "no" \
  "$([ -f "$misc/api-code-predeploy-20200104-000000.tar.gz" ] && echo yes || echo no)"
check "oldest-mtime api tarball dropped" "no" \
  "$([ -f "$misc/api-code-predeploy-20200105-000000.tar.gz" ] && echo yes || echo no)"
check "oldest fe tarball dropped" "no" \
  "$([ -f "$misc/fe-code-predeploy-20200201-000000.tar.gz" ] && echo yes || echo no)"
check "newer fe tarball kept" "yes" \
  "$([ -f "$misc/fe-code-predeploy-20200204-000000.tar.gz" ] && echo yes || echo no)"

newest=$(stat -c '%Y %n' "$misc"/api-code-predeploy-*.tar.gz | sort -k1,1nr -k2,2r | sed -n '1p' | cut -d' ' -f2-)
check "newest api tarball is the one rollback restores" "$archive" "$newest"
check "that newest tarball still has the code" "yes" "$(member "$newest" event/views.py)"
check "that newest tarball still omits the database backup" "no" \
  "$(member "$newest" db.sqlite3.bak-2026-11-28-044530-pre-stuck-log-fix)"

check "notes file kept" "notes" "$(cat "$misc/notes.txt")"
check "name without the timestamp hyphen kept" "almost" "$(cat "$misc/api-code-predeploy.tar.gz")"
check "name that only contains the prefix kept" "contains" \
  "$(cat "$misc/my-api-code-predeploy-20200101.tar.gz")"
check "different api prefix kept" "other" "$(cat "$misc/api-code-other.tar.gz")"
check "subdirectory tarball kept" "nested" \
  "$(cat "$misc/subdir/api-code-predeploy-19990101-000000.tar.gz")"
check "other directory untouched" "elsewhere" \
  "$(cat "$T/elsewhere/api-code-predeploy-19990101-000000.tar.gz")"
check "symlink with the prefix kept" "yes" \
  "$([ -L "$misc/api-code-predeploy-19990101-000000.tar.gz" ] && echo yes || echo no)"
check "symlink target kept" "target-body" "$(cat "$misc/notes-target.txt")"
check "directory with the prefix kept" "yes" \
  "$([ -d "$misc/api-code-predeploy-not-a-file" ] && echo yes || echo no)"

# Fewer than KEEP files: delete nothing.
small="$T/small"
mkdir -p "$small"
printf 'a\n' > "$small/api-code-predeploy-20200101-000000.tar.gz"
printf 'b\n' > "$small/fe-code-predeploy-20200101-000000.tar.gz"
# The deploy script runs under set -e. A false `[` in `&& continue` must
# not abort the rotation when one prefix has files and the other does not,
# or when there is something to delete.
sete="$T/sete"
mkdir -p "$sete"
printf 'a\n' > "$sete/fe-code-predeploy-20200101-000001.tar.gz"
printf 'b\n' > "$sete/fe-code-predeploy-20200101-000002.tar.gz"
printf 'c\n' > "$sete/fe-code-predeploy-20200101-000003.tar.gz"
printf 'd\n' > "$sete/fe-code-predeploy-20200101-000004.tar.gz"
touch -d '2020-01-01 00:00:01 UTC' "$sete/fe-code-predeploy-20200101-000001.tar.gz"
touch -d '2020-01-01 00:00:02 UTC' "$sete/fe-code-predeploy-20200101-000002.tar.gz"
touch -d '2020-01-01 00:00:03 UTC' "$sete/fe-code-predeploy-20200101-000003.tar.gz"
touch -d '2020-01-01 00:00:04 UTC' "$sete/fe-code-predeploy-20200101-000004.tar.gz"
(
  set -euo pipefail
  prune_code_tarballs "$sete"
)
sete_rc=$?
check "prune under set -e returns 0" "0" "$sete_rc"
check "set -e rotation still keeps three" "3" "$(count_prefix "$sete" fe-code-predeploy-)"
check "set -e rotation drops the oldest" "no" \
  "$([ -f "$sete/fe-code-predeploy-20200101-000001.tar.gz" ] && echo yes || echo no)"

prune_code_tarballs "$small"
check "a short api pile is kept" "1" "$(count_prefix "$small" api-code-predeploy-)"
check "a short fe pile is kept" "1" "$(count_prefix "$small" fe-code-predeploy-)"

# Equal mtimes: the higher filename is newer. ls -t would list it last.
tie="$T/tie"
mkdir -p "$tie"
for n in 01 02 03; do
  printf 't\n' > "$tie/api-code-predeploy-20200101-0000$n.tar.gz"
  touch -d '2020-01-01 00:00:00 UTC' "$tie/api-code-predeploy-20200101-0000$n.tar.gz"
done
( KEEP_CODE_TARBALLS=2 prune_code_tarballs "$tie" )
check "equal mtime keeps the highest name" "yes" \
  "$([ -f "$tie/api-code-predeploy-20200101-000003.tar.gz" ] && echo yes || echo no)"
check "equal mtime keeps the middle name" "yes" \
  "$([ -f "$tie/api-code-predeploy-20200101-000002.tar.gz" ] && echo yes || echo no)"
check "equal mtime drops the lowest name" "no" \
  "$([ -f "$tie/api-code-predeploy-20200101-000001.tar.gz" ] && echo yes || echo no)"
check "parent keep variable unchanged by the subshell" "3" "$KEEP_CODE_TARBALLS"

# A bad keep count must not delete the rollback file.
guard="$T/guard"
mkdir -p "$guard"
printf 'g\n' > "$guard/api-code-predeploy-20200101-000000.tar.gz"
printf 'g\n' > "$guard/api-code-predeploy-20200102-000000.tar.gz"
refused=no
( KEEP_CODE_TARBALLS=0 prune_code_tarballs "$guard" >/dev/null 2>&1 ) && refused=no || refused=yes
check "keep of 0 is refused" "yes" "$refused"
check "keep of 0 deleted nothing" "2" "$(count_prefix "$guard" api-code-predeploy-)"
refused=no
( prune_code_tarballs "" >/dev/null 2>&1 ) && refused=no || refused=yes
check "empty directory is refused" "yes" "$refused"
refused=no
msg=$(prune_code_tarballs / 2>&1) && refused=no || refused=yes
check "refusing to prune /" "yes" "$refused"
check "the / refusal names that path" "yes" \
  "$(printf '%s\n' "$msg" | grep -F "in '/'" >/dev/null && echo yes || echo no)"
refused=no
( prune_code_tarballs // >/dev/null 2>&1 ) && refused=no || refused=yes
check "refusing to prune //" "yes" "$refused"
missing="$T/does-not-exist"
refused=no
( prune_code_tarballs "$missing" >/dev/null 2>&1 ) && refused=no || refused=yes
check "missing directory is refused" "yes" "$refused"
check "a refused prune left the other directory alone" "elsewhere" \
  "$(cat "$T/elsewhere/api-code-predeploy-19990101-000000.tar.gz")"

# A trailing slash is the same directory. Four files, keep three.
slash="$T/slash"
mkdir -p "$slash"
for n in 1 2 3 4; do
  printf 's\n' > "$slash/api-code-predeploy-20200101-00000$n.tar.gz"
  touch -d "2020-01-01 00:00:0$n UTC" "$slash/api-code-predeploy-20200101-00000$n.tar.gz"
done
prune_code_tarballs "$slash/"
check "trailing slash still prunes that directory" "3" "$(count_prefix "$slash" api-code-predeploy-)"
check "trailing slash drops the oldest" "no" \
  "$([ -f "$slash/api-code-predeploy-20200101-000001.tar.gz" ] && echo yes || echo no)"

[ "$FAILS" -eq 0 ] && echo "ALL PASSED" || { echo "$FAILS FAILED"; exit 1; }
