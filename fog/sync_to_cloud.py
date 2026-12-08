"""
sync_to_cloud.py
===============================================================================
Menyinkronkan rekaman `sensor_readings` yang belum tersinkron dari PostGIS Fog
(`FOG_DB_*`) ke PostGIS Cloud (`CLOUD_DB_*`) secara idempoten (`ON CONFLICT DO NOTHING`).
===============================================================================
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db as fog_db  # noqa: E402

FETCH_NODES_SQL = """
SELECT node_id, nama_pos, kabupaten, is_simulated,
       ambang_waspada_cm, ambang_siaga_cm, ambang_awas_cm, ST_AsText(geom)
FROM sensor_nodes;
"""

UPSERT_NODE_CLOUD_SQL = """
INSERT INTO sensor_nodes (
    node_id, nama_pos, kabupaten, is_simulated,
    ambang_waspada_cm, ambang_siaga_cm, ambang_awas_cm, geom
)
VALUES (%s, %s, %s, %s, %s, %s, %s, ST_SetSRID(ST_GeomFromText(%s), 4326))
ON CONFLICT (node_id) DO NOTHING;
"""

FETCH_UNSYNCED_SQL = """
SELECT id, msg_id::text, node_id, recorded_at, received_at,
       distance_cm, water_level_cm, local_status, priority,
       is_alarm, is_simulated, source_device
FROM sensor_readings
WHERE synced_to_cloud = FALSE
ORDER BY priority ASC, id ASC
LIMIT %s;
"""

UPSERT_CLOUD_SQL = """
INSERT INTO sensor_readings (
    msg_id, node_id, recorded_at, received_at, distance_cm, water_level_cm,
    local_status, priority, is_alarm, is_simulated, source_device, synced_to_cloud
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
ON CONFLICT (msg_id) DO NOTHING;
"""

MARK_SYNCED_SQL = """
UPDATE sensor_readings
SET synced_to_cloud = TRUE
WHERE id = ANY(%s);
"""


def sync_once(batch_size: int = 100) -> int:
    fog_conn = fog_db.connect_postgis("fog")
    cloud_conn = fog_db.connect_postgis("cloud")
    total_synced = 0

    try:
        # Pastikan metadata node tersedia di Cloud sebelum menyinkronkan bacaan
        with fog_conn.cursor() as fcur:
            fcur.execute(FETCH_NODES_SQL)
            node_rows = fcur.fetchall()
        if node_rows:
            with cloud_conn:
                with cloud_conn.cursor() as ccur:
                    for nr in node_rows:
                        ccur.execute(UPSERT_NODE_CLOUD_SQL, nr)

        while True:
            with fog_conn.cursor() as fcur:
                fcur.execute(FETCH_UNSYNCED_SQL, (batch_size,))
                rows = fcur.fetchall()

            if not rows:
                break

            synced_ids: list[int] = []
            with cloud_conn:
                with cloud_conn.cursor() as ccur:
                    for r in rows:
                        ccur.execute(UPSERT_CLOUD_SQL, r[1:])
                        synced_ids.append(r[0])

            with fog_conn:
                with fog_conn.cursor() as fcur:
                    fcur.execute(MARK_SYNCED_SQL, (synced_ids,))

            total_synced += len(synced_ids)
            print(f"[SYNC FOG->CLOUD] Tersinkron {len(synced_ids)} baris (total sesi={total_synced})")
    finally:
        fog_conn.close()
        cloud_conn.close()

    return total_synced


def main() -> None:
    parser = argparse.ArgumentParser(description="Sinkronisasi PostGIS Fog ke PostGIS Cloud.")
    parser.add_argument("--once", action="store_true", help="Jalankan satu kali lalu keluar.")
    parser.add_argument("--interval", type=float, default=10.0, help="Interval polling sinkronisasi (detik).")
    args = parser.parse_args()

    if args.once:
        synced = sync_once()
        print(f"Selesai sinkron sekali jalan: {synced} baris.")
        return

    print("=== Sinkronisasi Fog -> Cloud Berjalan (Ctrl+C untuk berhenti) ===")
    try:
        while True:
            try:
                sync_once()
            except Exception as exc:
                print(f"[SYNC WARN] Sinkron tertunda (akan diulang): {exc}")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nSinkronisasi dihentikan.")


if __name__ == "__main__":
    main()

