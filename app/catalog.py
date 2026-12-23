import re
import unicodedata
from dataclasses import dataclass
from datetime import time


def format_brl(value: float) -> str:
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


@dataclass(frozen=True)
class ServiceItem:
    id: str
    name: str
    category: str
    duration_minutes: int
    price_brl: float
    aliases: tuple[str, ...] = ()
    subcategory: str = "Geral"
    price_type: str = "fixed"  # "fixed" | "from" | "range"
    price_max_brl: float | None = None
    requires_photo_quote: bool = False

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
        if self.price_type == "range" and self.price_max_brl is not None:
            return f"De {format_brl(self.price_brl)} a {format_brl(self.price_max_brl)}"
        if self.price_type == "from":
            return f"A partir de {format_brl(self.price_brl)}"
        return format_brl(self.price_brl)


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

DEFAULT_SERVICES: dict[str, ServiceItem] = {
    # ==================== CABELO ====================
    "escova": ServiceItem(
        id="escova",
        name="Escova",
        category="cabelo",
        subcategory="Simples",
        duration_minutes=60,
        price_brl=40.0,
        price_type="range",
        price_max_brl=60.0,
        requires_photo_quote=True,
        aliases=("escova", "cabelo escova", "escova simples"),
    ),
    "corte_com_escova": ServiceItem(
        id="corte_com_escova",
        name="Corte com Escova",
        category="cabelo",
        subcategory="Simples",
        duration_minutes=90,
        price_brl=65.0,
        price_type="from",
        requires_photo_quote=True,
        aliases=("corte com escova", "corte e escova", "corte"),
    ),
    "chapinha": ServiceItem(
        id="chapinha",
        name="Chapinha",
        category="cabelo",
        subcategory="Adicionais",
        duration_minutes=30,
        price_brl=20.0,
        aliases=("chapinha", "prancha"),
    ),
    "babyliss": ServiceItem(
        id="babyliss",
        name="Babyliss",
        category="cabelo",
        subcategory="Adicionais",
        duration_minutes=30,
        price_brl=20.0,
        aliases=("babyliss", "baby liss", "cachos"),
    ),
    "retoque_de_raiz": ServiceItem(
        id="retoque_de_raiz",
        name="Retoque de Raiz",
        category="cabelo",
        subcategory="Química",
        duration_minutes=120,
        price_brl=70.0,
        price_type="from",
        requires_photo_quote=True,
        aliases=("retoque de raiz", "retoque raiz", "raiz"),
    ),
    "botox": ServiceItem(
        id="botox",
        name="Botox",
        category="cabelo",
        subcategory="Química",
        duration_minutes=180,
        price_brl=120.0,
        price_type="from",
        requires_photo_quote=True,
        aliases=("botox", "botox capilar", "cabelo botox"),
    ),
    "progressiva_formol": ServiceItem(
        id="progressiva_formol",
        name="Progressiva Formol",
        category="cabelo",
        subcategory="Química",
        duration_minutes=180,
        price_brl=130.0,
        price_type="from",
        requires_photo_quote=True,
        aliases=("progressiva formol", "progressiva com formol", "progressiva"),
    ),
    "progressiva_sem_formol": ServiceItem(
        id="progressiva_sem_formol",
        name="Progressiva Sem Formol",
        category="cabelo",
        subcategory="Química",
        duration_minutes=180,
        price_brl=140.0,
        price_type="from",
        requires_photo_quote=True,
        aliases=("progressiva sem formol", "progressiva organica", "progressiva orgânica"),
    ),
    "hidratacao": ServiceItem(
        id="hidratacao",
        name="Hidratação",
        category="cabelo",
        subcategory="Tratamento",
        duration_minutes=60,
        price_brl=75.0,
        aliases=("hidratacao", "hidratação", "hidratação capilar"),
    ),
    "nutricao": ServiceItem(
        id="nutricao",
        name="Nutrição",
        category="cabelo",
        subcategory="Tratamento",
        duration_minutes=60,
        price_brl=80.0,
        aliases=("nutricao", "nutrição", "nutrição capilar"),
    ),
    "reconstrucao": ServiceItem(
        id="reconstrucao",
        name="Reconstrução",
        category="cabelo",
        subcategory="Tratamento",
        duration_minutes=60,
        price_brl=90.0,
        aliases=("reconstrucao", "reconstrução", "reconstrução capilar"),
    ),
    "cronograma_capilar": ServiceItem(
        id="cronograma_capilar",
        name="Cronograma Capilar",
        category="cabelo",
        subcategory="Tratamento",
        duration_minutes=90,
        price_brl=210.0,
        aliases=("cronograma capilar", "cronograma"),
    ),
    # ==================== UNHAS ====================
    "esmaltacao_gel": ServiceItem(
        id="esmaltacao_gel",
        name="Esmaltação em Gel",
        category="unha",
        subcategory="Simples",
        duration_minutes=60,
        price_brl=55.0,
        aliases=("esmaltacao em gel", "esmaltação em gel", "esmaltacao gel", "unha em gel"),
    ),
    "blindagem": ServiceItem(
        id="blindagem",
        name="Blindagem",
        category="unha",
        subcategory="Simples",
        duration_minutes=90,
        price_brl=65.0,
        aliases=("blindagem", "blindagem de unhas"),
    ),
    "banho_gel": ServiceItem(
        id="banho_gel",
        name="Banho de Gel",
        category="unha",
        subcategory="Simples",
        duration_minutes=120,
        price_brl=75.0,
        aliases=("banho de gel", "banho gel"),
    ),
    "molde_f1": ServiceItem(
        id="molde_f1",
        name="Molde F1",
        category="unha",
        subcategory="Alongamentos",
        duration_minutes=180,
        price_brl=130.0,
        aliases=("molde f1", "alongamento molde f1", "f1"),
    ),
    "fibra_de_vidro": ServiceItem(
        id="fibra_de_vidro",
        name="Fibra de Vidro",
        category="unha",
        subcategory="Alongamentos",
        duration_minutes=180,
        price_brl=130.0,
        aliases=("fibra de vidro", "alongamento fibra de vidro", "fibra"),
    ),
    "soft_gel": ServiceItem(
        id="soft_gel",
        name="Soft Gel",
        category="unha",
        subcategory="Alongamentos",
        duration_minutes=120,
        price_brl=90.0,
        aliases=("soft gel", "alongamento soft gel"),
    ),
    "manutencao_banho_gel": ServiceItem(
        id="manutencao_banho_gel",
        name="Manutenção — Banho de Gel",
        category="unha",
        subcategory="Manutenção",
        duration_minutes=90,
        price_brl=65.0,
        aliases=("manutencao banho de gel", "manutenção banho de gel"),
    ),
    "manutencao_molde_f1": ServiceItem(
        id="manutencao_molde_f1",
        name="Manutenção — Molde F1",
        category="unha",
        subcategory="Manutenção",
        duration_minutes=120,
        price_brl=95.0,
        aliases=("manutencao molde f1", "manutenção molde f1"),
    ),
    "manutencao_fibra_de_vidro": ServiceItem(
        id="manutencao_fibra_de_vidro",
        name="Manutenção — Fibra de Vidro",
        category="unha",
        subcategory="Manutenção",
        duration_minutes=120,
        price_brl=95.0,
        aliases=("manutencao fibra de vidro", "manutenção fibra de vidro"),
    ),
    "encapsulada": ServiceItem(
        id="encapsulada",
        name="Encapsulada",
        category="unha",
        subcategory="Adicionais",
        duration_minutes=15,
        price_brl=5.0,
        aliases=("encapsulada", "unha encapsulada"),
    ),
    "francesinha": ServiceItem(
        id="francesinha",
        name="Francesinha",
        category="unha",
        subcategory="Adicionais",
        duration_minutes=15,
        price_brl=5.0,
        aliases=("francesinha",),
    ),
    "po_cromado": ServiceItem(
        id="po_cromado",
        name="Pó Cromado",
        category="unha",
        subcategory="Adicionais",
        duration_minutes=15,
        price_brl=5.0,
        aliases=("po cromado", "pó cromado", "cromado"),
    ),
    "remocao": ServiceItem(
        id="remocao",
        name="Remoção",
        category="unha",
        subcategory="Extra",
        duration_minutes=45,
        price_brl=30.0,
        aliases=("remocao", "remoção", "retirada"),
    ),
}

SERVICES: dict[str, ServiceItem] = dict(DEFAULT_SERVICES)

LEGACY_V1_SERVICE_IDS = {"progressiva", "botox", "escova", "unha_gel"}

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
            # Prefer longest matching alias first so "progressiva sem formol" wins over "progressiva"
            candidates: list[tuple[int, ServiceItem]] = []
            for item in SERVICES.values():
                for alias in (*item.aliases, item.id, item.name.lower()):
                    if alias and alias in key:
                        candidates.append((len(alias), item))
            if candidates:
                candidates.sort(key=lambda pair: pair[0], reverse=True)
                matched = candidates[0][1]

        if matched is None:
            unknown.append(raw)
        elif matched.id not in seen:
            resolved.append(matched)
            seen.add(matched.id)

    return resolved, unknown


def summarize_services(items: list[ServiceItem]) -> dict:
    total_minutes = sum(i.duration_minutes for i in items)
    total_price = sum(i.price_brl for i in items)
    requires_photo_quote = any(i.requires_photo_quote for i in items)
    return {
        "service_ids": [i.id for i in items],
        "service_names": [i.name for i in items],
        "total_minutes": total_minutes,
        "total_price": total_price,
        "total_price_label": format_brl(total_price),
        "requires_photo_quote": requires_photo_quote,
    }


def _normalize_text(value: str) -> str:
    stripped = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", stripped.lower()).strip()


_CANCELLED_OR_NOSHOW_KEYWORDS = (
    "nao veio",
    "faltou",
    "desmarcou",
    "cancelou",
    "cancelado",
    "cancelada",
    "remarcou",
    "remarcado",
    "remarcada",
    "adiou",
    "nao compareceu",
)

_EXPENSE_KEYWORDS = (
    "pagar",
    "pagamento",
    "pago",
    "boleto",
    "fatura",
    "aluguel",
    "parcela",
    "emprestimo",
    "financiamento",
    "transferir",
    "transferencia",
    "despesa",
    "gasto",
    "compra",
    "comprar",
    "mercado",
    "supermercado",
    "farmacia",
    "imposto",
    "das",
    "mei",
    "conta de",
    "contas",
    "cartao",
    "divida",
    "devolver",
    "reembolso",
    "depositar",
    "saque",
)

_EXTRA_BEAUTY_KEYWORDS = (
    "ret de raiz",
    "ret raiz",
    "manutencao",
    "manut",
    "cabelo",
    "unha",
    "unhas",
    "corte",
    "tintura",
    "coloracao",
    "luzes",
    "mechas",
    "selagem",
    "alisamento",
    "cauterizacao",
    "acidificacao",
    "sobrancelha",
    "cilios",
)


def _parse_brl_number(raw: str) -> float | None:
    try:
        val = float((raw or "").replace(",", "."))
        return round(val, 2) if val > 0 else None
    except ValueError:
        return None


def estimate_manual_event_revenue(summary: str, description: str = "") -> dict:
    """Estimate revenue for a manual Google Calendar event using a safe hybrid strategy.

    1. Ignores '[BLOQUEIO]', no-show/cancelled events ('Não veio', 'Desmarcou', 'Cancelou'),
       and expense/bill-payment reminders ('Pagar ...', 'Boleto', 'Aluguel', 'Fatura').
    2. Requires matching at least one salon/beauty service (from catalog or beauty keywords) so
       personal reminders with monetary amounts are NEVER counted as studio revenue.
    3. Explicit final-price precedence:
       - 'ficou <valor>' (discounted final price)
       - 'total <valor>' (explicit total of multiple items)
       - 'de <X> por <Y>' (discount from X to Y -> uses Y)
       - Otherwise parses all explicit values ('R$ X', 'X reais', '120,0', '160,00'), avoiding
         double-counting when the largest value already equals the sum of the sub-items.
    4. When no explicit price is written, estimates from matched catalog services, treating
       follow-up package sessions like 'cronograma 2/3', '3/3', '2/2' as already paid (R$ 0
       for the package portion).
    """
    raw_summary = (summary or "").strip()
    if raw_summary.upper().startswith("[BLOQUEIO]"):
        return {"is_service_event": False, "price": 0.0, "services": [], "source": "block"}

    combined_raw = f"{raw_summary}\n{description or ''}".strip()
    if not combined_raw:
        return {"is_service_event": False, "price": 0.0, "services": [], "source": "none"}

    norm_text = _normalize_text(combined_raw)

    # 1. Reject no-show / cancelled events and expense / outgoing payment reminders immediately
    for cancel_kw in _CANCELLED_OR_NOSHOW_KEYWORDS:
        if re.search(rf"(?<!\w){re.escape(cancel_kw)}(?!\w)", norm_text):
            return {"is_service_event": False, "price": 0.0, "services": [], "source": "cancelled"}

    for exp_kw in _EXPENSE_KEYWORDS:
        if re.search(rf"(?<!\w){re.escape(exp_kw)}(?!\w)", norm_text):
            return {"is_service_event": False, "price": 0.0, "services": [], "source": "expense"}

    # 2. Match catalog services longest-term-first without double-counting overlapping substrings
    term_pairs: list[tuple[str, ServiceItem]] = []
    for item in SERVICES.values():
        candidates = {item.name, *item.aliases}
        for raw_term in candidates:
            norm_term = _normalize_text(raw_term)
            if len(norm_term) >= 3:
                term_pairs.append((norm_term, item))
    term_pairs.sort(key=lambda pair: len(pair[0]), reverse=True)

    working = norm_text
    matched_items: list[ServiceItem] = []
    seen_ids: set[str] = set()
    for term, item in term_pairs:
        if item.id in seen_ids:
            continue
        pattern = rf"(?<!\w){re.escape(term)}(?!\w)"
        if re.search(pattern, working):
            matched_items.append(item)
            seen_ids.add(item.id)
            working = re.sub(pattern, " ", working)

    has_extra_beauty_kw = any(
        re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", norm_text) for kw in _EXTRA_BEAUTY_KEYWORDS
    )

    # Must be a recognized salon/beauty service event to count as revenue
    if not matched_items and not has_extra_beauty_kw:
        return {"is_service_event": False, "price": 0.0, "services": [], "source": "none"}

    # 3. Explicit final-price overrides (highest accuracy for discounts & explicit totals)
    explicit_price: float | None = None

    ficou_matches = re.findall(
        r"\bficou\s*(?:em|por|a)?\s*(?:r\$\s*)?(\d{1,5}(?:[.,]\d{1,2})?)\b",
        norm_text,
    )
    if ficou_matches:
        explicit_price = _parse_brl_number(ficou_matches[-1])

    if explicit_price is None:
        total_matches = re.findall(
            r"\btotal\s*(?:de|:|=)?\s*(?:r\$\s*)?(\d{1,5}(?:[.,]\d{1,2})?)\b",
            norm_text,
        )
        if total_matches:
            explicit_price = _parse_brl_number(total_matches[-1])

    if explicit_price is None:
        discount_matches = re.findall(
            r"\bde\s*(?:r\$\s*)?\d{1,5}(?:[.,]\d{1,2})?\s*por\s*(?:r\$\s*)?(\d{1,5}(?:[.,]\d{1,2})?)\b",
            norm_text,
        )
        if discount_matches:
            explicit_price = _parse_brl_number(discount_matches[-1])

    # 4. General explicit monetary values ('R$ 150', '150 reais', '160,00', '120,0')
    if explicit_price is None:
        price_matches = re.findall(
            r"(?:r\$\s*(\d{1,5}(?:[.,]\d{1,2})?)|\b(\d{1,5}(?:[.,]\d{1,2})?)\s*(?:reais|real)\b|\b(\d{1,5},\d{1,2})\b)",
            combined_raw,
            flags=re.IGNORECASE,
        )
        values: list[float] = []
        for g1, g2, g3 in price_matches:
            parsed = _parse_brl_number(g1 or g2 or g3 or "")
            if parsed is not None:
                values.append(parsed)
        if values:
            if len(values) >= 3:
                largest = max(values)
                others_sum = round(sum(values) - largest, 2)
                if abs(largest - others_sum) < 0.05:
                    explicit_price = largest
                else:
                    explicit_price = round(sum(values), 2)
            else:
                explicit_price = round(sum(values), 2)

    if explicit_price is not None:
        return {
            "is_service_event": True,
            "price": explicit_price,
            "services": [i.name for i in matched_items],
            "source": "explicit",
        }

    if matched_items:
        # Follow-up package sessions (e.g. 'cronograma 2/3', '3/3', '2/2') without an explicit price
        # were already paid on session 1, so do not re-charge the full package price.
        is_followup_session = bool(re.search(r"\b([2-9])\s*/\s*([2-9])\b", norm_text))
        billable_items = [
            i for i in matched_items if not (is_followup_session and i.id == "cronograma_capilar")
        ]
        estimated = round(sum(float(i.price_brl) for i in billable_items), 2)
        return {
            "is_service_event": True,
            "price": estimated,
            "services": [i.name for i in matched_items],
            "source": "catalog",
        }

    return {"is_service_event": False, "price": 0.0, "services": [], "source": "none"}


def catalog_for_prompt() -> str:
    grouped: dict[tuple[str, str], list[ServiceItem]] = {}
    for s in SERVICES.values():
        cat_label = "Cabelo" if s.category.lower() == "cabelo" else ("Unhas" if s.category.lower() in {"unha", "unhas"} else s.category.title())
        key = (cat_label, s.subcategory or "Geral")
        grouped.setdefault(key, []).append(s)

    lines: list[str] = []
    for (cat_label, sub_label), items in grouped.items():
        lines.append(f"\n**{cat_label} — {sub_label}**")
        for s in items:
            photo_tag = " [REQUER FOTO DO CABELO P/ ORÇAMENTO]" if s.requires_photo_quote else ""
            lines.append(
                f"- `{s.id}`: {s.name} — Duração: {s.duration_label} ({s.duration_minutes} min) | Valor: {s.price_label}{photo_tag}"
            )
    return "\n".join(lines).strip()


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
    subcategory: str = "Geral",
    price_type: str = "fixed",
    price_max_brl: float | None = None,
    requires_photo_quote: bool = False,
) -> ServiceItem:
    clean_aliases = tuple(dict.fromkeys([a.strip().lower() for a in (aliases or []) if a.strip()]))
    item = ServiceItem(
        id=service_id,
        name=name.strip(),
        category=category.strip() or "geral",
        subcategory=(subcategory or "Geral").strip(),
        duration_minutes=int(duration_minutes),
        price_brl=float(price_brl),
        price_type=(price_type or "fixed").strip(),
        price_max_brl=float(price_max_brl) if price_max_brl is not None else None,
        requires_photo_quote=bool(requires_photo_quote),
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
    """Seed SQLite with defaults on first run (or auto-upgrade legacy v1 seed), otherwise load saved catalog into memory."""
    existing_services = db.list_services()
    existing_ids = {row["id"] for row in existing_services}

    if not existing_services or existing_ids == LEGACY_V1_SERVICE_IDS:
        db.clear_services()
        SERVICES.clear()
        for item in DEFAULT_SERVICES.values():
            db.upsert_service(
                service_id=item.id,
                name=item.name,
                category=item.category,
                subcategory=item.subcategory,
                duration_minutes=item.duration_minutes,
                price_brl=item.price_brl,
                price_type=item.price_type,
                price_max_brl=item.price_max_brl,
                requires_photo_quote=item.requires_photo_quote,
                aliases=list(item.aliases),
            )
            SERVICES[item.id] = item
    else:
        SERVICES.clear()
        for row in existing_services:
            apply_service_item(
                service_id=row["id"],
                name=row["name"],
                category=row["category"],
                subcategory=row.get("subcategory") or "Geral",
                duration_minutes=row["duration_minutes"],
                price_brl=row["price_brl"],
                price_type=row.get("price_type") or "fixed",
                price_max_brl=row.get("price_max_brl"),
                requires_photo_quote=bool(row.get("requires_photo_quote")),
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
