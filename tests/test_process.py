import logging
from datetime import date
from unittest.mock import MagicMock, call

import pytest

from mg_comm_slack_alert import constants, process


def _ctx(**overrides):
    defaults = dict(
        settings=MagicMock(
            google_service_account_key_path="dummy.json",
            vms_username="user",
            vms_password="pass",
        ),
        logger=logging.getLogger("test"),
        vms=MagicMock(),
        slack=MagicMock(),
        vms_token="tok",
    )
    defaults.update(overrides)
    return process.ProcessContext(**defaults)


# --- _safe_slack --------------------------------------------------------

def test_safe_slack_swallows_failure_and_logs_warning(caplog):
    ctx = _ctx()
    ctx.slack.send_message.side_effect = RuntimeError("slack down")

    with caplog.at_level(logging.WARNING):
        process._safe_slack(ctx, "C123", "hello", "test-label")  # must not raise

    assert any("test-label" in r.message for r in caplog.records)


def test_safe_slack_calls_through_on_success():
    ctx = _ctx()
    process._safe_slack(ctx, "C123", "hello", "label")
    ctx.slack.send_message.assert_called_once_with("C123", "hello", force_live=False)


# --- _build_task_list_message -------------------------------------------

def test_task_list_message_is_no_tasks_notice_when_empty():
    """Deliberate, user-approved deviation from the source (which always
    sent the header-only text unconditionally, no guard) — see
    docs/migration_map.md."""
    assert process._build_task_list_message([]) == "금일 이관된 Task가 없습니다."


def test_task_list_message_is_no_tasks_notice_when_all_ids_blank():
    tasks = [{"id": ""}, {"id": "   "}, {"id": None}]
    assert process._build_task_list_message(tasks) == "금일 이관된 Task가 없습니다."


def test_task_list_message_filters_blank_ids_and_joins_with_crlf():
    tasks = [{"id": "111"}, {"id": "  "}, {"id": ""}, {"id": " 222 "}]
    text = process._build_task_list_message(tasks)

    header, rest = text.split("\n", 1)
    assert header == "MG커뮤니케이션팀으로 이관된 Task가 있습니다"
    assert rest == (
        "https://ceo-portal.yogiyo.co.kr/assign/ticket/detail/111\r\n"
        "https://ceo-portal.yogiyo.co.kr/assign/ticket/detail/222"
    )


# --- download_tasks -------------------------------------------------------

def test_download_tasks_parses_csv_into_dicts_and_uses_one_month_window(monkeypatch):
    ctx = _ctx()
    ctx.vms.download_tasks_csv.return_value = "id,status\n1,ready\n2,pending\n"
    monkeypatch.setattr(process, "date", _FixedDate)

    tasks = process.download_tasks(ctx)

    assert tasks == [{"id": "1", "status": "ready"}, {"id": "2", "status": "pending"}]
    args = ctx.vms.download_tasks_csv.call_args.args
    assert args[0] == "tok"
    assert args[1] == "2026-07-27"  # one month before the fixed "today"
    assert args[2] == "2026-08-27"


class _FixedDate(date):
    @classmethod
    def today(cls):
        return date(2026, 8, 27)


# --- send_effect_log -------------------------------------------------------

def test_send_effect_log_success_appends_expected_row(monkeypatch):
    ctx = _ctx()
    fake_sheets = MagicMock()
    fake_sheets.find_file_id_by_name.return_value = "sheet-id"
    fake_sheets.count_data_rows.return_value = 5
    monkeypatch.setattr(process, "GoogleSheetsClient", lambda path: fake_sheets)
    monkeypatch.setattr(process, "get_week_of_year", lambda d: 35)
    monkeypatch.setattr(process, "date", _FixedDate)

    process.send_effect_log(ctx, "1")

    fake_sheets.find_file_id_by_name.assert_called_once_with("[MG] 자동화 업무 효과성 분석")
    fake_sheets.append_row.assert_called_once_with(
        "sheet-id", constants.EFFECT_LOG_SHEET_NAME, "A7", [35, "2026. 8. 27", "1", ""]
    )
    ctx.slack.send_message.assert_not_called()


def test_send_effect_log_failure_sends_diagnostic_slack_and_does_not_raise(monkeypatch):
    ctx = _ctx()
    monkeypatch.setattr(
        process, "GoogleSheetsClient",
        MagicMock(side_effect=RuntimeError("bad key file")),
    )

    process.send_effect_log(ctx, "1")  # must not raise

    ctx.slack.send_message.assert_called_once()
    channel, text = ctx.slack.send_message.call_args.args
    assert channel == constants.SLACK_CHANNEL_EFFECT_LOG_FAILURE
    assert text.startswith(f"*[{constants.EFFECT_LOG_SHEET_NAME}]  입력 실패*")
    # All 4 inputs are always non-blank literals - no blank lines expected.
    assert "공백" not in text


def test_send_effect_log_propagates_when_diagnostic_slack_itself_fails(monkeypatch):
    """The one Slack send in this project that does NOT swallow failures -
    ThrowExceptionOnError=True in the source, see docs/behavior_map.md §6.4/§8."""
    ctx = _ctx()
    monkeypatch.setattr(
        process, "GoogleSheetsClient",
        MagicMock(side_effect=RuntimeError("bad key file")),
    )
    ctx.slack.send_message.side_effect = RuntimeError("slack outage")

    with pytest.raises(RuntimeError, match="slack outage"):
        process.send_effect_log(ctx, "1")


# --- run_process orchestration --------------------------------------------

def test_run_process_calls_steps_in_order_and_sends_start_and_complete_messages(monkeypatch):
    ctx = _ctx()
    calls = []
    monkeypatch.setattr(process, "login_vms", lambda c: calls.append("login"))
    monkeypatch.setattr(process, "download_tasks", lambda c: calls.append("download") or [])
    monkeypatch.setattr(process, "send_effect_log", lambda c, n: calls.append("effect-log"))
    monkeypatch.setattr(process, "platform", MagicMock(node=lambda: "TEST-HOST"))

    process.run_process(ctx)

    assert calls == ["login", "download", "effect-log"]
    sent = [c.args for c in ctx.slack.send_message.call_args_list]
    assert sent[0] == (constants.SLACK_CHANNEL_RUN_STATUS, f"*[TEST-HOST] {ctx.project_name} 시작*")
    assert sent[-1] == (constants.SLACK_CHANNEL_RUN_STATUS, f"*[TEST-HOST] {ctx.project_name} 완료*")


def test_run_process_login_failure_is_not_swallowed_and_skips_later_steps(monkeypatch):
    ctx = _ctx()
    monkeypatch.setattr(process, "login_vms", MagicMock(side_effect=RuntimeError("login failed")))
    download_mock = MagicMock()
    monkeypatch.setattr(process, "download_tasks", download_mock)

    with pytest.raises(RuntimeError, match="login failed"):
        process.run_process(ctx)

    download_mock.assert_not_called()
    # Start message (swallowed Slack) was still attempted before the failure.
    assert ctx.slack.send_message.call_args_list[0].args[0] == constants.SLACK_CHANNEL_RUN_STATUS
