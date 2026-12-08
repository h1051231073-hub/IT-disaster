"""
bmkg_ingest.py
===============================================================================
Open API #2: Mengambil prakiraan cuaca resmi BMKG per kelurahan/desa (`adm4`)
di Kecamatan Sintang, Kab. Sintang (atribusi wajib BMKG), lalu menyimpan ke
tabel `bmkg_forecasts` di PostGIS.
===============================================================================
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

BMKG_API_URL = "https://api.bmkg.go.id/publik/prakiraan-cuaca"

# Kode wilayah Kemendagri (adm4) terverifikasi untuk kelurahan tepi Kapuas-Melawi Sintang
DEFAULT_SINTANG_ADM4 = [
    "61.05.01.1001",  # Ladang
    "61.05.01.1002",  # Kapuas Kanan Hulu
    "61.05.01.1003",  # Tanjung Puri
    "61.05.01.1006",  # Kapuas Kiri Hulu
]

UPSERT_BMKG_SQL = """
INSERT INTO bmkg_forecasts (
    adm4, desa_nama, forecast_utc, issued_at, temp_c, humidity_pct,
    rain_mm, weather_desc, geom
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))
ON CONFLICT (adm4, forecast_utc) DO UPDATE SET
    issued_at = EXCLUDED.issued_at,
    temp_c = EXCLUDED.temp_c,
    humidity_pct = EXCLUDED.humidity_pct,
    rain_mm = EXCLUDED.rain_mm,
    weather_desc = EXCLUDED.weather_desc;
"""


def _parse_bmkg_payload(payload: dict, issued_at: str) -> list[dict]:
    loc = payload.get("lokasi", {})
    adm4 = str(loc.get("adm4", ""))
    desa = str(loc.get("desa", adm4))
    lat = float(loc.get("lat", 0.0802))
    lon = float(loc.get("lon", 111.4955))

    rows: list[dict] = []
    for block in payload.get("data", []):
        for day_slots in block.get("cuaca", []):
            for slot in day_slots:
                utc_dt = slot.get("datetime") or slot.get("utc_datetime")
                if not utc_dt:
                    continue
                if " " in utc_dt and "T" not in utc_dt:
                    utc_dt = utc_dt.replace(" ", "T") + "Z"
                rows.append(
                    {
                        "adm4": adm4,
                        "desa_nama": desa,
                        "forecast_utc": utc_dt,
                        "issued_at": issued_at,
                        "temp_c": float(slot["t"]) if slot.get("t") is not None else None,
                        "humidity_pct": float(slot["hu"]) if slot.get("hu") is not None else None,
                        "rain_mm": float(slot.get("tp", 0.0) or 0.0),
                        "weather_desc": str(slot.get("weather_desc", "")),
                        "lat": lat,
                        "lon": lon,
                    }
                )
    return rows


def run_bmkg_ingest(refresh: bool = False, dry_run: bool = False, db_target: str = "fog") -> list[dict]:
    common.fog_db.load_dotenv()
    adm4_env = os.getenv("BMKG_ADM4_LIST", "")
    adm4_codes = [c.strip() for c in adm4_env.split(",") if c.strip()] if adm4_env else DEFAULT_SINTANG_ADM4

    issued_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    all_rows: list[dict] = []
    any_stale = False

    for code in adm4_codes:
        url = f"{BMKG_API_URL}?adm4={code}"
        cache_file = common.RAW_DIR / f"ingest_bmkg_{code.replace('.', '_')}.json"
        payload, is_stale = common.fetch_json_cached(
            url, cache_file, ttl_seconds=3600, refresh=refresh
        )
        any_stale = any_stale or is_stale
        all_rows.extend(_parse_bmkg_payload(payload, issued_at))
        time.sleep(0.3)

    desas = sorted({r["desa_nama"] for r in all_rows})
    print(
        f"[BMKG] Diperoleh {len(all_rows)} slot prakiraan ({len(desas)} kelurahan: {', '.join(desas)}) "
        f"| status={'STALE CACHE' if any_stale else 'SEGAR'}"
    )

    if dry_run:
        return all_rows

    for target in common.get_target_dbs(db_target):
        conn = common.fog_db.connect_postgis(target)
        try:
            with conn:
                with conn.cursor() as cur:
                    for rec in all_rows:
                        cur.execute(
                            UPSERT_BMKG_SQL,
                            (
                                rec["adm4"],
                                rec["desa_nama"],
                                rec["forecast_utc"],
                                rec["issued_at"],
                                rec["temp_c"],
                                rec["humidity_pct"],
                                rec["rain_mm"],
                                rec["weather_desc"],
                                rec["lon"],
                                rec["lat"],
                            ),
                        )
            common.record_ingest_status(
                conn,
                "bmkg",
                "stale" if any_stale else "ok",
                len(all_rows),
                "Prakiraan Cuaca Terbuka BMKG (atribusi wajib)",
            )
            print(f"[BMKG -> {target.upper()}] Tersimpan {len(all_rows)} slot prakiraan ke PostGIS.")
        finally:
            conn.close()

    return all_rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest prakiraan cuaca BMKG per desa/kelurahan Sintang.")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--db", choices=["fog", "cloud", "both"], default="fog")
    args = parser.parse_args()
    run_bmkg_ingest(refresh=args.refresh, dry_run=args.dry_run, db_target=args.db)


if __name__ == "__main__":
    main()

