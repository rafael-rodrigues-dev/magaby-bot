from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    timezone: str = "America/Sao_Paulo"
    port: int = 8000
    log_level: str = "INFO"

    database_path: str = "data/magaby.db"

    # Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    # Provider: "meta" (API oficial) ou "evolution" (Evolution API via QR Code)
    whatsapp_provider: str = "meta"

    # Meta WhatsApp Cloud API
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = "magaby_verify_token_seguro"
    whatsapp_api_version: str = "v21.0"
    owner_whatsapp_number: str = ""

    # Evolution API v2 (WhatsApp via QR Code)
    evolution_api_url: str = ""
    evolution_api_key: str = ""
    evolution_instance_name: str = "magaby"

    # Google Cloud (Service Account)
    google_service_account_file: str = "credentials/service_account.json"
    google_calendar_id: str = "primary"
    google_sheets_spreadsheet_id: str = ""
    google_sheets_tab_name: str = "Clientes"

    # Admin
    admin_api_key: str = "dev-admin-key"

    # Scheduler
    reminder_hours_before: int = 3
    reminder_check_interval_minutes: int = 5
    enable_scheduler: bool = True

    # Local mock mode
    mock_google: bool = False

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def whatsapp_configured(self) -> bool:
        if self.whatsapp_provider.lower() == "evolution":
            return bool(self.evolution_api_url and self.evolution_api_key and self.evolution_instance_name)
        return bool(self.whatsapp_access_token and self.whatsapp_phone_number_id)


@lru_cache
def get_settings() -> Settings:
    return Settings()
