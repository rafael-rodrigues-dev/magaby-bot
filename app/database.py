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
                """
            )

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

    @staticmethod
    def _decode_appointment(row: dict[str, Any]) -> dict[str, Any]:
        try:
            row["services"] = json.loads(row.get("services_json", "[]"))
        except json.JSONDecodeError:
            row["services"] = []
        return row
