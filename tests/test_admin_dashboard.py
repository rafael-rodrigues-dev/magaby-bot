from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app import main
from app.database import Database
from app.services.google_calendar import GoogleCalendarService
from app.services.google_sheets import GoogleSheetsService

TZ = ZoneInfo("America/Sao_Paulo")


def test_dashboard_html_and_static_assets():
    client = TestClient(main.app)
    res = client.get("/")
    assert res.status_code == 200
    assert "Magaby Beauty" in res.text
    assert "/static/app.js" in res.text
    assert "viewport-fit=cover" in res.text
    assert "apple-mobile-web-app-capable" in res.text
    assert "/static/apple-touch-icon.png" in res.text
    assert "/static/logo.png" in res.text
    assert "/static/manifest.webmanifest" in res.text
    assert 'id="mobile-tabbar"' in res.text

    css = client.get("/static/styles.css")
    assert css.status_code == 200
    assert "safe-area-inset-bottom" in css.text
    js = client.get("/static/app.js")
    assert js.status_code == 200
    manifest = client.get("/static/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.json()["display"] == "standalone"
    icon = client.get("/static/apple-touch-icon.png")
    assert icon.status_code == 200
    assert icon.content.startswith(b"\x89PNG")
    logo = client.get("/static/logo.png")
    assert logo.status_code == 200
    assert logo.content.startswith(b"\x89PNG")
    assert client.get("/apple-touch-icon.png").status_code == 200
    assert client.get("/apple-touch-icon-precomposed.png").status_code == 200
    assert client.get("/manifest.webmanifest").status_code == 200


def test_admin_overview_and_appointments_flow(tmp_path, monkeypatch):
    test_db = Database(str(tmp_path / "test_magaby.db"))
    monkeypatch.setattr(main, "db", test_db)

    orig_cal_mock = main.calendar_service.mock
    orig_sheets_mock = main.sheets_service.mock
    monkeypatch.setattr(main.calendar_service, "mock", True)
    monkeypatch.setattr(main.sheets_service, "mock", True)

    client = TestClient(main.app)
    headers = {"x-api-key": main.settings.admin_api_key}

    # Unauthenticated request must fail
    assert client.get("/admin/overview").status_code == 401

    # Overview
    ov = client.get("/admin/overview", headers=headers)
    assert ov.status_code == 200
    data = ov.json()
    assert data["stats"]["confirmed_appointments"] == 0
    assert len(data["catalog"]["services"]) == 25

    # Find next weekday (not Sunday)
    target = date.today() + timedelta(days=2)
    if target.weekday() == 6:
        target += timedelta(days=1)

    slots_res = client.get(
        f"/admin/slots?target_date={target.isoformat()}&services=escova",
        headers=headers,
    )
    assert slots_res.status_code == 200
    slots = slots_res.json()["slots"]
    assert len(slots) > 0

    # Create appointment
    create_res = client.post(
        "/admin/appointments",
        headers=headers,
        json={
            "customer_name": "Carla Teste",
            "phone": "5511988887777",
            "services": ["escova"],
            "start_iso": slots[0]["start_iso"],
            "notes": "Teste automatizado",
        },
    )
    assert create_res.status_code == 200
    event_id = create_res.json()["appointment"]["calendar_event_id"]

    # List calendar events (mock)
    cal_res = client.get(
        f"/admin/calendar/events?start={target.isoformat()}&end={target.isoformat()}",
        headers=headers,
    )
    assert cal_res.status_code == 200
    assert len(cal_res.json()["events"]) == 1

    # Update contact stage
    patch_contact = client.patch(
        "/admin/contacts/5511988887777",
        headers=headers,
        json={"funnel_stage": "Em negociação", "notes": "Retornar amanhã"},
    )
    assert patch_contact.status_code == 200
    assert patch_contact.json()["contact"]["funnel_stage"] == "Em negociação"

    # Cancel appointment
    del_res = client.delete(f"/admin/appointments/{event_id}", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["status"] == "cancelled"

    # Sheets mock read
    sheets_res = client.get("/admin/sheets/customers", headers=headers)
    assert sheets_res.status_code == 200
    assert sheets_res.json()["mode"] == "mock"

    # Restore not strictly needed because of monkeypatch, keep clean
    assert orig_cal_mock is not None or orig_sheets_mock is not None


def test_simulate_does_not_persist_to_db(tmp_path, monkeypatch):
    test_db = Database(str(tmp_path / "sim_magaby.db"))
    monkeypatch.setattr(main, "db", test_db)
    monkeypatch.setattr(main.studio_agent, "db", test_db)

    client = TestClient(main.app)
    headers = {"x-api-key": main.settings.admin_api_key}

    res = client.post(
        "/admin/simulate",
        headers=headers,
        json={"phone": "5511977776666", "message": "Oi, quanto custa a escova?", "history": []},
    )
    assert res.status_code == 200
    assert test_db.list_contacts() == []
    assert test_db.get_recent_messages("5511977776666") == []
    assert test_db.list_appointments() == []


def test_services_and_studio_crud_sync(tmp_path, monkeypatch):
    from app import catalog

    orig_services = dict(catalog.SERVICES)
    orig_studio = dict(catalog.STUDIO_INFO)
    orig_reminder = main.settings.reminder_hours_before

    test_db = Database(str(tmp_path / "catalog_magaby.db"))
    monkeypatch.setattr(main, "db", test_db)
    catalog.sync_catalog_from_db(test_db)

    client = TestClient(main.app)
    headers = {"x-api-key": main.settings.admin_api_key}

    try:
        # Create service
        create_res = client.post(
            "/admin/services",
            headers=headers,
            json={
                "name": "Hidratação Capilar",
                "category": "cabelo",
                "duration_minutes": 90,
                "price_brl": 85.0,
                "aliases": ["hidratacao", "hidratação"],
            },
        )
        assert create_res.status_code == 200
        svc_id = create_res.json()["service_id"]
        assert svc_id in catalog.SERVICES
        assert catalog.SERVICES[svc_id].price_brl == 85.0
        assert "Hidratação Capilar" in catalog.catalog_for_prompt()

        # Update price and duration
        patch_res = client.patch(
            f"/admin/services/{svc_id}",
            headers=headers,
            json={"price_brl": 99.5, "duration_minutes": 120},
        )
        assert patch_res.status_code == 200
        assert catalog.SERVICES[svc_id].price_brl == 99.5
        assert catalog.SERVICES[svc_id].duration_minutes == 120

        # Delete service
        del_res = client.delete(f"/admin/services/{svc_id}", headers=headers)
        assert del_res.status_code == 200
        assert svc_id not in catalog.SERVICES

        # Update studio info
        studio_res = client.patch(
            "/admin/studio",
            headers=headers,
            json={
                "address": "Rua Nova, 123",
                "min_advance_hours": 4,
                "buffer_minutes": 20,
                "reminder_hours_before": 2,
                "open_weekdays": [0, 1, 2, 3, 4],
            },
        )
        assert studio_res.status_code == 200
        assert catalog.STUDIO_INFO["address"] == "Rua Nova, 123"
        assert catalog.STUDIO_INFO["min_advance_hours"] == 4
        assert catalog.STUDIO_INFO["buffer_minutes"] == 20
        assert catalog.STUDIO_INFO["open_days_label"] == "Segunda a Sexta"
        assert main.settings.reminder_hours_before == 2
    finally:
        catalog.SERVICES.clear()
        catalog.SERVICES.update(orig_services)
        catalog.STUDIO_INFO.clear()
        catalog.STUDIO_INFO.update(orig_studio)
        main.settings.reminder_hours_before = orig_reminder


def test_photo_quote_end_to_end_owner_flow(tmp_path, monkeypatch):
    test_db = Database(str(tmp_path / "quote_magaby.db"))
    monkeypatch.setattr(main, "db", test_db)
    monkeypatch.setattr(main.studio_agent, "db", test_db)
    monkeypatch.setattr(main.sheets_service, "mock", True)
    monkeypatch.setattr(main.settings, "owner_whatsapp_number", "5512997720122")

    # Parsing and phone matching helpers
    assert main._is_owner_phone("5512997720122") is True
    assert main._is_owner_phone("551297720122") is True  # Brazil 9th digit variation
    assert main._is_owner_phone("5511988887777") is False
    assert main._parse_owner_quote_reply("#4 R$ 165,50 cabelo bem longo") == (4, 165.5, "cabelo bem longo")
    assert main._parse_owner_quote_reply("150") == (None, 150.0, "")

    sent_texts: list[tuple[str, str]] = []
    sent_images: list[tuple[str, bytes, str, str]] = []

    async def fake_download(_data):
        return b"fake-jpeg-bytes", "image/jpeg"

    async def fake_send_text(to, body):
        sent_texts.append((to, body))
        return {"ok": True}

    async def fake_send_image(to, image_bytes, mime_type="image/jpeg", caption=""):
        sent_images.append((to, image_bytes, mime_type, caption))
        return {"ok": True}

    monkeypatch.setattr(main.evolution_client, "download_media_from_message", fake_download)
    monkeypatch.setattr(main.evolution_client, "send_text", fake_send_text)
    monkeypatch.setattr(main.evolution_client, "send_image", fake_send_image)

    # 1. Customer already requested Progressiva Sem Formol (awaiting_photo)
    quote = test_db.create_or_update_quote_request(
        phone="5512988881111",
        services=["Progressiva Sem Formol"],
        customer_name="Mariana Silva",
        notes="Cabelo médio",
        status="awaiting_photo",
    )

    client = TestClient(main.app)

    # 2. Customer sends hair photo via Evolution webhook
    img_res = client.post(
        "/webhook/evolution",
        json={
            "event": "messages.upsert",
            "data": {
                "key": {"id": "msg_img_1", "fromMe": False, "remoteJid": "5512988881111@s.whatsapp.net"},
                "pushName": "Mariana Silva",
                "message": {"imageMessage": {"caption": "Segue a foto do meu cabelo", "mimetype": "image/jpeg"}},
            },
        },
    )
    assert img_res.status_code == 200
    assert img_res.json()["status"] == "quote_photo_forwarded"
    assert len(sent_images) == 1
    assert sent_images[0][0] == "5512997720122"
    assert sent_images[0][1] == b"fake-jpeg-bytes"
    assert "Progressiva Sem Formol" in sent_images[0][3]
    assert f"#{quote['id']}" in sent_images[0][3]
    # Customer got acknowledgment
    assert any(to == "5512988881111" and "Recebi sua foto" in txt for to, txt in sent_texts)

    # 3. Owner replies with the quoted price
    owner_res = client.post(
        "/webhook/evolution",
        json={
            "event": "messages.upsert",
            "data": {
                "key": {"id": "msg_owner_1", "fromMe": False, "remoteJid": "5512997720122@s.whatsapp.net"},
                "pushName": "Maíne",
                "message": {"conversation": f"#{quote['id']} 165 cabelo volumoso"},
            },
        },
    )
    assert owner_res.status_code == 200
    assert owner_res.json()["status"] == "owner_quote_replied"

    updated_quote = test_db.get_quote_by_id(quote["id"])
    assert updated_quote["status"] == "quoted"
    assert updated_quote["quoted_price"] == 165.0
    assert updated_quote["owner_notes"] == "cabelo volumoso"

    # Customer received the approved quote price and owner received confirmation
    assert any(to == "5512988881111" and "R$ 165,00" in txt for to, txt in sent_texts)
    assert any(to == "5512997720122" and "repassado" in txt for to, txt in sent_texts)


def test_update_google_calendar_integration_persists(tmp_path, monkeypatch):
    test_db = Database(str(tmp_path / "gcal_magaby.db"))
    monkeypatch.setattr(main, "db", test_db)
    orig_settings_cal = main.settings.google_calendar_id
    orig_service_cal = main.calendar_service.calendar_id

    client = TestClient(main.app)
    headers = {"x-api-key": main.settings.admin_api_key}

    try:
        # Invalid email must be rejected
        bad = client.patch(
            "/admin/integrations/google-calendar",
            headers=headers,
            json={"calendar_id": "email-invalido"},
        )
        assert bad.status_code == 400

        # Valid email updates live settings, service, overview, and persists in DB
        ok = client.patch(
            "/admin/integrations/google-calendar",
            headers=headers,
            json={"calendar_id": "maine.nova@gmail.com"},
        )
        assert ok.status_code == 200
        assert ok.json()["google_calendar_id"] == "maine.nova@gmail.com"
        assert main.calendar_service.calendar_id == "maine.nova@gmail.com"
        assert test_db.get_studio_settings()["google_calendar_id"] == "maine.nova@gmail.com"

        ov = client.get("/admin/overview", headers=headers)
        assert ov.status_code == 200
        assert ov.json()["integrations"]["google_calendar_id"] == "maine.nova@gmail.com"
    finally:
        main.settings.google_calendar_id = orig_settings_cal
        main.calendar_service.set_calendar_id(orig_service_cal)


def test_daily_owner_agenda_and_owner_security(tmp_path, monkeypatch):
    import asyncio
    from app.services.scheduler import build_daily_owner_agenda_message, create_scheduler, send_daily_owner_agenda

    test_db = Database(str(tmp_path / "owner_magaby.db"))
    monkeypatch.setattr(main, "db", test_db)
    monkeypatch.setattr(main.studio_agent, "db", test_db)
    monkeypatch.setattr(main.calendar_service, "mock", True)
    monkeypatch.setattr(main.settings, "owner_whatsapp_number", "5512981944949")

    # 1. Scheduler registers 08:00 daily job
    sched = create_scheduler(main.settings, test_db, main.evolution_client, calendar=main.calendar_service)
    job = sched.get_job("magaby_daily_owner_agenda")
    assert job is not None
    assert "hour='8'" in str(job.trigger) and "minute='0'" in str(job.trigger)

    # 2. Daily agenda message addresses owner as "chefinha" and lists today's appointments
    today = datetime.now(TZ).date()
    start_dt = datetime(today.year, today.month, today.day, 10, 0, tzinfo=TZ)
    end_dt = datetime(today.year, today.month, today.day, 11, 0, tzinfo=TZ)
    test_db.save_appointment(
        calendar_event_id="evt_morning_1",
        phone="5511999991111",
        customer_name="Beatriz Costa",
        services=["Hidratação"],
        total_minutes=60,
        total_price=75.0,
        start_iso=start_dt.isoformat(),
        end_iso=end_dt.isoformat(),
    )
    msg = build_daily_owner_agenda_message(main.settings, test_db, calendar=main.calendar_service, target_date=today)
    assert "Bom dia, chefinha!" in msg
    assert "Beatriz Costa" in msg
    assert "R$ 75,00" in msg

    sent_messages: list[tuple[str, str]] = []

    class FakeWA:
        async def send_text(self, to: str, body: str):
            sent_messages.append((to, body))
            return {"ok": True}

    ok = asyncio.run(send_daily_owner_agenda(main.settings, test_db, FakeWA(), calendar=main.calendar_service))
    assert ok is True
    assert len(sent_messages) == 1
    assert sent_messages[0][0] == "5512981944949"
    assert "Bom dia, chefinha!" in sent_messages[0][1]

    # 3. Blocking a time slot prevents clients from booking inside that interval
    future_day = date.today() + timedelta(days=3)
    if future_day.weekday() == 6:
        future_day += timedelta(days=1)
    blk_start = datetime(future_day.year, future_day.month, future_day.day, 14, 0, tzinfo=TZ)
    blk_end = datetime(future_day.year, future_day.month, future_day.day, 18, 0, tzinfo=TZ)
    main.calendar_service.create_block_event("Compromisso pessoal", blk_start, blk_end, reason="Médico")
    avail, _ = main.calendar_service.is_slot_available(
        datetime(future_day.year, future_day.month, future_day.day, 15, 0, tzinfo=TZ),
        60,
    )
    assert avail is False

    # 4. Security guard: non-owner number is strictly rejected by handle_owner_message
    denied = main.studio_agent.handle_owner_message("5511988887777", "Bloqueia minha agenda amanhã")
    assert denied["authorized"] is False
    assert "autorizado" in denied["reply"].lower()

    # 5. Owner prompt explicitly grants encaixe/booking permission
    from app.services.agent import build_owner_system_prompt
    owner_prompt = build_owner_system_prompt(datetime.now(TZ), "5512981944949")
    assert "book_owner_appointment" in owner_prompt
    assert "encaixe" in owner_prompt.lower()


def test_manual_calendar_events_revenue_in_overview_and_daily_agenda(tmp_path, monkeypatch):
    from app.catalog import estimate_manual_event_revenue
    from app.services.scheduler import build_daily_owner_agenda_message

    # 1. Hybrid parser unit checks
    assert estimate_manual_event_revenue("Ana - Progressiva R$ 220,00")["price"] == 220.0
    assert estimate_manual_event_revenue("Sabrina progressiva 160,00")["price"] == 160.0
    assert estimate_manual_event_revenue("Adriana ret de raiz 20,00")["price"] == 20.0
    assert estimate_manual_event_revenue("Carla - Escova + Hidratação")["price"] == 115.0
    assert estimate_manual_event_revenue("Júlia - Progressiva sem formol")["price"] == 140.0
    assert estimate_manual_event_revenue("[BLOQUEIO] Médico")["is_service_event"] is False
    assert estimate_manual_event_revenue("Almoço com família")["is_service_event"] is False
    assert estimate_manual_event_revenue("Pagar Iuri 460,00")["is_service_event"] is False
    assert estimate_manual_event_revenue("Pagar aluguel R$ 1200,00")["is_service_event"] is False
    assert estimate_manual_event_revenue("Boleto internet 110,00")["is_service_event"] is False
    assert estimate_manual_event_revenue("Iuri 460,00")["is_service_event"] is False
    # Real-world edge cases: explicit total, discount 'ficou'/'de X por Y', 1-decimal typo, no-show, package 2/3 & 3/3
    assert estimate_manual_event_revenue("Paloma botox 110,00 + corte 30,00 (total 140,00)")["price"] == 140.0
    assert estimate_manual_event_revenue('Luana 280,00 progressiva (230,00) + Corte (50,00) Dei desconto, ficou 250,00')["price"] == 250.0
    assert estimate_manual_event_revenue("Tia Patricia progressiva (dei desconto de 130,00 por 100,00)")["price"] == 100.0
    assert estimate_manual_event_revenue("Flávia progressiva raiz 120,0")["price"] == 120.0
    assert estimate_manual_event_revenue("Aninha cronograma 1/3 170,00 ( Não veio)")["is_service_event"] is False
    assert estimate_manual_event_revenue("Flávia retoque de raiz e cronograma 3/3")["price"] == 70.0
    assert estimate_manual_event_revenue("Ana cronograma 3/3")["price"] == 0.0
    assert estimate_manual_event_revenue("Dani Melo cronograma 3/3 56,66")["price"] == 56.66

    # 2. Overview & 08:00 daily agenda sum both bot appointments and manual Google Calendar events
    test_db = Database(str(tmp_path / "manual_rev.db"))
    monkeypatch.setattr(main, "db", test_db)
    monkeypatch.setattr(main.calendar_service, "mock", True)

    today = datetime.now(TZ).date()
    t1_start = datetime(today.year, today.month, today.day, 9, 0, tzinfo=TZ)
    t1_end = datetime(today.year, today.month, today.day, 10, 0, tzinfo=TZ)
    test_db.save_appointment(
        calendar_event_id="bot_evt_1",
        phone="5511999990001",
        customer_name="Cliente Bot",
        services=["Hidratação"],
        total_minutes=60,
        total_price=75.0,
        start_iso=t1_start.isoformat(),
        end_iso=t1_end.isoformat(),
    )

    fake_manual_events = [
        {
            "id": "manual_1",
            "summary": "Ana - Progressiva R$ 200",
            "description": "",
            "start_iso": datetime(today.year, today.month, today.day, 14, 0, tzinfo=TZ).isoformat(),
            "end_iso": datetime(today.year, today.month, today.day, 17, 0, tzinfo=TZ).isoformat(),
        },
        {
            "id": "manual_2",
            "summary": "Paula - Fibra de Vidro",
            "description": "",
            "start_iso": datetime(today.year, today.month, today.day, 17, 30, tzinfo=TZ).isoformat(),
            "end_iso": datetime(today.year, today.month, today.day, 19, 30, tzinfo=TZ).isoformat(),
        },
        {
            "id": "personal_1",
            "summary": "Dentista",
            "description": "",
            "start_iso": datetime(today.year, today.month, today.day, 12, 0, tzinfo=TZ).isoformat(),
            "end_iso": datetime(today.year, today.month, today.day, 13, 0, tzinfo=TZ).isoformat(),
        },
    ]
    monkeypatch.setattr(main.calendar_service, "list_events", lambda _s, _e: fake_manual_events)

    client = TestClient(main.app)
    headers = {"x-api-key": main.settings.admin_api_key}
    ov = client.get("/admin/overview", headers=headers)
    assert ov.status_code == 200
    payload = ov.json()
    assert payload["period"]["start"] == today.replace(day=1).isoformat()
    stats = payload["stats"]
    # 75 (bot) + 200 (manual explicit) + 130 (manual catalog Fibra de Vidro) = 405.00; Dentista ignored
    assert stats["today_appointments"] == 3
    assert stats["confirmed_appointments"] == 3
    assert stats["projected_revenue"] == 405.0

    # Analytics payload (Spike 2 weekdays + Spike 3 weekly + goal)
    analytics = payload["analytics"]
    assert len(analytics["weekdays"]) >= 6
    assert sum(d["count"] for d in analytics["weekdays"]) == 3
    assert round(sum(d["revenue"] for d in analytics["weekdays"]), 2) == 405.0
    assert len(analytics["weekly"]) == 4
    assert round(sum(w["revenue"] for w in analytics["weekly"]), 2) == 405.0
    assert analytics["avg_ticket"] == 135.0
    assert analytics["monthly_goal_brl"] == 8000.0

    # Updating monthly goal persists in SQLite
    goal_res = client.patch("/admin/overview/goal", headers=headers, json={"monthly_goal_brl": 10000})
    assert goal_res.status_code == 200
    assert goal_res.json()["monthly_goal_brl"] == 10000.0
    ov2 = client.get("/admin/overview", headers=headers)
    assert ov2.json()["analytics"]["monthly_goal_brl"] == 10000.0

    # Custom date filter excluding today returns 0 for that empty range
    empty_day = (today + timedelta(days=20)).isoformat()
    ov_empty = client.get(f"/admin/overview?start={empty_day}&end={empty_day}", headers=headers)
    assert ov_empty.status_code == 200
    assert ov_empty.json()["stats"]["confirmed_appointments"] == 0
    assert ov_empty.json()["stats"]["projected_revenue"] == 0.0

    msg = build_daily_owner_agenda_message(main.settings, test_db, calendar=main.calendar_service, target_date=today)
    assert "R$ 405,00" in msg
    assert "3 atendimento(s)" in msg
    assert "Ana - Progressiva R$ 200 (R$ 200,00)" in msg
    assert "Paula - Fibra de Vidro (R$ 130,00)" in msg
