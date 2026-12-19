from dataclasses import dataclass
from datetime import time


@dataclass(frozen=True)
class ServiceItem:
    id: str
    name: str
    category: str
    duration_minutes: int
    price_brl: float
    aliases: tuple[str, ...] = ()

    @property
    def duration_label(self) -> str:
        hours = self.duration_minutes // 60
        minutes = self.duration_minutes % 60
        if hours and minutes:
            return f"{hours}h{minutes:02d}"
        if hours:
            return f"{hours}h"
        return f"{minutes}min"

    @property
    def price_label(self) -> str:
        return f"R$ {self.price_brl:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


STUDIO_INFO = {
    "name": "Magaby Beauty",
    "owner": "Maíne Gabrielle",
    "address": "Rua Pindamonhangaba, 54",
    "instagram": "@magaby.beauty",
    "parking": "Estacionamento na rua",
    "payment_methods": "Pix (preferencialmente) e Cartão de Crédito",
    "open_days_label": "Segunda a Sábado",
    "open_time": time(8, 0),
    "close_time": time(19, 0),
    # 0 = Monday ... 5 = Saturday, 6 = Sunday
    "open_weekdays": {0, 1, 2, 3, 4, 5},
    "min_advance_hours": 6,
    "buffer_minutes": 30,
    "reminder_hours_before": 3,
    "requires_deposit": False,
}

SERVICES: dict[str, ServiceItem] = {
    "progressiva": ServiceItem(
        id="progressiva",
        name="Cabelo (Progressiva)",
        category="cabelo",
        duration_minutes=180,
        price_brl=180.0,
        aliases=("progressiva", "cabelo progressiva", "escova progressiva"),
    ),
    "botox": ServiceItem(
        id="botox",
        name="Cabelo (Botox)",
        category="cabelo",
        duration_minutes=180,
        price_brl=180.0,
        aliases=("botox", "botox capilar", "cabelo botox"),
    ),
    "escova": ServiceItem(
        id="escova",
        name="Cabelo (Escova)",
        category="cabelo",
        duration_minutes=60,
        price_brl=50.0,
        aliases=("escova", "cabelo escova"),
    ),
    "unha_gel": ServiceItem(
        id="unha_gel",
        name="Unha em Gel",
        category="unha",
        duration_minutes=180,
        price_brl=50.0,
        aliases=("unha em gel", "unha gel", "unha", "gel"),
    ),
}

FUNNEL_STAGES = (
    "Entrou em contato",
    "Em negociação",
    "Agendado",
    "Concluído",
    "Desistiu",
    "Cancelado",
    "Atendimento humano",
)


def resolve_services(service_ids_or_names: list[str]) -> tuple[list[ServiceItem], list[str]]:
    """Resolve user/model service identifiers into catalog ServiceItem objects."""
    resolved: list[ServiceItem] = []
    unknown: list[str] = []
    seen: set[str] = set()

    for raw in service_ids_or_names:
        key = raw.strip().lower()
        if not key:
            continue

        matched: ServiceItem | None = SERVICES.get(key)
        if matched is None:
            for item in SERVICES.values():
                if key == item.name.lower() or key in item.aliases:
                    matched = item
                    break
        if matched is None:
            for item in SERVICES.values():
                if any(alias in key for alias in item.aliases) or item.id in key:
                    matched = item
                    break

        if matched is None:
            unknown.append(raw)
        elif matched.id not in seen:
            resolved.append(matched)
            seen.add(matched.id)

    return resolved, unknown


def summarize_services(items: list[ServiceItem]) -> dict:
    total_minutes = sum(i.duration_minutes for i in items)
    total_price = sum(i.price_brl for i in items)
    return {
        "service_ids": [i.id for i in items],
        "service_names": [i.name for i in items],
        "total_minutes": total_minutes,
        "total_price": total_price,
        "total_price_label": f"R$ {total_price:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
    }


def catalog_for_prompt() -> str:
    lines = []
    for s in SERVICES.values():
        lines.append(f"- `{s.id}`: {s.name} — Duração: {s.duration_label} ({s.duration_minutes} min) | Valor: {s.price_label}")
    return "\n".join(lines)


def _format_open_days_label(weekdays: set[int]) -> str:
    names = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
    full = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
    ordered = sorted(d for d in weekdays if 0 <= d <= 6)
    if not ordered:
        return "Fechado"
    if ordered == [0, 1, 2, 3, 4, 5]:
        return "Segunda a Sábado"
    if ordered == [0, 1, 2, 3, 4]:
        return "Segunda a Sexta"
    if ordered == [0, 1, 2, 3, 4, 5, 6]:
        return "Todos os dias"
    if len(ordered) == 1:
        return full[ordered[0]]
    return ", ".join(names[d] for d in ordered)


def apply_service_item(
    service_id: str,
    name: str,
    category: str,
    duration_minutes: int,
    price_brl: float,
    aliases: list[str] | tuple[str, ...] | None = None,
) -> ServiceItem:
    clean_aliases = tuple(dict.fromkeys([a.strip().lower() for a in (aliases or []) if a.strip()]))
    item = ServiceItem(
        id=service_id,
        name=name.strip(),
        category=category.strip() or "geral",
        duration_minutes=int(duration_minutes),
        price_brl=float(price_brl),
        aliases=clean_aliases,
    )
    SERVICES[service_id] = item
    return item


def remove_service_item(service_id: str) -> None:
    SERVICES.pop(service_id, None)


def apply_studio_info(updates: dict) -> None:
    str_fields = ("name", "owner", "address", "instagram", "parking", "payment_methods", "open_days_label")
    for field in str_fields:
        if field in updates and updates[field] is not None:
            STUDIO_INFO[field] = str(updates[field]).strip()

    for time_field in ("open_time", "close_time"):
        val = updates.get(time_field)
        if isinstance(val, str) and ":" in val:
            hh, mm = val.strip().split(":", 1)
            STUDIO_INFO[time_field] = time(int(hh), int(mm))
        elif isinstance(val, time):
            STUDIO_INFO[time_field] = val

    if "open_weekdays" in updates and updates["open_weekdays"] is not None:
        weekdays = {int(d) for d in updates["open_weekdays"] if 0 <= int(d) <= 6}
        STUDIO_INFO["open_weekdays"] = weekdays
        if "open_days_label" not in updates or not updates.get("open_days_label"):
            STUDIO_INFO["open_days_label"] = _format_open_days_label(weekdays)

    for int_field in ("min_advance_hours", "buffer_minutes", "reminder_hours_before"):
        if int_field in updates and updates[int_field] is not None:
            STUDIO_INFO[int_field] = int(updates[int_field])

    if "requires_deposit" in updates and updates["requires_deposit"] is not None:
        STUDIO_INFO["requires_deposit"] = bool(updates["requires_deposit"])


def sync_catalog_from_db(db) -> None:
    """Seed SQLite with defaults on first run, otherwise load saved catalog & studio info into memory."""
    existing_services = db.list_services()
    if not existing_services:
        for item in SERVICES.values():
            db.upsert_service(
                service_id=item.id,
                name=item.name,
                category=item.category,
                duration_minutes=item.duration_minutes,
                price_brl=item.price_brl,
                aliases=list(item.aliases),
            )
    else:
        SERVICES.clear()
        for row in existing_services:
            apply_service_item(
                service_id=row["id"],
                name=row["name"],
                category=row["category"],
                duration_minutes=row["duration_minutes"],
                price_brl=row["price_brl"],
                aliases=row.get("aliases") or [],
            )

    saved_info = db.get_studio_settings()
    if not saved_info:
        db.save_studio_settings(
            {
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
        )
    else:
        apply_studio_info(saved_info)
