import json
from pathlib import Path

from google.oauth2 import service_account

GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/spreadsheets",
]


def get_service_account_email(credentials_file: str) -> str:
    """Return the public client_email of the configured service account, if readable."""
    path = Path(credentials_file)
    if not path.exists():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return str(data.get("client_email") or "").strip()
    except Exception:
        return ""


def load_service_account_credentials(credentials_file: str):
    path = Path(credentials_file)
    if not path.exists():
        raise FileNotFoundError(
            f"Arquivo de credenciais da Service Account não encontrado em: {path}. "
            "Consulte docs/SETUP_GUIDE.md para gerar e posicionar o JSON."
        )
    return service_account.Credentials.from_service_account_file(str(path), scopes=GOOGLE_SCOPES)
