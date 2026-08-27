"""Core business logic — ports Process.xaml (business logic) and
InputEffect\\Input_Effect.xaml (inlined, since it is only ever invoked from
Process.xaml and never independently). Main.xaml's Initialization state is
also ported here (see `initialize`, effectively empty after the two approved
migration decisions — see docs/behavior_map.md §5).

See docs/behavior_map.md for the exact source of every literal/branch below.
"""
from __future__ import annotations

import csv
import io
import logging
import os
import platform
from dataclasses import dataclass
from datetime import date

from . import constants
from .config import Settings
from .google_sheets_client import GoogleSheetsClient
from .slack_client import SlackClient
from .vms_client import VmsClient, add_months
from .week_number import get_week_of_year


@dataclass
class ProcessContext:
    settings: Settings
    logger: logging.Logger
    vms: VmsClient
    slack: SlackClient
    vms_token: str | None = None
    project_name: str = constants.PROCESS_NAME


def build_context(settings: Settings, logger: logging.Logger) -> ProcessContext:
    # SLACK_DRY_RUN is a transient, ad-hoc operator toggle (not part of
    # Settings/.env) for exercising a real run against VMS/Google Sheets
    # without posting to Slack - logs what would have been sent instead.
    dry_run = os.environ.get("SLACK_DRY_RUN", "").strip().lower() in ("1", "true", "yes")
    if dry_run:
        logger.warning("SLACK_DRY_RUN active - no real Slack messages will be sent")
    return ProcessContext(
        settings=settings,
        logger=logger,
        vms=VmsClient(),
        slack=SlackClient(settings.slack_bot_token, dry_run=dry_run, logger=logger),
    )


def test_slack_overrides() -> tuple[str | None, bool]:
    """Ad-hoc, test-only overrides (not part of Settings/.env, not used in
    normal production runs): when TEST_SLACK_CHANNEL_OVERRIDE is set, EVERY
    Slack send in this run (start/complete, task-list, the effect-log
    failure diagnostic, and main.py's crash alert) targets that channel
    instead of its real one, and TEST_SLACK_LIVE=1 forces it to actually
    send even under SLACK_DRY_RUN. Unset both to fall back to normal
    production behavior (real channels, governed by SLACK_DRY_RUN)."""
    channel_override = os.environ.get("TEST_SLACK_CHANNEL_OVERRIDE") or None
    force_live = os.environ.get("TEST_SLACK_LIVE", "").strip().lower() in ("1", "true", "yes")
    return channel_override, force_live


def _safe_slack(ctx: ProcessContext, channel: str, text: str, label: str) -> None:
    """4 of the source's 5 Slack sends are wrapped in a try/catch with a
    completely empty Catch body — failure is fully swallowed (the source
    doesn't even log it; this port logs a warning, a strict operability
    improvement with no external behavior change). The 5th (the
    effectiveness-log failure diagnostic) does NOT swallow — see
    `send_effect_log`, which calls ctx.slack.send_message directly instead
    of through this helper."""
    channel_override, force_live = test_slack_overrides()
    try:
        ctx.slack.send_message(channel_override or channel, text, force_live=force_live)
    except Exception as exc:  # noqa: BLE001 - matches source's empty Catch(Exception)
        ctx.logger.warning("Slack send failed (%s): %s", label, exc)


def initialize(ctx: ProcessContext) -> None:
    """Main.xaml's Initialization state. Confirmed effectively empty for
    this process after both approved migration decisions: the source's only
    two Initialization-time actions were (1) downloading the Google
    service-account key from an Orchestrator Storage Bucket on every retry
    (removed — a persistent local path is read from .env instead) and (2)
    reading project.json's "name" field (removed — compiled in as
    constants.PROCESS_NAME, since it never changes). Kept as an explicit
    function, not folded away, to preserve the Init/Process state-machine
    shape and its distinct retry semantics — see docs/behavior_map.md §3 and
    §5, and main.py's retry loop, which does NOT retry or Slack-alert on a
    failure here, matching Main.xaml's "Init Exception" transition going
    straight to End Process with no retry."""
    ctx.logger.info("Initializing")


def login_vms(ctx: ProcessContext) -> None:
    ctx.vms_token = ctx.vms.login(ctx.settings.vms_username, ctx.settings.vms_password)


def download_tasks(ctx: ProcessContext) -> list[dict]:
    """GET /tickets/download/ -> CSV text -> generic rows (whatever columns
    the API returns; only "id" is used downstream). Not wrapped in a
    try/catch in the source, matching `VmsClient.download_tasks_csv`."""
    today = date.today()
    created_after = add_months(today, -1).strftime("%Y-%m-%d")
    created_before = today.strftime("%Y-%m-%d")
    csv_text = ctx.vms.download_tasks_csv(ctx.vms_token, created_after, created_before)
    return list(csv.DictReader(io.StringIO(csv_text)))


def _build_task_list_message(tasks: list[dict]) -> str:
    """Source (confirmed literally):
    "MG커뮤니케이션팀으로 이관된 Task가 있습니다" + vblf +
    String.Join(vbCrLf, taskDT.Where(id not blank).Select(url)) — header
    joined with "\\n", then every non-blank id's URL joined with "\\r\\n"
    (not "\\n" — a real if minor inconsistency in the source, preserved
    exactly), sent unconditionally regardless of row count (no row-count
    guard exists in the source) — see docs/behavior_map.md §6.3.

    **Deliberate, user-approved deviation from the source** (see
    docs/migration_map.md, "Deliberate deviations"): when there are zero
    non-blank `id` rows, this port sends a distinct "no tasks today" message
    instead of the source's header-only text — a new feature the user asked
    for during migration, not a source defect.
    """
    urls = [
        constants.TASK_DETAIL_URL_TEMPLATE.format(id=str(row.get("id") or "").strip())
        for row in tasks
        if str(row.get("id") or "").strip()
    ]
    if not urls:
        return "금일 이관된 Task가 없습니다."
    return "MG커뮤니케이션팀으로 이관된 Task가 있습니다\n" + "\r\n".join(urls)


def send_effect_log(ctx: ProcessContext, input_count: str) -> None:
    """Inlines InputEffect\\Input_Effect.xaml with the literal arguments
    Process.xaml always passes: in_sheetName="커뮤니케이션팀_Slack_alert",
    in_inputCount="1" (a hardcoded literal, not the real task count — see
    docs/behavior_map.md §6.4), in_inputNote="", in_headquarters="mg".

    The whole Google Sheets flow (client construction included, mirroring
    GSuiteApplicationScope opening *inside* the source's try block, not
    before it) is wrapped in one try/except. On any failure, a diagnostic
    Slack message is sent — and unlike every other Slack send in this
    project, that one is NOT swallowed if it itself fails (source:
    ThrowExceptionOnError="True", not further wrapped) — it propagates out
    of this function, becoming an uncaught exception that triggers the outer
    Main.xaml retry (main.py)."""
    service_account_path = ctx.settings.google_service_account_key_path
    headquarters = constants.EFFECT_LOG_HEADQUARTERS
    sheet_name = constants.EFFECT_LOG_SHEET_NAME
    input_note = constants.EFFECT_LOG_INPUT_NOTE
    # Pure string concatenation in the source, no external call - computed
    # before the try block there too, and can never actually be blank given
    # headquarters="mg" is a compile-time literal.
    effect_doc_name = f"[{headquarters.upper()}] 자동화 업무 효과성 분석"

    try:
        sheets = GoogleSheetsClient(service_account_path)
        effect_sheet_id = sheets.find_file_id_by_name(effect_doc_name)
        existing_row_count = sheets.count_data_rows(effect_sheet_id, sheet_name, "A:D")
        next_row = existing_row_count + 2
        today = date.today()
        week_of_year = get_week_of_year(today)
        # .NET "yyyy. M. d" - non-zero-padded month/day, e.g. "2026. 7. 28"
        formatted_date = f"{today.year}. {today.month}. {today.day}"
        sheets.append_row(
            effect_sheet_id, sheet_name, f"A{next_row}",
            [week_of_year, formatted_date, input_count, input_note],
        )
    except Exception as exc:  # noqa: BLE001 - matches Input_Effect.xaml's catch-and-Slack
        ctx.logger.warning("Effectiveness-log write failed: %s", exc)
        blanks = []
        if not service_account_path:
            blanks.append("Service Account 경로 공백")
        if not effect_doc_name:
            blanks.append("작업 본부명 공백")
        if not sheet_name:
            blanks.append("Google Sheets 시트명 공백")
        if not str(input_count):
            blanks.append("작업 건수 공백")
        text = f"*[{sheet_name}]  입력 실패*" + "".join(f"\n{b}" for b in blanks)
        channel_override, force_live = test_slack_overrides()
        # NOT swallowed - see docstring above.
        ctx.slack.send_message(
            channel_override or constants.SLACK_CHANNEL_EFFECT_LOG_FAILURE,
            text,
            force_live=force_live,
        )


def run_process(ctx: ProcessContext) -> None:
    """Process.xaml's top-level sequence, run once per attempt."""
    hostname = platform.node()

    _safe_slack(
        ctx, constants.SLACK_CHANNEL_RUN_STATUS,
        f"*[{hostname}] {ctx.project_name} 시작*", "run-start",
    )

    login_vms(ctx)  # not wrapped in the source - propagates

    tasks = download_tasks(ctx)  # not wrapped in the source - propagates

    _safe_slack(
        ctx, constants.SLACK_CHANNEL_TASK_LIST,
        _build_task_list_message(tasks), "task-list",
    )

    # Not wrapped at this call site in the source - can propagate (only if
    # the internal diagnostic Slack send itself fails, see send_effect_log).
    send_effect_log(ctx, constants.EFFECT_LOG_INPUT_COUNT)

    _safe_slack(
        ctx, constants.SLACK_CHANNEL_RUN_STATUS,
        f"*[{hostname}] {ctx.project_name} 완료*", "run-end",
    )

    # Source step 6 ("roi 업데이트" TryCatch: DeleteFileX on Config("oauth_Path"))
    # is dropped entirely - the service-account file is now a persistent,
    # reused local path (.env), not a fresh per-run download; deleting it
    # would break the next run. See docs/migration_map.md.
