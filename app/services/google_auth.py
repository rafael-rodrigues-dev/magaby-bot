from pathlib import Path

from google.oauth2 import service_account

GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/spreadsheets",
]


def load_service_account_credentials(credentials_file: str):
    path = Path(credentials_file)
    if not path.exists():
        raise FileNotFoundError(
            f"Arquivo de credenciais da Service Account não encontrado em: {path}. "
            "Consulte docs/SETUP_GUIDE.md para gerar e posicionar o JSON."
        )
    return service_account.Credentials.from_service_account_file(str(path), scopes=GOOGLE_SCOPES)
