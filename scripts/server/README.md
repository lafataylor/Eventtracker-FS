# Server scripts

## API deploy

`scripts/server/deploy_api.sh` is the repo copy of the script installed at
`/home/ubuntu/misc/deploy_api.sh`. `autodeploy.sh` calls that path to back
up the database, sync the API, migrate, and restart gunicorn.

The backup is a plain `cp`. `cp -a` preserves the database file's mtime, so
when nothing has written the database between deploys every
`db.sqlite3.predeploy-*` copy shares that mtime. `ls -1t` then sorts the
brand-new file last and `tail -n +3` deletes it. The later `ls -la` of that
path fails under `set -euo pipefail`, and the deploy aborts before any code
is synced ("the server part did not start"). `bash scripts/server/test_deploy_api_backup.sh`
checks that three backups of an unchanged database keep the newest two,
including the one just made.

## Soft preflight on the second check

`autodeploy.sh` treats a running scrape and a pipeline log from the last
15 minutes as soft: ordinary code still deploys, and low disk or a new
migration still waits. `deploy_api.sh` (and `deploy_fe.sh` on the server)
runs `preflight.sh` again. `PREFLIGHT_SKIP_WINDOW=1` is set on those two
commands only, and only when autodeploy has already decided to ship under
that soft gate. The variable skips those two checks. Left unset, preflight
still refuses a live scrape, so a manual run does too. Low disk, a log
timestamp that cannot be parsed, and any other failure still refuse either
way.

On 2026-12-01 the second check did not honor the soft gate. PR #107
(sha 133a221) aborted with "ABORT: preflight failed" on all 3 retries in
about a minute. Copy `autodeploy.sh` and `preflight.sh` to
`/home/ubuntu/misc/` together; the deploy scripts inherit the variable and
do not set it. `bash scripts/server/test_deploy_soft_preflight.sh` covers
the soft case, the hard cases, and a manual run during a scrape.

## Database copies before a deploy

Each deploy makes a `db.sqlite3.predeploy-*` copy of the live database, then
keeps the 2 newest files:

```
ls -1t .../db.sqlite3.predeploy-* | tail -n +3 | xargs -r rm -f
```

`tail -n +3` deletes from the third name on, so two files remain. The
rotation counts files, not contents. Nine identical copies are nine files,
and every one of them stays if it is inside the keep window.

On 2026-11-19 the `+3` was hand-edited to `+11` and the comment above it
still said "keep only the two newest". That left 9 byte-identical copies
from 15 November, about 5.9 GB. The server copy was put back to `+3` on
2026-11-28.

## Scrape log

`logrotate-run-scrape.conf` is the repo copy of
`/etc/logrotate.d/lafaslist-scrape`. It rotates
`/home/ubuntu/EventTracker-API/API/logs/run_scrape.log`, the file
`run_scrape.sh` and the admin Runs button append to: daily, or sooner once
the file passes 50 MB, and it keeps two compressed copies. The server
config was corrected to this path on 2026-11-28.
