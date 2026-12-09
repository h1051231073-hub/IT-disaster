"""
verifikasi_data.py
===============================================================================
Skrip verifikasi data untuk Uji Gangguan 5 Langkah (R5):
- Memeriksa COUNT(*), COUNT(DISTINCT msg_id), dan mendeteksi ada/tidaknya duplikat
  di PostGIS Fog maupun Cloud.
- Mendukung mode `--save-baseline` (sebelum putus link) dan `--compare`
  (sesudah pemulihan) untuk membuktikan tidak ada data hilang dan 0 duplikat.
===============================================================================
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "fog"))
import db as fog_db  # noqa: E402

BASELINE_FILE = ROOT_DIR / "test" / "r5_baseline_snapshot.json"


def inspect_db(target: str) -> dict:
    conn = fog_db.connect_postgis(target)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*) AS total_rows,
                    COUNT(DISTINCT msg_id) AS unique_msg_ids,
                    COUNT(*) FILTER (WHERE is_alarm) AS total_alarms,
                    COUNT(*) FILTER (WHERE NOT synced_to_cloud) AS unsynced_rows,
                    MIN(recorded_at) AS first_utc,
                    MAX(recorded_at) AS last_utc
                FROM sensor_readings;
                """
            )
            row = cur.fetchone()
            cur.execute(
                """
                SELECT local_status, COUNT(*)
                FROM sensor_readings
                GROUP BY local_status
                ORDER BY local_status;
                """
            )
            by_status = {r[0]: int(r[1]) for r in cur.fetchall()}
    finally:
        conn.close()

    total_rows, unique_ids, total_alarms, unsynced, first_utc, last_utc = row
    duplicates = int(total_rows) - int(unique_ids)
    return {
        "target": target,
        "checked_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_rows": int(total_rows),
        "unique_msg_ids": int(unique_ids),
        "duplicates": duplicates,
        "total_alarms": int(total_alarms),
        "unsynced_rows": int(unsynced),
        "first_recorded_utc": first_utc.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ") if first_utc else None,
        "last_recorded_utc": last_utc.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ") if last_utc else None,
        "by_status": by_status,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Verifikasi keutuhan & bebas duplikat data PostGIS (Uji R5).")
    parser.add_argument("--save-baseline", action="store_true", help="Simpan jumlah COUNT(*) awal sebelum broker dimatikan.")
    parser.add_argument("--compare", action="store_true", help="Bandingkan kondisi sesudah pemulihan dengan baseline.")
    parser.add_argument("--skip-cloud", action="store_true", help="Periksa DB Fog saja jika DB Cloud belum disiapkan.")
    args = parser.parse_args()

    fog_stats = inspect_db("fog")
    cloud_stats = None if args.skip_cloud else inspect_db("cloud")

    print("=== Verifikasi Integritas Data PostGIS (Uji R5) ===")
    print(json.dumps({"fog": fog_stats, "cloud": cloud_stats}, indent=2))

    if fog_stats["duplicates"] != 0:
        raise AssertionError(f"Ditemukan {fog_stats['duplicates']} duplikat pada DB Fog!")
    if cloud_stats and cloud_stats["duplicates"] != 0:
        raise AssertionError(f"Ditemukan {cloud_stats['duplicates']} duplikat pada DB Cloud!")

    if args.save_baseline:
        BASELINE_FILE.write_text(json.dumps({"fog": fog_stats, "cloud": cloud_stats}, indent=2), encoding="utf-8")
        print(f"\n[BASELINE] Disimpan ke {BASELINE_FILE.relative_to(ROOT_DIR)}. Silakan matikan broker untuk Uji R5.")

    if args.compare:
        if not BASELINE_FILE.exists():
            raise FileNotFoundError(f"Baseline belum ada: {BASELINE_FILE}. Jalankan `--save-baseline` dulu.")
        base = json.loads(BASELINE_FILE.read_text(encoding="utf-8"))
        delta_fog = fog_stats["total_rows"] - base["fog"]["total_rows"]
        print(f"\n[COMPARE R5] Tambahan baris masuk ke Fog setelah pemulihan: +{delta_fog} baris (duplikat = {fog_stats['duplicates']})")
        if delta_fog < 0:
            raise AssertionError("Jumlah baris berkurang setelah pemulihan!")
        if cloud_stats and base.get("cloud"):
            delta_cloud = cloud_stats["total_rows"] - base["cloud"]["total_rows"]
            print(f"[COMPARE R5] Tambahan baris di Cloud: +{delta_cloud} baris (duplikat = {cloud_stats['duplicates']})")


if __name__ == "__main__":
    main()

