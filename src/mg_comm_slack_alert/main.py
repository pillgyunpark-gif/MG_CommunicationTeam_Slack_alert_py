"""Entry point — replicates Main.xaml's Initialization <-> Process
Transaction <-> System Exception loop.

Unlike the sibling MG_VMS_OD_배달지역등록_py project, this retry loop is
deliberately NOT a single uniform try/except around
`initialize()+run_process()`. Verified directly against
Framework\\SetTransactionStatus.xaml and Framework\\RetryCurrentTransaction.xaml
(docs/behavior_map.md §3): an Initialization failure transitions straight to
End Process with NO retry and NO Slack alert, while a Process-Transaction
failure sends a Slack crash alert, takes a best-effort screenshot, and
retries up to MAX_RETRY_NUMBER total attempts. For this process that
asymmetry is observable in production (VMS login/task-download failures are
realistic), not a hypothetical edge case, so it is preserved exactly.
"""
from __future__ import annotations

import sys
from pathlib import Path

from . import constants
from .config import Settings
from .logging_setup import clean_old_logs, setup_logging
from .process import build_context, initialize, run_process, test_slack_overrides
from .screenshot import take_screenshot_best_effort

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = PROJECT_ROOT / "logs"


def main() -> int:
    logger = setup_logging(constants.PROCESS_NAME, LOG_DIR)

    try:
        settings = Settings.load()
    except Exception as exc:  # noqa: BLE001
        logger.error("Configuration error: %s", exc)
        return 1

    clean_old_logs(constants.PROCESS_NAME, LOG_DIR, settings.log_retention_days)

    ctx = build_context(settings, logger)

    retry_number = 0
    while retry_number < constants.MAX_RETRY_NUMBER:
        try:
            initialize(ctx)
        except Exception as exc:  # noqa: BLE001
            # Main.xaml: Initialization's own catch sets SystemException and
            # transitions straight to End Process - no retry, no Slack alert.
            logger.error("Initialization failed (no retry): %s", exc)
            return 1

        try:
            run_process(ctx)
            logger.info("Transaction Successful.")
            return 0
        except Exception as exc:  # noqa: BLE001 - Process Transaction's own catch treats any escaping exception as a SystemException
            try:
                channel_override, force_live = test_slack_overrides()
                ctx.slack.send_message(
                    channel_override or constants.SLACK_CHANNEL_CRASH_ALERT,
                    f"`{ctx.project_name}`",
                    force_live=force_live,
                )
            except Exception as slack_exc:  # noqa: BLE001
                logger.warning("Crash-alert Slack send failed: %s", slack_exc)
            take_screenshot_best_effort(logger, PROJECT_ROOT)
            logger.error("System exception. Retry: %s. %s", retry_number, exc)
            retry_number += 1

    logger.error("System exception. Max number of retries reached.")
    return 1


if __name__ == "__main__":
    from . import critical_alert  # 크리티컬 실패(크래시/설정·초기화·재시도초과) -> Slack C0BKBGMH6PM

    sys.exit(critical_alert.run_guarded(main))
