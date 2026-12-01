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
is synced ("the server part did not start"). PR #107 (sha 133a221) failed
this way three times on 2026-12-01. `bash scripts/server/test_deploy_api_backup.sh`
checks that three backups of an unchanged database keep the newest two,
including the one just made.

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
