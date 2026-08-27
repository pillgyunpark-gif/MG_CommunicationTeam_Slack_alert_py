from datetime import datetime

import pytest

from mg_comm_slack_alert.logging_setup import clean_old_logs, setup_logging

PROCESS = "MG_커뮤니케이션팀_Slack_alert"


def test_setup_logging_creates_one_utf8_file_named_by_process_and_date(tmp_path):
    logger = setup_logging(PROCESS, tmp_path, today=datetime(2026, 8, 27))
    logger.info("hello 안녕")

    expected = tmp_path / f"{PROCESS}_2026-08-27.log"
    assert expected.exists()
    content = expected.read_text(encoding="utf-8")
    assert "hello 안녕" in content


def test_clean_old_logs_deletes_only_matching_files_older_than_cutoff(tmp_path):
    today = datetime(2026, 8, 27)
    old_match = tmp_path / f"{PROCESS}_2026-07-01.log"  # 57 days old - beyond default 30
    recent_match = tmp_path / f"{PROCESS}_2026-08-20.log"  # 7 days old - within retention
    unrelated_old = tmp_path / "some_other_process_2026-01-01.log"
    non_log_file = tmp_path / f"{PROCESS}_2026-07-01.txt"

    for f in (old_match, recent_match, unrelated_old, non_log_file):
        f.write_text("x", encoding="utf-8")

    deleted = clean_old_logs(PROCESS, tmp_path, 30, today=today)

    assert deleted == [old_match]
    assert not old_match.exists()
    assert recent_match.exists()
    assert unrelated_old.exists()
    assert non_log_file.exists()


def test_clean_old_logs_rejects_retention_outside_1_to_30():
    with pytest.raises(ValueError):
        clean_old_logs(PROCESS, "unused", 0)
    with pytest.raises(ValueError):
        clean_old_logs(PROCESS, "unused", 31)


def test_clean_old_logs_on_missing_directory_returns_empty(tmp_path):
    missing = tmp_path / "does-not-exist"
    assert clean_old_logs(PROCESS, missing, 30) == []
