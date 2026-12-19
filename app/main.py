import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from app.catalog import STUDIO_INFO
from app.config import get_settings
from app.database import Database
from app.services.agent import StudioAgent
from app.services.evolution import EvolutionClient
from app.services.google_calendar import GoogleCalendarService
from app.services.google_sheets import GoogleSheetsService
from app.services.scheduler import create_scheduler, send_due_reminders
from app.services.whatsapp import WhatsAppClient

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

db = Database(settings.database_path)
calendar_service = GoogleCalendarService(settings)
sheets_service = GoogleSheetsService(settings)
meta_whatsapp_client = WhatsAppClient(settings)
evolution_client = EvolutionClient(settings)
whatsapp_client = evolution_client if settings.whatsapp_provider.lower() == "evolution" else meta_whatsapp_client
studio_agent = StudioAgent(settings, db, calendar_service, sheets_service)


@asynccontextmanager
async def lifespan(_: FastAPI):
    scheduler = None
    if settings.enable_scheduler:
        scheduler = create_scheduler(settings, db, whatsapp_client)
        scheduler.start()
        logger.info("Agendador de lembretes iniciado (%sh antes).", settings.reminder_hours_before)
    yield
    if scheduler is not None:
        scheduler.shutdown(wait=False)


app = FastAPI(title=f"{STUDIO_INFO['name']} - WhatsApp AI Agent", version="1.0.0", lifespan=lifespan)


def require_admin_key(x_api_key: str = Header(default="")) -> None:
    if not settings.admin_api_key or x_api_key != settings.admin_api_key:
        raise HTTPException(status_code=401, detail="Chave de administrador inválida.")


class SimulateRequest(BaseModel):
    phone: str = "5511999990000"
    message: str


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "studio": STUDIO_INFO["name"],
        "whatsapp_provider": settings.whatsapp_provider,
        "gemini_configured": bool(settings.gemini_api_key),
        "whatsapp_configured": settings.whatsapp_configured,
        "mock_google": settings.mock_google,
    }


@app.get("/webhook/whatsapp")
async def verify_whatsapp_webhook(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
):
    if hub_mode == "subscribe" and hub_verify_token == settings.whatsapp_verify_token:
        return PlainTextResponse(content=hub_challenge, status_code=200)
    raise HTTPException(status_code=403, detail="Token de verificação inválido.")


@app.post("/webhook/whatsapp")
async def receive_whatsapp_webhook(request: Request) -> dict[str, str]:
    payload = await request.json()
    entries = payload.get("entry", [])

    for entry in entries:
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for st in value.get("statuses", []):
                status_name = st.get("status")
                recipient = st.get("recipient_id")
                errors = st.get("errors")
                if errors:
                    logger.error("Status WhatsApp FAILED para %s: %s", recipient, errors)
                else:
                    logger.info("Status WhatsApp para %s: %s", recipient, status_name)

            messages = value.get("messages", [])
            contacts = {c.get("wa_id"): c.get("profile", {}).get("name", "") for c in value.get("contacts", [])}

            for msg in messages:
                msg_id = msg.get("id", "")
                if msg_id and not db.mark_event_processed(msg_id):
                    continue

                phone = msg.get("from", "")
                if not phone:
                    continue

                profile_name = contacts.get(phone, "")
                if profile_name:
                    db.upsert_contact(phone, name=profile_name)

                await whatsapp_client.mark_as_read(msg_id)

                msg_type = msg.get("type", "")
                user_text = ""
                audio_bytes: bytes | None = None
                audio_mime = "audio/ogg"

                if msg_type == "text":
                    user_text = msg.get("text", {}).get("body", "")
                elif msg_type == "audio":
                    media_id = msg.get("audio", {}).get("id", "")
                    if media_id:
                        try:
                            audio_bytes, audio_mime = await whatsapp_client.download_media(media_id)
                        except Exception:
                            logger.exception("Erro ao baixar áudio %s de %s", media_id, phone)
                            await whatsapp_client.send_text(
                                phone,
                                "Não consegui abrir seu áudio agora 😅. Pode me mandar por texto ou reenviar o áudio?",
                            )
                            continue
                elif msg_type == "image":
                    caption = msg.get("image", {}).get("caption", "")
                    user_text = caption or "A cliente enviou uma foto (não obrigatória). Agradeça com carinho e continue o atendimento."
                else:
                    await whatsapp_client.send_text(
                        phone,
                        "Por aqui eu consigo te atender por texto ou áudio 😊. Como posso te ajudar?",
                    )
                    continue

                result = studio_agent.handle_message(
                    phone=phone,
                    user_text=user_text,
                    audio_bytes=audio_bytes,
                    audio_mime_type=audio_mime,
                )

                reply = result.get("reply")
                if reply:
                    await whatsapp_client.send_text(phone, reply)

                if result.get("handoff_triggered") and settings.owner_whatsapp_number:
                    contact = db.get_contact(phone) or {}
                    alert = (
                        f"🔔 *Transbordo para atendimento humano*\n\n"
                        f"Cliente: {contact.get('name') or 'Não informado'}\n"
                        f"WhatsApp: {phone}\n"
                        f"Motivo: {result.get('handoff_reason')}\n"
                        f"Resumo: {result.get('handoff_summary')}\n\n"
                        f"A IA foi pausada para esta cliente até você reativar."
                    )
                    try:
                        await whatsapp_client.send_text(settings.owner_whatsapp_number, alert)
                    except Exception:
                        logger.exception("Erro ao alertar Maíne sobre transbordo de %s", phone)

    return {"status": "ok"}


@app.post("/webhook/evolution")
async def receive_evolution_webhook(request: Request) -> dict[str, str]:
    payload = await request.json()
    event = (payload.get("event") or "").lower()

    if event not in {"messages.upsert", "messages_upsert"}:
        return {"status": "ignored"}

    data = payload.get("data", {})
    key = data.get("key", {})
    if key.get("fromMe"):
        return {"status": "ignored_self"}

    remote_jid = key.get("remoteJid", "")
    if not remote_jid or remote_jid.endswith("@g.us") or remote_jid == "status@broadcast":
        return {"status": "ignored_group_or_status"}

    msg_id = key.get("id", "")
    if msg_id and not db.mark_event_processed(f"evo_{msg_id}"):
        return {"status": "duplicate"}

    phone = remote_jid.split("@")[0]
    profile_name = (data.get("pushName") or "").strip()
    if profile_name:
        db.upsert_contact(phone, name=profile_name)

    msg = data.get("message") or {}
    user_text = ""
    audio_bytes: bytes | None = None
    audio_mime = "audio/ogg"

    if "conversation" in msg and msg["conversation"]:
        user_text = msg["conversation"]
    elif "extendedTextMessage" in msg:
        user_text = (msg["extendedTextMessage"] or {}).get("text", "")
    elif "audioMessage" in msg:
        try:
            audio_bytes, audio_mime = await evolution_client.download_media_from_message(data)
        except Exception:
            logger.exception("Erro ao baixar áudio via Evolution API de %s", phone)
            await evolution_client.send_text(
                phone,
                "Não consegui abrir seu áudio agora 😅. Pode me mandar por texto ou reenviar o áudio?",
            )
            return {"status": "audio_error"}
    elif "imageMessage" in msg:
        caption = (msg["imageMessage"] or {}).get("caption", "")
        user_text = caption or "A cliente enviou uma foto (não obrigatória). Agradeça com carinho e continue o atendimento."
    else:
        await evolution_client.send_text(
            phone,
            "Por aqui eu consigo te atender por texto ou áudio 😊. Como posso te ajudar?",
        )
        return {"status": "unsupported_type"}

    result = studio_agent.handle_message(
        phone=phone,
        user_text=user_text,
        audio_bytes=audio_bytes,
        audio_mime_type=audio_mime,
    )

    reply = result.get("reply")
    if reply:
        await evolution_client.send_text(phone, reply)

    if result.get("handoff_triggered") and settings.owner_whatsapp_number:
        contact = db.get_contact(phone) or {}
        alert = (
            f"🔔 *Transbordo para atendimento humano*\n\n"
            f"Cliente: {contact.get('name') or 'Não informado'}\n"
            f"WhatsApp: {phone}\n"
            f"Motivo: {result.get('handoff_reason')}\n"
            f"Resumo: {result.get('handoff_summary')}\n\n"
            f"A IA foi pausada para esta cliente até você reativar."
        )
        try:
            await evolution_client.send_text(settings.owner_whatsapp_number, alert)
        except Exception:
            logger.exception("Erro ao alertar Maíne sobre transbordo de %s", phone)

    return {"status": "ok"}


@app.post("/admin/simulate", dependencies=[Depends(require_admin_key)])
async def simulate_message(body: SimulateRequest) -> dict[str, Any]:
    return studio_agent.handle_message(phone=body.phone, user_text=body.message)


@app.get("/admin/contacts", dependencies=[Depends(require_admin_key)])
async def list_contacts() -> list[dict[str, Any]]:
    return db.list_contacts()


@app.post("/admin/contacts/{phone}/resume", dependencies=[Depends(require_admin_key)])
async def resume_contact(phone: str) -> dict[str, Any]:
    updated = db.set_handoff(phone, active=False)
    return {"status": "resumed", "contact": updated}


@app.post("/admin/reminders/run", dependencies=[Depends(require_admin_key)])
async def run_reminders_now() -> dict[str, int]:
    sent = await send_due_reminders(settings, db, whatsapp_client)
    return {"sent": sent}
