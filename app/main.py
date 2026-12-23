import base64
import calendar as py_calendar
import logging
import re
import unicodedata
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.catalog import (
    FUNNEL_STAGES,
    SERVICES,
    STUDIO_INFO,
    apply_service_item,
    apply_studio_info,
    estimate_manual_event_revenue,
    format_brl,
    remove_service_item,
    resolve_services,
    summarize_services,
    sync_catalog_from_db,
)
from app.config import get_settings
from app.database import Database
from app.services.agent import StudioAgent, is_owner_phone
from app.services.evolution import EvolutionClient
from app.services.google_auth import get_service_account_email
from app.services.google_calendar import GoogleCalendarService
from app.services.google_sheets import GoogleSheetsService
from app.services.scheduler import create_scheduler, send_daily_owner_agenda, send_due_reminders
from app.services.whatsapp import WhatsAppClient

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

db = Database(settings.database_path)
sync_catalog_from_db(db)
settings.reminder_hours_before = int(STUDIO_INFO["reminder_hours_before"])
_saved_google_calendar_id = str(db.get_studio_settings().get("google_calendar_id") or "").strip()
if _saved_google_calendar_id:
    settings.google_calendar_id = _saved_google_calendar_id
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
        scheduler = create_scheduler(settings, db, whatsapp_client, calendar=calendar_service)
        scheduler.start()
        logger.info("Agendador iniciado (lembretes %sh antes + agenda diária às 08:00).", settings.reminder_hours_before)
    yield
    if scheduler is not None:
        scheduler.shutdown(wait=False)


app = FastAPI(title=f"{STUDIO_INFO['name']} - WhatsApp AI Agent", version="1.0.0", lifespan=lifespan)

STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def require_admin_key(x_api_key: str = Header(default="")) -> None:
    if not settings.admin_api_key or x_api_key != settings.admin_api_key:
        raise HTTPException(status_code=401, detail="Chave de administrador inválida.")


class SimulateRequest(BaseModel):
    phone: str = "5511999990000"
    message: str = ""
    history: list[dict[str, str]] = Field(default_factory=list)
    image_base64: str | None = None
    image_mime: str = "image/jpeg"


class CreateAppointmentRequest(BaseModel):
    customer_name: str = Field(min_length=1)
    phone: str = Field(min_length=1)
    services: list[str] = Field(min_length=1)
    start_iso: str
    notes: str = ""
    force: bool = False


class RescheduleAppointmentRequest(BaseModel):
    start_iso: str
    force: bool = False


class UpdateContactRequest(BaseModel):
    name: str | None = None
    funnel_stage: str | None = None
    notes: str | None = None


class HandoffRequest(BaseModel):
    reason: str = "Atendimento assumido manualmente pelo painel."


class ServicePayload(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1)
    category: str = "geral"
    subcategory: str = "Geral"
    duration_minutes: int = Field(ge=5, le=720)
    price_brl: float = Field(ge=0)
    price_type: str = "fixed"
    price_max_brl: float | None = Field(default=None, ge=0)
    requires_photo_quote: bool = False
    aliases: list[str] = Field(default_factory=list)


class UpdateServiceRequest(BaseModel):
    name: str | None = None
    category: str | None = None
    subcategory: str | None = None
    duration_minutes: int | None = Field(default=None, ge=5, le=720)
    price_brl: float | None = Field(default=None, ge=0)
    price_type: str | None = None
    price_max_brl: float | None = Field(default=None, ge=0)
    requires_photo_quote: bool | None = None
    aliases: list[str] | None = None


class UpdateStudioRequest(BaseModel):
    name: str | None = None
    owner: str | None = None
    address: str | None = None
    instagram: str | None = None
    parking: str | None = None
    payment_methods: str | None = None
    open_days_label: str | None = None
    open_weekdays: list[int] | None = None
    open_time: str | None = None
    close_time: str | None = None
    min_advance_hours: int | None = Field(default=None, ge=0, le=168)
    buffer_minutes: int | None = Field(default=None, ge=0, le=240)
    reminder_hours_before: int | None = Field(default=None, ge=1, le=72)
    requires_deposit: bool | None = None


class UpdateGoogleCalendarRequest(BaseModel):
    calendar_id: str = Field(min_length=1, max_length=255)


class UpdateMonthlyGoalRequest(BaseModel):
    monthly_goal_brl: float = Field(gt=0, le=1000000)


def _slugify_service_id(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "_", normalized.lower()).strip("_")
    return slug or "servico"


def _catalog_payload() -> dict[str, Any]:
    return {
        "studio": {
            "name": STUDIO_INFO["name"],
            "owner": STUDIO_INFO["owner"],
            "address": STUDIO_INFO["address"],
            "instagram": STUDIO_INFO["instagram"],
            "parking": STUDIO_INFO["parking"],
            "payment_methods": STUDIO_INFO["payment_methods"],
            "open_days_label": STUDIO_INFO["open_days_label"],
            "open_weekdays": sorted(STUDIO_INFO["open_weekdays"]),
            "open_time": STUDIO_INFO["open_time"].strftime("%H:%M"),
            "close_time": STUDIO_INFO["close_time"].strftime("%H:%M"),
            "min_advance_hours": STUDIO_INFO["min_advance_hours"],
            "buffer_minutes": STUDIO_INFO["buffer_minutes"],
            "reminder_hours_before": STUDIO_INFO["reminder_hours_before"],
            "requires_deposit": STUDIO_INFO["requires_deposit"],
            "owner_whatsapp_number": settings.owner_whatsapp_number,
        },
        "services": [
            {
                "id": item.id,
                "name": item.name,
                "category": item.category,
                "subcategory": item.subcategory,
                "duration_minutes": item.duration_minutes,
                "duration_label": item.duration_label,
                "price_brl": item.price_brl,
                "price_type": item.price_type,
                "price_max_brl": item.price_max_brl,
                "price_label": item.price_label,
                "requires_photo_quote": item.requires_photo_quote,
                "aliases": list(item.aliases),
            }
            for item in SERVICES.values()
        ],
        "funnel_stages": list(FUNNEL_STAGES),
    }


def _digits_only(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def _is_owner_phone(sender_phone: str) -> bool:
    return is_owner_phone(sender_phone, settings.owner_whatsapp_number)


def _parse_owner_quote_reply(text: str) -> tuple[int | None, float | None, str]:
    """Parse owner's quote reply such as '150', 'R$ 150,00', '#3 160 cabelo longo'."""
    raw = (text or "").strip()
    if not raw:
        return None, None, ""

    quote_id: int | None = None
    working = raw
    id_match = re.search(r"#\s*(\d+)", working)
    if id_match:
        quote_id = int(id_match.group(1))
        working = (working[: id_match.start()] + " " + working[id_match.end() :]).strip()

    price_match = re.search(r"(?:r\$\s*)?(\d{1,5}(?:[.,]\d{1,2})?)", working, flags=re.IGNORECASE)
    if not price_match:
        return quote_id, None, working

    num_str = price_match.group(1).replace(",", ".")
    try:
        price = float(num_str)
    except ValueError:
        return quote_id, None, working

    remainder = (working[: price_match.start()] + " " + working[price_match.end() :]).strip()
    remainder = re.sub(r"^(?:reais|real|rs|r\$|:|-|–|\.)+\s*", "", remainder, flags=re.IGNORECASE).strip()
    return quote_id, price, remainder


async def _handle_owner_quote_reply(text: str, client: Any) -> bool:
    """Handle owner replies to pending hair-photo quote requests.

    Returns True if the message was handled as a quote response, False otherwise.
    """
    pending = db.get_pending_owner_quotes()
    if not pending:
        return False

    quote_id, price, owner_notes = _parse_owner_quote_reply(text)
    if price is None or price <= 0:
        return False

    target_quote = None
    if quote_id is not None:
        target_quote = db.get_quote_by_id(quote_id)
        if not target_quote or target_quote.get("status") != "awaiting_owner":
            await client.send_text(
                settings.owner_whatsapp_number,
                f"⚠️ Não encontrei orçamento pendente *#{quote_id}*. Verifique o número e tente novamente.",
            )
            return True
    else:
        target_quote = pending[0]

    updated = db.set_quote_price(int(target_quote["id"]), price, owner_notes=owner_notes)
    if not updated:
        return True

    customer_phone = updated["phone"]
    customer_name = updated.get("customer_name") or (db.get_contact(customer_phone) or {}).get("name", "")
    services_str = " + ".join(updated.get("services") or [])
    price_label = format_brl(price)

    name_part = f", {customer_name.split()[0]}" if customer_name else ""
    notes_part = f"\n📝 Observação da {STUDIO_INFO['owner']}: {owner_notes}" if owner_notes else ""
    customer_msg = (
        f"Oi{name_part}! ✨ A {STUDIO_INFO['owner']} avaliou a foto do seu cabelo para *{services_str}*!\n\n"
        f"💰 O valor do orçamento ficou em *{price_label}*.{notes_part}\n\n"
        f"Se estiver tudo certinho pra você, qual dia e horário prefere para agendarmos? 😊"
    )

    db.upsert_contact(
        phone=customer_phone,
        name=customer_name or None,
        funnel_stage="Em negociação",
        last_services=services_str,
        last_total_value=price,
        notes=owner_notes or None,
    )
    db.append_message(customer_phone, "model", customer_msg)

    try:
        sheets_service.upsert_customer(
            phone=customer_phone,
            name=customer_name,
            funnel_stage="Em negociação",
            services=services_str,
            total_value=price,
            status=f"Orçamento: {price_label}",
            notes=owner_notes,
        )
    except Exception:
        logger.exception("Erro ao sincronizar orçamento #%s no Google Sheets", updated["id"])

    await client.send_text(customer_phone, customer_msg)
    await client.send_text(
        settings.owner_whatsapp_number,
        f"✅ Orçamento *#{updated['id']}* ({price_label}) repassado para *{customer_name or customer_phone}*! "
        f"Vou continuar o agendamento com ela por aqui.",
    )
    return True


async def _handle_customer_quote_photo(
    phone: str,
    caption: str,
    image_bytes: bytes | None,
    image_mime: str,
    client: Any,
) -> bool:
    """Forward a customer's hair photo to the salon owner for quote approval when applicable."""
    active_quote = db.get_active_quote_for_phone(phone, statuses=("awaiting_photo", "awaiting_owner"))

    # If no quote was formally opened yet, check if caption mentions a photo-quote service
    if active_quote is None and caption:
        resolved, _ = resolve_services([caption])
        if resolved and any(item.requires_photo_quote for item in resolved):
            contact = db.get_contact(phone) or {}
            active_quote = db.create_or_update_quote_request(
                phone=phone,
                services=[item.name for item in resolved],
                customer_name=contact.get("name", ""),
                notes=caption,
                status="awaiting_photo",
            )

    if active_quote is None:
        return False

    updated_quote = db.mark_quote_photo_received(
        int(active_quote["id"]),
        photo_mime=image_mime or "image/jpeg",
        notes=caption,
    )
    contact = db.get_contact(phone) or {}
    customer_name = updated_quote.get("customer_name") or contact.get("name") or "Não informado"
    services_list = updated_quote.get("services") or []
    services_str = " + ".join(services_list) if services_list else "Serviço de cabelo"

    resolved_items, _ = resolve_services(services_list)
    base_prices = ", ".join(f"{i.name} ({i.price_label})" for i in resolved_items) if resolved_items else "Sob avaliação"
    notes_str = updated_quote.get("notes") or "Nenhuma"

    owner_caption = (
        f"📸 *Novo Orçamento p/ Aprovação (#{updated_quote['id']})*\n\n"
        f"Cliente: {customer_name}\n"
        f"WhatsApp: {phone}\n"
        f"Serviço(s): {services_str}\n"
        f"Tabela: {base_prices}\n"
        f"Obs.: {notes_str}\n\n"
        f"Responda aqui com o valor (ex.: `150` ou `#{updated_quote['id']} 150`) "
        f"que eu repasso para a cliente e continuo o agendamento!"
    )

    if settings.owner_whatsapp_number:
        try:
            if image_bytes:
                await client.send_image(
                    settings.owner_whatsapp_number,
                    image_bytes=image_bytes,
                    mime_type=image_mime or "image/jpeg",
                    caption=owner_caption,
                )
            else:
                await client.send_text(settings.owner_whatsapp_number, owner_caption)
        except Exception:
            logger.exception("Erro ao enviar foto de orçamento #%s para a dona", updated_quote["id"])
            try:
                await client.send_text(
                    settings.owner_whatsapp_number,
                    owner_caption + "\n\n(Não foi possível anexar a foto automaticamente.)",
                )
            except Exception:
                logger.exception("Erro no fallback de texto para a dona no orçamento #%s", updated_quote["id"])

    user_hist = f"[Foto do cabelo enviada]{f': {caption}' if caption else ''}"
    reply_msg = (
        f"Recebi sua foto, obrigada! 📸✨ Já encaminhei para a {STUDIO_INFO['owner']} avaliar "
        f"certinho o orçamento de *{services_str}*. Assim que ela me responder o valor, "
        f"eu já te passo por aqui pra gente finalizar seu agendamento! 💖"
    )
    db.append_message(phone, "user", user_hist)
    db.append_message(phone, "model", reply_msg)
    try:
        sheets_service.upsert_customer(
            phone=phone,
            name=customer_name if customer_name != "Não informado" else "",
            funnel_stage="Em negociação",
            services=services_str,
            status="Aguardando orçamento da Maíne",
            notes=caption,
        )
    except Exception:
        logger.exception("Erro ao sincronizar foto de orçamento #%s no Google Sheets", updated_quote["id"])

    await client.send_text(phone, reply_msg)
    return True


def _parse_iso_dt(value: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Data/hora inválida: {value}") from exc
    if dt.tzinfo is None:
        return dt.replace(tzinfo=settings.tz)
    return dt.astimezone(settings.tz)


@app.get("/", include_in_schema=False)
async def serve_dashboard():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Painel web não encontrado.")
    return FileResponse(str(index_file))


@app.get("/apple-touch-icon.png", include_in_schema=False)
@app.get("/apple-touch-icon-precomposed.png", include_in_schema=False)
async def serve_apple_touch_icon():
    icon_file = STATIC_DIR / "apple-touch-icon.png"
    if not icon_file.exists():
        raise HTTPException(status_code=404, detail="Ícone não encontrado.")
    return FileResponse(str(icon_file), media_type="image/png")


@app.get("/manifest.webmanifest", include_in_schema=False)
async def serve_manifest():
    manifest_file = STATIC_DIR / "manifest.webmanifest"
    if not manifest_file.exists():
        raise HTTPException(status_code=404, detail="Manifesto não encontrado.")
    return FileResponse(str(manifest_file), media_type="application/manifest+json")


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
                    if _is_owner_phone(phone):
                        if await _handle_owner_quote_reply(user_text, whatsapp_client):
                            continue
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
                    media_id = msg.get("image", {}).get("id", "")
                    img_bytes: bytes | None = None
                    img_mime = "image/jpeg"
                    if media_id:
                        try:
                            img_bytes, img_mime = await whatsapp_client.download_media(media_id)
                        except Exception:
                            logger.exception("Erro ao baixar imagem %s de %s", media_id, phone)
                    if await _handle_customer_quote_photo(phone, caption, img_bytes, img_mime, whatsapp_client):
                        continue
                    user_text = caption or "A cliente enviou uma foto (não obrigatória). Agradeça com carinho e continue o atendimento."
                else:
                    await whatsapp_client.send_text(
                        phone,
                        "Por aqui eu consigo te atender por texto ou áudio 😊. Como posso te ajudar?",
                    )
                    continue

                if _is_owner_phone(phone):
                    owner_result = studio_agent.handle_owner_message(
                        phone=phone,
                        user_text=user_text,
                        audio_bytes=audio_bytes,
                        audio_mime_type=audio_mime,
                    )
                    if owner_result.get("reply"):
                        await whatsapp_client.send_text(phone, owner_result["reply"])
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
        img_bytes: bytes | None = None
        img_mime = (msg["imageMessage"] or {}).get("mimetype", "image/jpeg")
        try:
            img_bytes, img_mime = await evolution_client.download_media_from_message(data)
        except Exception:
            logger.exception("Erro ao baixar imagem via Evolution API de %s", phone)
        if await _handle_customer_quote_photo(phone, caption, img_bytes, img_mime, evolution_client):
            return {"status": "quote_photo_forwarded"}
        user_text = caption or "A cliente enviou uma foto (não obrigatória). Agradeça com carinho e continue o atendimento."
    else:
        await evolution_client.send_text(
            phone,
            "Por aqui eu consigo te atender por texto, áudio ou foto 😊. Como posso te ajudar?",
        )
        return {"status": "unsupported_type"}

    if _is_owner_phone(phone):
        if user_text and await _handle_owner_quote_reply(user_text, evolution_client):
            return {"status": "owner_quote_replied"}
        owner_result = studio_agent.handle_owner_message(
            phone=phone,
            user_text=user_text,
            audio_bytes=audio_bytes,
            audio_mime_type=audio_mime,
        )
        if owner_result.get("reply"):
            await evolution_client.send_text(phone, owner_result["reply"])
        return {"status": "owner_command_handled"}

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
    image_bytes: bytes | None = None
    image_mime = (body.image_mime or "image/jpeg").split(";")[0].strip()
    if body.image_base64:
        b64 = body.image_base64
        if "," in b64 and b64.startswith("data:"):
            header, b64 = b64.split(",", 1)
            if ":" in header and ";" in header:
                image_mime = header.split(":", 1)[1].split(";", 1)[0].strip()
        try:
            image_bytes = base64.b64decode(b64)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Imagem inválida em base64.") from exc

    if not body.message.strip() and image_bytes is None:
        raise HTTPException(status_code=400, detail="Envie uma mensagem ou anexe uma foto.")

    result = studio_agent.handle_message(
        phone=body.phone,
        user_text=body.message,
        image_bytes=image_bytes,
        image_mime_type=image_mime,
        simulate=True,
        history=body.history,
    )
    if image_bytes is not None:
        result["owner_forward_preview"] = (
            f"No WhatsApp real, esta foto ({len(image_bytes) // 1024 or 1} KB, {image_mime}) seria enviada para "
            f"{STUDIO_INFO['owner']} ({settings.owner_whatsapp_number or 'OWNER_WHATSAPP_NUMBER não definido'}) "
            f"para aprovação do orçamento."
        )
    return result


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


@app.post("/admin/owner/agenda-now", dependencies=[Depends(require_admin_key)])
async def send_owner_agenda_now() -> dict[str, bool]:
    sent = await send_daily_owner_agenda(settings, db, whatsapp_client, calendar=calendar_service)
    return {"sent": sent}


@app.get("/admin/overview", dependencies=[Depends(require_admin_key)])
async def admin_overview(
    start: str | None = Query(default=None, description="Data inicial YYYY-MM-DD (padrão: 1º dia do mês atual)"),
    end: str | None = Query(default=None, description="Data final YYYY-MM-DD (padrão: último dia do mês atual)"),
) -> dict[str, Any]:
    now_local = datetime.now(settings.tz)
    today = now_local.date()
    today_prefix = today.isoformat()

    last_day = py_calendar.monthrange(today.year, today.month)[1]
    default_start = today.replace(day=1)
    default_end = today.replace(day=last_day)

    try:
        period_start = date.fromisoformat(start) if start else default_start
        period_end = date.fromisoformat(end) if end else default_end
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Datas inválidas. Use o formato YYYY-MM-DD.") from exc

    if period_end < period_start:
        raise HTTPException(status_code=400, detail="A data final deve ser maior ou igual à data inicial.")

    stats = db.get_dashboard_stats(today_prefix=today_prefix)

    confirmed_appts = db.list_appointments(status="confirmed", limit=500)
    seen_event_ids = {str(a.get("calendar_event_id") or "") for a in confirmed_appts}
    upcoming_cutoff = (now_local - timedelta(hours=4)).isoformat()
    upcoming = [appt for appt in confirmed_appts if appt["start_iso"] >= upcoming_cutoff]

    # Compute bot appointments strictly within [period_start, period_end]
    period_start_iso = period_start.isoformat()
    period_end_iso = period_end.isoformat()
    period_confirmed = 0
    period_revenue = 0.0
    period_items: list[tuple[date, float]] = []
    for appt in confirmed_appts:
        appt_day = str(appt.get("start_iso") or "")[:10]
        if period_start_iso <= appt_day <= period_end_iso:
            price = float(appt.get("total_price") or 0.0)
            period_confirmed += 1
            period_revenue += price
            try:
                period_items.append((date.fromisoformat(appt_day), price))
            except ValueError:
                pass

    # Fetch manual Google Calendar events covering both the selected period and today/upcoming
    fetch_start = min(period_start, today)
    fetch_end = max(period_end, today + timedelta(days=14))
    manual_today = 0
    try:
        cal_events = calendar_service.list_events(fetch_start, fetch_end)
    except Exception:
        logger.exception("Erro ao ler eventos manuais do Google Agenda para o overview")
        cal_events = []

    for ev in cal_events:
        ev_id = str(ev.get("id") or "")
        if ev_id and ev_id in seen_event_ids:
            continue
        est = estimate_manual_event_revenue(ev.get("summary", ""), ev.get("description", ""))
        if not est["is_service_event"]:
            continue
        ev_start_iso = str(ev.get("start_iso") or "")
        ev_day = ev_start_iso[:10]
        if ev_day == today_prefix:
            manual_today += 1
        if period_start_iso <= ev_day <= period_end_iso:
            price = float(est["price"])
            period_confirmed += 1
            period_revenue += price
            try:
                period_items.append((date.fromisoformat(ev_day), price))
            except ValueError:
                pass
        if ev_start_iso >= upcoming_cutoff:
            upcoming.append(
                {
                    "calendar_event_id": ev_id,
                    "phone": "",
                    "customer_name": ev.get("summary") or "Agendamento manual",
                    "services": est["services"] or ["Agendamento manual"],
                    "total_price": est["price"],
                    "start_iso": ev_start_iso,
                    "end_iso": str(ev.get("end_iso") or ev_start_iso),
                    "status": "confirmed",
                    "source": "google_calendar",
                }
            )

    stats["today_appointments"] = int(stats["today_appointments"]) + manual_today
    stats["confirmed_appointments"] = period_confirmed
    stats["projected_revenue"] = round(period_revenue, 2)
    upcoming.sort(key=lambda x: x["start_iso"])

    # --- Spike 2: Movimento por Dia da Semana ---
    dow_short = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
    dow_full = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo"]
    dow_counts = [0] * 7
    dow_revenues = [0.0] * 7
    for item_day, item_price in period_items:
        wd = item_day.weekday()
        dow_counts[wd] += 1
        dow_revenues[wd] += item_price

    weekday_indices = list(range(6)) + ([6] if dow_counts[6] > 0 else [])
    weekday_stats = [
        {
            "weekday": wd,
            "label": dow_short[wd],
            "full_label": dow_full[wd],
            "count": dow_counts[wd],
            "revenue": round(dow_revenues[wd], 2),
        }
        for wd in weekday_indices
    ]

    # --- Spike 3: Evolução do Faturamento por Semana (ou dia se período <= 7 dias) ---
    total_days = (period_end - period_start).days + 1
    weekly_buckets: list[tuple[str, date, date]] = []
    if total_days <= 7:
        for offset in range(total_days):
            d = period_start + timedelta(days=offset)
            weekly_buckets.append((f"{dow_short[d.weekday()]} {d.strftime('%d')}", d, d))
    elif total_days <= 31:
        # Clean 4-week breakdown for any standard month (28-31 days)
        w1_end = min(period_start + timedelta(days=6), period_end)
        w2_start = min(period_start + timedelta(days=7), period_end)
        w2_end = min(period_start + timedelta(days=13), period_end)
        w3_start = min(period_start + timedelta(days=14), period_end)
        w3_end = min(period_start + timedelta(days=20), period_end)
        w4_start = min(period_start + timedelta(days=21), period_end)
        candidates = [
            ("Sem 1", period_start, w1_end),
            ("Sem 2", w2_start, w2_end),
            ("Sem 3", w3_start, w3_end),
            ("Sem 4", w4_start, period_end),
        ]
        seen_starts: set[date] = set()
        for lbl, b_start, b_end in candidates:
            if b_start <= b_end and b_start not in seen_starts:
                seen_starts.add(b_start)
                weekly_buckets.append((lbl, b_start, b_end))
    else:
        cursor = period_start
        idx = 1
        while cursor <= period_end:
            b_end = min(cursor + timedelta(days=6), period_end)
            weekly_buckets.append((f"Sem {idx}", cursor, b_end))
            cursor = b_end + timedelta(days=1)
            idx += 1

    weekly_stats = []
    for lbl, b_start, b_end in weekly_buckets:
        b_count = 0
        b_rev = 0.0
        for item_day, item_price in period_items:
            if b_start <= item_day <= b_end:
                b_count += 1
                b_rev += item_price
        if b_start == b_end:
            range_str = b_start.strftime("%d/%m")
        elif b_start.month == b_end.month:
            range_str = f"{b_start.strftime('%d')}–{b_end.strftime('%d/%m')}"
        else:
            range_str = f"{b_start.strftime('%d/%m')}–{b_end.strftime('%d/%m')}"
        weekly_stats.append(
            {
                "label": lbl,
                "range": range_str,
                "count": b_count,
                "revenue": round(b_rev, 2),
            }
        )

    saved_goal_raw = db.get_studio_settings().get("monthly_goal_brl")
    try:
        monthly_goal_brl = float(saved_goal_raw) if saved_goal_raw else 8000.0
    except (TypeError, ValueError):
        monthly_goal_brl = 8000.0

    avg_ticket = round(period_revenue / period_confirmed, 2) if period_confirmed > 0 else 0.0

    return {
        "now_iso": now_local.isoformat(),
        "timezone": settings.timezone,
        "period": {
            "start": period_start_iso,
            "end": period_end_iso,
        },
        "stats": stats,
        "analytics": {
            "weekdays": weekday_stats,
            "weekly": weekly_stats,
            "avg_ticket": avg_ticket,
            "monthly_goal_brl": round(monthly_goal_brl, 2),
        },
        "upcoming_appointments": upcoming[:8],
        "integrations": {
            "gemini_configured": bool(settings.gemini_api_key),
            "gemini_model": settings.gemini_model,
            "whatsapp_provider": settings.whatsapp_provider,
            "whatsapp_configured": settings.whatsapp_configured,
            "google_calendar_mode": "mock" if calendar_service.mock else "live",
            "google_calendar_id": calendar_service.calendar_id,
            "google_service_account_email": get_service_account_email(settings.google_service_account_file),
            "google_sheets_mode": "mock" if sheets_service.mock else "live",
            "google_sheets_tab": settings.google_sheets_tab_name,
            "google_sheets_url": sheets_service.spreadsheet_url,
            "scheduler_enabled": settings.enable_scheduler,
            "reminder_hours_before": settings.reminder_hours_before,
        },
        "catalog": _catalog_payload(),
    }


@app.get("/admin/catalog", dependencies=[Depends(require_admin_key)])
async def admin_catalog() -> dict[str, Any]:
    return _catalog_payload()


@app.post("/admin/services", dependencies=[Depends(require_admin_key)])
async def create_service(body: ServicePayload) -> dict[str, Any]:
    base_id = _slugify_service_id(body.id or body.name)
    service_id = base_id
    counter = 2
    while service_id in SERVICES:
        service_id = f"{base_id}_{counter}"
        counter += 1

    aliases = body.aliases or [body.name.strip().lower()]
    db.upsert_service(
        service_id=service_id,
        name=body.name.strip(),
        category=body.category.strip() or "geral",
        subcategory=body.subcategory.strip() or "Geral",
        duration_minutes=body.duration_minutes,
        price_brl=body.price_brl,
        price_type=body.price_type.strip() or "fixed",
        price_max_brl=body.price_max_brl,
        requires_photo_quote=body.requires_photo_quote,
        aliases=aliases,
    )
    apply_service_item(
        service_id=service_id,
        name=body.name.strip(),
        category=body.category.strip() or "geral",
        subcategory=body.subcategory.strip() or "Geral",
        duration_minutes=body.duration_minutes,
        price_brl=body.price_brl,
        price_type=body.price_type.strip() or "fixed",
        price_max_brl=body.price_max_brl,
        requires_photo_quote=body.requires_photo_quote,
        aliases=aliases,
    )
    return {"status": "created", "service_id": service_id, "catalog": _catalog_payload()}


@app.patch("/admin/services/{service_id}", dependencies=[Depends(require_admin_key)])
async def update_service(service_id: str, body: UpdateServiceRequest) -> dict[str, Any]:
    existing = SERVICES.get(service_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Serviço não encontrado.")

    new_name = body.name.strip() if body.name is not None and body.name.strip() else existing.name
    new_category = body.category.strip() if body.category is not None and body.category.strip() else existing.category
    new_subcategory = body.subcategory.strip() if body.subcategory is not None and body.subcategory.strip() else existing.subcategory
    new_duration = body.duration_minutes if body.duration_minutes is not None else existing.duration_minutes
    new_price = body.price_brl if body.price_brl is not None else existing.price_brl
    new_price_type = body.price_type.strip() if body.price_type is not None and body.price_type.strip() else existing.price_type
    new_price_max = body.price_max_brl if body.price_max_brl is not None else existing.price_max_brl
    if new_price_type != "range":
        new_price_max = None
    new_requires_photo = (
        body.requires_photo_quote if body.requires_photo_quote is not None else existing.requires_photo_quote
    )
    new_aliases = body.aliases if body.aliases is not None else list(existing.aliases)

    db.upsert_service(
        service_id=service_id,
        name=new_name,
        category=new_category,
        subcategory=new_subcategory,
        duration_minutes=new_duration,
        price_brl=new_price,
        price_type=new_price_type,
        price_max_brl=new_price_max,
        requires_photo_quote=new_requires_photo,
        aliases=new_aliases,
    )
    apply_service_item(
        service_id=service_id,
        name=new_name,
        category=new_category,
        subcategory=new_subcategory,
        duration_minutes=new_duration,
        price_brl=new_price,
        price_type=new_price_type,
        price_max_brl=new_price_max,
        requires_photo_quote=new_requires_photo,
        aliases=new_aliases,
    )
    return {"status": "updated", "service_id": service_id, "catalog": _catalog_payload()}


@app.get("/admin/quotes", dependencies=[Depends(require_admin_key)])
async def list_pending_quotes() -> list[dict[str, Any]]:
    return db.get_pending_owner_quotes()


@app.delete("/admin/services/{service_id}", dependencies=[Depends(require_admin_key)])
async def delete_service(service_id: str) -> dict[str, Any]:
    if service_id not in SERVICES:
        raise HTTPException(status_code=404, detail="Serviço não encontrado.")
    db.delete_service(service_id)
    remove_service_item(service_id)
    return {"status": "deleted", "service_id": service_id, "catalog": _catalog_payload()}


@app.patch("/admin/studio", dependencies=[Depends(require_admin_key)])
async def update_studio_settings(body: UpdateStudioRequest) -> dict[str, Any]:
    updates = body.model_dump(exclude_none=True)
    for time_key in ("open_time", "close_time"):
        if time_key in updates:
            raw = str(updates[time_key]).strip()
            parts = raw.split(":")
            if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
                raise HTTPException(status_code=400, detail=f"Horário inválido em {time_key}. Use HH:MM.")
            hh, mm = int(parts[0]), int(parts[1])
            if not (0 <= hh <= 23 and 0 <= mm <= 59):
                raise HTTPException(status_code=400, detail=f"Horário fora do intervalo em {time_key}.")
            updates[time_key] = f"{hh:02d}:{mm:02d}"

    try:
        apply_studio_info(updates)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Dados inválidos: {exc}") from exc

    persisted = {
        "name": STUDIO_INFO["name"],
        "owner": STUDIO_INFO["owner"],
        "address": STUDIO_INFO["address"],
        "instagram": STUDIO_INFO["instagram"],
        "parking": STUDIO_INFO["parking"],
        "payment_methods": STUDIO_INFO["payment_methods"],
        "open_days_label": STUDIO_INFO["open_days_label"],
        "open_time": STUDIO_INFO["open_time"].strftime("%H:%M"),
        "close_time": STUDIO_INFO["close_time"].strftime("%H:%M"),
        "open_weekdays": sorted(STUDIO_INFO["open_weekdays"]),
        "min_advance_hours": STUDIO_INFO["min_advance_hours"],
        "buffer_minutes": STUDIO_INFO["buffer_minutes"],
        "reminder_hours_before": STUDIO_INFO["reminder_hours_before"],
        "requires_deposit": STUDIO_INFO["requires_deposit"],
    }
    db.save_studio_settings(persisted)
    settings.reminder_hours_before = int(STUDIO_INFO["reminder_hours_before"])
    return {"status": "updated", "catalog": _catalog_payload()}


@app.patch("/admin/overview/goal", dependencies=[Depends(require_admin_key)])
async def update_monthly_goal(body: UpdateMonthlyGoalRequest) -> dict[str, Any]:
    goal_val = round(float(body.monthly_goal_brl), 2)
    db.save_studio_settings({"monthly_goal_brl": goal_val})
    return {"status": "updated", "monthly_goal_brl": goal_val}


@app.patch("/admin/integrations/google-calendar", dependencies=[Depends(require_admin_key)])
async def update_google_calendar_integration(body: UpdateGoogleCalendarRequest) -> dict[str, Any]:
    clean_id = body.calendar_id.strip()
    if not clean_id or any(ch.isspace() for ch in clean_id):
        raise HTTPException(
            status_code=400,
            detail="Informe um e-mail ou ID de agenda válido (sem espaços).",
        )
    if clean_id.lower() == "primary":
        clean_id = "primary"
    else:
        local, sep, domain = clean_id.partition("@")
        if not sep or not local or "." not in domain or domain.startswith(".") or domain.endswith("."):
            raise HTTPException(
                status_code=400,
                detail="Informe um e-mail válido do Google Agenda (ex.: nome@gmail.com) ou 'primary'.",
            )

    db.save_studio_settings({"google_calendar_id": clean_id})
    settings.google_calendar_id = clean_id
    calendar_service.set_calendar_id(clean_id)
    logger.info("Google Calendar ID atualizado via painel para: %s", clean_id)
    return {
        "status": "updated",
        "google_calendar_id": calendar_service.calendar_id,
        "google_calendar_mode": "mock" if calendar_service.mock else "live",
    }


@app.get("/admin/contacts/summary", dependencies=[Depends(require_admin_key)])
async def list_contacts_summary() -> list[dict[str, Any]]:
    return db.list_contacts_with_last_message()


@app.get("/admin/contacts/{phone}/messages", dependencies=[Depends(require_admin_key)])
async def get_contact_messages(phone: str, limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    return {
        "contact": db.get_contact(phone),
        "messages": db.get_recent_messages(phone, limit=limit),
        "appointments": db.get_customer_appointments(phone, only_confirmed=False),
    }


@app.patch("/admin/contacts/{phone}", dependencies=[Depends(require_admin_key)])
async def update_contact(phone: str, body: UpdateContactRequest) -> dict[str, Any]:
    if body.funnel_stage is not None and body.funnel_stage not in FUNNEL_STAGES:
        raise HTTPException(status_code=400, detail=f"Etapa inválida. Use: {', '.join(FUNNEL_STAGES)}")
    updated = db.update_contact_stage(
        phone,
        funnel_stage=body.funnel_stage,
        notes=body.notes,
        name=body.name,
    )
    if body.funnel_stage == "Atendimento humano":
        updated = db.set_handoff(phone, active=True, reason="Movido para Atendimento humano pelo painel.")
    try:
        sheets_service.upsert_customer(
            phone=phone,
            name=updated.get("name", ""),
            funnel_stage=updated.get("funnel_stage", ""),
            services=updated.get("last_services", ""),
            total_value=float(updated.get("last_total_value") or 0.0),
            notes=updated.get("notes", ""),
        )
    except Exception:
        logger.exception("Erro ao sincronizar atualização de %s no Google Sheets", phone)
    return {"status": "updated", "contact": updated}


@app.post("/admin/contacts/{phone}/handoff", dependencies=[Depends(require_admin_key)])
async def pause_ai_for_contact(phone: str, body: HandoffRequest) -> dict[str, Any]:
    updated = db.set_handoff(phone, active=True, reason=body.reason)
    db.update_contact_stage(phone, funnel_stage="Atendimento humano")
    return {"status": "paused", "contact": updated}


@app.get("/admin/appointments", dependencies=[Depends(require_admin_key)])
async def list_admin_appointments(
    status: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
) -> list[dict[str, Any]]:
    return db.list_appointments(status=status or None, limit=limit)


@app.get("/admin/slots", dependencies=[Depends(require_admin_key)])
async def get_available_slots(
    target_date: str = Query(..., description="Data no formato YYYY-MM-DD"),
    services: str = Query(..., description="IDs ou nomes separados por vírgula"),
    exclude_event_id: str | None = Query(default=None),
) -> dict[str, Any]:
    try:
        parsed_date = date.fromisoformat(target_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Data inválida. Use YYYY-MM-DD.") from exc

    raw_services = [s.strip() for s in services.split(",") if s.strip()]
    resolved, unknown = resolve_services(raw_services)
    if unknown or not resolved:
        raise HTTPException(status_code=400, detail=f"Serviço(s) inválido(s): {', '.join(unknown) or 'nenhum'}")

    summary = summarize_services(resolved)
    try:
        slots = calendar_service.list_available_slots(
            parsed_date,
            summary["total_minutes"],
            exclude_event_id=exclude_event_id,
        )
    except Exception as exc:
        logger.exception("Erro ao consultar horários no Google Agenda")
        raise HTTPException(status_code=502, detail=f"Erro ao consultar Google Agenda: {exc}") from exc

    return {
        "date": target_date,
        "summary": summary,
        "slots": [
            {
                "start_iso": s.isoformat(),
                "end_iso": e.isoformat(),
                "label": s.strftime("%H:%M"),
                "range_label": f"{s.strftime('%H:%M')} - {e.strftime('%H:%M')}",
            }
            for s, e in slots
        ],
    }


@app.post("/admin/appointments", dependencies=[Depends(require_admin_key)])
async def create_admin_appointment(body: CreateAppointmentRequest) -> dict[str, Any]:
    resolved, unknown = resolve_services(body.services)
    if unknown or not resolved:
        raise HTTPException(status_code=400, detail=f"Serviço(s) inválido(s): {', '.join(unknown) or 'nenhum'}")

    summary = summarize_services(resolved)
    start_dt = _parse_iso_dt(body.start_iso)

    if not body.force:
        try:
            available, reason = calendar_service.is_slot_available(start_dt, summary["total_minutes"])
        except Exception as exc:
            logger.exception("Erro ao validar horário no Google Agenda")
            raise HTTPException(status_code=502, detail=f"Erro ao validar horário no Google Agenda: {exc}") from exc
        if not available:
            raise HTTPException(status_code=409, detail=reason)

    try:
        event = calendar_service.create_event(
            customer_name=body.customer_name.strip(),
            phone=body.phone.strip(),
            services=summary["service_names"],
            total_price_label=summary["total_price_label"],
            start_dt=start_dt,
            duration_minutes=summary["total_minutes"],
        )
    except Exception as exc:
        logger.exception("Erro ao criar evento no Google Agenda")
        raise HTTPException(status_code=502, detail=f"Erro ao criar evento no Google Agenda: {exc}") from exc

    saved = db.save_appointment(
        calendar_event_id=event["event_id"],
        phone=body.phone.strip(),
        customer_name=body.customer_name.strip(),
        services=summary["service_names"],
        total_minutes=summary["total_minutes"],
        total_price=summary["total_price"],
        start_iso=event["start_iso"],
        end_iso=event["end_iso"],
    )
    services_str = " + ".join(summary["service_names"])
    db.upsert_contact(
        phone=body.phone.strip(),
        name=body.customer_name.strip(),
        funnel_stage="Agendado",
        notes=body.notes.strip() or None,
        last_services=services_str,
        last_total_value=summary["total_price"],
    )
    try:
        sheets_service.upsert_customer(
            phone=body.phone.strip(),
            name=body.customer_name.strip(),
            funnel_stage="Agendado",
            services=services_str,
            total_value=summary["total_price"],
            appointment_dt_str=start_dt.strftime("%d/%m/%Y %H:%M"),
            status="Confirmado",
            notes=body.notes.strip(),
        )
    except Exception:
        logger.exception("Erro ao sincronizar agendamento no Google Sheets")

    return {"status": "created", "appointment": saved, "html_link": event.get("html_link", "")}


@app.patch("/admin/appointments/{event_id}", dependencies=[Depends(require_admin_key)])
async def reschedule_admin_appointment(event_id: str, body: RescheduleAppointmentRequest) -> dict[str, Any]:
    existing = db.get_appointment_by_event_id(event_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Agendamento não encontrado no banco local.")

    new_start = _parse_iso_dt(body.start_iso)
    duration = int(existing["total_minutes"])

    if not body.force:
        try:
            available, reason = calendar_service.is_slot_available(new_start, duration, exclude_event_id=event_id)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Erro ao validar horário no Google Agenda: {exc}") from exc
        if not available:
            raise HTTPException(status_code=409, detail=reason)

    try:
        updated_ev = calendar_service.update_event_time(event_id, new_start, duration)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Erro ao reagendar no Google Agenda: {exc}") from exc

    db.update_appointment_time(event_id, updated_ev["start_iso"], updated_ev["end_iso"])
    try:
        sheets_service.upsert_customer(
            phone=existing["phone"],
            name=existing.get("customer_name", ""),
            funnel_stage="Agendado",
            services=" + ".join(existing.get("services", [])),
            total_value=float(existing.get("total_price") or 0.0),
            appointment_dt_str=new_start.strftime("%d/%m/%Y %H:%M"),
            status="Reagendado",
        )
    except Exception:
        logger.exception("Erro ao sincronizar reagendamento no Google Sheets")

    return {"status": "rescheduled", "appointment": db.get_appointment_by_event_id(event_id)}


@app.delete("/admin/appointments/{event_id}", dependencies=[Depends(require_admin_key)])
async def cancel_admin_appointment(event_id: str) -> dict[str, Any]:
    existing = db.get_appointment_by_event_id(event_id)
    try:
        calendar_service.delete_event(event_id)
    except Exception as exc:
        logger.warning("Aviso ao remover evento %s do Google Agenda: %s", event_id, exc)

    if existing:
        db.cancel_appointment(event_id)
        db.update_contact_stage(existing["phone"], funnel_stage="Cancelado")
        try:
            sheets_service.upsert_customer(
                phone=existing["phone"],
                name=existing.get("customer_name", ""),
                funnel_stage="Cancelado",
                services=" + ".join(existing.get("services", [])),
                total_value=float(existing.get("total_price") or 0.0),
                status="Cancelado",
            )
        except Exception:
            logger.exception("Erro ao sincronizar cancelamento no Google Sheets")

    return {"status": "cancelled", "event_id": event_id}


@app.get("/admin/calendar/events", dependencies=[Depends(require_admin_key)])
async def list_calendar_events(
    start: str = Query(..., description="Data inicial YYYY-MM-DD"),
    end: str = Query(..., description="Data final YYYY-MM-DD"),
) -> dict[str, Any]:
    try:
        start_date = date.fromisoformat(start)
        end_date = date.fromisoformat(end)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Datas inválidas. Use YYYY-MM-DD.") from exc

    if (end_date - start_date).days > 62:
        raise HTTPException(status_code=400, detail="Intervalo máximo de 62 dias.")

    try:
        events = calendar_service.list_events(start_date, end_date)
    except Exception as exc:
        logger.exception("Erro ao listar eventos do Google Agenda")
        return {
            "mode": "mock" if calendar_service.mock else "error",
            "error": str(exc),
            "events": [],
        }

    return {
        "mode": "mock" if calendar_service.mock else "live",
        "calendar_id": calendar_service.calendar_id,
        "events": events,
    }


@app.get("/admin/sheets/customers", dependencies=[Depends(require_admin_key)])
async def list_sheets_customers() -> dict[str, Any]:
    try:
        return sheets_service.list_customers()
    except Exception as exc:
        logger.exception("Erro ao ler dados do Google Sheets")
        return {
            "mode": "error",
            "error": str(exc),
            "tab_name": settings.google_sheets_tab_name,
            "spreadsheet_url": sheets_service.spreadsheet_url,
            "headers": [],
            "rows": [],
        }
