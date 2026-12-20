from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.catalog import resolve_services, summarize_services
from app.services.google_calendar import compute_available_slots

TZ = ZoneInfo("America/Sao_Paulo")


def test_resolve_services_and_combo_summary():
    items, unknown = resolve_services(["hidratação", "esmaltação em gel"])
    assert unknown == []
    summary = summarize_services(items)
    assert summary["total_minutes"] == 120  # 1h + 1h
    assert summary["total_price"] == 130.0  # R$ 75 + R$ 55
    assert summary["total_price_label"] == "R$ 130,00"
    assert summary["requires_photo_quote"] is False


def test_photo_quote_flag_on_variable_hair_services():
    items, unknown = resolve_services(["progressiva sem formol"])
    assert unknown == []
    assert items[0].id == "progressiva_sem_formol"
    assert items[0].price_label == "A partir de R$ 140,00"
    assert items[0].requires_photo_quote is True

    escova_items, unknown = resolve_services(["escova"])
    assert unknown == []
    assert escova_items[0].price_label == "De R$ 40,00 a R$ 60,00"
    assert escova_items[0].requires_photo_quote is True


def test_closed_on_sunday():
    # 2026-12-20 is a Sunday
    sunday = date(2026, 12, 20)
    now = datetime(2026, 12, 18, 10, 0, tzinfo=TZ)
    assert compute_available_slots(sunday, 60, [], now) == []


def test_respects_6h_advance_notice():
    # Saturday 2026-12-19 at 08:00 -> 6h notice means earliest slot is 14:00
    # Last allowed start time is 19:00 (even if it finishes after 19:00)
    sat = date(2026, 12, 19)
    now = datetime(2026, 12, 19, 8, 0, tzinfo=TZ)
    slots = compute_available_slots(sat, 60, [], now)
    assert slots[0][0].strftime("%H:%M") == "14:00"
    assert slots[-1][0].strftime("%H:%M") == "19:00"
    assert slots[-1][1].strftime("%H:%M") == "20:00"


def test_respects_30min_buffer_between_appointments():
    sat = date(2026, 12, 19)
    now = datetime(2026, 12, 18, 10, 0, tzinfo=TZ)
    # Existing booking: 08:00 - 11:00 (3h)
    busy = [(datetime(2026, 12, 19, 8, 0, tzinfo=TZ), datetime(2026, 12, 19, 11, 0, tzinfo=TZ))]
    slots = compute_available_slots(sat, 180, busy, now)
    starts = [s.strftime("%H:%M") for s, _ in slots]
    assert "11:00" not in starts
    assert "11:30" in starts
    # 19:00 is allowed to start even for a 3h service (19:00 - 22:00)
    assert "19:00" in starts
    assert "19:30" not in starts
