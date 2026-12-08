"""
glofas_ingest.py
===============================================================================
Open API #1: Mengambil debit sungai terbaru & prakiraan dari Open-Meteo Flood
(GloFAS) serta hujan harian terbaru (Open-Meteo Forecast) untuk Kab. Sintang,
lalu menyimpannya ke tabel `glofas_forecasts` di PostGIS.
===============================================================================
"""

from __future__ import annotations

import argparse
import os
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

FLOOD_URL = "https://flood-api.open-meteo.com/v1/flood"
WEATHER_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

UPSERT_SQL = """
INSERT INTO glofas_forecasts (
    point_id, forecast_date, issued_at, river_discharge_m3s, rain_24h_mm, geom
)
VALUES (%s, %s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))
ON CONFLICT (point_id, forecast_date) DO UPDATE SET
    issued_at = EXCLUDED.issued_at,
    river_discharge_m3s = EXCLUDED.river_discharge_m3s,
    rain_24h_mm = EXCLUDED.rain_24h_mm,
    geom = EXCLUDED.geom;
"""


def run_glofas_ingest(refresh: bool = False, dry_run: bool = False, db_target: str = "fog") -> list[dict]:
    common.fog_db.load_dotenv()
    lat = float(os.getenv("SINTANG_LAT", "0.0802"))
    lon = float(os.getenv("SINTANG_LON", "111.4955"))
    point_id = "GLOFAS-STG-01"

    flood_query = urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lon,
            "daily": "river_discharge",
            "past_days": 14,
            "forecast_days": 5,
        }
    )
    rain_query = urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lon,
            "daily": "precipitation_sum",
            "past_days": 14,
            "forecast_days": 5,
            "timezone": "UTC",
        }
    )

    flood_json, flood_stale = common.fetch_json_cached(
        f"{FLOOD_URL}?{flood_query}",
        common.RAW_DIR / "ingest_glofas_latest.json",
        ttl_seconds=3 * 3600,
        refresh=refresh,
    )
    rain_json, rain_stale = common.fetch_json_cached(
        f"{WEATHER_FORECAST_URL}?{rain_query}",
        common.RAW_DIR / "ingest_openmeteo_rain_latest.json",
        ttl_seconds=3 * 3600,
        refresh=refresh,
    )

    rain_map = dict(
        zip(
            rain_json["daily"]["time"],
            rain_json["daily"]["precipitation_sum"],
        )
    )
    grid_lat = float(flood_json.get("latitude", lat))
    grid_lon = float(flood_json.get("longitude", lon))
    issued_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    records: list[dict] = []
    for d_str, q_val in zip(flood_json["daily"]["time"], flood_json["daily"]["river_discharge"]):
        if q_val is None:
            continue
        r_val = rain_map.get(d_str)
        records.append(
            {
                "point_id": point_id,
                "forecast_date": d_str,
                "issued_at": issued_at,
                "river_discharge_m3s": round(float(q_val), 2),
                "rain_24h_mm": round(float(r_val), 2) if r_val is not None else 0.0,
                "grid_lat": grid_lat,
                "grid_lon": grid_lon,
            }
        )

    is_stale = flood_stale or rain_stale
    print(
        f"[GLOFAS] Diperoleh {len(records)} hari (grid={grid_lat:.4f},{grid_lon:.4f}) "
        f"| status={'STALE CACHE' if is_stale else 'SEGAR'}"
    )
    if records:
        print(
            f"         Rentang: {records[0]['forecast_date']} s.d. {records[-1]['forecast_date']} "
            f"| Terakhir: {records[-1]['river_discharge_m3s']} m3/s"
        )

    if dry_run:
        return records

    for target in common.get_target_dbs(db_target):
        conn = common.fog_db.connect_postgis(target)
        try:
            with conn:
                with conn.cursor() as cur:
                    for rec in records:
                        cur.execute(
                            UPSERT_SQL,
                            (
                                rec["point_id"],
                                rec["forecast_date"],
                                rec["issued_at"],
                                rec["river_discharge_m3s"],
                                rec["rain_24h_mm"],
                                rec["grid_lon"],
                                rec["grid_lat"],
                            ),
                        )
            common.record_ingest_status(
                conn,
                "glofas",
                "stale" if is_stale else "ok",
                len(records),
                "Open-Meteo Flood API (GloFAS) + Forecast Rain",
            )
            print(f"[GLOFAS -> {target.upper()}] Tersimpan {len(records)} baris ke PostGIS.")
        finally:
            conn.close()

    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest Open-Meteo GloFAS terbaru ke PostGIS.")
    parser.add_argument("--refresh", action="store_true", help="Abaikan TTL cache dan ambil ulang dari API.")
    parser.add_argument("--dry-run", action="store_true", help="Ambil & cache API tanpa menulis ke PostgreSQL.")
    parser.add_argument("--db", choices=["fog", "cloud", "both"], default="fog")
    args = parser.parse_args()
    run_glofas_ingest(refresh=args.refresh, dry_run=args.dry_run, db_target=args.db)


if __name__ == "__main__":
    main()

