"""
buffer.py
===============================================================================
Buffer SQLite persisten dengan antrean keluar berprioritas untuk perangkat Edge.
Aturan keras (README bagian 4.3):
1. Prioritas pengiriman:
   - Priority 1: Alarm (Waspada / Siaga / Awas)
   - Priority 2: Data telemetri terbaru
   - Priority 3: Riwayat telemetri lama
2. Ketika buffer penuh: buang riwayat non-alarm tertua (priority 3 lalu 2).
   JANGAN PERNAH membuang alarm yang belum terkirim!
3. Pesan hanya dihapus dari buffer setelah broker MQTT mengembalikan PUBACK.
===============================================================================
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BufferedMessage:
    msg_id: str
    node_id: str
    recorded_at_utc: str
    priority: int
    is_alarm: bool
    topic: str
    payload_json: str


class PriorityBuffer:
    """Antrean persisten berbasis SQLite (WAL mode) dengan prioritas pengiriman."""

    def __init__(self, db_path: Path | str, max_rows: int = 500) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_rows = max_rows
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS outbound_queue (
                    msg_id           TEXT PRIMARY KEY,
                    node_id          TEXT NOT NULL,
                    recorded_at_utc  TEXT NOT NULL,
                    distance_cm      REAL NOT NULL,
                    water_level_cm   REAL NOT NULL,
                    local_status     TEXT NOT NULL,
                    priority         INTEGER NOT NULL CHECK (priority IN (1, 2, 3)),
                    is_alarm         INTEGER NOT NULL CHECK (is_alarm IN (0, 1)),
                    topic            TEXT NOT NULL,
                    payload_json     TEXT NOT NULL,
                    created_at_utc   TEXT NOT NULL
                );
                """
            )
            self._conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_outbound_priority
                ON outbound_queue (priority ASC, created_at_utc ASC);
                """
            )

    def count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) AS cnt FROM outbound_queue").fetchone()
        return int(row["cnt"]) if row else 0

    def stats(self) -> dict[str, int]:
        rows = self._conn.execute(
            "SELECT priority, COUNT(*) AS cnt FROM outbound_queue GROUP BY priority"
        ).fetchall()
        counts = {1: 0, 2: 0, 3: 0}
        for r in rows:
            counts[int(r["priority"])] = int(r["cnt"])
        return {
            "p1_alarm": counts[1],
            "p2_latest": counts[2],
            "p3_history": counts[3],
            "total": sum(counts.values()),
        }

    def enqueue(
        self,
        *,
        msg_id: str,
        node_id: str,
        recorded_at_utc: str,
        distance_cm: float,
        water_level_cm: float,
        local_status: str,
        is_alarm: bool,
        topic: str,
        payload: dict[str, Any],
    ) -> bool:
        """
        Simpan pesan ke SQLite. Mengembalikan True jika berhasil masuk buffer,
        atau False jika buffer penuh seluruhnya oleh alarm yang belum terkirim
        dan pesan masuk bukan alarm.
        """
        priority = 1 if is_alarm else 2
        created_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

        # Pastikan payload membawa prioritas yang konsisten
        payload_out = dict(payload)
        payload_out["priority"] = priority
        payload_json = json.dumps(payload_out, separators=(",", ":"))

        with self._conn:
            # Turunkan data terbaru non-alarm sebelumnya menjadi riwayat (2 -> 3)
            if not is_alarm:
                self._conn.execute(
                    "UPDATE outbound_queue SET priority = 3 WHERE is_alarm = 0 AND priority = 2"
                )

            current_total = self.count()
            while current_total >= self.max_rows:
                # Cari non-alarm tertua dengan prioritas terendah (3 dulu, lalu 2)
                victim = self._conn.execute(
                    """
                    SELECT msg_id FROM outbound_queue
                    WHERE is_alarm = 0 AND priority IN (3, 2)
                    ORDER BY priority DESC, created_at_utc ASC, rowid ASC
                    LIMIT 1
                    """
                ).fetchone()

                if victim is None:
                    # Buffer penuh 100% oleh alarm -> JANGAN pernah buang alarm!
                    if not is_alarm:
                        return False
                    # Jika pesan baru juga alarm, paksa ruang baru tidak dibuang kecuali sangat darurat;
                    # tetap simpan alarm baru agar alarm tidak hilang.
                    break

                self._conn.execute("DELETE FROM outbound_queue WHERE msg_id = ?", (victim["msg_id"],))
                current_total -= 1

            self._conn.execute(
                """
                INSERT OR IGNORE INTO outbound_queue (
                    msg_id, node_id, recorded_at_utc, distance_cm, water_level_cm,
                    local_status, priority, is_alarm, topic, payload_json, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg_id,
                    node_id,
                    recorded_at_utc,
                    float(distance_cm),
                    float(water_level_cm),
                    local_status,
                    priority,
                    1 if is_alarm else 0,
                    topic,
                    payload_json,
                    created_at,
                ),
            )
        return True

    def peek_next_batch(self, limit: int = 10) -> list[BufferedMessage]:
        """Ambil batch berikutnya berdasarkan urutan prioritas: Alarm (1) > Terbaru (2) > Riwayat (3)."""
        rows = self._conn.execute(
            """
            SELECT msg_id, node_id, recorded_at_utc, priority, is_alarm, topic, payload_json
            FROM outbound_queue
            ORDER BY priority ASC, created_at_utc ASC, rowid ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            BufferedMessage(
                msg_id=r["msg_id"],
                node_id=r["node_id"],
                recorded_at_utc=r["recorded_at_utc"],
                priority=int(r["priority"]),
                is_alarm=bool(r["is_alarm"]),
                topic=r["topic"],
                payload_json=r["payload_json"],
            )
            for r in rows
        ]

    def ack_delete(self, msg_id: str) -> None:
        """Hapus pesan dari buffer HANYA setelah menerima PUBACK dari broker."""
        with self._conn:
            self._conn.execute("DELETE FROM outbound_queue WHERE msg_id = ?", (msg_id,))

    def close(self) -> None:
        self._conn.close()

