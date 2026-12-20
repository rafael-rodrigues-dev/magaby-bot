import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Lightweight SQLite store for internal bot state.

    Google Sheets remains the business CRM / sales funnel view for Maíne,
    while SQLite guarantees fast conversation history, idempotency on Meta
    webhooks, human handoff pause flags, and reliable 3h reminder tracking.
    """

    def __init__(self, db_path: str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS contacts (
                    phone TEXT PRIMARY KEY,
                    name TEXT DEFAULT '',
                    funnel_stage TEXT DEFAULT 'Entrou em contato',
                    handoff_active INTEGER DEFAULT 0,
                    handoff_reason TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    last_services TEXT DEFAULT '',
                    last_total_value REAL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    phone TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_messages_phone
                    ON messages (phone, id);

                CREATE TABLE IF NOT EXISTS processed_events (
                    event_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS appointments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    calendar_event_id TEXT UNIQUE NOT NULL,
                    phone TEXT NOT NULL,
                    customer_name TEXT DEFAULT '',
                    services_json TEXT NOT NULL,
                    total_minutes INTEGER NOT NULL,
                    total_price REAL NOT NULL,
                    start_iso TEXT NOT NULL,
                    end_iso TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'confirmed',
                    reminder_sent_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_appointments_phone_status
                    ON appointments (phone, status);

                CREATE TABLE IF NOT EXISTS services (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'geral',
                    subcategory TEXT NOT NULL DEFAULT 'Geral',
                    duration_minutes INTEGER NOT NULL,
                    price_brl REAL NOT NULL,
                    price_type TEXT NOT NULL DEFAULT 'fixed',
                    price_max_brl REAL,
                    requires_photo_quote INTEGER NOT NULL DEFAULT 0,
                    aliases_json TEXT NOT NULL DEFAULT '[]',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS studio_settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS quote_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    phone TEXT NOT NULL,
                    customer_name TEXT DEFAULT '',
                    services_json TEXT NOT NULL,
                    notes TEXT DEFAULT '',
                    photo_received INTEGER NOT NULL DEFAULT 0,
                    photo_mime TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'awaiting_photo',
                    quoted_price REAL,
                    owner_notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_quote_requests_phone_status
                    ON quote_requests (phone, status);
                """
            )
            # Safe migrations for existing databases created before v2
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(services)").fetchall()}
            if "subcategory" not in cols:
                conn.execute("ALTER TABLE services ADD COLUMN subcategory TEXT NOT NULL DEFAULT 'Geral'")
            if "price_type" not in cols:
                conn.execute("ALTER TABLE services ADD COLUMN price_type TEXT NOT NULL DEFAULT 'fixed'")
            if "price_max_brl" not in cols:
                conn.execute("ALTER TABLE services ADD COLUMN price_max_brl REAL")
            if "requires_photo_quote" not in cols:
                conn.execute("ALTER TABLE services ADD COLUMN requires_photo_quote INTEGER NOT NULL DEFAULT 0")

    def mark_event_processed(self, event_id: str) -> bool:
        """Returns True if this event is new, False if already processed."""
        with self._conn() as conn:
            try:
                conn.execute(
                    "INSERT INTO processed_events (event_id, created_at) VALUES (?, ?)",
                    (event_id, _utc_now_iso()),
                )
                return True
            except sqlite3.IntegrityError:
                return False

    def upsert_contact(
        self,
        phone: str,
        name: str | None = None,
        funnel_stage: str | None = None,
        notes: str | None = None,
        last_services: str | None = None,
        last_total_value: float | None = None,
    ) -> dict[str, Any]:
        now = _utc_now_iso()
        with self._conn() as conn:
            existing = conn.execute("SELECT * FROM contacts WHERE phone = ?", (phone,)).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO contacts (
                        phone, name, funnel_stage, handoff_active, handoff_reason,
                        notes, last_services, last_total_value, created_at, updated_at
                    ) VALUES (?, ?, ?, 0, '', ?, ?, ?, ?, ?)
                    """,
                    (
                        phone,
                        name or "",
                        funnel_stage or "Entrou em contato",
                        notes or "",
                        last_services or "",
                        last_total_value or 0.0,
                        now,
                        now,
                    ),
                )
            else:
                new_name = name if name else existing["name"]
                new_stage = funnel_stage if funnel_stage else existing["funnel_stage"]
                new_notes = notes if notes is not None else existing["notes"]
                new_services = last_services if last_services is not None else existing["last_services"]
                new_value = last_total_value if last_total_value is not None else existing["last_total_value"]
                conn.execute(
                    """
                    UPDATE contacts
                    SET name = ?, funnel_stage = ?, notes = ?, last_services = ?,
                        last_total_value = ?, updated_at = ?
                    WHERE phone = ?
                    """,
                    (new_name, new_stage, new_notes, new_services, new_value, now, phone),
                )
            row = conn.execute("SELECT * FROM contacts WHERE phone = ?", (phone,)).fetchone()
            return dict(row)

    def get_contact(self, phone: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM contacts WHERE phone = ?", (phone,)).fetchone()
            return dict(row) if row else None

    def list_contacts(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM contacts ORDER BY updated_at DESC").fetchall()
            return [dict(r) for r in rows]

    def update_contact_stage(
        self,
        phone: str,
        funnel_stage: str | None = None,
        notes: str | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        return self.upsert_contact(phone, name=name, funnel_stage=funnel_stage, notes=notes)

    def set_handoff(self, phone: str, active: bool, reason: str = "") -> dict[str, Any]:
        self.upsert_contact(phone)
        now = _utc_now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE contacts
                SET handoff_active = ?, handoff_reason = ?, updated_at = ?
                WHERE phone = ?
                """,
                (1 if active else 0, reason if active else "", now, phone),
            )
            row = conn.execute("SELECT * FROM contacts WHERE phone = ?", (phone,)).fetchone()
            return dict(row)

    def append_message(self, phone: str, role: str, content: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO messages (phone, role, content, created_at) VALUES (?, ?, ?, ?)",
                (phone, role, content, _utc_now_iso()),
            )

    def get_recent_messages(self, phone: str, limit: int = 20) -> list[dict[str, str]]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT role, content, created_at
                FROM messages
                WHERE phone = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (phone, limit),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def save_appointment(
        self,
        calendar_event_id: str,
        phone: str,
        customer_name: str,
        services: list[str],
        total_minutes: int,
        total_price: float,
        start_iso: str,
        end_iso: str,
    ) -> dict[str, Any]:
        now = _utc_now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO appointments (
                    calendar_event_id, phone, customer_name, services_json,
                    total_minutes, total_price, start_iso, end_iso,
                    status, reminder_sent_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', NULL, ?, ?)
                ON CONFLICT(calendar_event_id) DO UPDATE SET
                    customer_name = excluded.customer_name,
                    services_json = excluded.services_json,
                    total_minutes = excluded.total_minutes,
                    total_price = excluded.total_price,
                    start_iso = excluded.start_iso,
                    end_iso = excluded.end_iso,
                    status = 'confirmed',
                    reminder_sent_at = NULL,
                    updated_at = excluded.updated_at
                """,
                (
                    calendar_event_id,
                    phone,
                    customer_name,
                    json.dumps(services, ensure_ascii=False),
                    total_minutes,
                    total_price,
                    start_iso,
                    end_iso,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM appointments WHERE calendar_event_id = ?",
                (calendar_event_id,),
            ).fetchone()
            return self._decode_appointment(dict(row))

    def get_customer_appointments(self, phone: str, only_confirmed: bool = True) -> list[dict[str, Any]]:
        query = "SELECT * FROM appointments WHERE phone = ?"
        params: list[Any] = [phone]
        if only_confirmed:
            query += " AND status = 'confirmed'"
        query += " ORDER BY start_iso ASC"
        with self._conn() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._decode_appointment(dict(r)) for r in rows]

    def get_appointment_by_event_id(self, calendar_event_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM appointments WHERE calendar_event_id = ?",
                (calendar_event_id,),
            ).fetchone()
        return self._decode_appointment(dict(row)) if row else None

    def update_appointment_time(self, calendar_event_id: str, start_iso: str, end_iso: str) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE appointments
                SET start_iso = ?, end_iso = ?, reminder_sent_at = NULL, updated_at = ?
                WHERE calendar_event_id = ?
                """,
                (start_iso, end_iso, _utc_now_iso(), calendar_event_id),
            )

    def cancel_appointment(self, calendar_event_id: str) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE appointments
                SET status = 'cancelled', updated_at = ?
                WHERE calendar_event_id = ?
                """,
                (_utc_now_iso(), calendar_event_id),
            )

    def get_pending_reminders(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM appointments
                WHERE status = 'confirmed' AND reminder_sent_at IS NULL
                ORDER BY start_iso ASC
                """
            ).fetchall()
        return [self._decode_appointment(dict(r)) for r in rows]

    def mark_reminder_sent(self, calendar_event_id: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE appointments SET reminder_sent_at = ?, updated_at = ? WHERE calendar_event_id = ?",
                (_utc_now_iso(), _utc_now_iso(), calendar_event_id),
            )

    def list_appointments(self, status: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        query = "SELECT * FROM appointments"
        params: list[Any] = []
        if status:
            query += " WHERE status = ?"
            params.append(status)
        query += " ORDER BY start_iso DESC LIMIT ?"
        params.append(limit)
        with self._conn() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._decode_appointment(dict(r)) for r in rows]

    def get_dashboard_stats(self, today_prefix: str) -> dict[str, Any]:
        with self._conn() as conn:
            total_contacts = conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
            handoff_count = conn.execute(
                "SELECT COUNT(*) FROM contacts WHERE handoff_active = 1"
            ).fetchone()[0]
            total_messages = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            confirmed_rows = conn.execute(
                "SELECT start_iso, total_price FROM appointments WHERE status = 'confirmed'"
            ).fetchall()
            stage_rows = conn.execute(
                "SELECT funnel_stage, COUNT(*) as cnt FROM contacts GROUP BY funnel_stage"
            ).fetchall()

        today_count = sum(1 for r in confirmed_rows if str(r["start_iso"]).startswith(today_prefix))
        confirmed_count = len(confirmed_rows)
        projected_revenue = sum(float(r["total_price"] or 0.0) for r in confirmed_rows)
        funnel_counts = {str(r["funnel_stage"]): int(r["cnt"]) for r in stage_rows}

        return {
            "total_contacts": int(total_contacts),
            "handoff_count": int(handoff_count),
            "total_messages": int(total_messages),
            "today_appointments": int(today_count),
            "confirmed_appointments": int(confirmed_count),
            "projected_revenue": round(projected_revenue, 2),
            "funnel_counts": funnel_counts,
        }

    def list_contacts_with_last_message(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT
                    c.*,
                    (
                        SELECT m.content FROM messages m
                        WHERE m.phone = c.phone
                        ORDER BY m.id DESC LIMIT 1
                    ) AS last_message,
                    (
                        SELECT m.created_at FROM messages m
                        WHERE m.phone = c.phone
                        ORDER BY m.id DESC LIMIT 1
                    ) AS last_message_at,
                    (
                        SELECT COUNT(*) FROM messages m
                        WHERE m.phone = c.phone
                    ) AS message_count
                FROM contacts c
                ORDER BY COALESCE(last_message_at, c.updated_at) DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def list_services(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM services ORDER BY category ASC, rowid ASC").fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                d["aliases"] = json.loads(d.get("aliases_json") or "[]")
            except json.JSONDecodeError:
                d["aliases"] = []
            d["requires_photo_quote"] = bool(d.get("requires_photo_quote"))
            result.append(d)
        return result

    def upsert_service(
        self,
        service_id: str,
        name: str,
        category: str,
        duration_minutes: int,
        price_brl: float,
        aliases: list[str] | None = None,
        subcategory: str = "Geral",
        price_type: str = "fixed",
        price_max_brl: float | None = None,
        requires_photo_quote: bool = False,
    ) -> dict[str, Any]:
        now = _utc_now_iso()
        clean_aliases = [a.strip().lower() for a in (aliases or []) if a.strip()]
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO services (
                    id, name, category, subcategory, duration_minutes, price_brl,
                    price_type, price_max_brl, requires_photo_quote, aliases_json, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    category = excluded.category,
                    subcategory = excluded.subcategory,
                    duration_minutes = excluded.duration_minutes,
                    price_brl = excluded.price_brl,
                    price_type = excluded.price_type,
                    price_max_brl = excluded.price_max_brl,
                    requires_photo_quote = excluded.requires_photo_quote,
                    aliases_json = excluded.aliases_json,
                    updated_at = excluded.updated_at
                """,
                (
                    service_id,
                    name,
                    category,
                    subcategory or "Geral",
                    int(duration_minutes),
                    float(price_brl),
                    price_type or "fixed",
                    float(price_max_brl) if price_max_brl is not None else None,
                    1 if requires_photo_quote else 0,
                    json.dumps(clean_aliases, ensure_ascii=False),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM services WHERE id = ?", (service_id,)).fetchone()
        d = dict(row)
        d["aliases"] = clean_aliases
        d["requires_photo_quote"] = bool(d.get("requires_photo_quote"))
        return d

    def clear_services(self) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM services")

    def delete_service(self, service_id: str) -> bool:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM services WHERE id = ?", (service_id,))
            return cur.rowcount > 0

    # --- Quote Requests (orçamento por foto com aprovação da dona) ---

    @staticmethod
    def _decode_quote(row: dict[str, Any]) -> dict[str, Any]:
        try:
            row["services"] = json.loads(row.get("services_json") or "[]")
        except json.JSONDecodeError:
            row["services"] = []
        row["photo_received"] = bool(row.get("photo_received"))
        return row

    def create_or_update_quote_request(
        self,
        phone: str,
        services: list[str],
        customer_name: str = "",
        notes: str = "",
        status: str = "awaiting_photo",
    ) -> dict[str, Any]:
        now = _utc_now_iso()
        with self._conn() as conn:
            existing = conn.execute(
                """
                SELECT * FROM quote_requests
                WHERE phone = ? AND status IN ('awaiting_photo', 'awaiting_owner')
                ORDER BY id DESC LIMIT 1
                """,
                (phone,),
            ).fetchone()
            if existing is not None:
                new_name = customer_name.strip() or existing["customer_name"]
                new_notes = notes.strip() or existing["notes"]
                conn.execute(
                    """
                    UPDATE quote_requests
                    SET customer_name = ?, services_json = ?, notes = ?, status = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        new_name,
                        json.dumps(services, ensure_ascii=False),
                        new_notes,
                        status,
                        now,
                        existing["id"],
                    ),
                )
                row = conn.execute("SELECT * FROM quote_requests WHERE id = ?", (existing["id"],)).fetchone()
            else:
                cur = conn.execute(
                    """
                    INSERT INTO quote_requests (
                        phone, customer_name, services_json, notes,
                        photo_received, photo_mime, status, quoted_price, owner_notes,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, 0, '', ?, NULL, '', ?, ?)
                    """,
                    (
                        phone,
                        customer_name.strip(),
                        json.dumps(services, ensure_ascii=False),
                        notes.strip(),
                        status,
                        now,
                        now,
                    ),
                )
                row = conn.execute("SELECT * FROM quote_requests WHERE id = ?", (cur.lastrowid,)).fetchone()
        return self._decode_quote(dict(row))

    def get_active_quote_for_phone(
        self,
        phone: str,
        statuses: tuple[str, ...] = ("awaiting_photo", "awaiting_owner", "quoted"),
    ) -> dict[str, Any] | None:
        placeholders = ",".join("?" for _ in statuses)
        with self._conn() as conn:
            row = conn.execute(
                f"""
                SELECT * FROM quote_requests
                WHERE phone = ? AND status IN ({placeholders})
                ORDER BY id DESC LIMIT 1
                """,
                (phone, *statuses),
            ).fetchone()
        return self._decode_quote(dict(row)) if row else None

    def mark_quote_photo_received(self, quote_id: int, photo_mime: str = "image/jpeg", notes: str = "") -> dict[str, Any]:
        now = _utc_now_iso()
        with self._conn() as conn:
            existing = conn.execute("SELECT notes FROM quote_requests WHERE id = ?", (quote_id,)).fetchone()
            merged_notes = (existing["notes"] if existing else "") or ""
            if notes.strip():
                merged_notes = f"{merged_notes} | {notes.strip()}".strip(" |")
            conn.execute(
                """
                UPDATE quote_requests
                SET photo_received = 1, photo_mime = ?, notes = ?, status = 'awaiting_owner', updated_at = ?
                WHERE id = ?
                """,
                (photo_mime, merged_notes, now, quote_id),
            )
            row = conn.execute("SELECT * FROM quote_requests WHERE id = ?", (quote_id,)).fetchone()
        return self._decode_quote(dict(row))

    def get_pending_owner_quotes(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM quote_requests
                WHERE status = 'awaiting_owner'
                ORDER BY id DESC
                """
            ).fetchall()
        return [self._decode_quote(dict(r)) for r in rows]

    def get_quote_by_id(self, quote_id: int) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM quote_requests WHERE id = ?", (quote_id,)).fetchone()
        return self._decode_quote(dict(row)) if row else None

    def set_quote_price(self, quote_id: int, quoted_price: float, owner_notes: str = "") -> dict[str, Any] | None:
        now = _utc_now_iso()
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE quote_requests
                SET quoted_price = ?, owner_notes = ?, status = 'quoted', updated_at = ?
                WHERE id = ?
                """,
                (float(quoted_price), owner_notes.strip(), now, quote_id),
            )
            row = conn.execute("SELECT * FROM quote_requests WHERE id = ?", (quote_id,)).fetchone()
        return self._decode_quote(dict(row)) if row else None

    def mark_quote_booked(self, quote_id: int) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE quote_requests SET status = 'booked', updated_at = ? WHERE id = ?",
                (_utc_now_iso(), quote_id),
            )

    def get_studio_settings(self) -> dict[str, Any]:
        with self._conn() as conn:
            rows = conn.execute("SELECT key, value_json FROM studio_settings").fetchall()
        data: dict[str, Any] = {}
        for r in rows:
            try:
                data[r["key"]] = json.loads(r["value_json"])
            except json.JSONDecodeError:
                continue
        return data

    def save_studio_settings(self, updates: dict[str, Any]) -> None:
        now = _utc_now_iso()
        with self._conn() as conn:
            for key, value in updates.items():
                conn.execute(
                    """
                    INSERT INTO studio_settings (key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (key, json.dumps(value, ensure_ascii=False), now),
                )

    @staticmethod
    def _decode_appointment(row: dict[str, Any]) -> dict[str, Any]:
        try:
            row["services"] = json.loads(row.get("services_json", "[]"))
        except json.JSONDecodeError:
            row["services"] = []
        return row
