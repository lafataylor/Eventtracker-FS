# Putting your changes live

Written for the owner. You can deploy on your own, from Cursor, any time.

## The short version

1. Make your change with Cursor and check it on your computer.
2. Get it onto `main` (Cursor commits it, opens a pull request, you merge it on GitHub).
3. In Cursor, say: **"deploy to production"**.
4. Watch **https://lafaslist.com/deploy-status** until it says **LIVE**. About 5 to 10 minutes.

That's it. Cursor knows the steps; they are written in `AGENTS.md`.

## What happens when you say "deploy"

Cursor runs `make deploy`. That marks the current `main` as "this should be
live" on GitHub (a branch called `production`). Nothing else happens on your
computer.

The server checks that mark every two minutes. When it moves, the server:

1. runs the 400 automatic checks on the new code,
2. builds the website,
3. swaps the new version in (the site blinks for under a minute),
4. opens every city page, the admin login and the API to make sure they work,
5. if anything fails, puts the previous version back on its own,
6. writes what happened on the status page.

If a step fails before the swap, nothing on the live site changes.

## When a deploy can go out

Deploys are gated by a running scrape, not by fixed hours. There is no
clock window. The server looks at whether a scrape process is actually
running (the nightly cron, or the admin Run button). The hourly cleanup
does not count.

Ordinary website and API code can still go live while a scrape or the
nightly Instagram import is running. Database layout changes (migrations)
wait until that scrape has finished and the import is idle, and they still
need the database lock. Low disk space always waits.

## What the status page can say

- **LIVE**: your change is on the site.
- **WAITING**: low disk, or a database change waiting for a scrape or the
  import to finish. It will go by itself when it can.
- **DEPLOYING**: in progress.
- **FAILED ... Trying again in a few minutes**: a passing problem (internet,
  a slow restart). It retries by itself, up to 3 times. Nothing to do.
- **FAILED ... the website did not build**: usually a typo. Paste the status
  page into Cursor and ask it to fix it, then deploy again. The live site was
  not touched.
- **FAILED ... the automatic tests did not pass**: same, paste it into Cursor.
- **STOPPED ... it needs a developer**: the change edits an old migration,
  drops or rewrites a column, or changes the server's Python packages. Those
  wait for a person. A new migration marked `AUTO_APPLY = True` that only
  adds a nullable column, an index, or an empty table goes out on its own
  (verified backup first; if a write landed during the change the restore
  is refused and the status page says it needs a person).

## Undo

Say **"roll back production"** in Cursor (it runs `make rollback`). The
previous version goes back live within about 10 minutes. Rolling back again
goes one version further back; it never brings the undone change back. Then ask Cursor to
undo the change on `main` too, otherwise the next deploy brings it back.

## For developers

- Owner side: `scripts/deploy.sh` (`make deploy`, `make deploy-status`, `make rollback`).
- Server side: `scripts/server/autodeploy.sh`, installed as
  `/home/ubuntu/misc/autodeploy.sh`, run every 2 minutes from the ubuntu
  crontab. State in `/home/ubuntu/autodeploy/` (`live_sha`,
  `live_api_tree`, `live_fe_tree`, `history.log`, last test/build output).
  Status file `/var/www/lafaslist-deploy/status.txt`, served by nginx at
  `/deploy-status`.
- Deploy gate: `scripts/server/preflight.sh`, on the server as
  `/home/ubuntu/misc/preflight.sh`. It fails while a scrape is running,
  while the pipeline wrote in the last 15 minutes, or under 3 G free.
  Ordinary code may still ship through the first two; low disk always waits.
  When autodeploy has already decided to ship that ordinary code (those
  two failures only, and no new migration), it starts `deploy_api.sh` and
  `deploy_fe.sh` with `PREFLIGHT_SKIP_WINDOW=1`. The preflight those
  scripts run then skips the scrape-running and pipeline-idle checks and
  still refuses low disk. A manual run does not set the variable, so a
  live scrape still aborts it. On 2026-12-01 the two scripts disagreed:
  autodeploy went ahead and `deploy_api.sh` aborted with "ABORT: preflight
  failed", and PR #107 (sha 133a221) used all 3 retries in about a minute.
  Copy `autodeploy.sh` and `preflight.sh` to `/home/ubuntu/misc/` together.
  The API and site deploy scripts inherit the variable; they do not set it.
- Safety rail tests: `make test-deploy`. Additive schema: a new migration
  with `AUTO_APPLY = True` (nullable AddField / AddIndex / CreateModel) is
  applied by `manage.py safe_migrate` after a verified SQLite backup, with
  gunicorn stopped. `deploy_api.sh` should honour `SKIP_MIGRATE=1` so it
  copies code and leaves migrate to that command; an older script that
  ignores the flag still runs while gunicorn is down. After this change is
  first live, copy `scripts/server/autodeploy.sh` to
  `/home/ubuntu/misc/autodeploy.sh` once so the classifier is used.
- One-time setup (done 2026-11-07): copy `scripts/server/autodeploy.sh` to
  `/home/ubuntu/misc/`, write the live API tree id
  (`git rev-parse <live commit>:API/API`) to `/home/ubuntu/autodeploy/live_api_tree`
  (and the FE tree to `live_fe_tree`, or leave it empty to rebuild the site on
  the first run), create `/var/www/lafaslist-deploy/` owned by ubuntu, add the
  nginx `location = /deploy-status`, then the cron line
  `*/2 * * * * /home/ubuntu/misc/autodeploy.sh >> /home/ubuntu/autodeploy/cron.log 2>&1`.
  `deploy_api.sh` reads `SRC` from the environment (default unchanged).
- The server only reads from GitHub (public repo, anonymous). If the repo goes
  private it needs a read-only deploy key in `/home/ubuntu/autodeploy/repo`.
- The old `server-api` / `server-fe` branches are retired; `production` is
  what's live.
