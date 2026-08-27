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

    def login(self, username: str, password: str) -> str:
        """POST /auth/login/token/ with form params. Not wrapped in a
        try/catch in the source ("vms 로그인" Sequence sits directly in
        Process.xaml's top-level Sequence) — raises on any failure,
        including a missing/blank access_token (the source would let a
        NullReferenceException-equivalent propagate here too; this raises
        with a clearer message for the identical externally-observable
        outcome: an uncaught exception)."""
        response = self._session.post(
            f"{self._base_url}/auth/login/token/",
            data={"username": username, "password": password, "service_name": "VMS"},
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
