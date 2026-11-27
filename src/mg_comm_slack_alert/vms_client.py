"""VMS (ceo-portal-api.yogiyo.co.kr) client — ports the two raw HttpClient
calls Process.xaml makes directly. Neither call is wrapped in a RetryScope in
the source (see docs/behavior_map.md §6.2-6.3), so neither is retried here —
both raise immediately on failure, exactly as an uncaught exception would
propagate out of Process.xaml and trigger the outer Main.xaml retry.
"""
from __future__ import annotations

from datetime import date

import requests

from . import constants


class VmsApiError(RuntimeError):
    pass


def add_months(d: date, delta_months: int) -> date:
    """Mirrors .NET's DateTime.AddMonths: shifts by whole months and clamps
    the day-of-month to the target month's last valid day (e.g. Mar 31 minus
    1 month -> Feb 28/29, not an overflow into March)."""
    month_index = d.month - 1 + delta_months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    if month == 12:
        next_month_first = date(year + 1, 1, 1)
    else:
        next_month_first = date(year, month + 1, 1)
    last_day_of_month = (next_month_first - date(year, month, 1)).days
    day = min(d.day, last_day_of_month)
    return date(year, month, day)


class VmsClient:
    def __init__(self, session: requests.Session | None = None, base_url: str = constants.VMS_API_BASE_URL):
        self._session = session or requests.Session()
        self._base_url = base_url

    def login(self, api_key: str) -> str:
        """Issue a VMS access token: POST permyo .../api-keys/authenticate/VMS
        with header `X-API-Key` -> {"access_token": ...}. Replaces the source's
        id/password POST to /auth/login/token/ (migration_map.md #13). Like the
        source, not wrapped in a try/catch or retried here — raises on any
        failure (HTTP error, or a missing/blank access_token) so the outer
        Main.xaml-style retry loop handles it. The key and token are never
        logged."""
        response = self._session.post(
            f"{constants.PERMYO_BASE_URL}{constants.PERMYO_AUTH_PATH}",
            headers={"X-API-Key": api_key},
            timeout=constants.VMS_LOGIN_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        body = response.json()
        token = body.get("access_token")
        if not token:
            raise VmsApiError("VMS login did not return an access_token")
        return token

    def download_tasks_csv(self, token: str, created_after: str, created_before: str) -> str:
        """GET /tickets/download/ -> raw CSV response text. Source used
        TimeoutMS="60000000" (~16.7 hours) — treated as a bug fix, not a
        silent behavior change (see docs/behavior_map.md §6.3); a bounded
        60s timeout is used instead."""
        response = self._session.get(
            f"{self._base_url}/tickets/download/",
            headers={"Authorization": f"Bearer {token}"},
            params={
                "created_datetime_after": created_after,
                "created_datetime_before": created_before,
                "assigned_organization_name": constants.TASK_ASSIGNED_ORGANIZATION_NAME,
                "status": constants.TASK_STATUS_FILTER,
            },
            timeout=constants.VMS_TASK_DOWNLOAD_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        return response.text
