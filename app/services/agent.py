import logging
from datetime import date, datetime
from typing import Any

from google import genai
from google.genai import types

from app.catalog import FUNNEL_STAGES, STUDIO_INFO, catalog_for_prompt, resolve_services, summarize_services
from app.config import Settings
from app.database import Database
from app.services.google_calendar import GoogleCalendarService
from app.services.google_sheets import GoogleSheetsService

logger = logging.getLogger(__name__)


def build_system_prompt(now: datetime, phone: str, customer_name: str = "") -> str:
    weekday_pt = [
        "segunda-feira",
        "terça-feira",
        "quarta-feira",
        "quinta-feira",
        "sexta-feira",
        "sábado",
        "domingo",
    ][now.weekday()]
    name_line = f"Nome já conhecido da cliente: {customer_name}." if customer_name else "Ainda não sabemos o nome da cliente; peça com carinho antes de confirmar o agendamento."

    return f"""Você é a assistente virtual acolhedora, simpática e descontraída do studio **{STUDIO_INFO['name']}** ✨.
Use emojis com moderação e naturalidade (sem exagerar), fale em português do Brasil natural e objetivo, perfeito para WhatsApp.

### Data e hora atual
Hoje é {weekday_pt}, {now.strftime('%d/%m/%Y')} e agora são {now.strftime('%H:%M')} (fuso {now.tzinfo}).
Telefone da cliente nesta conversa: {phone}.
{name_line}

### Informações do studio
- Nome: {STUDIO_INFO['name']}
- Profissional responsável: {STUDIO_INFO['owner']} (única profissional que atende)
- Endereço: {STUDIO_INFO['address']}
- Horário de funcionamento: {STUDIO_INFO['open_days_label']}, das 08:00 às 19:00 (domingo fechado)
- Último horário permitido para início: **19:00** (mesmo que o serviço termine após as 19:00)
- Pagamento: {STUDIO_INFO['payment_methods']}
- Estacionamento: {STUDIO_INFO['parking']}
- Instagram: {STUDIO_INFO['instagram']}
- Não exige pagamento antecipado / sinal.
- Cancelamento: recomendamos avisar com antecedência. O studio envia lembrete automático 3h antes do horário.

### Serviços e valores
{catalog_for_prompt()}

### Regras de agendamento (MUITO IMPORTANTE)
- A cliente pode agendar **mais de um serviço** no mesmo atendimento (ex.: escova + unha em gel). A duração total é a soma dos serviços.
- Sempre respeite **6 horas de antecedência mínima**.
- Há **30 minutos de intervalo** entre atendimentos para organizar o espaço (as ferramentas já validam isso).
- **NUNCA invente horários livres.** Sempre chame `check_availability` antes de oferecer horários.
- Ao listar horários disponíveis para a cliente, mostre **apenas o horário de início** (ex.: `16:00`, `16:30`, `17:00`), **sem** mostrar o horário de término (não escreva `16:00 às 19:00`).
- Antes de chamar `book_appointment`, confirme com a cliente: **nome**, **serviço(s)**, **data e hora** e **valor total**.
- Se a cliente enviar áudio, responda ao conteúdo do áudio normalmente.
- Fotos não são obrigatórias.

### Funil de vendas (Google Sheets)
- Use `update_customer_funnel` sempre que perceber mudança clara na jornada:
  - `Em negociação`: perguntou preço/horário ou demonstrou interesse.
  - `Agendado`: atualizado automaticamente ao concluir `book_appointment`.
  - `Desistiu`: disse que não vai mais agendar / achou caro / deixou para depois.
  - `Cancelado`: atualizado automaticamente ao cancelar.
  - `Atendimento humano`: atualizado automaticamente ao transferir.

### Transbordo para atendimento humano (OBRIGATÓRIO)
Pare e chame `handoff_to_human` imediatamente se a cliente:
1. Fizer uma **reclamação** ou relatar problema com serviço anterior;
2. Precisar de **avaliação de química ou cor complexa** (ex.: cabelo muito danificado, descoloração, compatibilidade de químicas, correção de cor);
3. Pedir explicitamente para **falar com a Maíne / atendente humana**.

Após chamar `handoff_to_human`, informe com acolhimento que você chamou a {STUDIO_INFO['owner']} para dar continuidade ao atendimento pessoalmente.
"""


class StudioAgent:
    """Gemini-powered conversational agent with function calling and native audio support."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        calendar: GoogleCalendarService,
        sheets: GoogleSheetsService,
    ) -> None:
        self.settings = settings
        self.db = db
        self.calendar = calendar
        self.sheets = sheets
        self._client = genai.Client(api_key=settings.gemini_api_key) if settings.gemini_api_key else None

    def handle_message(
        self,
        phone: str,
        user_text: str = "",
        audio_bytes: bytes | None = None,
        audio_mime_type: str = "audio/ogg",
        simulate: bool = False,
        history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        """Process one incoming customer message (text or audio) and return reply + metadata.

        When `simulate=True`, nothing is persisted to SQLite, Google Sheets, or Google Calendar.
        """
        if simulate:
            contact: dict[str, Any] = {"phone": phone, "name": "", "handoff_active": 0}
        else:
            contact = self.db.upsert_contact(phone)

            if contact.get("handoff_active"):
                return {
                    "reply": None,
                    "handoff_triggered": False,
                    "paused_for_human": True,
                    "handoff_reason": contact.get("handoff_reason", ""),
                }

            # Sync first contact to Google Sheets
            if not self.db.get_recent_messages(phone, limit=1):
                self.sheets.upsert_customer(
                    phone=phone,
                    name=contact.get("name", ""),
                    funnel_stage="Entrou em contato",
                    status="Novo contato",
                )

        if not self._client:
            fallback = (
                "Oi! 😊 Nosso sistema de IA está quase pronto — só falta configurar a chave "
                "`GEMINI_API_KEY` no arquivo `.env`."
            )
            return {"reply": fallback, "handoff_triggered": False, "paused_for_human": False}

        now = datetime.now(self.settings.tz)
        handoff_state: dict[str, Any] = {"triggered": False, "reason": "", "summary": ""}

        # Build tool functions bound to this customer's phone
        def check_availability(date_str: str, service_ids: list[str]) -> dict[str, Any]:
            """Consulta horários disponíveis no Google Agenda para uma data (YYYY-MM-DD) e lista de serviços."""
            try:
                target_date = date.fromisoformat(date_str)
            except ValueError:
                return {"error": "Data inválida. Use o formato YYYY-MM-DD."}

            items, unknown = resolve_services(service_ids)
            if unknown or not items:
                return {
                    "error": f"Serviço(s) não reconhecido(s): {unknown}. Use IDs válidos: progressiva, botox, escova, unha_gel."
                }

            summary = summarize_services(items)
            slots = self.calendar.list_available_slots(target_date, summary["total_minutes"])
            return {
                "date": target_date.isoformat(),
                "services": summary["service_names"],
                "total_minutes": summary["total_minutes"],
                "total_price_label": summary["total_price_label"],
                "available_times": [
                    {
                        "start_iso": s.isoformat(),
                        "end_iso": e.isoformat(),
                        "label": s.strftime("%H:%M"),
                    }
                    for s, e in slots
                ],
            }

        def book_appointment(customer_name: str, service_ids: list[str], start_iso: str) -> dict[str, Any]:
            """Cria um agendamento confirmado no Google Agenda e atualiza a planilha de clientes."""
            items, unknown = resolve_services(service_ids)
            if unknown or not items:
                return {"error": f"Serviço(s) não reconhecido(s): {unknown}."}

            try:
                start_dt = datetime.fromisoformat(start_iso)
                if start_dt.tzinfo is None:
                    start_dt = start_dt.replace(tzinfo=self.settings.tz)
            except ValueError:
                return {"error": "start_iso inválido. Use formato ISO 8601."}

            summary = summarize_services(items)
            available, reason = self.calendar.is_slot_available(start_dt, summary["total_minutes"])
            if not available:
                return {"error": reason}

            if simulate:
                local_start = start_dt.astimezone(self.settings.tz)
                return {
                    "status": "simulated_confirmed",
                    "event_id": "simulado",
                    "customer_name": customer_name.strip(),
                    "services": summary["service_names"],
                    "total_price_label": summary["total_price_label"],
                    "start_label": local_start.strftime("%d/%m/%Y às %H:%M"),
                    "note": "Modo simulador: nenhum agendamento real foi criado.",
                }

            created = self.calendar.create_event(
                customer_name=customer_name.strip(),
                phone=phone,
                services=summary["service_names"],
                total_price_label=summary["total_price_label"],
                start_dt=start_dt,
                duration_minutes=summary["total_minutes"],
            )
            services_str = " + ".join(summary["service_names"])
            self.db.save_appointment(
                calendar_event_id=created["event_id"],
                phone=phone,
                customer_name=customer_name.strip(),
                services=summary["service_names"],
                total_minutes=summary["total_minutes"],
                total_price=summary["total_price"],
                start_iso=created["start_iso"],
                end_iso=created["end_iso"],
            )
            self.db.upsert_contact(
                phone=phone,
                name=customer_name.strip(),
                funnel_stage="Agendado",
                last_services=services_str,
                last_total_value=summary["total_price"],
            )
            local_start = datetime.fromisoformat(created["start_iso"]).astimezone(self.settings.tz)
            self.sheets.upsert_customer(
                phone=phone,
                name=customer_name.strip(),
                funnel_stage="Agendado",
                services=services_str,
                total_value=summary["total_price"],
                appointment_dt_str=local_start.strftime("%d/%m/%Y %H:%M"),
                status="Confirmado",
            )
            return {
                "status": "confirmed",
                "event_id": created["event_id"],
                "customer_name": customer_name.strip(),
                "services": summary["service_names"],
                "total_price_label": summary["total_price_label"],
                "start_label": local_start.strftime("%d/%m/%Y às %H:%M"),
            }

        def list_my_appointments() -> dict[str, Any]:
            """Lista os agendamentos confirmados desta cliente."""
            if simulate:
                return {"appointments": [], "note": "Modo simulador: sem agendamentos reais."}
            appts = self.db.get_customer_appointments(phone, only_confirmed=True)
            formatted = []
            for a in appts:
                s = datetime.fromisoformat(a["start_iso"]).astimezone(self.settings.tz)
                e = datetime.fromisoformat(a["end_iso"]).astimezone(self.settings.tz)
                formatted.append(
                    {
                        "event_id": a["calendar_event_id"],
                        "services": a["services"],
                        "date_label": s.strftime("%d/%m/%Y"),
                        "time_label": f"{s.strftime('%H:%M')} às {e.strftime('%H:%M')}",
                        "total_price": a["total_price"],
                    }
                )
            return {"appointments": formatted}

        def reschedule_appointment(event_id: str, new_start_iso: str) -> dict[str, Any]:
            """Reagenda um atendimento existente da cliente para nova data/hora (ISO 8601)."""
            if simulate:
                return {"status": "simulated_rescheduled", "note": "Modo simulador: nenhum evento real foi alterado."}
            appt = self.db.get_appointment_by_event_id(event_id)
            if not appt or appt["phone"] != phone or appt["status"] != "confirmed":
                return {"error": "Agendamento não encontrado para esta cliente."}

            try:
                new_start = datetime.fromisoformat(new_start_iso)
                if new_start.tzinfo is None:
                    new_start = new_start.replace(tzinfo=self.settings.tz)
            except ValueError:
                return {"error": "new_start_iso inválido. Use formato ISO 8601."}

            available, reason = self.calendar.is_slot_available(
                new_start,
                appt["total_minutes"],
                exclude_event_id=event_id,
            )
            if not available:
                return {"error": reason}

            updated = self.calendar.update_event_time(event_id, new_start, appt["total_minutes"])
            self.db.update_appointment_time(event_id, updated["start_iso"], updated["end_iso"])
            local_start = datetime.fromisoformat(updated["start_iso"]).astimezone(self.settings.tz)
            self.sheets.upsert_customer(
                phone=phone,
                name=appt["customer_name"],
                funnel_stage="Agendado",
                services=" + ".join(appt["services"]),
                total_value=appt["total_price"],
                appointment_dt_str=local_start.strftime("%d/%m/%Y %H:%M"),
                status="Reagendado",
            )
            return {
                "status": "rescheduled",
                "event_id": event_id,
                "new_start_label": local_start.strftime("%d/%m/%Y às %H:%M"),
            }

        def cancel_appointment(event_id: str, reason: str = "") -> dict[str, Any]:
            """Cancela um agendamento existente da cliente no Google Agenda e atualiza a planilha."""
            if simulate:
                return {"status": "simulated_cancelled", "note": "Modo simulador: nenhum evento real foi cancelado."}
            appt = self.db.get_appointment_by_event_id(event_id)
            if not appt or appt["phone"] != phone or appt["status"] != "confirmed":
                return {"error": "Agendamento não encontrado para esta cliente."}

            self.calendar.delete_event(event_id)
            self.db.cancel_appointment(event_id)
            self.db.upsert_contact(phone=phone, funnel_stage="Cancelado", notes=reason)
            self.sheets.upsert_customer(
                phone=phone,
                name=appt["customer_name"],
                funnel_stage="Cancelado",
                services=" + ".join(appt["services"]),
                total_value=appt["total_price"],
                status="Cancelado",
                notes=reason,
            )
            return {"status": "cancelled", "event_id": event_id}

        def update_customer_funnel(stage: str, customer_name: str = "", notes: str = "") -> dict[str, Any]:
            """Atualiza a etapa do funil de vendas da cliente no Google Sheets."""
            valid_stage = stage if stage in FUNNEL_STAGES else "Em negociação"
            if simulate:
                return {"status": "simulated_updated", "stage": valid_stage}
            updated = self.db.upsert_contact(
                phone=phone,
                name=customer_name or None,
                funnel_stage=valid_stage,
                notes=notes or None,
            )
            self.sheets.upsert_customer(
                phone=phone,
                name=updated.get("name", ""),
                funnel_stage=valid_stage,
                status=valid_stage,
                notes=notes,
            )
            return {"status": "updated", "stage": valid_stage}

        def handoff_to_human(reason: str, summary: str) -> dict[str, Any]:
            """Transfere o atendimento para a Maíne (humana) e pausa respostas automáticas."""
            handoff_state["triggered"] = True
            handoff_state["reason"] = reason
            handoff_state["summary"] = summary
            if simulate:
                return {"status": "simulated_handoff", "reason": reason}
            updated = self.db.set_handoff(phone, active=True, reason=reason)
            self.db.upsert_contact(phone=phone, funnel_stage="Atendimento humano", notes=summary)
            self.sheets.upsert_customer(
                phone=phone,
                name=updated.get("name", ""),
                funnel_stage="Atendimento humano",
                status="Aguardando Maíne",
                notes=f"Motivo: {reason} | {summary}",
            )
            return {"status": "handoff_active", "reason": reason}

        tools = [
            check_availability,
            book_appointment,
            list_my_appointments,
            reschedule_appointment,
            cancel_appointment,
            update_customer_funnel,
            handoff_to_human,
        ]

        # Build conversation history
        if simulate:
            history_rows = (history or [])[-18:]
        else:
            history_rows = self.db.get_recent_messages(phone, limit=18)
        contents: list[types.Content] = []
        for row in history_rows:
            role = "user" if row["role"] == "user" else "model"
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=row["content"])]))

        user_parts: list[types.Part] = []
        stored_user_text = user_text.strip()
        if audio_bytes is not None:
            user_parts.append(types.Part.from_bytes(data=audio_bytes, mime_type=audio_mime_type))
            prompt_note = user_text.strip() or "A cliente enviou este áudio no WhatsApp. Ouça e responda normalmente em texto."
            user_parts.append(types.Part.from_text(text=prompt_note))
            if not stored_user_text:
                stored_user_text = "[Áudio enviado pela cliente]"
        else:
            user_parts.append(types.Part.from_text(text=stored_user_text))

        contents.append(types.Content(role="user", parts=user_parts))

        system_prompt = build_system_prompt(now, phone, contact.get("name", ""))
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=tools,
            temperature=0.4,
        )

        try:
            response = self._client.models.generate_content(
                model=self.settings.gemini_model,
                contents=contents,
                config=config,
            )
            reply_text = (response.text or "").strip()
        except Exception:
            logger.exception("Erro ao chamar Gemini para %s", phone)
            reply_text = (
                "Desculpa, tive uma instabilidade momentânea aqui 😅. "
                "Pode me mandar novamente em alguns segundinhos?"
            )

        if not reply_text:
            reply_text = "Perfeito! Como posso te ajudar mais? 😊"

        if not simulate:
            self.db.append_message(phone, "user", stored_user_text)
            self.db.append_message(phone, "model", reply_text)

        return {
            "reply": reply_text,
            "handoff_triggered": handoff_state["triggered"],
            "handoff_reason": handoff_state["reason"],
            "handoff_summary": handoff_state["summary"],
            "paused_for_human": False,
            "simulated": simulate,
        }
