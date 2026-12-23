import asyncio
import logging
from datetime import date, datetime, timedelta
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.catalog import STUDIO_INFO, estimate_manual_event_revenue, format_brl
from app.config import Settings
from app.database import Database
from app.services.whatsapp import WhatsAppClient

logger = logging.getLogger(__name__)

WEEKDAYS_PT = [
    "Segunda-feira",
    "Terça-feira",
    "Quarta-feira",
    "Quinta-feira",
    "Sexta-feira",
    "Sábado",
    "Domingo",
]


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


def build_daily_owner_agenda_message(
    settings: Settings,
    db: Database,
    calendar: Any | None = None,
    target_date: date | None = None,
) -> str:
    """Build the 08:00 daily agenda summary message addressed cordially to the salon owner."""
    day = target_date or datetime.now(settings.tz).date()
    day_prefix = day.isoformat()
    weekday_label = WEEKDAYS_PT[day.weekday()]

    items: list[tuple[datetime, str]] = []
    seen_ids: set[str] = set()
    appt_count = 0
    total_revenue = 0.0

    for appt in db.list_appointments(status="confirmed", limit=300):
        if not str(appt.get("start_iso", "")).startswith(day_prefix):
            continue
        try:
            start_dt = datetime.fromisoformat(appt["start_iso"]).astimezone(settings.tz)
            end_dt = datetime.fromisoformat(appt["end_iso"]).astimezone(settings.tz)
        except ValueError:
            continue
        seen_ids.add(str(appt.get("calendar_event_id") or ""))
        appt_count += 1
        price = float(appt.get("total_price") or 0.0)
        total_revenue += price
        services_str = " + ".join(appt.get("services") or [])
        name = appt.get("customer_name") or appt.get("phone") or "Cliente"
        line = f"• *{start_dt.strftime('%H:%M')}–{end_dt.strftime('%H:%M')}* — {name} | {services_str} ({format_brl(price)})"
        items.append((start_dt, line))

    if calendar is not None:
        try:
            cal_events = calendar.list_events(day, day)
        except Exception:
            logger.exception("Erro ao ler eventos do Google Agenda para resumo diário da dona")
            cal_events = []
        for ev in cal_events:
            ev_id = str(ev.get("id") or "")
            if ev_id and ev_id in seen_ids:
                continue
            try:
                start_dt = datetime.fromisoformat(ev["start_iso"]).astimezone(settings.tz)
                end_dt = datetime.fromisoformat(ev["end_iso"]).astimezone(settings.tz)
            except (KeyError, ValueError):
                continue
            summary = str(ev.get("summary") or "Compromisso").strip()
            description = str(ev.get("description") or "").strip()
            if summary.upper().startswith("[BLOQUEIO]"):
                line = f"• *{start_dt.strftime('%H:%M')}–{end_dt.strftime('%H:%M')}* — 🔒 {summary}"
            else:
                est = estimate_manual_event_revenue(summary, description)
                if est["is_service_event"]:
                    appt_count += 1
                    price = float(est["price"])
                    total_revenue += price
                    line = f"• *{start_dt.strftime('%H:%M')}–{end_dt.strftime('%H:%M')}* — 📌 {summary} ({format_brl(price)})"
                else:
                    line = f"• *{start_dt.strftime('%H:%M')}–{end_dt.strftime('%H:%M')}* — 📌 {summary}"
            items.append((start_dt, line))

    items.sort(key=lambda pair: pair[0])

    header = f"Bom dia, chefinha! ☀️✨\n\n📅 *Agenda de hoje ({weekday_label}, {day.strftime('%d/%m/%Y')}):*\n"
    if not items:
        return (
            f"{header}\n"
            f"Hoje ainda não temos agendamentos confirmados na agenda.\n\n"
            f"Se quiser bloquear algum horário ou precisar de qualquer ajuste, é só me chamar por aqui, chefinha! 💖"
        )

    lines_block = "\n".join(line for _, line in items)
    footer = ""
    if appt_count > 0:
        footer = f"\n\n📊 Total: *{appt_count} atendimento(s)* · Receita prevista: *{format_brl(total_revenue)}*"

    return (
        f"{header}\n"
        f"{lines_block}"
        f"{footer}\n\n"
        f"Se precisar bloquear algum horário ou ajustar algo hoje, é só me avisar por aqui, chefinha! 💖"
    )


async def send_daily_owner_agenda(
    settings: Settings,
    db: Database,
    whatsapp: WhatsAppClient,
    calendar: Any | None = None,
) -> bool:
    """Send the daily 08:00 agenda summary to the configured salon owner WhatsApp number."""
    owner_phone = (settings.owner_whatsapp_number or "").strip()
    if not owner_phone:
        logger.warning("OWNER_WHATSAPP_NUMBER não configurado; resumo diário das 08:00 não enviado.")
        return False

    msg = build_daily_owner_agenda_message(settings, db, calendar=calendar)
    try:
        await whatsapp.send_text(owner_phone, msg)
        logger.info("Resumo diário das 08:00 enviado para a proprietária (%s).", owner_phone)
        return True
    except Exception:
        logger.exception("Falha ao enviar resumo diário das 08:00 para %s", owner_phone)
        return False


def create_scheduler(
    settings: Settings,
    db: Database,
    whatsapp: WhatsAppClient,
    calendar: Any | None = None,
) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=settings.tz)
    scheduler.add_job(
        send_due_reminders,
        "interval",
        minutes=settings.reminder_check_interval_minutes,
        args=[settings, db, whatsapp],
        id="magaby_reminders",
        replace_existing=True,
    )
    scheduler.add_job(
        send_daily_owner_agenda,
        CronTrigger(hour=8, minute=0, timezone=settings.tz),
        args=[settings, db, whatsapp, calendar],
        id="magaby_daily_owner_agenda",
        replace_existing=True,
    )
    return scheduler
