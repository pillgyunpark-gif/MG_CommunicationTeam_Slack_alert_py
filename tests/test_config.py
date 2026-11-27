import pytest

from mg_comm_slack_alert import process
from mg_comm_slack_alert.config import Settings

_KEYS = (
    "VMS_API_KEY", "VMS_USERNAME", "VMS_PASSWORD",
    "GOOGLE_SERVICE_ACCOUNT_KEY_PATH", "SLACK_BOT_TOKEN", "LOG_RETENTION_DAYS",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in _KEYS:
        monkeypatch.delenv(k, raising=False)


def _write_env(tmp_path, **values):
    p = tmp_path / ".env"
    p.write_text("\n".join(f"{k}={v}" for k, v in values.items()), encoding="utf-8")
    return str(p)


def test_settings_load_reads_only_the_api_key_for_vms(tmp_path):
    env = _write_env(
        tmp_path, VMS_API_KEY="auth_x", GOOGLE_SERVICE_ACCOUNT_KEY_PATH="k.json", SLACK_BOT_TOKEN="xoxb-x"
    )
    s = Settings.load(env)
    assert s.vms_api_key == "auth_x"
    assert not hasattr(s, "vms_username") and not hasattr(s, "vms_password")


def test_id_password_alone_no_longer_satisfies_vms_config(tmp_path):
    env = _write_env(
        tmp_path, VMS_USERNAME="u", VMS_PASSWORD="p",
        GOOGLE_SERVICE_ACCOUNT_KEY_PATH="k.json", SLACK_BOT_TOKEN="xoxb-x",
    )
    with pytest.raises(RuntimeError) as exc:
        Settings.load(env)
    assert "VMS_API_KEY" in str(exc.value)


def test_login_vms_passes_the_api_key_and_stores_the_token():
    from unittest.mock import MagicMock

    ctx = process.ProcessContext(
        settings=MagicMock(vms_api_key="KEY"), logger=MagicMock(), vms=MagicMock(), slack=MagicMock()
    )
    ctx.vms.login.return_value = "tok"
    process.login_vms(ctx)
    ctx.vms.login.assert_called_once_with("KEY")
    assert ctx.vms_token == "tok"
