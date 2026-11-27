# Migration Map — MG_커뮤니케이션팀_Slack_alert → Python

Source: `MG_커뮤니케이션팀_Slack_alert.zip` (preserved untouched at
`C:\Users\B202111009\Documents\UiPath\MG_커뮤니케이션팀_Slack_alert.zip`).
New project: `C:\workspace\MG_커뮤니케이션팀_Slack_alert_py`.
Full behavior analysis: [behavior_map.md](behavior_map.md).

## Workflow → Python replacement

| UiPath workflow | Python replacement |
|---|---|
| `Main.xaml` (state machine, Init/Process/System Exception) | [`main.py`](../src/mg_comm_slack_alert/main.py) — asymmetric retry loop (`MAX_RETRY_NUMBER=5`), see "Deliberate deviations" below for why it is asymmetric |
| `Framework\InitAllApplications.xaml`, `init\Var_init.xaml` | [`process.initialize()`](../src/mg_comm_slack_alert/process.py) — confirmed effectively empty after the two approved deviations, see behavior_map.md §5 |
| `Process.xaml` (business logic) | [`process.run_process()`](../src/mg_comm_slack_alert/process.py) plus `login_vms`/`download_tasks`/`send_effect_log` |
| Inline `GetRobotCredential(AssetName="ATV-032")` (VMS login credential) | [`config.py`](../src/mg_comm_slack_alert/config.py) — `.env` `VMS_API_KEY` (was `VMS_USERNAME`/`VMS_PASSWORD` until 2026-11-27, #13) |
| Inline VMS login/task-download `HttpClient` calls | [`vms_client.py`](../src/mg_comm_slack_alert/vms_client.py) |
| Inline `SlackScopeActivity`/`SendMessage` (5 call sites total, across Main.xaml/Process.xaml/Input_Effect.xaml) | [`slack_client.py`](../src/mg_comm_slack_alert/slack_client.py) via `process._safe_slack()` (4 sites) and direct calls (2 sites — the crash alert in `main.py` and the effect-log failure diagnostic in `process.send_effect_log`, both of which do NOT swallow, see behavior_map.md §8) |
| `Framework\InitAllApplications.xaml`'s `DownloadStorageFile` (Google service-account key) | Replaced by a local file path in `.env` (user decision — see below) |
| `InputEffect\Input_Effect.xaml` (GSuite auth, `FindFiles`/`ReadRange`/`AppendRow`) | [`google_sheets_client.py`](../src/mg_comm_slack_alert/google_sheets_client.py) via `process.send_effect_log()` (inlined, since `Input_Effect.xaml` is never invoked from anywhere else) |
| Week-of-year calculation inside `Input_Effect.xaml` | [`week_number.py`](../src/mg_comm_slack_alert/week_number.py) |
| `Framework\TakeScreenshot.xaml` (invoked from `SetTransactionStatus.xaml`'s System Exception branch) | [`screenshot.py`](../src/mg_comm_slack_alert/screenshot.py) — confirmed a real, reachable side effect, not a stub; see behavior_map.md §4 and "Deliberate deviations" below |

## Deliberately removed — with evidence

All of the following were traced from `Main.xaml` and `Process.xaml` (the
only two entry points that ever run in normal operation) and confirmed
either never invoked, or invoked but proven to have no observable effect, so
removing them cannot change any returned result, message, schedule, error
alert, Asset/Queue update, file output, downstream workflow, or recovery
path:

- **`init\Project_Information.xaml`** — zero `InvokeWorkflowFile` references
  anywhere in the project (confirmed by grepping every `WorkflowFileName=`
  attribute in the whole project). Dead code.
- **`Framework\GetTransactionData.xaml`** — exists in the project but is
  never wired into Main.xaml's state machine (same grep confirms zero
  references); this process never reads an Orchestrator queue.
- **`Framework\CloseAllApplications.xaml`, `Framework\KillAllProcesses.xaml`**
  — both invoked (from both `Main.xaml`'s End Process state and
  `SetTransactionStatus.xaml`'s System Exception branch), but each contains
  **only a single `LogMessage` activity and nothing else** — confirmed by
  reading both files in full. Removing them drops zero behavior.
- **Config.xlsx's `LogMessage_*` template strings and the `AddLogFields`/
  `RemoveLogFields` framework-logging calls throughout `Main.xaml` and
  `SetTransactionStatus.xaml`** — routine REFramework operational logging
  (transaction numbers, log field grouping), not outcome-level
  success/failure content. Per the migration checklist's Logging rule
  ("automation- and item-level success/failure outcomes... no debug/progress
  noise"), these are intentionally not ported line-for-line; `main.py`/
  `process.py` log the equivalent outcomes (start/success/failure/retry) in
  plain `logger.info`/`logger.warning`/`logger.error` calls instead.
- **Step 6 of `Process.xaml`: `DeleteFileX` on `Config("oauth_Path")`** (the
  `TryCatch` misleadingly named "roi 업데이트") — dropped entirely because
  the Google service-account key is no longer a fresh per-run download (see
  deviation #2 below); it is now a persistent, reused local file, and
  deleting it after every run would break the next run. This is a
  consequence of deviation #2, not an independent removal.

## Deliberate deviations (all explicitly approved, not silent changes)

1. **VMS credential source**: source resolves `vmsID`/`vmsPW` via
   `GetRobotCredential(AssetName="ATV-032")`. **User-approved: decoupled
   entirely from Orchestrator** — `VMS_USERNAME`/`VMS_PASSWORD` are read
   directly from `.env` (`config.py`, `process.login_vms`). Same decision,
   for the same reason (no Unattended robot provisioned in the on-prem
   Orchestrator folder to authorize a Credential-asset release), already
   made for the sibling `MG_VMS_OD_배달지역등록_py` project.
2. **Google service-account key source**: source downloads
   `oauth-327306-cc4938ff2505.json` fresh from Orchestrator Storage Bucket
   `Service_Account` to `data\serviceAccount.json` on **every** Initialization
   entry (i.e. every retry, not just first run — confirmed by reading
   `Framework\InitAllApplications.xaml`, which sits outside the "first run
   only" `If` block in `Main.xaml`). **User-approved: read a persistent
   local file path from `.env` (`GOOGLE_SERVICE_ACCOUNT_KEY_PATH`)** instead
   — no Storage Bucket call, and the file is consequently never deleted
   (unlike the source's per-run cleanup, which only made sense for a
   freshly-downloaded copy). The real file already exists at
   `C:\Users\B202111009\Documents\UiPath\oauth-327306-cc4938ff2505.json` and
   that exact path is used as the illustrative default in `.env.example`,
   matching how the sibling project's `.env.example` handled its own
   equivalent local-file setting.
3. **VMS task-download HTTP timeout**: source sets `TimeoutMS="60000000"`
   (~16.7 hours — confirmed literally in `Process.xaml`, not a
   transcription error). Treated as a bug fix, not a silent behavior change:
   no one would deliberately choose a 16.7-hour timeout, and a genuinely
   hung request would otherwise block the whole automation indefinitely with
   no operator visibility. **Changed to a bounded 60-second timeout**
   (`constants.VMS_TASK_DOWNLOAD_TIMEOUT_SECONDS`).
4. **Empty task-list Slack message** (user-requested during migration, after
   the initial behavior-map review): the source sends the exact same
   header-only text (`"MG커뮤니케이션팀으로 이관된 Task가 있습니다"` plus a
   trailing newline and no URLs) to channel `C05N29963GC` whether or not any
   tickets were found — confirmed no `If taskDT.Rows.Count > 0` guard exists
   anywhere around this `SlackScopeActivity`. **User-approved new behavior**:
   when there are zero non-blank `id` rows, the Python port instead sends
   `"금일 이관된 Task가 없습니다."` (a distinct, clearer "no tasks today"
   message). This is a deliberate feature addition requested by the user
   during migration, not a defect fix — see
   `process._build_task_list_message()` and
   `tests/test_process.py::test_task_list_message_is_no_tasks_notice_when_empty`
   / `..._when_all_ids_blank`.
5. **`Framework\TakeScreenshot.xaml`**: confirmed (by reading the file in
   full, not assumed) to be a real screen-capture activity, not a stub, and
   confirmed reachable in production for this process (see
   behavior_map.md §3-4: a VMS login or task-download failure is a
   realistic, non-hypothetical way to trigger the outer System Exception
   path here, unlike the sibling `MG_VMS_OD_배달지역등록_py` project where
   that path was shown to be practically unreachable for its own source).
   **Ported using Pillow's `ImageGrab.grab()`** (a plain Windows desktop
   screen-grab) instead of UiPath's UI-automation-based `TakeScreenshot`
   activity — a like-for-like replacement, since the source itself captures
   "the whole screen" with no specific UI target (`ui:Target` is unset), and
   this process performs no UI automation for the screenshot to usefully
   capture in the first place. Wrapped in the same swallow-and-`Warn`
   semantics as the source (`screenshot.take_screenshot_best_effort`) — a
   screenshot failure (e.g. no display attached on a headless host) never
   affects the retry loop.
6. **Project-name self-read**: the source reads its own `project.json`'s
   `"name"` field at runtime (`init\Var_init.xaml`) purely to embed it in
   the start/complete/crash Slack messages. The Python port has no
   `project.json`, so this is a compiled-in constant
   (`constants.PROCESS_NAME = "MG_커뮤니케이션팀_Slack_alert"`) with the
   identical value — not a behavior change, just removing a pointless file
   read for a value that was never going to change.
7. **Google Drive file search now includes Shared Drives**: the source's
   `FindFiles` activity (`Input_Effect.xaml`) hardcodes
   `SupportsTeamDrives="False"`. This has **not** been confirmed broken for
   *this* process's effectiveness-analysis spreadsheet, but the sibling
   `MG_VMS_OD_배달지역등록_py` migration already discovered in real-environment
   testing that an equivalent spreadsheet had moved into a Shared Drive,
   breaking name search under this exact flag. **Proactively applied the
   same, already-production-validated fix here**:
   `supportsAllDrives=True, includeItemsFromAllDrives=True` in
   `google_sheets_client.find_file_id_by_name`, rather than waiting for the
   same failure mode to recur and cause a production incident before fixing
   it. Flagged as an open item in behavior_map.md §9 since it has not been
   independently re-verified against this specific spreadsheet.
8. **Outer retry loop is asymmetric, not a uniform catch-all** (a correction
   to the pattern used in the sibling `MG_VMS_OD_배달지역등록_py` project,
   not applicable there but real here): verified directly against
   `Framework\SetTransactionStatus.xaml` and
   `Framework\RetryCurrentTransaction.xaml` (rather than assumed to be
   "standard boilerplate", per the user's own explicit instruction to check)
   that an **Initialization failure gets no retry and no Slack alert**
   (`Main.xaml`'s "Init Exception" transition goes straight to `End Process`,
   bypassing `SetTransactionStatus.xaml` entirely), while a **Process
   Transaction failure** sends the `C0BKBGMH6PM` crash Slack alert, takes a
   best-effort screenshot, and retries up to 5 total attempts. `main.py`
   implements this exactly, with two separate `try/except` blocks around
   `initialize()` and `run_process()` rather than one shared block around
   both. See behavior_map.md §3 for the full worked-through retry-count
   derivation confirming exactly 5 total attempts.
9. **Slack bot token**: found hardcoded in plaintext (`xoxb-...`) in
   `Process.xaml` (×3), `Main.xaml` (×1), `Input_Effect.xaml` (×1) — all the
   identical single token, plus a separately DPAPI-encrypted design-time
   value alongside each. **None of these values were written into the
   Python port, any doc, or this report.** It must be set once, directly by
   a person with access to it, in the deployed `.env` file as
   `SLACK_BOT_TOKEN` — it is not present anywhere in this repository.

## Bugs found and intentionally NOT fixed (business-rule ambiguity — flagged, not silently changed)

- **`in_inputCount="1"` is a hardcoded literal in `Process.xaml`'s invoke
  args to `Input_Effect.xaml`, not the actual number of tasks downloaded**
  (`taskDT.Rows.Count`). Every effectiveness-log row therefore always
  records "1" regardless of how many tickets were actually found that day.
  This looks like a plausible defect, but changing it would alter a
  business-facing effectiveness report's historical numbers without
  explicit approval — preserved exactly as
  `constants.EFFECT_LOG_INPUT_COUNT = "1"`, passed through unchanged in
  `process.run_process()`. Flagged here rather than silently "fixed".
- **Task-list Slack message join inconsistency**: the header is joined to
  the URL list with `vblf` (`"\n"`), but the URLs themselves are joined with
  `vbCrLf` (`"\r\n"`) — a real, if minor, inconsistency in the source XAML.
  Preserved exactly in `process._build_task_list_message()` rather than
  normalized to one line-ending style, since it's cosmetic and not worth
  risking any downstream Slack-message-parsing assumption that might exist.

## Processing / success counts

No Orchestrator Asset-backed processed/success counter exists anywhere in
the source — `Data\Config.xlsx`'s `Assets` sheet is confirmed completely
empty (header row only, dumped directly from the workbook). **No counter was
added during migration** (nothing in the source to connect to, and none was
requested).

## Logging

UTF-8, one file per calendar day at
`logs/MG_커뮤니케이션팀_Slack_alert_YYYY-MM-DD.log`, default 30-day retention
(rejects configuration outside 1–30 days), cleanup deletes only files
matching the exact `MG_커뮤니케이션팀_Slack_alert_YYYY-MM-DD.log` pattern and
past the cutoff. See [`logging_setup.py`](../src/mg_comm_slack_alert/logging_setup.py)
and `tests/test_logging_setup.py`.

## BAT launcher

[`run_migration.bat`](../run_migration.bat) sets the console codepage to
UTF-8, prints the automation name/description, sets `PYTHONPATH` to the
`src/` layout, runs `python -m mg_comm_slack_alert.main`, and propagates its
exit code.

## Retry / item isolation

There is no per-item loop in this process (a single "transaction" is one
full run of `run_process()` — login, one task download, up to two Slack
sends, one effectiveness-log write, one more Slack send), so
"item isolation" in the checklist's sense does not apply here the way it
does for a batch-processing migration. What *is* isolated:

- The task-list Slack send and the effectiveness-log write are each
  independent steps; a task-list Slack failure (swallowed) does not prevent
  the effectiveness-log write from being attempted.
- Per-message swallow-vs-propagate semantics are preserved exactly per call
  site (4 of 5 Slack sends swallow; the effect-log failure diagnostic does
  not) — see behavior_map.md §8 and `tests/test_process.py`.
- The one outer retry loop (`main.py`, up to 5 attempts) matches
  `Main.xaml`'s Init/Process/System-Exception loop, including its asymmetry
  (deviation #8 above) — verified in `tests/test_main.py`.
- Duplicate side effects on retry: since the whole `run_process()` reruns
  from scratch on every retry (matching the source exactly — this is not a
  simplification, `Process.xaml`'s Slack sends, VMS login, task download,
  and effectiveness-log write genuinely all repeat on every attempt in the
  source too), a transient failure followed by success **will** send
  duplicate start/task-list/complete Slack messages and potentially a
  duplicate effectiveness-log row across retries. This is preserved exactly
  as the source behaves (there is no idempotency mechanism in the source
  either) — not something this migration introduced or is expected to fix.

## Validation performed (see completion report for exact commands/output)

- `python -m py_compile` on every module under `src/`.
- `python -m compileall -q src tests`.
- `pip check` inside a fresh venv with `requirements-dev.txt` installed.
- `pytest` — covering: the asymmetric retry loop (init-failure-no-retry vs.
  process-failure-retries-and-alerts), retry exhaustion, eventual success
  after transient failures, crash-alert Slack text/channel, crash-alert
  Slack-failure resilience, per-Slack-call-site swallow-vs-propagate
  semantics (including the one non-swallowing effect-log diagnostic send),
  the empty/all-blank-id task-list message deviation, week-of-year
  boundary cases, `.NET` `AddMonths` day-clamping, log file
  creation/UTF-8 content, and log retention cleanup
  (matching-pattern-and-age-only deletion, rejecting out-of-range
  retention).
- Smoke-tested `python -m mg_comm_slack_alert.main` with no `.env` present:
  fails fast with a clear "Missing required .env values" error, logged
  correctly to `logs/`, exit code 1.

## Live checks intentionally NOT performed

No `.env` has been populated with real values (VMS credentials, Google
service-account key path, Slack bot token are all placeholders in
`.env.example`), so none of the following were exercised against real
systems, per the validation-gate rule against live mutations during
migration:

- Real VMS login / any `ceo-portal-api.yogiyo.co.kr` call.
- Real Google Drive/Sheets calls (the `SupportsTeamDrives`→`supportsAllDrives`
  fix in deviation #7 is applied proactively but not independently
  re-verified against this specific spreadsheet).
- Real Slack message sends (any of the 5 message types).
- Real screenshot capture on the actual robot machine (the Pillow
  `ImageGrab.grab()` call itself was not exercised in an unattended/headless
  session — only its swallow-on-failure wrapper is unit-tested).
- Log retention cleanup was only exercised with synthetic fixture files, not
  a real multi-week log history.

## Post-migration: real end-to-end test (2026-08-27)

With a real `.env` populated (VMS credentials, the real local Google
service-account key path, real Slack bot token), a full live run was
executed: real VMS login, real task download (1 real task found), a real
Google Sheets effectiveness-log append, and — across two further runs — the
시작/결과/완료 Slack messages sent for real to a test channel
(`C053PPNU8PJ`) rather than the production channels, via two ad-hoc,
env-var-gated overrides added for this purpose
(`SLACK_DRY_RUN`/`TEST_SLACK_CHANNEL_OVERRIDE`/`TEST_SLACK_LIVE` — see
`slack_client.py`/`process.py`; unset in normal production use, where every
message goes to its real channel from `constants.py`). All runs succeeded on
the first attempt (no retries), 36/36 tests passed throughout.

## Deliberate deviations (post-migration, user-requested)

10. **Project display name**: `constants.PROCESS_NAME` changed from the
    source's exact value `"MG_커뮤니케이션팀_Slack_alert"` (see §5 above and
    `docs/behavior_map.md` §5) to `"MG_CommunicationTeam_Slack_alert"`, to
    match this project's GitHub repository name
    (`pillgyunpark-gif/MG_CommunicationTeam_Slack_alert_py`). This is a
    **real, visible behavior change**: the 시작/완료 Slack message text and
    the daily log filename prefix both changed accordingly (now
    `logs/MG_CommunicationTeam_Slack_alert_YYYY-MM-DD.log`). Any log files
    already on disk under the old Korean-named pattern are not renamed and
    are no longer matched by the retention-cleanup pattern (which matches
    the current `PROCESS_NAME` exactly) — harmless for a project this new,
    but worth knowing if old log files are ever found still sitting in
    `logs/`.

11. **Task-list ("결과") Slack channel**: `constants.SLACK_CHANNEL_TASK_LIST`
    changed from the source's `C05N29963GC` to `C05T5M72FU4` (2026-08-27,
    user request), consolidating it with the 시작/완료 channel
    (`SLACK_CHANNEL_RUN_STATUS`). Requested ahead of testing the renamed
    project on the ATV-033 deployment machine. The two constants are kept
    separate in code (not merged into one), since they remain conceptually
    distinct message types.
12. **Task-list ("결과") Slack channel, reverted**: later the same day, the
    user requested this reverted back to the source's original
    `C05N29963GC` (undoing deviation #11 above). `constants.SLACK_CHANNEL_TASK_LIST`
    is back to matching the source exactly; only `SLACK_CHANNEL_RUN_STATUS`
    (시작/완료) and the project-name rename (deviation #10) remain as active
    deviations from the source's Slack configuration.

13. **VMS login: id/password → API Key** (2026-11-27, user request).
    `VmsClient.login()` no longer POSTs `username`/`password`/`service_name`
    to `ceo-portal-api.yogiyo.co.kr/auth/login/token/`; it now issues the
    token with `POST https://permyo.yogiyo.in/api/admin/api-keys/authenticate/VMS`
    + header `X-API-Key` (`.env` `VMS_API_KEY`), the same mechanism the
    sibling VMS automations already use. `VMS_USERNAME`/`VMS_PASSWORD` are no
    longer read (supersedes the credential-source part of deviation #1 and
    the "Inline GetRobotCredential" row above). The returned `access_token`
    is used unchanged as the Bearer token for `/tickets/download/` on
    `ceo-portal-api.yogiyo.co.kr` (verified live, read-only: token issued,
    task download returned rows). Login timeout 6s → 10s (same bound as the
    siblings; the permyo endpoint is a different host). Failure behavior is
    unchanged: no retry here, any error propagates to the outer retry loop.
    Tests: 40 pass (login request shape, no form body, key never in error
    text, `Settings` requires `VMS_API_KEY`).
