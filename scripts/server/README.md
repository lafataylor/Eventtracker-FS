# Server scripts

## Database copies before a deploy

`deploy_api.sh` has never lived in this repo. The server copy is
`/home/ubuntu/misc/deploy_api.sh` (called from `autodeploy.sh`). This note
is the retention rule, so it is not only on that machine.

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
`/home/ubuntu/EventTracker-API/API/run_scrape.log`: daily, or sooner once
the file passes 50 MB, and it keeps two compressed copies. The runner in
this repo (`API/API/run_scrape.sh`, and the admin Runs button) appends to
`logs/run_scrape.log` instead, which this installed rule does not name.
