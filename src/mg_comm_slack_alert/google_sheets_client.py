"""Google Drive (file search) + Sheets (range read/append) client — ports the
GSuiteApplicationScope / FindFiles / ReadRange / AppendRow calls inlined from
InputEffect\\Input_Effect.xaml (see docs/behavior_map.md §6.4).

All three call sites in the source use the same RetryScope cadence (5
attempts, 10s interval) — uniform here, unlike the sibling MG_VMS_OD project.
"""
from __future__ import annotations

from google.oauth2 import service_account
from googleapiclient.discovery import build

from . import constants
from .retry_util import retry


class GoogleSheetsClient:
    def __init__(self, service_account_key_path: str):
        credentials = service_account.Credentials.from_service_account_file(
            service_account_key_path, scopes=constants.GOOGLE_AUTH_SCOPES
        )
        self._drive = build("drive", "v3", credentials=credentials, cache_discovery=False)
        self._sheets = build("sheets", "v4", credentials=credentials, cache_discovery=False)

    def find_file_id_by_name(
        self,
        name: str,
        attempts: int = constants.RETRY_ATTEMPTS_GOOGLE,
        interval_seconds: float = constants.RETRY_INTERVAL_GOOGLE_SECONDS,
    ) -> str:
        """Mirrors FindFiles(SearchExpression="name = '...'").FirstResultId.
        supportsAllDrives/includeItemsFromAllDrives are set defensively (the
        source's SupportsTeamDrives="False" already caused a production
        outage for the sibling MG_VMS_OD project once its spreadsheet moved
        into a Shared Drive — see docs/behavior_map.md §9)."""

        def fetch():
            response = (
                self._drive.files()
                .list(
                    q=f"name = '{name}'",
                    pageSize=50,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                    fields="files(id)",
                )
                .execute()
            )
            files = response.get("files") or []
            if not files:
                raise FileNotFoundError(f"No Google Drive file named {name!r}")
            return files[0]["id"]

        return retry(fetch, attempts, interval_seconds)

    def count_data_rows(
        self,
        spreadsheet_id: str,
        sheet_name: str,
        cell_range: str,
        attempts: int = constants.RETRY_ATTEMPTS_GOOGLE,
        interval_seconds: float = constants.RETRY_INTERVAL_GOOGLE_SECONDS,
    ) -> int:
        """Mirrors ReadRange(IncludeHeaders=True).Result.Rows.Count — the
        number of data rows, excluding the header row (if the range returned
        one). An empty range, or a range containing only a header row, both
        count as zero data rows."""
        range_a1 = f"{sheet_name}!{cell_range}"

        def fetch():
            response = (
                self._sheets.spreadsheets()
                .values()
                .get(spreadsheetId=spreadsheet_id, range=range_a1)
                .execute()
            )
            return response.get("values") or []

        values = retry(fetch, attempts, interval_seconds)
        return max(len(values) - 1, 0)

    def append_row(
        self,
        spreadsheet_id: str,
        sheet_name: str,
        start_cell: str,
        values: list,
        attempts: int = constants.RETRY_ATTEMPTS_GOOGLE,
        interval_seconds: float = constants.RETRY_INTERVAL_GOOGLE_SECONDS,
    ) -> None:
        """Writes one row at an explicit, pre-computed cell — matches the
        source, which always computes the exact next row itself
        (`cellNum = googleDocsSheetDT.Rows.Count + 2`) before calling
        AppendRow, rather than relying on the Sheets API's own
        auto-append-detection."""

        def send():
            self._sheets.spreadsheets().values().update(
                spreadsheetId=spreadsheet_id,
                range=f"{sheet_name}!{start_cell}",
                valueInputOption="USER_ENTERED",
                body={"values": [values]},
            ).execute()

        retry(send, attempts, interval_seconds)
