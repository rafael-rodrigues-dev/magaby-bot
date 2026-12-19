"""Interactive terminal chat to test the Magaby Beauty agent without Meta WhatsApp."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import get_settings
from app.database import Database
from app.services.agent import StudioAgent
from app.services.google_calendar import GoogleCalendarService
from app.services.google_sheets import GoogleSheetsService


def _new_test_phone() -> str:
    return f"55119{int(time.time()) % 100000000:08d}"


def main() -> None:
    settings = get_settings()
    db = Database(settings.database_path)
    calendar = GoogleCalendarService(settings)
    sheets = GoogleSheetsService(settings)
    agent = StudioAgent(settings, db, calendar, sheets)

    phone = sys.argv[1] if len(sys.argv) > 1 else _new_test_phone()
    print("=== Simulador Magaby Beauty ===")
    print(f"Telefone simulado: {phone} | MOCK_GOOGLE={settings.mock_google}")
    print("Comandos: 'nova' (inicia outra cliente), 'reativar' (sai de atendimento humano), 'sair'.\n")

    while True:
        try:
            text = input("Cliente: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text.lower() in {"sair", "exit", "quit"}:
            break
        if text.lower() == "nova":
            phone = _new_test_phone()
            print(f"Assistente: [Nova conversa iniciada com telefone {phone}]\n")
            continue
        if text.lower() == "reativar":
            db.set_handoff(phone, active=False)
            print("Assistente: [IA reativada para este telefone]\n")
            continue

        result = agent.handle_message(phone=phone, user_text=text)
        if result.get("paused_for_human"):
            print(f"Assistente: [PAUSADA - atendimento humano: {result.get('handoff_reason')}]\n")
        else:
            print(f"Assistente: {result.get('reply')}\n")
            if result.get("handoff_triggered"):
                print(f"[ALERTA MAÍNE] Motivo: {result.get('handoff_reason')} | {result.get('handoff_summary')}\n")


if __name__ == "__main__":
    main()
