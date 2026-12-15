"""Critical-failure Slack alert shared by every automation under C:\\py (stdlib only).

Single source of truth: C:\\py\\_shared\\critical_alert\\critical_alert.py. Every project carries its own copy
(`apply_critical_alert.py` copies it and wires the entry point) so each project can still be deployed alone.

What it does
------------
`run_guarded(main)` wraps the entry point (`sys.exit(run_guarded(main))`). When the automation ends abnormally it posts
ONE message with the automation name to Slack channel C0BKBGMH6PM (#rpa_실패_알림):

  * an exception escaped `main()` (crash)                                   -> "예기치 않은 예외로 종료"
  * `main()` returned a non-zero exit code for a fatal reason: broken .env / configuration, initialisation failure
    (login, token, key file, server unreachable), authentication rejected, sheet format problem, retry limit reached
    -> "설정/초기화/인증/재시도 한도 초과 ..."

What it deliberately does NOT alert on: a single failed row / request / sheet recorded in the result sheet, dry-runs and
other non-production invocations (--dry-run, --preview, --test-rows, --env test ...), Ctrl+C, argparse usage errors.

`require_fatal_log=True` is for projects whose exit code 1 also means "some rows/sheets failed" (QC MOV, boss100,
site coupon, FR registration, bargainyo): there the alert fires only when a fatal-looking ERROR was logged
(see _FATAL_PATTERNS), so partial failures stay quiet. Elsewhere any non-zero exit code is fatal by definition of the
project's own entry point ("0 = run completed, 1 = run could not complete").

The alert is best effort: it never raises, never changes the exit code and never blocks for more than ~25 seconds.
Needs SLACK_BOT_TOKEN (environment or the project's .env) - the same rpa_bot token every project already uses
(scope chat:write.public, so the bot does not have to be a channel member).
"""
from __future__ import annotations

import json
import logging
import os
import platform
import re
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

CRITICAL_ALERT_CHANNEL = "C0BKBGMH6PM"  # #rpa_실패_알림
_POST_URL = "https://slack.com/api/chat.postMessage"
_TIMEOUT_SECONDS = 10.0
_MAX_POST_ATTEMPTS = 2

# Invocations that never touch production: no alert for them.
_NON_PRODUCTION_FLAGS = ("--dry-run", "--preview", "--check-vendors", "--test-rows", "--test-vendors", "--download-only")

# ERROR messages that mean "the run could not complete" (used for kind labels, and as the gate when require_fatal_log).
_FATAL_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"configuration (error|problem)|설정 ?오류", "설정(.env) 오류"),
    (r"initiali[sz]ation failed|초기화 ?실패", "초기화 실패(로그인/토큰/키 파일/서버 연결 등)"),
    (r"max number of retries|retry limit|run failed after|재시도.{0,6}(초과|한도|모두)", "재시도 한도 초과"),
    (r"authentication failed|auth(entication)? (failed|rejected)|token request rejected|인증 ?실패|로그인.{0,6}실패",
     "인증 실패"),
    (r"sheet format|header (mismatch|changed|missing)|시트 ?양식|헤더 ?(불일치|오류)", "시트 양식 오류"),
    (r"\(no retry\)|automation aborted|중단|unhandled", "처리 중단"),
)

# ERROR messages that look like an abort but only mean "nothing to do today" / bad business data entered by the
# business side (e.g. an empty request sheet). They stop the run on purpose and are NOT critical: no alert for them.
_BENIGN_PATTERNS: tuple[str, ...] = (
    r"business rule failure",
    r"적용대상캠페인id가 비어",
    r"nothing to (do|process)",
    r"처리할 (대상|건|데이터|행)(이|은)? ?없",
)

_SECRET_ENV_HINTS = ("TOKEN", "KEY", "PASSWORD", "PASSWD", "SECRET", "CREDENTIAL")
_SECRET_PATTERNS = (
    re.compile(r"xox[abprs]-[A-Za-z0-9-]+"),
    re.compile(r"\bauth_[A-Za-z0-9]{12,}"),
    re.compile(r"(?i)(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(x-api-key|api[_-]?key|password|passwd|secret|token)(['\"]?\s*[:=]\s*['\"]?)[^\s'\",;&]+"),
)

_records: deque[tuple[int, str]] = deque(maxlen=40)
_factory_installed = False


# --------------------------------------------------------------------------------------------------------------------
# helpers


def _project_root() -> Path:
    """Nearest parent of this file holding .env / requirements.txt (src/<pkg>/ and src/ layouts both work)."""
    for parent in Path(__file__).resolve().parents:
        if (parent / ".env").exists() or (parent / "requirements.txt").exists():
            return parent
    return Path(__file__).resolve().parents[1]


def default_name() -> str:
    """Automation name = project folder name without the migration suffix (e.g. 'MG_VMS_FR등록')."""
    name = _project_root().name
    return name[:-3] if name.endswith("_py") else name


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, raw = line.partition("=")
            value = raw.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[key.strip().removeprefix("export ").strip()] = value
    except OSError:
        pass
    return values


def _slack_token() -> str | None:
    return os.environ.get("SLACK_BOT_TOKEN") or _read_env_file(_project_root() / ".env").get("SLACK_BOT_TOKEN")


def _secret_values() -> list[str]:
    found = {v for k, v in os.environ.items() if any(h in k.upper() for h in _SECRET_ENV_HINTS) and len(v) >= 8}
    found |= {v for k, v in _read_env_file(_project_root() / ".env").items()
              if any(h in k.upper() for h in _SECRET_ENV_HINTS) and len(v) >= 8}
    return sorted(found, key=len, reverse=True)


def mask_secrets(text: str, secrets: Iterable[str] = ()) -> str:
    for secret in secrets:
        text = text.replace(secret, "***")
    for pattern in _SECRET_PATTERNS:
        if pattern.groups >= 2:
            text = pattern.sub(lambda m: f"{m.group(1)}{m.group(2)}***", text)
        elif pattern.groups == 1:
            text = pattern.sub(lambda m: f"{m.group(1)} ***", text)
        else:
            text = pattern.sub("***", text)
    return text


def _one_line(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _classify(message: str) -> str | None:
    lowered = message.lower()
    for pattern, label in _FATAL_PATTERNS:
        if re.search(pattern, lowered):
            return label
    return None


def _is_benign(message: str) -> bool:
    lowered = message.lower()
    return any(re.search(pattern, lowered) for pattern in _BENIGN_PATTERNS)


def _is_non_production(argv: list[str]) -> bool:
    if os.environ.get("CRITICAL_ALERT_DISABLE") == "1":
        return True
    if any(arg == flag or arg.startswith(flag + "=") for arg in argv for flag in _NON_PRODUCTION_FLAGS):
        return True
    for i, arg in enumerate(argv):  # "--env test" / "--env=test"
        if arg == "--env=test" or (arg == "--env" and i + 1 < len(argv) and argv[i + 1] == "test"):
            return True
    return False


def _install_record_capture() -> None:
    """Remember ERROR+ log records of every logger (works whatever propagate / handlers the project configured)."""
    global _factory_installed
    if _factory_installed:
        return
    previous = logging.getLogRecordFactory()

    def factory(*args, **kwargs):
        record = previous(*args, **kwargs)
        if record.levelno >= logging.ERROR:
            try:
                _records.append((record.levelno, record.getMessage()))
            except Exception:  # noqa: BLE001 - a bad %-format must never break the project's own logging
                pass
        return record

    logging.setLogRecordFactory(factory)
    _factory_installed = True


# --------------------------------------------------------------------------------------------------------------------
# Slack


def build_message(name: str, kind: str, reason: str, *, host: str | None = None, now: datetime | None = None) -> str:
    host = host or os.environ.get("COMPUTERNAME") or platform.node()
    now = now or datetime.now()
    return (
        f":rotating_light: *[크리티컬 실패] {name}*\n"
        f"• 구분: {kind}\n"
        f"• 사유: {reason or '(로그 확인 필요)'}\n"
        f"• 서버: {host}\n"
        f"• 일시: {now:%Y-%m-%d %H:%M:%S}\n"
        f"자동화가 정상 종료되지 못했습니다. 로그(logs 폴더)를 확인해 주세요."
    )


def _post(token: str, text: str, channel: str = CRITICAL_ALERT_CHANNEL) -> tuple[bool, str]:
    payload = json.dumps({"channel": channel, "text": text}).encode("utf-8")
    last_error = "unknown"
    for attempt in range(1, _MAX_POST_ATTEMPTS + 1):
        request = urllib.request.Request(
            _POST_URL, data=payload, method="POST",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
        )
        try:
            with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
                body = json.loads(response.read().decode("utf-8"))
            if body.get("ok"):
                return True, "ok"
            last_error = str(body.get("error"))
            if last_error != "ratelimited":
                return False, last_error
            time.sleep(2.0)
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code}"
            if exc.code == 429:
                time.sleep(float(exc.headers.get("Retry-After", "2") or 2))
                continue
            return False, last_error
        except Exception as exc:  # noqa: BLE001 - network down etc.
            last_error = type(exc).__name__
            time.sleep(1.0)
    return False, last_error


def send_critical_alert(name: str, kind: str, reason: str) -> bool:
    """Post the alert. Never raises; returns whether Slack accepted it."""
    try:
        token = _slack_token()
        if not token:
            print(f"[critical_alert] SLACK_BOT_TOKEN not found - alert for '{name}' not sent", file=sys.stderr)
            return False
        text = mask_secrets(build_message(name, kind, mask_secrets(reason, _secret_values())), _secret_values())
        ok, detail = _post(token, text)
        if not ok:
            print(f"[critical_alert] Slack post failed ({detail}) for '{name}'", file=sys.stderr)
        return ok
    except Exception as exc:  # noqa: BLE001
        print(f"[critical_alert] unexpected error: {type(exc).__name__}", file=sys.stderr)
        return False


# --------------------------------------------------------------------------------------------------------------------
# entry-point wrapper


def _exit_code(value) -> int:
    if value is None:
        return 0
    if isinstance(value, int):
        return value
    return 1


def _reason_from_records(limit_each: int = 220) -> tuple[str | None, str]:
    """(kind of the most recent fatal-looking ERROR or None, reason text from the last distinct ERROR lines)."""
    kind = None
    for _, message in reversed(_records):
        if _is_benign(message):
            continue  # "nothing to do today" style stops never make a run critical
        kind = _classify(message)
        if kind:
            break
    tail: list[str] = []
    for _, message in reversed(_records):
        line = _one_line(message, limit_each)
        if line and line not in tail:
            tail.append(line)
        if len(tail) == 2:
            break
    return kind, " / ".join(reversed(tail))


def run_guarded(main: Callable[[], object], *, name: str | None = None, require_fatal_log: bool = False,
                argv: list[str] | None = None) -> int:
    """Run `main()`; alert Slack if it crashes or exits fatally. Returns the exit code (re-raises crashes)."""
    name = name or default_name()
    argv = list(sys.argv[1:] if argv is None else argv)
    skip = _is_non_production(argv)
    if not skip:
        _install_record_capture()

    try:
        code = _exit_code(main())
    except SystemExit as exc:
        code = _exit_code(exc.code)
        if code not in (0, 2) or (code == 2 and _records):
            _maybe_alert_exit(name, code, skip, require_fatal_log)
        raise
    except KeyboardInterrupt:
        raise
    except BaseException as exc:  # noqa: BLE001 - crash: alert, then let the traceback / exit code behave as before
        if not skip:
            detail = "".join(traceback.format_exception_only(type(exc), exc)).strip()
            frames = traceback.extract_tb(exc.__traceback__)
            where = f" ({Path(frames[-1].filename).name}:{frames[-1].lineno})" if frames else ""
            send_critical_alert(name, "예기치 않은 예외로 종료", _one_line(detail, 300) + where)
        raise

    _maybe_alert_exit(name, code, skip, require_fatal_log)
    return code


def _maybe_alert_exit(name: str, code: int, skip: bool, require_fatal_log: bool) -> None:
    if skip or code == 0:
        return
    kind, reason = _reason_from_records()
    if kind is None and any(_is_benign(message) for _, message in _records):
        return  # stopped on purpose because there was nothing to do / the business side left the input empty
    if require_fatal_log and kind is None:
        return  # exit code 1 for partial failures (rows / sheets) - not critical
    send_critical_alert(name, kind or f"비정상 종료 (exit code {code})", reason)
