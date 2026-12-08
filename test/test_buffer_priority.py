"""
test_buffer_priority.py
===============================================================================
Pengujian unit otomatis (tanpa memerlukan broker/DB hidup) untuk membuktikan
aturan keras Edge Buffer (R3 & R5):
1. Evaluasi ambang lokal bekerja mandiri.
2. Antrean SQLite persisten bertahan antar-restart proses.
3. Pengiriman memprioritaskan Alarm (1) > Telemetri Terbaru (2) > Riwayat (3).
4. Saat buffer penuh, riwayat lama dibuang dan alarm TIDAK PERNAH dibuang.
5. Pesan hanya hilang setelah `ack_delete(msg_id)` dipanggil.
===============================================================================
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "edge"))

from buffer import PriorityBuffer  # noqa: E402
import config as edge_config  # noqa: E402


class TestEdgePriorityBuffer(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test_buffer.db"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _make_payload(self, msg_id: str, water_cm: float, status: str, is_alarm: bool) -> dict:
        return {
            "msg_id": msg_id,
            "node_id": "NODE-STG-01",
            "recorded_at_utc": "2026-12-08T02:30:00Z",
            "distance_cm": 600.0 - water_cm,
            "water_level_cm": water_cm,
            "local_status": status,
            "is_alarm": is_alarm,
            "is_simulated": True,
            "label": "SIMULASI",
        }

    def test_local_alarm_thresholds(self) -> None:
        self.assertEqual(edge_config.evaluate_local_alarm(310.0)[:2], ("NORMAL", False))
        self.assertEqual(edge_config.evaluate_local_alarm(385.0)[:2], ("WASPADA", True))
        self.assertEqual(edge_config.evaluate_local_alarm(430.0)[:2], ("SIAGA", True))
        self.assertEqual(edge_config.evaluate_local_alarm(490.0)[:2], ("AWAS", True))

    def test_priority_order_and_persistence_across_restart(self) -> None:
        buf = PriorityBuffer(self.db_path, max_rows=10)
        # Masuk 2 data normal dulu (item 1 otomatis turun jadi P3 riwayat saat item 2 masuk)
        buf.enqueue(
            msg_id="m-hist",
            node_id="NODE-STG-01",
            recorded_at_utc="2026-12-08T02:00:00Z",
            distance_cm=290.0,
            water_level_cm=310.0,
            local_status="NORMAL",
            is_alarm=False,
            topic="kapuas/ews/sintang/NODE-STG-01/telemetry",
            payload=self._make_payload("m-hist", 310.0, "NORMAL", False),
        )
        buf.enqueue(
            msg_id="m-latest",
            node_id="NODE-STG-01",
            recorded_at_utc="2026-12-08T02:01:00Z",
            distance_cm=285.0,
            water_level_cm=315.0,
            local_status="NORMAL",
            is_alarm=False,
            topic="kapuas/ews/sintang/NODE-STG-01/telemetry",
            payload=self._make_payload("m-latest", 315.0, "NORMAL", False),
        )
        # Lalu masuk 1 alarm (P1) — harus keluar PALING PERTAMA saat dikirim ulang
        buf.enqueue(
            msg_id="m-alarm",
            node_id="NODE-STG-01",
            recorded_at_utc="2026-12-08T02:02:00Z",
            distance_cm=150.0,
            water_level_cm=450.0,
            local_status="SIAGA",
            is_alarm=True,
            topic="kapuas/ews/sintang/NODE-STG-01/alarm",
            payload=self._make_payload("m-alarm", 450.0, "SIAGA", True),
        )
        buf.close()

        # Simulasi proses mati & hidup kembali dari file SQLite yang sama
        buf_reopened = PriorityBuffer(self.db_path, max_rows=10)
        batch = buf_reopened.peek_next_batch(limit=10)
        self.assertEqual([m.msg_id for m in batch], ["m-alarm", "m-latest", "m-hist"])

        # Hapus hanya setelah ACK
        buf_reopened.ack_delete("m-alarm")
        self.assertEqual(buf_reopened.count(), 2)
        buf_reopened.close()

    def test_buffer_full_evicts_history_never_alarms(self) -> None:
        buf = PriorityBuffer(self.db_path, max_rows=3)
        # 2 alarm + 1 normal
        for mid in ("a-1", "a-2"):
            self.assertTrue(
                buf.enqueue(
                    msg_id=mid,
                    node_id="NODE-STG-01",
                    recorded_at_utc="2026-12-08T02:00:00Z",
                    distance_cm=140.0,
                    water_level_cm=460.0,
                    local_status="SIAGA",
                    is_alarm=True,
                    topic="kapuas/ews/sintang/NODE-STG-01/alarm",
                    payload=self._make_payload(mid, 460.0, "SIAGA", True),
                )
            )
        self.assertTrue(
            buf.enqueue(
                msg_id="n-old",
                node_id="NODE-STG-01",
                recorded_at_utc="2026-12-08T02:01:00Z",
                distance_cm=280.0,
                water_level_cm=320.0,
                local_status="NORMAL",
                is_alarm=False,
                topic="kapuas/ews/sintang/NODE-STG-01/telemetry",
                payload=self._make_payload("n-old", 320.0, "NORMAL", False),
            )
        )
        # Buffer penuh (3/3): masuk 1 normal baru -> n-old terbuang, a-1 & a-2 tetap aman!
        self.assertTrue(
            buf.enqueue(
                msg_id="n-new",
                node_id="NODE-STG-01",
                recorded_at_utc="2026-12-08T02:02:00Z",
                distance_cm=275.0,
                water_level_cm=325.0,
                local_status="NORMAL",
                is_alarm=False,
                topic="kapuas/ews/sintang/NODE-STG-01/telemetry",
                payload=self._make_payload("n-new", 325.0, "NORMAL", False),
            )
        )
        ids = [m.msg_id for m in buf.peek_next_batch(limit=10)]
        self.assertEqual(set(ids), {"a-1", "a-2", "n-new"})

        # Tambah alarm ke-3 -> n-new terbuang, seluruh alarm aman!
        self.assertTrue(
            buf.enqueue(
                msg_id="a-3",
                node_id="NODE-STG-01",
                recorded_at_utc="2026-12-08T02:03:00Z",
                distance_cm=110.0,
                water_level_cm=490.0,
                local_status="AWAS",
                is_alarm=True,
                topic="kapuas/ews/sintang/NODE-STG-01/alarm",
                payload=self._make_payload("a-3", 490.0, "AWAS", True),
            )
        )
        # Kini buffer penuh 100% oleh 3 alarm -> data normal baru ditolak agar alarm tidak tertimpa
        self.assertFalse(
            buf.enqueue(
                msg_id="n-blocked",
                node_id="NODE-STG-01",
                recorded_at_utc="2026-12-08T02:04:00Z",
                distance_cm=270.0,
                water_level_cm=330.0,
                local_status="NORMAL",
                is_alarm=False,
                topic="kapuas/ews/sintang/NODE-STG-01/telemetry",
                payload=self._make_payload("n-blocked", 330.0, "NORMAL", False),
            )
        )
        st = buf.stats()
        self.assertEqual(st["p1_alarm"], 3)
        self.assertEqual(st["total"], 3)
        buf.close()


if __name__ == "__main__":
    unittest.main()

