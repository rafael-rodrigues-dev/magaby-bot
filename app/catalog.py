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
