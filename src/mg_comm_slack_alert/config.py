"""Runtime configuration loaded from .env. VMS credentials and the Slack bot
token are read directly from .env; the Google service-account secret lives
in a local key file whose path is named here (not Orchestrator — decoupled
from Orchestrator per user decision, see docs/migration_map.md).
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

_REQUIRED_VARS = (
    "VMS_USERNAME",
    "VMS_PASSWORD",
    "GOOGLE_SERVICE_ACCOUNT_KEY_PATH",
    "SLACK_BOT_TOKEN",
)


@dataclass(frozen=True)
class Settings:
    vms_username: str
    vms_password: str
    google_service_account_key_path: str
    slack_bot_token: str
    log_retention_days: int

    @staticmethod
    def load(env_file: str | None = None) -> "Settings":
        load_dotenv(dotenv_path=env_file, override=False)

        missing = [name for name in _REQUIRED_VARS if not os.environ.get(name)]
        if missing:
            raise RuntimeError(
                "Missing required .env values: " + ", ".join(missing)
            )

        retention_raw = os.environ.get("LOG_RETENTION_DAYS", "30")
        try:
            retention_days = int(retention_raw)
        except ValueError as exc:
            raise RuntimeError(
                f"LOG_RETENTION_DAYS must be an integer, got {retention_raw!r}"
            ) from exc
        if not 1 <= retention_days <= 30:
            raise RuntimeError(
                f"LOG_RETENTION_DAYS must be between 1 and 30, got {retention_days}"
            )

        return Settings(
            vms_username=os.environ["VMS_USERNAME"],
            vms_password=os.environ["VMS_PASSWORD"],
            google_service_account_key_path=os.environ[
                "GOOGLE_SERVICE_ACCOUNT_KEY_PATH"
            ],
            slack_bot_token=os.environ["SLACK_BOT_TOKEN"],
            log_retention_days=retention_days,
        )
