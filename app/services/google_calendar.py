import logging
import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

from googleapiclient.discovery import build

from app.catalog import STUDIO_INFO
from app.config import Settings
from app.services.google_auth import load_service_account_credentials

logger = logging.getLogger(__name__)


def compute_available_slots(
    target_date: date,
    duration_minutes: int,
    busy_intervals: list[tuple[datetime, datetime]],
    now: datetime,
    step_minutes: int = 30,
) -> list[tuple[datetime, datetime]]:
    """Pure slot-calculation helper (easy to unit test).

    Rules enforced:
    - Studio open Monday-Saturday (0..5), closed Sunday (6).
    - Last allowed start time is 19:00 (services may end after 19:00).
    - Minimum advance notice: 6 hours from `now`.
    - Buffer: 30 minutes before and after every existing event.
    """
    if target_date.weekday() not in STUDIO_INFO["open_weekdays"]:
        return []

    tz = now.tzinfo
    open_dt = datetime.combine(target_date, STUDIO_INFO["open_time"], tzinfo=tz)
    close_dt = datetime.combine(target_date, STUDIO_INFO["close_time"], tzinfo=tz)
    min_start = now + timedelta(hours=STUDIO_INFO["min_advance_hours"])
    buffer_delta = timedelta(minutes=STUDIO_INFO["buffer_minutes"])
    duration_delta = timedelta(minutes=duration_minutes)

    expanded_busy = [(s - buffer_delta, e + buffer_delta) for s, e in busy_intervals]

    slots: list[tuple[datetime, datetime]] = []
    cursor = open_dt
    while cursor <= close_dt:
        candidate_end = cursor + duration_delta
        if cursor >= min_start:
            overlaps = any(cursor < b_end and candidate_end > b_start for b_start, b_end in expanded_busy)
            if not overlaps:
                slots.append((cursor, candidate_end))
        cursor += timedelta(minutes=step_minutes)
    return slots


class GoogleCalendarService:
    """Manages Maíne's single Google Calendar via Service Account."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.calendar_id = settings.google_calendar_id
        self.tz = settings.tz
        self.mock = settings.mock_google
        self._service: Any | None = None
        self._mock_events: dict[str, dict[str, Any]] = {}

    def set_calendar_id(self, calendar_id: str) -> None:
        clean = calendar_id.strip()
        self.calendar_id = clean
        self.settings.google_calendar_id = clean

    def _get_service(self):
        if self._service is None:
            creds = load_service_account_credentials(self.settings.google_service_account_file)
            self._service = build("calendar", "v3", credentials=creds, cache_discovery=False)
        return self._service

    def _parse_event_dt(self, dt_obj: dict[str, Any]) -> datetime:
        if "dateTime" in dt_obj:
            return datetime.fromisoformat(dt_obj["dateTime"].replace("Z", "+00:00")).astimezone(self.tz)
        # All-day event
        d = date.fromisoformat(dt_obj["date"])
        return datetime.combine(d, time(0, 0), tzinfo=self.tz)

    def get_busy_intervals(self, target_date: date, exclude_event_id: str | None = None) -> list[tuple[datetime, datetime]]:
        day_start = datetime.combine(target_date, time(0, 0), tzinfo=self.tz)
        day_end = datetime.combine(target_date, time(23, 59, 59), tzinfo=self.tz)

        if self.mock:
            intervals: list[tuple[datetime, datetime]] = []
            for ev_id, ev in self._mock_events.items():
                if exclude_event_id and ev_id == exclude_event_id:
                    continue
                if ev["start"] < day_end and ev["end"] > day_start:
                    intervals.append((ev["start"], ev["end"]))
            return intervals

        service = self._get_service()
        result = (
            service.events()
            .list(
                calendarId=self.calendar_id,
                timeMin=day_start.isoformat(),
                timeMax=day_end.isoformat(),
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )
        intervals = []
        for item in result.get("items", []):
            if item.get("status") == "cancelled":
                continue
            if exclude_event_id and item.get("id") == exclude_event_id:
                continue
            # Respect Google Calendar's "Free / Disponível" flag
            if item.get("transparency") == "transparent":
                continue
            # All-day banners (e.g. "Férias Mayara", "Aniversário") should not block the entire day
            # unless explicitly marked as a studio block/closure
            if "date" in item.get("start", {}) and "dateTime" not in item.get("start", {}):
                summary_low = str(item.get("summary") or "").strip().lower()
                blocking_markers = ("[bloqueio]", "folga", "fechado", "não atendo", "nao atendo", "sem atendimento")
                if not any(m in summary_low for m in blocking_markers):
                    continue
            start_dt = self._parse_event_dt(item["start"])
            end_dt = self._parse_event_dt(item["end"])
            intervals.append((start_dt, end_dt))
        return intervals

    def list_available_slots(
        self,
        target_date: date,
        duration_minutes: int,
        exclude_event_id: str | None = None,
    ) -> list[tuple[datetime, datetime]]:
        now = datetime.now(self.tz)
        busy = self.get_busy_intervals(target_date, exclude_event_id=exclude_event_id)
        return compute_available_slots(target_date, duration_minutes, busy, now)

    def is_slot_available(
        self,
        start_dt: datetime,
        duration_minutes: int,
        exclude_event_id: str | None = None,
    ) -> tuple[bool, str]:
        local_start = start_dt.astimezone(self.tz)
        local_end = local_start + timedelta(minutes=duration_minutes)
        now = datetime.now(self.tz)

        if local_start.weekday() not in STUDIO_INFO["open_weekdays"]:
            return False, "O studio não funciona aos domingos. Atendemos de segunda a sábado, das 08:00 às 19:00."

        open_dt = datetime.combine(local_start.date(), STUDIO_INFO["open_time"], tzinfo=self.tz)
        close_dt = datetime.combine(local_start.date(), STUDIO_INFO["close_time"], tzinfo=self.tz)
        if local_start < open_dt or local_start > close_dt:
            return False, "O horário de início deve ser entre 08:00 e 19:00 (19:00 é o último horário permitido para início)."

        min_start = now + timedelta(hours=STUDIO_INFO["min_advance_hours"])
        if local_start < min_start:
            return False, f"Precisamos de pelo menos {STUDIO_INFO['min_advance_hours']} horas de antecedência para agendar."

        buffer_delta = timedelta(minutes=STUDIO_INFO["buffer_minutes"])
        busy = self.get_busy_intervals(local_start.date(), exclude_event_id=exclude_event_id)
        for b_start, b_end in busy:
            if local_start < (b_end + buffer_delta) and local_end > (b_start - buffer_delta):
                return False, "Esse horário conflita com outro atendimento (ou com o intervalo de 30 minutos de preparação)."

        return True, "ok"

    def create_event(
        self,
        customer_name: str,
        phone: str,
        services: list[str],
        total_price_label: str,
        start_dt: datetime,
        duration_minutes: int,
    ) -> dict[str, Any]:
        local_start = start_dt.astimezone(self.tz)
        local_end = local_start + timedelta(minutes=duration_minutes)
        services_str = " + ".join(services)
        summary = f"{customer_name} - {services_str}"
        description = (
            f"Cliente: {customer_name}\n"
            f"Telefone: {phone}\n"
            f"Serviço(s): {services_str}\n"
            f"Valor estimado: {total_price_label}\n"
            f"Profissional: {STUDIO_INFO['owner']}\n"
            f"Agendado via WhatsApp ({STUDIO_INFO['name']})"
        )

        if self.mock:
            ev_id = f"mock_{uuid.uuid4().hex[:10]}"
            self._mock_events[ev_id] = {
                "id": ev_id,
                "summary": summary,
                "description": description,
                "start": local_start,
                "end": local_end,
            }
            logger.info("[MOCK CALENDAR] Evento criado: %s (%s - %s)", summary, local_start, local_end)
            return {
                "event_id": ev_id,
                "start_iso": local_start.isoformat(),
                "end_iso": local_end.isoformat(),
                "html_link": "",
            }

        service = self._get_service()
        body = {
            "summary": summary,
            "location": STUDIO_INFO["address"],
            "description": description,
            "start": {"dateTime": local_start.isoformat(), "timeZone": self.settings.timezone},
            "end": {"dateTime": local_end.isoformat(), "timeZone": self.settings.timezone},
        }
        created = service.events().insert(calendarId=self.calendar_id, body=body).execute()
        return {
            "event_id": created["id"],
            "start_iso": local_start.isoformat(),
            "end_iso": local_end.isoformat(),
            "html_link": created.get("htmlLink", ""),
        }

    def update_event_time(self, event_id: str, new_start_dt: datetime, duration_minutes: int) -> dict[str, Any]:
        local_start = new_start_dt.astimezone(self.tz)
        local_end = local_start + timedelta(minutes=duration_minutes)

        if self.mock:
            if event_id in self._mock_events:
                self._mock_events[event_id]["start"] = local_start
                self._mock_events[event_id]["end"] = local_end
            logger.info("[MOCK CALENDAR] Evento reagendado: %s -> %s", event_id, local_start)
            return {"event_id": event_id, "start_iso": local_start.isoformat(), "end_iso": local_end.isoformat()}

        service = self._get_service()
        body = {
            "start": {"dateTime": local_start.isoformat(), "timeZone": self.settings.timezone},
            "end": {"dateTime": local_end.isoformat(), "timeZone": self.settings.timezone},
        }
        service.events().patch(calendarId=self.calendar_id, eventId=event_id, body=body).execute()
        return {"event_id": event_id, "start_iso": local_start.isoformat(), "end_iso": local_end.isoformat()}

    def delete_event(self, event_id: str) -> None:
        if self.mock:
            self._mock_events.pop(event_id, None)
            logger.info("[MOCK CALENDAR] Evento removido: %s", event_id)
            return

        service = self._get_service()
        service.events().delete(calendarId=self.calendar_id, eventId=event_id).execute()

    def create_block_event(
        self,
        title: str,
        start_dt: datetime,
        end_dt: datetime,
        reason: str = "",
    ) -> dict[str, Any]:
        """Create a blocking event in Google Calendar so no client can book in this interval."""
        local_start = start_dt.astimezone(self.tz)
        local_end = end_dt.astimezone(self.tz)
        summary = f"[BLOQUEIO] {title.strip() or 'Indisponível'}"
        description = f"Bloqueio solicitado pela proprietária ({STUDIO_INFO['owner']})."
        if reason.strip():
            description += f"\nMotivo: {reason.strip()}"

        if self.mock:
            ev_id = f"block_{uuid.uuid4().hex[:10]}"
            self._mock_events[ev_id] = {
                "id": ev_id,
                "summary": summary,
                "description": description,
                "start": local_start,
                "end": local_end,
            }
            logger.info("[MOCK CALENDAR] Bloqueio criado: %s (%s - %s)", summary, local_start, local_end)
            return {
                "event_id": ev_id,
                "summary": summary,
                "start_iso": local_start.isoformat(),
                "end_iso": local_end.isoformat(),
            }

        service = self._get_service()
        body = {
            "summary": summary,
            "description": description,
            "start": {"dateTime": local_start.isoformat(), "timeZone": self.settings.timezone},
            "end": {"dateTime": local_end.isoformat(), "timeZone": self.settings.timezone},
        }
        created = service.events().insert(calendarId=self.calendar_id, body=body).execute()
        return {
            "event_id": created["id"],
            "summary": summary,
            "start_iso": local_start.isoformat(),
            "end_iso": local_end.isoformat(),
        }

    def list_events(self, start_date: date, end_date: date) -> list[dict[str, Any]]:
        """List calendar events between start_date and end_date (inclusive)."""
        range_start = datetime.combine(start_date, time(0, 0), tzinfo=self.tz)
        range_end = datetime.combine(end_date, time(23, 59, 59), tzinfo=self.tz)

        if self.mock:
            events: list[dict[str, Any]] = []
            for ev in self._mock_events.values():
                if ev["start"] < range_end and ev["end"] > range_start:
                    events.append(
                        {
                            "id": ev["id"],
                            "summary": ev.get("summary", "Sem título"),
                            "description": ev.get("description", ""),
                            "start_iso": ev["start"].isoformat(),
                            "end_iso": ev["end"].isoformat(),
                            "html_link": "",
                            "source": "mock",
                        }
                    )
            events.sort(key=lambda x: x["start_iso"])
            return events

        service = self._get_service()
        result = (
            service.events()
            .list(
                calendarId=self.calendar_id,
                timeMin=range_start.isoformat(),
                timeMax=range_end.isoformat(),
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )
        events = []
        for item in result.get("items", []):
            if item.get("status") == "cancelled":
                continue
            start_dt = self._parse_event_dt(item["start"])
            end_dt = self._parse_event_dt(item["end"])
            events.append(
                {
                    "id": item.get("id", ""),
                    "summary": item.get("summary", "Sem título"),
                    "description": item.get("description", ""),
                    "location": item.get("location", ""),
                    "start_iso": start_dt.isoformat(),
                    "end_iso": end_dt.isoformat(),
                    "html_link": item.get("htmlLink", ""),
                    "source": "google_calendar",
                }
            )
        return events
