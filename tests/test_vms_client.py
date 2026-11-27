from datetime import date
from unittest.mock import MagicMock

import pytest

from mg_comm_slack_alert.vms_client import VmsApiError, VmsClient, add_months


def _client_with_session(session):
    return VmsClient(session=session)


def test_login_returns_access_token(fake_response):
    session = MagicMock()
    session.post.return_value = fake_response(json_body={"access_token": "tok-123"})

    client = _client_with_session(session)
    token = client.login("KEY-123")

    assert token == "tok-123"
    args = session.post.call_args.args
    kwargs = session.post.call_args.kwargs
    assert args == ("https://permyo.yogiyo.in/api/admin/api-keys/authenticate/VMS",)
    assert kwargs["headers"] == {"X-API-Key": "KEY-123"}
    assert "data" not in kwargs  # no id/password form body any more
    assert kwargs["timeout"] == 10.0


def test_login_raises_when_access_token_missing(fake_response):
    session = MagicMock()
    session.post.return_value = fake_response(json_body={})

    client = _client_with_session(session)
    with pytest.raises(VmsApiError):
        client.login("KEY-123")


def test_login_propagates_http_error(fake_response):
    session = MagicMock()
    session.post.return_value = fake_response(status_code=500)

    client = _client_with_session(session)
    with pytest.raises(Exception):
        client.login("KEY-123")


def test_login_error_message_never_contains_the_api_key(fake_response):
    session = MagicMock()
    session.post.return_value = fake_response(json_body={})

    client = _client_with_session(session)
    with pytest.raises(VmsApiError) as exc:
        client.login("SECRET-KEY-VALUE")
    assert "SECRET-KEY-VALUE" not in str(exc.value)


def test_download_tasks_csv_uses_bounded_timeout_and_returns_raw_text(fake_response):
    session = MagicMock()
    session.get.return_value = fake_response(text_body="id,status\n1,ready\n")

    client = _client_with_session(session)
    text = client.download_tasks_csv("tok", "2026-07-01", "2026-08-01")

    assert text == "id,status\n1,ready\n"
    kwargs = session.get.call_args.kwargs
    assert kwargs["timeout"] == 60.0
    assert kwargs["headers"] == {"Authorization": "Bearer tok"}
    assert kwargs["params"]["created_datetime_after"] == "2026-07-01"
    assert kwargs["params"]["created_datetime_before"] == "2026-08-01"
    assert kwargs["params"]["status"] == "ready,in_progress,pending"


def test_download_tasks_csv_propagates_http_error(fake_response):
    session = MagicMock()
    session.get.return_value = fake_response(status_code=503)

    client = _client_with_session(session)
    with pytest.raises(Exception):
        client.download_tasks_csv("tok", "2026-07-01", "2026-08-01")


@pytest.mark.parametrize(
    "start,expected",
    [
        (date(2026, 8, 27), date(2026, 7, 27)),
        (date(2026, 3, 31), date(2026, 2, 28)),  # clamps to Feb's last day
        (date(2026, 1, 15), date(2025, 12, 15)),  # year rollover
        (date(2024, 3, 31), date(2024, 2, 29)),  # leap year clamp
    ],
)
def test_add_months_matches_dotnet_addmonths_clamping(start, expected):
    assert add_months(start, -1) == expected
