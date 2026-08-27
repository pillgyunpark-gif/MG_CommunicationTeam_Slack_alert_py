# Behavior Map — MG_커뮤니케이션팀_Slack_alert

Source: `MG_커뮤니케이션팀_Slack_alert.zip` (extracted UiPath REFramework project,
studio 20.4.3, project version 1.0.1), preserved untouched at
`C:\Users\B202111009\Documents\UiPath\MG_커뮤니케이션팀_Slack_alert.zip`.
This map is the sole basis for the Python rewrite. Every branch, literal, and
side effect below must be preserved unless explicitly marked as a deliberate
deviation (approved by the user before or during migration) in
[migration_map.md](migration_map.md).

Everything below was verified by directly reading the source XAML files
(`Main.xaml`, `Process.xaml`, `Framework\SetTransactionStatus.xaml`,
`Framework\RetryCurrentTransaction.xaml`, `Framework\InitAllApplications.xaml`,
`Framework\TakeScreenshot.xaml`, `Framework\CloseAllApplications.xaml`,
`Framework\KillAllProcesses.xaml`, `Framework\GetTransactionData.xaml`,
`init\Var_init.xaml`, `init\Project_Information.xaml`,
`InputEffect\Input_Effect.xaml`, `project.json`) and dumping `Data\Config.xlsx`
(Settings/Constants/Assets sheets) — not taken on faith from any prior summary.

## 1. Top-level run shape (Main.xaml REFramework, single-shot — no queue loop)

Main.xaml is a state machine: **Initialization → Process Transaction → End
Process**. `Framework\GetTransactionData.xaml` exists in the project but has
**zero `InvokeWorkflowFile` references anywhere** in Main.xaml or any other
workflow — confirmed by grepping every `WorkflowFileName=` in the project.
`Config("OrchestratorQueueName")` (`Settings!OrchestratorQueueName` =
`ProcessABCQueue`, confirmed in the Config.xlsx dump) and the
`in_OrchestratorQueueName` argument exist but are never used to read a queue.
The whole "transaction" is one execution of `Process.xaml`, invoked
unconditionally once per Initialization cycle from `Process Transaction`'s
`State.Entry` (`ui:InvokeWorkflowFile WorkflowFileName="Process.xaml"`).

`init\Project_Information.xaml` exists but has no `InvokeWorkflowFile`
reference anywhere (confirmed by grep) — dead code, not ported.

## 2. Config.xlsx (confirmed by direct workbook dump)

- **Settings**: `OrchestratorQueueName` = `ProcessABCQueue` (dead, unused
  template default), `logF_BusinessProcessName` = `Framework`.
- **Constants**: `MaxRetryNumber` = `5`, `ExScreenshotsFolderPath` =
  `Exceptions_Screenshots`, plus four `LogMessage_*` stock REFramework
  template strings (`LogMessage_GetTransactionData`,
  `LogMessage_GetTransactionDataError`, `LogMessage_Success`,
  `LogMessage_BusinessRuleException`, `LogMessage_ApplicationException`) —
  routine framework log text, not ported verbatim (the migration-checklist's
  Logging rule calls for outcome-level messages only, not framework
  boilerplate).
- **Assets**: header row only, **completely empty** — no Orchestrator
  Config-driven assets are used anywhere in this project.

## 3. Outer retry loop — verified against SetTransactionStatus.xaml and RetryCurrentTransaction.xaml (asymmetric, not a uniform catch-all)

This is the one place the user's original summary needed a correction: the
retry loop is **not symmetric** between Initialization failures and Process
failures.

**Initialization state** (`Main.xaml` `State_2`): its own `TryCatch`
(`Sequence_4`) sets `SystemException = Exception` on failure. The state's own
`State.Transitions` are:
- `Successful` (`SystemException is Nothing`) → `Process Transaction`.
- `Init Exception` (`SystemException IsNot Nothing`) → **directly to `End
  Process`**, `IsFinal=True`.

An Initialization failure **never invokes `SetTransactionStatus.xaml`**, never
increments `RetryNumber`, and never sends the `C0BKBGMH6PM` crash Slack alert
(that alert only lives inside Process Transaction's own catch — see below).
It simply ends the run immediately.

**Process Transaction state** (`Main.xaml` `State_3`): `State.Entry` wraps the
`Process.xaml` invocation in a `TryCatch`:
- `Try`: `InvokeWorkflowFile WorkflowFileName="Process.xaml"`.
- `Catch(Exception)`: `SystemException = Exception`, then sends a Slack
  message to channel **`C0BKBGMH6PM`** with text `` `{projectName}` ``
  (project name wrapped in backticks, no error detail, no channel/other text —
  confirmed literally: `["\`"+projectName+"\`"]`). This
  `SlackScopeActivity`/`SendMessage` has no further try/catch around it inside
  this Catch block, so if the Slack send itself fails, that new exception
  replaces the one being handled and propagates out of the state (this is a
  rare edge case, not specially handled by the port either — a failed crash
  alert simply means this attempt's failure isn't logged via Slack, but the
  Python port's own `try/except` in `main.py` still catches it and continues
  the retry loop, which is *more* robust than the source, not less).
- `Finally`: invokes `Framework\SetTransactionStatus.xaml` (wrapped in its own
  swallow-and-log `TryCatch`).

Inside `SetTransactionStatus.xaml`: with no queue (`TransactionItem` is
always `Nothing` here), `BusinessException` is always `Nothing` (this
process never throws a `BusinessRuleException` anywhere), so execution always
reaches the **System Exception** branch when `SystemException` is set:
1. `QueueRetry` = `False` (no `QueueItem`).
2. Skips the queue-specific `SetTransactionStatus` call.
3. `AddLogFields` (routine framework logging, not ported).
4. Invokes `Framework\RetryCurrentTransaction.xaml`.
5. `TryCatch` (swallowed, `Warn` on failure): invokes
   `Framework\TakeScreenshot.xaml` — **see §4, this is a real, reachable
   side effect, not a stub.**
6. `TryCatch` (swallowed): invokes `Framework\CloseAllApplications.xaml`,
   whose own catch invokes `Framework\KillAllProcesses.xaml` — **both
   confirmed genuine no-op stubs**, each containing only a single
   `LogMessage` activity and nothing else (verified by reading both files in
   full). Not ported.

Inside `RetryCurrentTransaction.xaml` (this is where `RetryNumber` actually
changes):
- `FlowDecision "Retry transaction?"` (`MaxRetryNumber > 0`) — always `True`
  here (`MaxRetryNumber=5`).
- `FlowDecision "Max retries reached?"` (`io_RetryNumber >= MaxRetryNumber`):
  - **False** (budget remains): logs a `Retry: N...` message, then (since
    `QueueRetry=False`) **increments `io_RetryNumber` by 1**.
  - **True** (budget exhausted): logs a `Max retries reached` error message.
    The one activity that would reset `RetryNumber` back to 0 here
    (`Assign "Reset retry counter"`) is wrapped in a `ui:CommentOut` — **it is
    disabled design-time and never executes.** `RetryNumber` is left at its
    current value (`>= 5`) and only `TransactionNumber` (irrelevant for a
    single-shot process) is incremented.

Back in `Main.xaml`, `Process Transaction`'s own `State.Transitions` are
checked in this order after `State.Entry` (including the `Finally` above)
completes:
1. `Retry Limit` (`RetryNumber >= Convert.ToInt32(Config("MaxRetryNumber"))`)
   → `End Process`.
2. `System Exception` (`SystemException IsNot Nothing`) → back to
   `Initialization`, logging another `Retry: RetryNumber...` message on the
   transition itself (a second, near-duplicate log of step 4 above — routine
   framework noise, not ported twice).
3. `Success` (`SystemException Is Nothing`) → `End Process`.

**Net effect, worked through precisely:** `RetryNumber` starts at 0. Each
failed Process-Transaction attempt increments it by 1 (until it saturates at
5, after which it no longer changes). The loop exits to `End Process` as soon
as `RetryNumber >= 5` is true *at the point the Retry Limit transition is
evaluated*, which happens **after** the increment from that same failed
attempt. Working through it: attempt 1 fails → `RetryNumber` 0→1 → 1<5 →
retry. Attempt 2 fails → 1→2 → retry. Attempt 3 fails → 2→3 → retry.
Attempt 4 fails → 3→4 → retry. Attempt 5 fails → 4→5 → 5>=5 → `End Process`.
**Exactly 5 total attempts at Process.xaml are made before giving up** — this
matches `MaxRetryNumber`'s literal value and name.

**Python port implication:** the retry loop must NOT uniformly wrap
`initialize()+run_process()` in one `try/except` (the pattern used in the
sibling `MG_VMS_OD_배달지역등록_py` project, whose source has a different,
effectively-unreachable outer-retry path — see that project's own
`behavior_map.md` §2 for why a uniform catch was equivalent *there*). For
*this* process the asymmetry is real and observable in production (VMS login
or task download failing is a completely realistic, non-hypothetical
failure mode): an `initialize()` failure must exit immediately with no retry
and no Slack alert; a `run_process()` failure must send the crash Slack alert,
take a best-effort screenshot, and retry up to 5 total attempts. See
`src/mg_comm_slack_alert/main.py`.

## 4. TakeScreenshot.xaml — verified NOT a stub, genuinely reachable

Read in full: `Framework\TakeScreenshot.xaml` is a real screen-capture
activity (`ui:TakeScreenshot` capturing the whole screen, `ui:SaveImage` to
`Path.Combine(in_Folder, "ExceptionScreenshot_"+Now.ToString("yyMMdd.hhmmss")+".png")`,
creating the folder if missing, then a `LogMessage`). `in_Folder` =
`Config("ExScreenshotsFolderPath")` = the literal relative path
`Exceptions_Screenshots`. Unlike `CloseAllApplications.xaml` /
`KillAllProcesses.xaml` (genuine no-op stubs, confirmed above), this activity
**does fire for real** on every failed Process-Transaction attempt, as shown
in §3. Since the process is 100% API-driven (VMS/Slack/Google, no UI
automation touches the screen), a captured screenshot is of limited
diagnostic value in practice, but it is still a real, observable file-output
side effect in the deployed automation and is ported as a best-effort,
failure-swallowed step (matching the source's own swallow-and-`Warn` wrapper)
— see `src/mg_comm_slack_alert/screenshot.py` and the deviation note in
`migration_map.md` about using a Windows-only screen-grab instead of UiPath's
UI-automation-based capture.

## 5. Initialization — confirmed effectively empty after the two approved deviations

`Framework\InitAllApplications.xaml` (invoked unconditionally every time the
`Initialization` state is entered — i.e., on every retry, not just first
run) does exactly two things:
1. **Service-account download** (`ucas:DownloadStorageFile`,
   `StorageBucketName="Service_Account"`,
   `Path="oauth-327306-cc4938ff2505.json"`, `Destination="data\serviceAccount.json"`),
   then reads it back to extract `client_email` into
   `Config("Service_Account_Email")`, and stores the local path into
   `Config("oauth_Path")`. **Removed per user decision #2** (see
   `migration_map.md`) — the Python port reads
   `GOOGLE_SERVICE_ACCOUNT_KEY_PATH` from `.env` instead, a persistent local
   file, never downloaded or deleted.
2. Invokes `init\Var_init.xaml`, which reads `project.json`'s `"name"` field
   (`"MG_커뮤니케이션팀_Slack_alert"`) purely to embed it in Slack messages.
   **Replaced by a compiled-in constant** (`constants.PROCESS_NAME`) — not a
   behavior change, the value is identical and was never going to change at
   runtime.

`Framework\InitAllSettings.xaml` (first-run only: reads `Data\Config.xlsx`
into the `Config` dictionary) has no effect on the Python port beyond
`constants.py`, since every value read from it (`MaxRetryNumber=5`,
`ExScreenshotsFolderPath`, the `LogMessage_*` strings) is either a static
literal (hardcoded as a constant) or routine framework logging text (not
ported, per the Logging rule).

**Net result: with both approved deviations applied, `initialize()` in the
Python port has nothing left to do.** It is kept as an explicit (near
no-op) function purely to preserve the Init/Process state-machine shape and
its distinct retry semantics (§3) — not because it still performs a
meaningful action. This is called out explicitly rather than silently
collapsing `main()` into one function, since a future change to either
decision could reintroduce real Initialization-time work.

## 6. Process.xaml — the actual business logic, runs top-to-bottom every attempt

Verified by reading the whole file (both halves, lines 1–766).

1. **Start Slack message**, channel `C05T5M72FU4`: text
   `` *[{hostname}] {projectName} 시작* `` (`hostname` =
   `System.Environment.MachineName`; `platform.node()` in Python is the
   direct equivalent). Wrapped in a `TryCatch` whose `Catch` body is
   completely empty (no `LogMessage`, nothing) — failure is fully swallowed
   and not even logged. The Python port logs a `warning` on swallow (a strict
   improvement in operability, not a behavior change to any *external*
   outcome).
2. **VMS login** (`Sequence DisplayName="vms 로그인"`, **NOT wrapped in any
   try/catch** — confirmed, this `Sequence` sits directly in `Process.xaml`'s
   top-level `Sequence`, not inside a `TryCatch`):
   - `GetRobotCredential(AssetName="ATV-032")` → `vmsID`/`vmsPW`
     (`SecureString`). **Removed per user decision #1** — `.env`
     `VMS_USERNAME`/`VMS_PASSWORD` used directly instead.
   - `POST https://ceo-portal-api.yogiyo.co.kr/auth/login/token/`, form
     params `username`, `password` (`NetworkCredential(...).Password`
     plaintext-decodes the SecureString — the Python port never needs a
     SecureString equivalent since `.env` values are already plain strings),
     `service_name=VMS`; `TimeoutMS="6000"`.
   - `DeserializeJson` → `apiResultJson("access_token").ToString()` →
     `vmsToken`. **No error handling at all** on a missing/blank
     `access_token` — a `KeyNotFoundException`-equivalent or `NullReferenceException`
     would propagate as an uncaught exception exactly like any other failure
     here. The Python port raises explicitly with a clear message instead of
     letting a `KeyError`/`AttributeError` propagate — this is a
     defect-quality improvement (clearer error message) with **identical
     externally observable behavior** (still an uncaught exception →
     triggers the outer retry).
3. **Task download** (`Sequence DisplayName="vms task 다운로드"`, the
   `HttpClient` + `GenerateDataTable` part is **NOT wrapped** in try/catch;
   only the *subsequent Slack send* is):
   - `GET https://ceo-portal-api.yogiyo.co.kr/tickets/download/`, header
     `Authorization: Bearer {vmsToken}`, params: `created_datetime_after` =
     `datetime.now.addmonths(-1).ToString("yyyy-MM-dd")`,
     `created_datetime_before` = `datetime.now.ToString("yyyy-MM-dd")`,
     `assigned_organization_name` = `Merchant Growth 본부>MG 사업운영실>MG커뮤니케이션팀`,
     `status` = `ready,in_progress,pending`. **`TimeoutMS="60000000"`**
     (60,000,000 ms ≈ 16.7 hours — confirmed literally in the XAML, not a
     typo in the user's summary). This is treated as a bug fix, not a
     silent behavior change: no one would deliberately choose a
     16.7-hour timeout, and a genuinely hung request would otherwise block
     the whole automation indefinitely. **Deviation**: the Python port uses
     a bounded 60-second timeout — see `migration_map.md`.
   - `GenerateDataTable(CSVParsing="True", UseColumnHeader="True")` on the
     raw response text → `taskDT`. Columns are whatever the API returns; the
     only column used downstream is `id`. Ported as generic CSV parsing
     (`csv.DictReader`), not a hardcoded schema.
   - **Task-list Slack message**, channel `C05N29963GC`, wrapped in a
     `TryCatch` with an empty `Catch` (swallowed, same as step 1). Text
     (confirmed literally):
     `"MG커뮤니케이션팀으로 이관된 Task가 있습니다" + vblf + String.Join(vbCrLf, taskDT.AsEnumerable().Where(Function(row) Not String.IsNullOrWhiteSpace(row("id").ToString)).Select(Function(row) "https://ceo-portal.yogiyo.co.kr/assign/ticket/detail/" & row("id").ToString.Trim()))`
     — i.e. header line, then `vblf` (`"\n"`), then every non-blank `id`'s
     URL joined with `vbCrLf` (`"\r\n"`, **not** `"\n"` — a real, if minor,
     inconsistency in the source, preserved exactly). **Confirmed: there is
     no `If taskDT.Rows.Count > 0` guard anywhere around this** — the message
     is built and sent unconditionally, even when `taskDT` has zero rows
     (in which case the `Where(...).Select(...)` LINQ chain yields an empty
     sequence and `String.Join` returns `""`, so the message is just the
     header line followed by one trailing newline). Ported with the same
     unconditional send and the exact `\n` + `\r\n`-joined structure.
4. **Effectiveness-log write** (`InputEffect\Input_Effect.xaml`, invoked
   **directly in `Process.xaml`'s top-level `Sequence`, NOT wrapped in any
   try/catch at this call site** — confirmed, the `InvokeWorkflowFile` sits
   between the task-list `TryCatch` and the completion-message `TryCatch`,
   with no `TryCatch` of its own). Arguments (all literal, confirmed):
   `in_serviceAccountPath = in_config("oauth_Path").ToString`,
   `in_sheetName = "커뮤니케이션팀_Slack_alert"`, `in_inputCount = "1"`
   (**a hardcoded literal `"1"`, not the actual downloaded task count** —
   preserved exactly, not "fixed" to reflect the real count, since this is a
   business-rule question, not a technical defect), `in_inputNote = ""`,
   `in_headquarters = "mg"`.

   Inside `Input_Effect.xaml` (read in full):
   1. Reads `in_serviceAccountPath` as text, deserializes JSON, extracts
      `client_email` → used only for `GSuiteApplicationScope`'s
      `ServiceAccountEmail` (an internal auth-flow detail; the Python port's
      Google client library handles this itself from the key file).
   2. `googleDocsSheetName = "[" + UCase(in_headquarters.Trim) + "] 자동화 업무 효과성 분석"`
      → `"[MG] 자동화 업무 효과성 분석"` (this assignment is a pure string
      concatenation with **no external call**, so it can never actually be
      blank given `in_headquarters="mg"` is a compile-time literal).
   3. `weekOfYear = CultureInfo.CurrentCulture.Calendar.GetWeekOfYear(DateTime.Now, CultureInfo.CurrentCulture.DateTimeFormat.CalendarWeekRule, CultureInfo.CurrentCulture.DateTimeFormat.FirstDayOfWeek)`
      — see §7.
   4. `GSuiteApplicationScope(AuthenticationType=ServiceAccountKey, KeyPath=in_serviceAccountPath)`,
      inside it, **three separate `RetryScope(NumberOfRetries=5, RetryInterval=00:00:10)`**
      (5 attempts, 10-second interval, uniformly — confirmed identical on all
      three, unlike the sibling `MG_VMS_OD` project's non-uniform cadence):
      1. `FindFiles(SearchExpression="name = '" + googleDocsSheetName + "'")` →
         `googleDocsID` (first result's file id). `SupportsTeamDrives="False"`
         (confirmed) — same Shared-Drive caveat the sibling project hit in
         production; flagged as an open risk in §9, not silently "fixed"
         here since it hasn't been confirmed broken for *this* spreadsheet.
      2. `ReadRange(Range="A:D", IncludeHeaders=True, SheetName=in_sheetName)` →
         `googleDocsSheetDT`. `IncludeHeaders=True` means `.Rows.Count`
         excludes the header row (data rows only).
      3. `cellNum = (googleDocsSheetDT.Rows.Count + 2).ToString` (row 1 =
         header, row 2 = first data row, so `+2` is the first empty row).
      4. `AppendRow(CellReference="A" + cellNum, Row={weekOfYear.ToString, DateTime.Now.ToString("yyyy. M. d"), in_inputCount, in_inputNote})`
         — i.e. `[weekOfYear, "yyyy. M. d" formatted today, "1", ""]`.
   5. **On ANY exception anywhere in the whole try block above** (service
      account read, JSON parse, GSuite auth, any of the three retried Google
      calls), the `Catch` sends a Slack message to channel `C0AB93V15GC`:
      text `` *[{in_sheetName}]  입력 실패* `` (note: two spaces between `]`
      and `입력`, confirmed literally in the XAML source text) followed by one
      `vblf`-prefixed line for each of the 4 inputs that is blank:
      `in_serviceAccountPath` → `"Service Account 경로 공백"`,
      `googleDocsSheetName` (**not** `in_headquarters` directly — the
      constructed doc-name string is what's actually checked) →
      `"작업 본부명 공백"`, `in_sheetName` → `"Google Sheets 시트명 공백"`,
      `in_inputCount` → `"작업 건수 공백"`. In practice this branch never
      fires with any blank lines (all 4 are always non-blank literals from
      `Process.xaml`'s invoke args) — preserved anyway, cheap and matches
      source intent exactly. **This `SendMessage` has
      `ThrowExceptionOnError="True"` and is not wrapped in any further
      try/catch** — if the diagnostic Slack send itself fails (e.g. Slack API
      outage), that new exception propagates out of `Input_Effect.xaml`'s
      `Catch`, out of the `InvokeWorkflowFile` in `Process.xaml` (uncaught at
      that call site too), becoming an uncaught `SystemException` that
      triggers the outer Main.xaml retry (§3). **This is the one Slack send
      in the whole project that does NOT swallow failures.**
5. **Completion Slack message**, channel `C05T5M72FU4`: text
   `` *[{hostname}] {projectName} 완료* ``. Wrapped in a `TryCatch` with an
   empty `Catch` (swallowed, same pattern as step 1).
6. **Delete service-account file** (`TryCatch` around
   `ui:DeleteFileX Path="[in_Config("oauth_Path").toString]"`, swallowed —
   empty `Catch`, `DisplayName="roi 업데이트"` despite the misleading name,
   confirmed by reading the activity directly: it is a plain `DeleteFileX`,
   nothing ROI-related). **Dropped entirely per user decision #2** — see
   `migration_map.md` for why (the file is now a persistent, reused local
   path, not a fresh per-run download; deleting it would break the next run).

## 7. Week-of-year calculation

Confirmed identical expression to the one already documented and solved in
the sibling `MG_VMS_OD_배달지역등록_py` project:
`CultureInfo.CurrentCulture.Calendar.GetWeekOfYear(DateTime.Now, CultureInfo.CurrentCulture.DateTimeFormat.CalendarWeekRule, CultureInfo.CurrentCulture.DateTimeFormat.FirstDayOfWeek)`.
Both `CalendarWeekRule` and `FirstDayOfWeek` come from the OS locale on the
robot machine, not a hardcoded value in the workflow. This is **not**
guaranteed to equal Python's `datetime.isocalendar()[1]` (ISO-8601 uses a
fixed Monday-start / first-4-day-week rule; the `ko-KR` culture's default is
`CalendarWeekRule.FirstDay` with `Sunday` as the first day of the week, which
does not match ISO). The Python port implements `.NET`'s
`CalendarWeekRule.FirstDay` rule explicitly (assuming the `ko-KR` /
Sunday-first default, the same assumption the sibling project documented and
carried forward) rather than assuming `isocalendar()` is equivalent — see
`src/mg_comm_slack_alert/week_number.py` and the open-item note in §9.

## 8. Slack messages — exact literals and swallow/propagate semantics

| # | When | Channel | Text | Failure behavior |
|---|---|---|---|---|
| 1 | Run start | `C05T5M72FU4` | `*[{hostname}] {projectName} 시작*` | Swallowed (empty `Catch`) |
| 2 | Task list (unconditional, even if empty) | `C05N29963GC` | `MG커뮤니케이션팀으로 이관된 Task가 있습니다\n` + `\r\n`-joined ticket URLs | Swallowed (empty `Catch`) |
| 3 | Run complete | `C05T5M72FU4` | `*[{hostname}] {projectName} 완료*` | Swallowed (empty `Catch`) |
| 4 | Main.xaml crash alert (outer `SystemException`, once per failed attempt) | `C0BKBGMH6PM` | `` `{projectName}` `` (backticks, no error detail) | Not further wrapped — a failure here just means no crash alert reached Slack for that attempt; the outer retry loop is unaffected |
| 5 | Effectiveness-log failure diagnostic | `C0AB93V15GC` | `` *[{sheetName}]  입력 실패* `` + one line per blank input | **NOT swallowed** — `ThrowExceptionOnError=True`, propagates out of `Input_Effect.xaml` and `Process.xaml`, becomes an uncaught `SystemException` |

All five are sent via the Slack Web API `chat.postMessage` using a single
bot token (`xoxb-...`, found hardcoded in plaintext in `Process.xaml` ×3,
`Main.xaml` ×1, `Input_Effect.xaml` ×1 — always the identical value). **This
value was never written into any file in this Python port, this doc, or any
test.** It must be set once, directly by a person with access to it, in the
deployed `.env` as `SLACK_BOT_TOKEN`.

## 9. Open items / assumptions carried into implementation

- Windows locale for week-of-year calculation assumed `ko-KR` default
  (`CalendarWeekRule.FirstDay`, `Sunday` first-day-of-week) — confirm against
  the actual robot machine before relying on the effectiveness-log week
  number in a locale-sensitive report. Same assumption and same caveat as
  the sibling `MG_VMS_OD_배달지역등록_py` project.
- `FindFiles(SupportsTeamDrives="False")` on the effectiveness-analysis
  spreadsheet: the sibling `MG_VMS_OD_배달지역등록_py` migration discovered in
  real-environment testing that its equivalent spreadsheet had moved into a
  Shared Drive, breaking name search under this same flag. This has **not**
  been confirmed to be a problem for *this* process's target spreadsheet
  (`[MG] 자동화 업무 효과성 분석`) — the Python port includes
  `supportsAllDrives=True, includeItemsFromAllDrives=True` defensively (same
  fix already validated in production for the sibling project, applied here
  proactively rather than waiting for the same failure to recur), but this
  has not been independently re-verified against this specific spreadsheet.
- The task-list Slack message's `id` values are used verbatim from whatever
  the VMS `/tickets/download/` CSV returns; no validation beyond
  "non-blank after `.strip()`" is applied, matching source.
