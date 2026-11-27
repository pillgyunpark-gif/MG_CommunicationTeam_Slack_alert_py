"""Literal values copied verbatim from the source UiPath workflows.

These are behavior-critical strings/numbers, not configuration — they stay as
code constants (not .env values) because the source hardcodes them the same
way. See docs/behavior_map.md for the workflow each constant came from.
"""

PROCESS_NAME = "MG_CommunicationTeam_Slack_alert"  # project.json "name" in the
# source was "MG_커뮤니케이션팀_Slack_alert" (see docs/behavior_map.md §5);
# renamed post-migration to match this project's GitHub repo
# (pillgyunpark-gif/MG_CommunicationTeam_Slack_alert_py) — a deliberate,
# user-requested deviation from the source value, since this string is
# embedded verbatim in the 시작/완료 Slack messages and the log filename
# prefix. See docs/migration_map.md, "Deliberate deviations".

VMS_API_BASE_URL = "https://ceo-portal-api.yogiyo.co.kr"
# Token issuance: API Key (replaces the source's id/password POST to
# /auth/login/token/, TimeoutMS="6000") — see docs/migration_map.md #13.
PERMYO_BASE_URL = "https://permyo.yogiyo.in"
PERMYO_AUTH_PATH = "/api/admin/api-keys/authenticate/VMS"
VMS_LOGIN_TIMEOUT_SECONDS = 10.0  # same bound the sibling API-Key projects use

# Source: TimeoutMS="60000000" (~16.7 hours) on the task-download HttpClient
# call — confirmed literally in Process.xaml, not a typo. Treated as a bug
# fix (see docs/migration_map.md): a bounded, sane timeout is used instead.
VMS_TASK_DOWNLOAD_TIMEOUT_SECONDS = 60.0

MAX_RETRY_NUMBER = 5  # Constants!MaxRetryNumber in Config.xlsx

TASK_ASSIGNED_ORGANIZATION_NAME = "Merchant Growth 본부>MG 사업운영실>MG커뮤니케이션팀"
TASK_STATUS_FILTER = "ready,in_progress,pending"
TASK_DETAIL_URL_TEMPLATE = "https://ceo-portal.yogiyo.co.kr/assign/ticket/detail/{id}"

# Slack channels (hardcoded in source XAML — not secrets, just fixed
# destinations). Four distinct destinations, kept as four separate
# constants — do not collapse them.
SLACK_CHANNEL_RUN_STATUS = "C05T5M72FU4"  # start/complete messages (Process.xaml)
# Task list ("결과") message. Briefly changed to C05T5M72FU4 (2026-08-27),
# then reverted back to the source's original C05N29963GC the same day —
# see docs/migration_map.md, deviations #11-12.
SLACK_CHANNEL_TASK_LIST = "C05N29963GC"
SLACK_CHANNEL_CRASH_ALERT = "C0BKBGMH6PM"  # Main.xaml's own crash alert
SLACK_CHANNEL_EFFECT_LOG_FAILURE = "C0AB93V15GC"  # Input_Effect.xaml's own failure report

# Effectiveness-log sheet (InputEffect.xaml, inlined — see docs/behavior_map.md §6.4)
EFFECT_LOG_HEADQUARTERS = "mg"
EFFECT_LOG_SHEET_NAME = "커뮤니케이션팀_Slack_alert"
EFFECT_LOG_INPUT_COUNT = "1"  # hardcoded literal in Process.xaml's invoke args,
# NOT the actual downloaded task count — preserved exactly, see behavior_map.md §6.4.
EFFECT_LOG_INPUT_NOTE = ""

RETRY_ATTEMPTS_GOOGLE = 5  # RetryScope NumberOfRetries="5" (all 3 call sites, uniform)
RETRY_INTERVAL_GOOGLE_SECONDS = 10.0  # RetryScope RetryInterval="00:00:10"

GOOGLE_AUTH_SCOPES = [
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/drive.metadata.readonly",
    "https://www.googleapis.com/auth/drive.appdata",
    "https://www.googleapis.com/auth/drive.metadata",
    "https://www.googleapis.com/auth/drive.photos.readonly",
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/spreadsheets",
]

# Framework\TakeScreenshot.xaml — Constants!ExScreenshotsFolderPath.
SCREENSHOT_FOLDER_NAME = "Exceptions_Screenshots"
