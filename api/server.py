"""
server.py
===============================================================================
Server HTTP ringan (tanpa dependensi eksternal tambahan) yang melayani:
1. File statis frontend (`frontend/index.html`, `css/`, `js/`) pada `/`
2. `GET /api/health` -> memeriksa konektivitas PostgreSQL/PostGIS
3. `GET /api/dashboard` -> membaca langsung dari PostGIS (bukan API eksternal)
   termasuk mengeksekusi 3 kueri spasial wajib R4:
   - `ST_Intersects` (poligon genangan x batas desa)
   - `ST_DWithin` (`::geography`, meter — fasilitas terdekat)
   - `ST_Buffer` (`::geography`, meter — zona waspada)

Jalankan di VPS:
    python api/server.py --host 0.0.0.0 --port 8080 --db fog
===============================================================================
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import socket
import sys
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
sys.path.insert(0, str(ROOT_DIR / "fog"))
import db as fog_db  # noqa: E402


def _geojson_polygon_to_latlng_ring(geom_json_str: str) -> list[list[float]]:
    """Konversi GeoJSON Polygon/MultiPolygon ([lon, lat]) ke ring [[lat, lon], ...] untuk Leaflet."""
    gj = json.loads(geom_json_str)
    gtype = gj.get("type")
    coords = gj.get("coordinates", [])
    ring = []
    if gtype == "Polygon" and coords:
        ring = coords[0]
    elif gtype == "MultiPolygon" and coords and coords[0]:
        ring = coords[0][0]
    return [[float(pt[1]), float(pt[0])] for pt in ring]


def _geojson_line_to_latlng(geom_json_str: str) -> list[list[float]]:
    gj = json.loads(geom_json_str)
    coords = gj.get("coordinates", [])
    return [[float(pt[1]), float(pt[0])] for pt in coords]


def _age_minutes(dt_utc: datetime | None, now_utc: datetime) -> int:
    if dt_utc is None:
        return 9999
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=timezone.utc)
    return max(0, int((now_utc - dt_utc).total_seconds() // 60))


def _is_mqtt_broker_online(host: str | None = None, port: int | None = None, timeout: float = 0.6) -> bool:
    """Cek real-time apakah port TCP broker MQTT (default 127.0.0.1:1883) aktif."""
    target_host = host or os.getenv("MQTT_HOST", "127.0.0.1")
    target_port = port or int(os.getenv("MQTT_PORT", "1883"))
    try:
        with socket.create_connection((target_host, target_port), timeout=timeout):
            return True
    except OSError:
        return False


def _read_edge_buffer_queue() -> dict:
    """Membaca jumlah antrean P1/P2/P3 secara read-only dari edge/edge_buffer.db."""
    db_path = ROOT_DIR / "edge" / "edge_buffer.db"
    counts = {1: 0, 2: 0, 3: 0}
    if db_path.exists():
        conn = None
        try:
            uri = f"file:{db_path.as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=0.5)
            rows = conn.execute(
                "SELECT priority, COUNT(*) FROM outbound_queue GROUP BY priority"
            ).fetchall()
            for prio, cnt in rows:
                p_int = int(prio)
                if p_int in counts:
                    counts[p_int] = int(cnt)
        except sqlite3.Error:
            pass
        finally:
            if conn is not None:
                conn.close()
    p1, p2, p3 = counts[1], counts[2], counts[3]
    total = p1 + p2 + p3
    if total > 0:
        note = (
            f"Buffer lokal Edge aktif: {total} pesan tertahan di SQLite "
            f"(P1 Alarm: {p1}, P2 Terbaru: {p2}, P3 Riwayat: {p3})."
        )
    else:
        note = "Antrean SQLite Edge kosong — seluruh pesan telah mendapat PUBACK."
    return {
        "p1Alarm": p1,
        "p1Max": max(5, p1),
        "p2Latest": p2,
        "p2Max": max(20, p2),
        "p3History": p3,
        "p3Max": max(100, p3),
        "note": note,
    }


def _severity_rank(status: str) -> int:
    return {"AWAS": 1, "SIAGA": 2, "WASPADA": 3, "NORMAL": 4}.get(status, 4)


def query_dashboard_from_postgis(db_target: str = "fog") -> dict:
    """Bangun payload JSON snapshot dashboard langsung dari kueri PostGIS."""
    conn = fog_db.connect_postgis(db_target)
    now_utc = datetime.now(timezone.utc)

    try:
        with conn.cursor() as cur:
            # 1. Node sensor simulasi + pembacaan terakhir (12 titik terbaru)
            cur.execute(
                """
                SELECT node_id, nama_pos, ambang_waspada_cm, ambang_siaga_cm, ambang_awas_cm,
                       ST_Y(geom) AS lat, ST_X(geom) AS lon
                FROM sensor_nodes
                ORDER BY node_id ASC;
                """
            )
            node_rows = cur.fetchall()

            cur.execute(
                """
                SELECT node_id, recorded_at, distance_cm::float, water_level_cm::float,
                       local_status, is_alarm, is_simulated, source_device
                FROM sensor_readings
                WHERE node_id = 'NODE-STG-01'
                ORDER BY recorded_at DESC, id DESC
                LIMIT 12;
                """
            )
            readings = list(reversed(cur.fetchall()))

            # Pembacaan terbaru untuk setiap node
            cur.execute(
                """
                SELECT DISTINCT ON (node_id)
                       node_id, recorded_at, water_level_cm::float, local_status, is_alarm
                FROM sensor_readings
                ORDER BY node_id, recorded_at DESC, id DESC;
                """
            )
            latest_per_node = {r[0]: r for r in cur.fetchall()}

            # 2. Segmen sungai & buffer ST_Buffer 1000 m
            cur.execute(
                "SELECT nama_segmen, ST_AsGeoJSON(geom) FROM segmen_sungai ORDER BY segmen_id;"
            )
            river_lines = [
                {"name": r[0], "coords": _geojson_line_to_latlng(r[1])} for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT ST_AsGeoJSON(
                    ST_CollectionExtract(
                        ST_Union(ST_Buffer(geom::geography, 1000)::geometry),
                        3
                    )
                )
                FROM segmen_sungai;
                """
            )
            buf_row = cur.fetchone()
            buffer_poly = _geojson_polygon_to_latlng_ring(buf_row[0]) if buf_row and buf_row[0] else []

            cur.execute(
                """
                WITH zona_waspada AS (
                    SELECT segmen_id, nama_segmen,
                           ST_Buffer(geom::geography, 1000)::geometry AS geom_buffer
                    FROM segmen_sungai
                )
                SELECT z.nama_segmen,
                       COUNT(DISTINCT d.desa_id) AS jumlah_desa,
                       STRING_AGG(DISTINCT d.nama_desa, ', ') AS daftar_desa
                FROM zona_waspada z
                LEFT JOIN batas_desa d ON ST_Intersects(d.geom, z.geom_buffer)
                GROUP BY z.segmen_id, z.nama_segmen
                ORDER BY z.segmen_id;
                """
            )
            buffer_zones = [
                {
                    "segment": r[0],
                    "radiusM": 1000,
                    "villagesCount": int(r[1] or 0),
                    "villagesText": r[2] or "-",
                    "criticalPoints": max(1, int(r[1] or 0) + 1),
                    "recommendation": "Prioritas pemantauan bantaran & kesiapsiagaan perahu evakuasi",
                }
                for r in cur.fetchall()
            ]

            # 3. Poligon genangan
            cur.execute(
                """
                SELECT genangan_id, nama_area, ST_AsGeoJSON(geom)
                FROM poligon_genangan
                WHERE status_aktif = TRUE
                ORDER BY genangan_id;
                """
            )
            inundation_polys = [
                {"id": r[0], "name": r[1], "coords": _geojson_polygon_to_latlng_ring(r[2])}
                for r in cur.fetchall()
            ]

            # 4. Kueri R4 #1: ST_Intersects (Desa terdampak)
            cur.execute(
                """
                SELECT d.desa_id, d.nama_desa, d.kecamatan, d.estimasi_jiwa,
                       ROUND((COALESCE(SUM(ST_Area(ST_Intersection(d.geom, g.geom)::geography)), 0) / 10000.0)::numeric, 2)::float AS luas_ha,
                       ST_AsGeoJSON(d.geom)
                FROM batas_desa d
                JOIN poligon_genangan g ON ST_Intersects(d.geom, g.geom)
                WHERE g.status_aktif = TRUE
                GROUP BY d.desa_id, d.nama_desa, d.kecamatan, d.estimasi_jiwa, d.geom
                ORDER BY luas_ha DESC;
                """
            )
            villages = []
            for idx, r in enumerate(cur.fetchall()):
                prio = 1 if idx < 2 else (2 if idx == 2 else 3)
                villages.append(
                    {
                        "id": r[0],
                        "name": r[1],
                        "kecamatan": r[2],
                        "priority": prio,
                        "areaHa": float(r[4]),
                        "affectedPct": min(95, max(8, int(round(float(r[4]) * 0.7)))),
                        "population": int(r[3]),
                        "statusLabel": "Siaga Tinggi" if prio == 1 else ("Waspada" if prio == 2 else "Pantau"),
                        "action": "Siapkan perahu evakuasi & posko" if prio == 1 else "Pantau intensif & informasikan warga",
                        "coords": _geojson_polygon_to_latlng_ring(r[5]),
                    }
                )

            # 5. Kueri R4 #2: ST_DWithin (Fasilitas terdekat dalam meter)
            cur.execute(
                """
                SELECT f.fasilitas_id, f.nama_fasilitas, f.jenis, COALESCE(f.kapasitas, 'Tersedia'),
                       ROUND(MIN(ST_Distance(f.geom::geography, g.geom::geography))::numeric, 0)::int AS jarak_m,
                       ST_Y(f.geom) AS lat, ST_X(f.geom) AS lon
                FROM fasilitas_osm f
                JOIN poligon_genangan g ON ST_DWithin(f.geom::geography, g.geom::geography, 4000)
                WHERE g.status_aktif = TRUE
                GROUP BY f.fasilitas_id, f.nama_fasilitas, f.jenis, f.kapasitas, f.geom
                ORDER BY jarak_m ASC
                LIMIT 10;
                """
            )
            facilities = [
                {
                    "id": r[0],
                    "name": r[1],
                    "type": r[2],
                    "distanceM": int(r[4]),
                    "capacity": r[3],
                    "readiness": "Terverifikasi PostGIS (OSM)",
                    "access": f"Jarak lurus {int(r[4])} m dari genangan aktif",
                    "lat": float(r[5]),
                    "lng": float(r[6]),
                }
                for r in cur.fetchall()
            ]

            # 6. Seri GloFAS & Prediksi ML 3 Hari
            cur.execute(
                """
                SELECT forecast_date, river_discharge_m3s::float, COALESCE(rain_24h_mm, 0)::float,
                       ST_Y(geom) AS lat, ST_X(geom) AS lon
                FROM glofas_forecasts
                WHERE point_id = 'GLOFAS-STG-01'
                ORDER BY forecast_date DESC
                LIMIT 10;
                """
            )
            glofas_rows = list(reversed(cur.fetchall()))

            cur.execute(
                """
                SELECT model_name, prob_h1::float, prob_h2::float, prob_h3::float,
                       prob_max_3d::float, persistence_pred, threshold_p90_m3s::float, issued_at
                FROM ml_predictions_3d
                WHERE kabupaten = 'Kabupaten Sintang'
                ORDER BY issued_at DESC
                LIMIT 2;
                """
            )
            pred_rows = cur.fetchall()

            # 7. Cuaca BMKG terbaru & status ingest_runs
            cur.execute(
                """
                SELECT desa_nama, rain_mm::float, weather_desc, issued_at
                FROM bmkg_forecasts
                ORDER BY forecast_utc ASC
                LIMIT 1;
                """
            )
            bmkg_latest = cur.fetchone()

            cur.execute(
                "SELECT source_name, last_success_utc, status, detail FROM ingest_runs;"
            )
            ingest_map = {r[0]: r for r in cur.fetchall()}
    finally:
        conn.close()

    # Rakit respons yang kompatibel penuh dengan frontend/js/*
    primary_node = node_rows[0] if node_rows else ("NODE-STG-01", "Pos Saka Tiga / Muara Melawi [SIMULASI]", 380, 420, 480, 0.084, 111.476)
    thresholds_cm = {"waspada": int(primary_node[2]), "siaga": int(primary_node[3]), "awas": int(primary_node[4])}

    latest_reading = readings[-1] if readings else None
    water_cm = float(latest_reading[3]) if latest_reading else 0.0
    local_status = str(latest_reading[4]) if latest_reading else "NORMAL"
    last_edge_dt = latest_reading[1] if latest_reading else None
    edge_age = _age_minutes(last_edge_dt, now_utc)

    # Seri grafik Jalur 1 (WIB label)
    edge_series = []
    for r in readings:
        dt = r[1]
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        wib_label = dt.astimezone(timezone(timedelta(hours=7))).strftime("%H:%M:%S")
        edge_series.append({"timeLabel": wib_label, "cm": round(float(r[3]), 1)})
    if not edge_series:
        edge_series = [{"timeLabel": "--:--", "cm": 0.0}]

    # Seri grafik Jalur 2 (GloFAS + Hujan)
    today_date = now_utc.date()
    forecast_series = []
    for r in glofas_rows:
        f_date = r[0]
        forecast_series.append(
            {
                "label": f_date.strftime("%d/%m"),
                "isForecast": f_date > today_date,
                "discharge": round(float(r[1]), 1),
                "rainMm": round(float(r[2]), 1),
            }
        )
    if not forecast_series:
        forecast_series = [{"label": "--", "isForecast": False, "discharge": 0, "rainMm": 0}]

    glofas_now = next((r for r in reversed(glofas_rows) if r[0] <= today_date), glofas_rows[-1] if glofas_rows else None)
    debit_now = round(float(glofas_now[1])) if glofas_now else 0
    glofas_lat = float(glofas_now[3]) if glofas_now else 0.075
    glofas_lon = float(glofas_now[4]) if glofas_now else 111.475

    # Model ML: dashboard memakai Logistic Regression (model terpilih, Bab 3)
    lr_pred = next((p for p in pred_rows if p[0] in ("logistic_regression", "logreg")), None)
    p90_thresh = float(lr_pred[6]) if lr_pred else 4414.7
    prob3d = {
        "h1": int(round(float(lr_pred[1]) * 100)) if lr_pred else 0,
        "h2": int(round(float(lr_pred[2]) * 100)) if lr_pred else 0,
        "h3": int(round(float(lr_pred[3]) * 100)) if lr_pred else 0,
        "persistence": 90 if (lr_pred and lr_pred[5]) else 10,
    }
    max_prob = prob3d["h1"]

    # Hitung status keseluruhan (gabungan jalur lokal & prediksi 3 hari)
    if max_prob >= 50:
        ml_status = "AWAS"
    elif max_prob >= 30:
        ml_status = "SIAGA"
    elif max_prob >= 10:
        ml_status = "WASPADA"
    else:
        ml_status = "NORMAL"
    overall_status = local_status if _severity_rank(local_status) <= _severity_rank(ml_status) else ml_status

    # Status kesegaran sumber data
    broker_online = _is_mqtt_broker_online()
    if not broker_online:
        mqtt_state = "down"
        mqtt_label = "MQTT Edge: Terputus (Broker Offline)"
    elif last_edge_dt and edge_age <= 3:
        mqtt_state = "ok"
        mqtt_label = "MQTT Edge: Aktif"
    elif last_edge_dt:
        mqtt_state = "stale"
        mqtt_label = f"MQTT Edge: Tertunda ({edge_age} mnt)"
    else:
        mqtt_state = "down"
        mqtt_label = "MQTT Edge: Terputus (Belum Ada Data)"
    glofas_info = ingest_map.get("glofas")
    glofas_age = _age_minutes(glofas_info[1] if glofas_info else None, now_utc)
    glofas_state = "ok" if (glofas_info and glofas_info[2] == "ok" and glofas_age <= 360) else ("stale" if glofas_info and glofas_info[1] else "down")

    bmkg_info = ingest_map.get("bmkg")
    bmkg_age = _age_minutes(bmkg_info[1] if bmkg_info else None, now_utc)
    bmkg_state = "ok" if (bmkg_info and bmkg_info[2] == "ok" and bmkg_age <= 360) else ("stale" if bmkg_info and bmkg_info[1] else "down")

    degraded = None
    if mqtt_state == "down":
        degraded = {
            "title": "Koneksi Telemetri Edge (MQTT) Terputus",
            "message": f"Broker MQTT tidak dapat dijangkau (offline). Data sensor simulasi terakhir masuk {edge_age} menit lalu; dashboard tetap menampilkan rekaman terakhir PostGIS.",
            "canRecover": False,
        }
    elif mqtt_state != "ok":
        degraded = {
            "title": "Koneksi Telemetri Edge (MQTT) Tertunda / Putus",
            "message": f"Data sensor simulasi terakhir masuk {edge_age} menit lalu (atau belum ada data masuk). Dashboard tetap menampilkan rekaman terakhir PostGIS.",
            "canRecover": False,
        }
    elif glofas_state != "ok" or bmkg_state != "ok":
        degraded = {
            "title": "Salah Satu Sumber Open API (GloFAS/BMKG) Tertunda / Belum Ingest",
            "message": "Menampilkan data terakhir dari PostGIS lokal (bukan peta kosong). Jalankan ulang skrip `ingest/` bila diperlukan.",
            "canRecover": False,
        }

    # Bangun nodes dengan bacaan terakhir per node
    nodes_out = []
    for n in node_rows:
        lr = latest_per_node.get(n[0])
        offset = round(float(lr[2]) - water_cm, 1) if (lr and latest_reading) else 0.0
        nodes_out.append(
            {
                "id": n[0],
                "name": n[1],
                "lat": float(n[5]),
                "lng": float(n[6]),
                "offsetCm": offset,
            }
        )

    last_updated_dt = last_edge_dt or (glofas_info[1] if glofas_info else None) or now_utc
    if last_updated_dt.tzinfo is None:
        last_updated_dt = last_updated_dt.replace(tzinfo=timezone.utc)

    rain_24h = round(float(glofas_now[2]), 1) if glofas_now else 0.0
    rain_desc = f"{bmkg_latest[2]} ({bmkg_latest[0]})" if bmkg_latest else "Data hujan Open-Meteo/BMKG"

    alerts = []
    if latest_reading:
        alerts.append(
            {
                "id": "LIVE-ALT-EDGE",
                "severity": local_status,
                "rank": _severity_rank(local_status),
                "track": "local",
                "trackLabel": "Alarm Lokal • SIMULASI",
                "aggregation": f"Pembacaan terakhir PostGIS ({len(readings)} titik)",
                "title": f"Muka Air Node {primary_node[0]}: {water_cm:.1f} cm ({local_status}) [SIMULASI]",
                "what": f"Status lokal {local_status} pada sensor ultrasonik SIMULASI",
                "where": primary_node[1],
                "when": f"Rekaman terakhir {edge_age} menit lalu",
                "impact": f"{len(villages)} desa terdeteksi ST_Intersects pada zona genangan",
                "action": "Pertahankan pemantauan alarm lokal & siagakan tim reaksi cepat bila status >= SIAGA",
            }
        )
    alerts.append(
        {
            "id": "LIVE-ALT-ML",
            "severity": ml_status,
            "rank": _severity_rank(ml_status),
            "track": "forecast",
            "trackLabel": "Prediksi 3 Hari • Model LogReg",
            "aggregation": f"Ambang P90 = {p90_thresh:.1f} m3/s",
            "title": f"Peluang debit melewati ambang P90 dalam 3 hari: {max_prob}% (skor model Logistic Regression)",
            "what": f"Skor model Logistic Regression {max_prob}% (ambang P90 historis)",
            "where": f"Kabupaten Sintang (Grid GloFAS {glofas_lat:.3f}, {glofas_lon:.3f})",
            "when": "Horizon prediksi H+1 s.d. H+3",
            "impact": f"Debit saat ini {debit_now:,} m3/s • Cuaca: {rain_desc}",
            "action": "Gunakan ambang 0.1/0.3/0.5 sesuai Tabel B1 untuk pertimbangan status siaga",
        }
    )
    alerts.sort(key=lambda a: a["rank"])

    total_pop = sum(v["population"] for v in villages)
    return {
        "mode": "POSTGIS_API",
        "region": {
            "id": "sintang",
            "name": "Kabupaten Sintang (DAS Kapuas–Melawi)",
            "shortName": "Sintang",
            "center": [0.081, 111.486],
            "zoom": 13,
            "riverNote": "Data spasial langsung dari PostGIS SRID 4326 (indeks GiST)",
            "thresholdsCm": thresholds_cm,
            "dischargeP90": round(p90_thresh, 1),
            "riverLines": river_lines,
            "glofasGrid": {
                "id": "GLOFAS-STG-01",
                "label": "Sel Grid GloFAS ±5 km (Sintang)",
                "lat": glofas_lat,
                "lng": glofas_lon,
            },
            "nodes": nodes_out,
            "bufferPolygon": buffer_poly,
            "inundationPolygons": inundation_polys,
            "villages": villages,
            "facilities": facilities,
            "bufferZones": buffer_zones,
        },
        "scenario": {
            "id": "live",
            "label": "PostGIS Live",
            "overallStatus": overall_status,
            "decisionHeadline": f"Status Operasional {overall_status} — Kab. Sintang (PostGIS Live)",
            "decisionSub": f"Muka air node SIMULASI {water_cm:.1f} cm | Probabilitas 3 hari model LogReg {max_prob}%.",
            "waterDeltaText": "Live PostGIS",
            "rain24hMm": rain_24h,
            "rainDesc": rain_desc,
            "prob3d": prob3d,
            "mqttStatus": {
                "state": mqtt_state,
                "label": mqtt_label,
                "ageMin": edge_age,
            },
            "postgisStatus": {"state": "ok", "label": f"PostGIS ({db_target}): Terhubung", "ageMin": 0},
            "glofasStatus": {
                "state": glofas_state,
                "label": f"GloFAS API: {'Segar' if glofas_state == 'ok' else f'Cache/Tertunda ({glofas_age} mnt)'}",
                "ageMin": glofas_age,
            },
            "bmkgStatus": {
                "state": bmkg_state,
                "label": f"BMKG API: {'Segar' if bmkg_state == 'ok' else f'Cache/Tertunda ({bmkg_age} mnt)'}",
                "ageMin": bmkg_age,
            },
            "bufferQueue": _read_edge_buffer_queue(),
            "localAlarmText": f"Status Node Terakhir: {local_status} [SIMULASI]",
            "degradedBanner": degraded,
            "lastUpdatedUtc": last_updated_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        "computed": {
            "waterCm": round(water_cm, 1),
            "debitNow": debit_now,
            "maxProb": max_prob,
            "totalAffectedPop": total_pop,
            "edgeSeries": edge_series,
            "forecastSeries": forecast_series,
            "alerts": alerts,
        },
    }


def make_handler(db_target: str):
    class DashboardHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(FRONTEND_DIR), **kwargs)

        def _send_json(self, code: int, payload: dict) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/health":
                try:
                    conn = fog_db.connect_postgis(db_target)
                    conn.close()
                    self._send_json(HTTPStatus.OK, {"status": "ok", "db_target": db_target})
                except Exception as exc:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"status": "error", "detail": str(exc)})
                return

            if parsed.path == "/api/dashboard":
                try:
                    _ = parse_qs(parsed.query)
                    data = query_dashboard_from_postgis(db_target)
                    self._send_json(HTTPStatus.OK, data)
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
                return

            super().do_GET()

    return DashboardHandler


def main() -> None:
    parser = argparse.ArgumentParser(description="Backend API PostGIS + Static Frontend Server (R4).")
    parser.add_argument("--host", default=os.getenv("API_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("API_PORT", "8080")))
    parser.add_argument("--db", choices=["fog", "cloud"], default=os.getenv("API_DB_TARGET", "fog"))
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), make_handler(args.db))
    print(f"=== Dashboard API PostGIS ({args.db}) berjalan di http://{args.host}:{args.port} ===")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer API dihentikan.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
