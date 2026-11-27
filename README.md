# MG_CommunicationTeam_Slack_alert (Python)

Python rewrite of the UiPath REFramework automation
`MG_커뮤니케이션팀_Slack_alert` — downloads VMS tickets assigned to the MG
커뮤니케이션팀 org, posts the list to Slack, and logs one row per run to a
shared Google Sheets effectiveness-tracking spreadsheet. See
[docs/behavior_map.md](docs/behavior_map.md) for the exact source behavior
this preserves, and [docs/migration_map.md](docs/migration_map.md) for what
changed and why.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
copy .env.example .env
```

Fill in `.env`:
- `VMS_API_KEY`: VMS token issuance
  (`POST https://permyo.yogiyo.in/api/admin/api-keys/authenticate/VMS`,
  header `X-API-Key`) — replaces the old `VMS_USERNAME`/`VMS_PASSWORD`
  id/password login (see [docs/migration_map.md](docs/migration_map.md) #13).
  Supplied directly, **not** resolved via UiPath Orchestrator. Old
  `VMS_USERNAME`/`VMS_PASSWORD` lines in an existing `.env` are now ignored
  and can be deleted.
- `GOOGLE_SERVICE_ACCOUNT_KEY_PATH`: local path to the Google service-account
  JSON key. The source downloaded this fresh from an Orchestrator Storage
  Bucket on every run; this port reads a persistent local file instead (see
  [docs/migration_map.md](docs/migration_map.md)) — it is never deleted.
- `SLACK_BOT_TOKEN`: the Slack bot token found hardcoded in the source XAML
  during migration — move it here and nowhere else.

## Running

```bash
run_migration.bat
```

or directly:

```bash
set PYTHONPATH=src
python -m mg_comm_slack_alert.main
```

Exit code `0` = a full run (Slack start, VMS login, task download, Slack task
list, effectiveness-log write, Slack complete) succeeded on some attempt.
Exit code `1` = either the initial `.env` configuration was invalid, the
Initialization step itself failed (no retry — see
[docs/behavior_map.md](docs/behavior_map.md) §3), or the whole run failed
after retrying up to 5 times (`MAX_RETRY_NUMBER`, matching the source's
`MaxRetryNumber`).

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Logs

One UTF-8 file per day at `logs/MG_CommunicationTeam_Slack_alert_YYYY-MM-DD.log`,
retained for `LOG_RETENTION_DAYS` (default 30, 1-30 only) and cleaned up
automatically on each run.

## Screenshots

On every failed attempt (a Process-Transaction-level exception, matching the
source's outer retry trigger), a best-effort desktop screenshot is saved
under `Exceptions_Screenshots/` at the project root, mirroring
`Framework\TakeScreenshot.xaml` — see
[docs/behavior_map.md](docs/behavior_map.md) §4. A screenshot failure (e.g.
no display attached) is logged and swallowed; it never affects the retry
loop.

## Deployment (Windows Task Scheduler)

1. On the target machine, install Python (matching the version this was
   tested with; check with `python --version` here) and create a project
   venv exactly as in "Setup" above (`python -m venv .venv` +
   `pip install -r requirements.txt`, inside this same folder once copied
   over). **Do not copy the `.venv/` folder itself between machines** — it
   contains absolute paths baked in at creation time and will not work
   copied verbatim; `run_migration.bat` will fall back to a bare `python` on
   PATH if no local `.venv` exists, which also works but is less isolated.
2. Create a real `.env` on that machine (never commit it, never copy it
   through email/chat) — see "Setup" above. `GOOGLE_SERVICE_ACCOUNT_KEY_PATH`
   must point to a real key file that exists **on that machine**, not the
   development machine's path in `.env.example`.
3. In Task Scheduler, point the action at `run_migration.bat` with "Start in"
   set to this project's folder (the `.bat` also `cd`s to its own folder
   itself via `%~dp0`, so this is a belt-and-suspenders setting, not
   strictly required).
4. This process makes only outbound HTTPS calls (VMS API, Google Sheets API,
   Slack API) — no UI automation — so "Run whether user is logged on or
   not" is safe to use. One consequence: under that mode there is normally
   no visible desktop, so the best-effort screenshot-on-failure (see
   "Screenshots" above) will typically fail to capture anything and just log
   a warning — this is expected, not a bug, and never blocks the run.
5. Enable "Do not start a new instance if one is already running" (or an
   equivalent trigger-overlap guard). A single run is normally a few
   seconds, but a real failure can extend that: each of the 3 Google Sheets
   calls in the effectiveness-log step retries up to 5 times at a 10s
   interval on its own (~50s worst case for that step alone), and the outer
   loop retries the *entire* run (VMS login through Slack "완료") up to
   `MAX_RETRY_NUMBER` (5) times on any uncaught failure — so a bad run can
   legitimately take several minutes before giving up.
