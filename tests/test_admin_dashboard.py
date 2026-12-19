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

    css = client.get("/static/styles.css")
    assert css.status_code == 200
    js = client.get("/static/app.js")
    assert js.status_code == 200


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
    assert len(data["catalog"]["services"]) == 4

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
