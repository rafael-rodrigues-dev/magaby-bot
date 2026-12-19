import logging
from datetime import datetime
from typing import Any

from googleapiclient.discovery import build

from app.config import Settings
from app.services.google_auth import load_service_account_credentials

logger = logging.getLogger(__name__)

SHEET_HEADERS = [
    "Telefone",
    "Nome",
    "Etapa do Funil",
    "Serviço(s)",
    "Valor Total (R$)",
    "Data/Hora Agendamento",
    "Status",
    "Último Contato",
    "Observações",
]


class GoogleSheetsService:
    """CRM and sales funnel tracker synced to Google Sheets via Service Account."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.spreadsheet_id = settings.google_sheets_spreadsheet_id
        self.tab_name = settings.google_sheets_tab_name
        self.tz = settings.tz
        self.mock = settings.mock_google or not bool(self.spreadsheet_id)
        self._service: Any | None = None
        self._header_checked = False

    def _get_service(self):
        if self._service is None:
            creds = load_service_account_credentials(self.settings.google_service_account_file)
            self._service = build("sheets", "v4", credentials=creds, cache_discovery=False)
        return self._service

    def _ensure_header(self) -> None:
        if self._header_checked or self.mock:
            return
        service = self._get_service()
        rng = f"{self.tab_name}!A1:I1"
        res = service.spreadsheets().values().get(spreadsheetId=self.spreadsheet_id, range=rng).execute()
        values = res.get("values", [])
        if not values:
            service.spreadsheets().values().update(
                spreadsheetId=self.spreadsheet_id,
                range=rng,
                valueInputOption="USER_ENTERED",
                body={"values": [SHEET_HEADERS]},
            ).execute()
        self._header_checked = True

    def upsert_customer(
        self,
        phone: str,
        name: str = "",
        funnel_stage: str = "Entrou em contato",
        services: str = "",
        total_value: float = 0.0,
        appointment_dt_str: str = "",
        status: str = "",
        notes: str = "",
    ) -> None:
        """Insert or update a customer row keyed by phone number."""
        last_contact = datetime.now(self.tz).strftime("%d/%m/%Y %H:%M")
        value_str = f"{total_value:.2f}".replace(".", ",") if total_value else ""

        if self.mock:
            logger.info(
                "[MOCK SHEETS] %s | %s | funil=%s | serv=%s | val=%s | agend=%s | status=%s | obs=%s",
                phone,
                name,
                funnel_stage,
                services,
                value_str,
                appointment_dt_str,
                status,
                notes,
            )
            return

        try:
            self._ensure_header()
            service = self._get_service()
            read_rng = f"{self.tab_name}!A:I"
            res = service.spreadsheets().values().get(spreadsheetId=self.spreadsheet_id, range=read_rng).execute()
            rows = res.get("values", [])

            target_row_index: int | None = None
            existing_row: list[str] = []
            for idx, row in enumerate(rows[1:], start=2):
                if row and row[0].strip() == phone.strip():
                    target_row_index = idx
                    existing_row = row
                    break

            def _keep_or(new_val: str, col_idx: int) -> str:
                if new_val:
                    return new_val
                return existing_row[col_idx] if col_idx < len(existing_row) else ""

            row_data = [
                phone,
                _keep_or(name, 1),
                funnel_stage or _keep_or("", 2),
                _keep_or(services, 3),
                _keep_or(value_str, 4),
                _keep_or(appointment_dt_str, 5),
                _keep_or(status, 6),
                last_contact,
                _keep_or(notes, 8),
            ]

            if target_row_index is not None:
                update_rng = f"{self.tab_name}!A{target_row_index}:I{target_row_index}"
                service.spreadsheets().values().update(
                    spreadsheetId=self.spreadsheet_id,
                    range=update_rng,
                    valueInputOption="USER_ENTERED",
                    body={"values": [row_data]},
                ).execute()
            else:
                service.spreadsheets().values().append(
                    spreadsheetId=self.spreadsheet_id,
                    range=f"{self.tab_name}!A:I",
                    valueInputOption="USER_ENTERED",
                    insertDataOption="INSERT_ROWS",
                    body={"values": [row_data]},
                ).execute()
        except Exception:
            logger.exception("Erro ao sincronizar cliente %s no Google Sheets", phone)

    @property
    def spreadsheet_url(self) -> str:
        if not self.spreadsheet_id:
            return ""
        return f"https://docs.google.com/spreadsheets/d/{self.spreadsheet_id}/edit"

    def list_customers(self) -> dict[str, Any]:
        """Read all customer rows from the configured Google Sheets tab."""
        if self.mock:
            return {
                "mode": "mock",
                "tab_name": self.tab_name,
                "spreadsheet_url": self.spreadsheet_url,
                "headers": SHEET_HEADERS,
                "rows": [],
            }

        self._ensure_header()
        service = self._get_service()
        read_rng = f"{self.tab_name}!A:I"
        res = service.spreadsheets().values().get(spreadsheetId=self.spreadsheet_id, range=read_rng).execute()
        values = res.get("values", [])
        if not values:
            return {
                "mode": "live",
                "tab_name": self.tab_name,
                "spreadsheet_url": self.spreadsheet_url,
                "headers": SHEET_HEADERS,
                "rows": [],
            }

        headers = values[0]
        rows: list[dict[str, str]] = []
        for idx, raw in enumerate(values[1:], start=2):
            if not any(cell.strip() for cell in raw if isinstance(cell, str)):
                continue
            padded = raw + [""] * (len(SHEET_HEADERS) - len(raw))
            rows.append(
                {
                    "row_number": str(idx),
                    "phone": padded[0],
                    "name": padded[1],
                    "funnel_stage": padded[2],
                    "services": padded[3],
                    "total_value": padded[4],
                    "appointment_dt": padded[5],
                    "status": padded[6],
                    "last_contact": padded[7],
                    "notes": padded[8],
                }
            )
        return {
            "mode": "live",
            "tab_name": self.tab_name,
            "spreadsheet_url": self.spreadsheet_url,
            "headers": headers,
            "rows": rows,
        }
