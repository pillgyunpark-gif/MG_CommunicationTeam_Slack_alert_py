"""Logging policy: one UTF-8 file per process per calendar day under logs/,
outcome-level messages only, bounded retention cleanup.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

_FILENAME_RE_TEMPLATE = r"^{process}_(\d{{4}}-\d{{2}}-\d{{2}})\.log$"


def _log_path(process_name: str, log_dir: Path, *, today: datetime) -> Path:
    return log_dir / f"{process_name}_{today:%Y-%m-%d}.log"


def setup_logging(process_name: str, log_dir: Path, *, today: datetime | None = None) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    today = today or datetime.now()

    logger = logging.getLogger(process_name)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    handler = logging.FileHandler(_log_path(process_name, log_dir, today=today), encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def clean_old_logs(
    process_name: str,
    log_dir: Path,
    retention_days: int,
    *,
    today: datetime | None = None,
) -> list[Path]:
    """Delete only files matching '<process_name>_YYYY-MM-DD.log' older than
    the retention cutoff. Returns the list of deleted paths. Never touches
    files that don't match the exact pattern.
    """
    if not 1 <= retention_days <= 30:
        raise ValueError(f"retention_days must be between 1 and 30, got {retention_days}")

    today = today or datetime.now()
    cutoff = today.date() - timedelta(days=retention_days)
    pattern = re.compile(_FILENAME_RE_TEMPLATE.format(process=re.escape(process_name)))

    deleted = []
    if not log_dir.exists():
        return deleted

    for path in log_dir.iterdir():
        if not path.is_file():
            continue
        match = pattern.match(path.name)
        if not match:
            continue
        file_date = datetime.strptime(match.group(1), "%Y-%m-%d").date()
        if file_date < cutoff:
            path.unlink()
            deleted.append(path)
    return deleted
