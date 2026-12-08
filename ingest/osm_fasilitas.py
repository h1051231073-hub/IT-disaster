"""
osm_fasilitas.py
===============================================================================
Mengambil titik fasilitas evakuasi & kesehatan (rumah sakit, puskesmas/klinik,
sekolah, kantor pemerintahan/BPBD) sekitar Kota Sintang dari OpenStreetMap
(Overpass API, lisensi ODbL) ke tabel `fasilitas_osm` di PostGIS.
===============================================================================
"""

from __future__ import annotations

import argparse
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# Bounding box sekitar Kota Sintang & Muara Melawi
SINTANG_BBOX = "(0.04,111.45,0.12,111.55)"

UPSERT_FAC_SQL = """
INSERT INTO fasilitas_osm (fasilitas_id, nama_fasilitas, jenis, kapasitas, geom)
VALUES (%s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))
ON CONFLICT (fasilitas_id) DO UPDATE SET
    nama_fasilitas = EXCLUDED.nama_fasilitas,
    jenis = EXCLUDED.jenis,
    geom = EXCLUDED.geom;
"""


def _classify_facility(tags: dict) -> tuple[str, str]:
    amenity = tags.get("amenity", "")
    office = tags.get("office", "")
    if amenity == "hospital":
        return "Rumah Sakit", "Layanan rujukan & IGD"
    if amenity in ("clinic", "doctors", "health_post"):
        return "Puskesmas", "Pos kesehatan darurat"
    if amenity == "school":
        return "Sekolah", "Potensi titik evakuasi sementara"
    if office == "government":
        return "Posko Pemerintah/BPBD", "Koordinasi & logistik"
    return "Fasilitas Umum", "Pendukung evakuasi"


def run_osm_ingest(refresh: bool = False, dry_run: bool = False, db_target: str = "fog") -> list[dict]:
    query = (
        f"[out:json][timeout:25];("
        f'node["amenity"~"hospital|clinic|doctors|school"]{SINTANG_BBOX};'
        f'way["amenity"~"hospital|clinic|doctors|school"]{SINTANG_BBOX};'
        f'node["office"="government"]{SINTANG_BBOX};'
        f'way["office"="government"]{SINTANG_BBOX};'
        f");out center 60;"
    )
    body = urllib.parse.urlencode({"data": query}).encode("utf-8")
    cache_path = common.RAW_DIR / "ingest_osm_sintang.json"

    data = None
    used_stale = False
    last_err = None

    for endpoint in OVERPASS_ENDPOINTS:
        try:
            data, used_stale = common.fetch_json_cached(
                endpoint,
                cache_path,
                ttl_seconds=24 * 3600,
                refresh=refresh,
                post_data=body,
                timeout=30,
                max_retries=2,
            )
            break
        except Exception as exc:
            last_err = exc
            continue

    if data is None:
        print(f"[OSM WARN] Overpass API gagal ({last_err}); mempertahankan data fasilitas seed yang ada di DB.")
        return []

    records: list[dict] = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        name = tags.get("name")
        if not name:
            continue
        lat = el.get("lat") or el.get("center", {}).get("lat")
        lon = el.get("lon") or el.get("center", {}).get("lon")
        if lat is None or lon is None:
            continue
        jenis, kapasitas = _classify_facility(tags)
        records.append(
            {
                "fasilitas_id": f"OSM-{el.get('type', 'n')[0].upper()}-{el.get('id')}",
                "nama_fasilitas": name,
                "jenis": jenis,
                "kapasitas": kapasitas,
                "lat": float(lat),
                "lon": float(lon),
            }
        )

    print(
        f"[OSM] Diperoleh {len(records)} fasilitas bernamakan di Sintang (ODbL) "
        f"| status={'CACHE' if used_stale else 'OK'}"
    )

    if dry_run or not records:
        return records

    for target in common.get_target_dbs(db_target):
        conn = common.fog_db.connect_postgis(target)
        try:
            with conn:
                with conn.cursor() as cur:
                    for rec in records:
                        cur.execute(
                            UPSERT_FAC_SQL,
                            (
                                rec["fasilitas_id"],
                                rec["nama_fasilitas"],
                                rec["jenis"],
                                rec["kapasitas"],
                                rec["lon"],
                                rec["lat"],
                            ),
                        )
            common.record_ingest_status(
                conn,
                "osm",
                "stale" if used_stale else "ok",
                len(records),
                "OpenStreetMap Overpass API (ODbL)",
            )
            print(f"[OSM -> {target.upper()}] Tersimpan {len(records)} fasilitas ke PostGIS.")
        finally:
            conn.close()

    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest fasilitas Sintang dari OpenStreetMap Overpass API.")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--db", choices=["fog", "cloud", "both"], default="fog")
    args = parser.parse_args()
    run_osm_ingest(refresh=args.refresh, dry_run=args.dry_run, db_target=args.db)


if __name__ == "__main__":
    main()

