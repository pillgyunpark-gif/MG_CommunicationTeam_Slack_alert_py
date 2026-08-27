from unittest.mock import MagicMock

import pytest

from mg_comm_slack_alert import constants, main as main_module


@pytest.fixture(autouse=True)
def _patch_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "LOG_DIR", tmp_path)
    monkeypatch.setattr(main_module, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(main_module, "take_screenshot_best_effort", lambda logger, base_dir: None)


@pytest.fixture
def valid_settings(monkeypatch):
    settings = MagicMock(log_retention_days=30)
    monkeypatch.setattr(main_module.Settings, "load", staticmethod(lambda: settings))
    ctx = MagicMock()
    ctx.project_name = constants.PROCESS_NAME
    monkeypatch.setattr(main_module, "build_context", lambda s, l: ctx)
    return settings


def test_returns_zero_on_first_success(valid_settings, monkeypatch):
    monkeypatch.setattr(main_module, "initialize", lambda ctx: None)
    monkeypatch.setattr(main_module, "run_process", lambda ctx: None)

    assert main_module.main() == 0


def test_retries_up_to_max_then_gives_up(valid_settings, monkeypatch):
    calls = {"count": 0}

    def failing_run_process(ctx):
        calls["count"] += 1
        raise RuntimeError("system exception")

    monkeypatch.setattr(main_module, "initialize", lambda ctx: None)
    monkeypatch.setattr(main_module, "run_process", failing_run_process)

    assert main_module.main() == 1
    assert calls["count"] == constants.MAX_RETRY_NUMBER


def test_succeeds_after_transient_process_failures_within_retry_budget(valid_settings, monkeypatch):
    calls = {"count": 0}

    def flaky_run_process(ctx):
        calls["count"] += 1
        if calls["count"] < 3:
            raise RuntimeError("transient")

    monkeypatch.setattr(main_module, "initialize", lambda ctx: None)
    monkeypatch.setattr(main_module, "run_process", flaky_run_process)

    assert main_module.main() == 0
    assert calls["count"] == 3


def test_configuration_error_fails_fast_without_retry_loop(monkeypatch):
    def broken_load():
        raise RuntimeError("Missing required .env values: SLACK_BOT_TOKEN")

    monkeypatch.setattr(main_module.Settings, "load", staticmethod(broken_load))

    assert main_module.main() == 1


def test_initialization_failure_exits_immediately_with_no_retry_and_no_slack_alert(valid_settings, monkeypatch):
    """Verified against Main.xaml: an Initialization failure transitions
    straight to End Process - no RetryCurrentTransaction call, no
    C0BKBGMH6PM Slack alert. See docs/behavior_map.md §3."""
    init_calls = {"count": 0}

    def failing_initialize(ctx):
        init_calls["count"] += 1
        raise RuntimeError("init blew up")

    run_process_mock = MagicMock()
    monkeypatch.setattr(main_module, "initialize", failing_initialize)
    monkeypatch.setattr(main_module, "run_process", run_process_mock)

    result = main_module.main()

    assert result == 1
    assert init_calls["count"] == 1  # no retry
    run_process_mock.assert_not_called()


def test_process_failure_sends_crash_alert_with_backtick_wrapped_project_name(valid_settings, monkeypatch):
    ctx = MagicMock()
    ctx.project_name = constants.PROCESS_NAME
    monkeypatch.setattr(main_module, "build_context", lambda s, l: ctx)
    monkeypatch.setattr(main_module, "initialize", lambda c: None)
    monkeypatch.setattr(main_module, "run_process", MagicMock(side_effect=RuntimeError("boom")))

    main_module.main()

    assert ctx.slack.send_message.call_count == constants.MAX_RETRY_NUMBER
    for call_args in ctx.slack.send_message.call_args_list:
        channel, text = call_args.args
        assert channel == constants.SLACK_CHANNEL_CRASH_ALERT
        assert text == f"`{constants.PROCESS_NAME}`"


def test_crash_alert_slack_failure_does_not_break_the_retry_loop(valid_settings, monkeypatch):
    ctx = MagicMock()
    ctx.project_name = constants.PROCESS_NAME
    ctx.slack.send_message.side_effect = RuntimeError("slack down too")
    monkeypatch.setattr(main_module, "build_context", lambda s, l: ctx)
    monkeypatch.setattr(main_module, "initialize", lambda c: None)
    calls = {"count": 0}

    def failing_run_process(c):
        calls["count"] += 1
        raise RuntimeError("boom")

    monkeypatch.setattr(main_module, "run_process", failing_run_process)

    assert main_module.main() == 1
    assert calls["count"] == constants.MAX_RETRY_NUMBER
