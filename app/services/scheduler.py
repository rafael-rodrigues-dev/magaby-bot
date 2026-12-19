import asyncio
import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.catalog import STUDIO_INFO
from app.config import Settings
from app.database import Database
from app.services.whatsapp import WhatsAppClient

logger = logging.getLogger(__name__)


async def send_due_reminders(settings: Settings, db: Database, whatsapp: WhatsAppClient) -> int:
    """Send WhatsApp reminders for appointments starting within the configured reminder window."""
    now = datetime.now(settings.tz)
    target_hours = settings.reminder_hours_before
    # Window: e.g., between 2h40m and 3h15m before start
    min_lead = timedelta(hours=target_hours) - timedelta(minutes=20)
    max_lead = timedelta(hours=target_hours) + timedelta(minutes=15)

    sent_count = 0
    for appt in db.get_pending_reminders():
        try:
            start_dt = datetime.fromisoformat(appt["start_iso"]).astimezone(settings.tz)
        except ValueError:
            continue

        lead = start_dt - now
        if lead < timedelta(0):
            # Already passed, skip
            continue
        if min_lead <= lead <= max_lead:
            services_str = " + ".join(appt["services"])
            name = appt.get("customer_name") or "linda"
            msg = (
                f"Oi, {name}! ✨ Passando para lembrar do seu horário no *{STUDIO_INFO['name']}* "
                f"hoje às *{start_dt.strftime('%H:%M')}*!\n\n"
                f"💆‍♀️ Serviço(s): {services_str}\n"
                f"📍 Endereço: {STUDIO_INFO['address']} ({STUDIO_INFO['parking']})\n\n"
                f"Se precisar reagendar ou cancelar, é só me avisar por aqui. Te esperamos! 💖"
            )
            try:
                await whatsapp.send_text(appt["phone"], msg)
                db.mark_reminder_sent(appt["calendar_event_id"])
                sent_count += 1
                logger.info("Lembrete 3h enviado para %s (evento %s)", appt["phone"], appt["calendar_event_id"])
            except Exception:
                logger.exception("Falha ao enviar lembrete para %s", appt["phone"])
            await asyncio.sleep(0.2)

    return sent_count


def create_scheduler(settings: Settings, db: Database, whatsapp: WhatsAppClient) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=settings.tz)
    scheduler.add_job(
        send_due_reminders,
        "interval",
        minutes=settings.reminder_check_interval_minutes,
        args=[settings, db, whatsapp],
        id="magaby_reminders",
        replace_existing=True,
    )
    return scheduler
