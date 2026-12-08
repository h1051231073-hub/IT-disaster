"""
01_ambil_debit_hujan.py
===============================================================================
Mengambil data historis nyata untuk Kabupaten Sintang dari dua Open API:
1. Open-Meteo Flood API (GloFAS) -> debit sungai harian (m^3/s)
2. Open-Meteo Historical Weather (ERA5) -> curah hujan harian (mm)

Fitur wajib sesuai aturan brief (README bagian 2 & 4.4):
- Menggunakan cache disk lokal agar tidak memanggil API berulang tanpa perlu
  (gunakan flag `--refresh` untuk memaksa unduh ulang).
- Penanganan rate limit (HTTP 429) dan error sementara (5xx) dengan exponential backoff.
- Mencatat atribusi sumber dan pemeriksaan kecocokan sel grid GloFAS (+/- 5 km).
- Data mentah disimpan ke `data/raw/` (tidak di-commit) dan contoh kecil 90 hari
  ke `data/sample/` untuk dokumentasi.
===============================================================================
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

FLOOD_API_URL = "https://flood-api.open-meteo.com/v1/flood"
ERA5_API_URL = "https://archive-api.open-meteo.com/v1/archive"
USER_AGENT = "SK3104-Kapuas-EWS-Sintang/1.0 (Academic Prototype)"


def fetch_json_with_cache(
    base_url: str,
    params: dict[str, Any],
    cache_path: Path,
    refresh: bool = False,
    max_retries: int = 4,
) -> dict[str, Any]:
    """Ambil JSON dari API dengan cache lokal dan retry backoff untuk 429/5xx."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    if cache_path.exists() and not refresh:
        print(f"[CACHE] Memakai cache lokal: {cache_path.relative_to(config.ROOT_DIR)}")
        return json.loads(cache_path.read_text(encoding="utf-8"))

    query = urllib.parse.urlencode(params)
    url = f"{base_url}?{query}"

    for attempt in range(max_retries):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            cache_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            print(f"[API]   Berhasil mengambil & menyimpan ke {cache_path.relative_to(config.ROOT_DIR)}")
            return payload
        except urllib.error.HTTPError as exc:
            wait_sec = 2 ** (attempt + 1)
            if exc.code in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
                print(f"[RETRY] HTTP {exc.code} dari {base_url}; tunggu {wait_sec}s...")
                time.sleep(wait_sec)
                continue
            raise RuntimeError(f"Gagal HTTP {exc.code} saat memanggil {url}") from exc
        except urllib.error.URLError as exc:
            wait_sec = 2 ** (attempt + 1)
            if attempt < max_retries - 1:
                print(f"[RETRY] Gangguan jaringan ({exc.reason}); tunggu {wait_sec}s...")
                time.sleep(wait_sec)
                continue
            raise RuntimeError(f"Gagal jaringan saat memanggil {url}: {exc.reason}") from exc

    raise RuntimeError(f"Batas percobaan ulang terlampaui untuk {url}")


def verify_glofas_grid_cells(refresh: bool = False) -> list[dict[str, Any]]:
    """
    Memeriksa beberapa titik di sekitar Kota Sintang untuk mendokumentasikan
    kecocokan sel grid GloFAS (+/- 5 km) terhadap alur Sungai Kapuas & Melawi.
    """
    results: list[dict[str, Any]] = []
    for idx, pt in enumerate(config.GLOFAS_VERIFICATION_POINTS):
        cache_file = config.RAW_DIR / f"glofas_probe_{idx}.json"
        data = fetch_json_with_cache(
            FLOOD_API_URL,
            {
                "latitude": pt["lat"],
                "longitude": pt["lon"],
                "daily": "river_discharge",
                "start_date": "2024-01-01",
                "end_date": config.ML_END_DATE,
            },
            cache_file,
            refresh=refresh,
        )
        vals = [v for v in data["daily"]["river_discharge"] if v is not None]
        results.append(
            {
                "nama_titik": pt["name"],
                "req_lat": pt["lat"],
                "req_lon": pt["lon"],
                "grid_lat": data.get("latitude"),
                "grid_lon": data.get("longitude"),
                "jumlah_hari_2024_2026": len(vals),
                "debit_min_m3s": round(min(vals), 2) if vals else None,
                "debit_mean_m3s": round(sum(vals) / len(vals), 2) if vals else None,
                "debit_max_m3s": round(max(vals), 2) if vals else None,
            }
        )
        # Jeda sopan antar panggilan API
        time.sleep(0.25)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Ambil data debit GloFAS + hujan ERA5 untuk Kab. Sintang.")
    parser.add_argument("--refresh", action="store_true", help="Abaikan cache dan unduh ulang dari Open-Meteo.")
    args = parser.parse_args()

    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    config.SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

    print(f"=== Pengambilan Data Nyata Kab. {config.TARGET_KABUPATEN.title()} ===")
    print(f"Koordinat target: ({config.SINTANG_LAT}, {config.SINTANG_LON})")
    print(f"Rentang tanggal : {config.ML_START_DATE} s.d. {config.ML_END_DATE} (UTC)")

    # 1. Ambil Debit Sungai GloFAS
    glofas_cache = config.RAW_DIR / "sintang_glofas_raw.json"
    glofas_json = fetch_json_with_cache(
        FLOOD_API_URL,
        {
            "latitude": config.SINTANG_LAT,
            "longitude": config.SINTANG_LON,
            "daily": "river_discharge",
            "start_date": config.ML_START_DATE,
            "end_date": config.ML_END_DATE,
        },
        glofas_cache,
        refresh=args.refresh,
    )

    # 2. Ambil Curah Hujan Harian ERA5
    era5_cache = config.RAW_DIR / "sintang_era5_raw.json"
    era5_json = fetch_json_with_cache(
        ERA5_API_URL,
        {
            "latitude": config.SINTANG_LAT,
            "longitude": config.SINTANG_LON,
            "daily": "precipitation_sum,rain_sum",
            "start_date": config.ML_START_DATE,
            "end_date": config.ML_END_DATE,
            "timezone": "UTC",
        },
        era5_cache,
        refresh=args.refresh,
    )

    # 3. Verifikasi sel grid GloFAS sekitar Sintang
    grid_check = verify_glofas_grid_cells(refresh=args.refresh)

    # 4. Gabungkan menjadi satu DataFrame harian berindeks tanggal UTC
    df_glofas = pd.DataFrame(
        {
            "date": glofas_json["daily"]["time"],
            "debit_m3s": glofas_json["daily"]["river_discharge"],
        }
    )
    df_era5 = pd.DataFrame(
        {
            "date": era5_json["daily"]["time"],
            "precipitation_mm": era5_json["daily"]["precipitation_sum"],
            "rain_mm": era5_json["daily"].get("rain_sum", era5_json["daily"]["precipitation_sum"]),
        }
    )

    df = pd.merge(df_glofas, df_era5, on="date", how="inner")
    df["date"] = pd.to_datetime(df["date"], utc=True)
    df = df.sort_values("date").reset_index(drop=True)

    # Catat kekosongan jika ada sebelum membersihkan
    missing_before = df[["debit_m3s", "precipitation_mm"]].isna().sum().to_dict()
    df_clean = df.dropna(subset=["debit_m3s", "precipitation_mm"]).copy()
    df_clean["date_utc"] = df_clean["date"].dt.strftime("%Y-%m-%d")

    out_csv = config.RAW_DIR / "sintang_debit_hujan_raw.csv"
    df_clean[["date_utc", "debit_m3s", "precipitation_mm", "rain_mm"]].to_csv(out_csv, index=False)

    # Simpan sampel 90 hari terakhir untuk dokumentasi / repositori
    sample_csv = config.SAMPLE_DIR / "sintang_sample_90hari.csv"
    df_clean[["date_utc", "debit_m3s", "precipitation_mm", "rain_mm"]].tail(90).to_csv(sample_csv, index=False)

    metadata = {
        "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "kabupaten": "Kabupaten Sintang, Kalimantan Barat",
        "requested_coord": {"lat": config.SINTANG_LAT, "lon": config.SINTANG_LON},
        "glofas_snapped_grid": {
            "lat": glofas_json.get("latitude"),
            "lon": glofas_json.get("longitude"),
            "note": "Sel grid GloFAS beresolusi +/- 5 km; koordinat kota Sintang memetakan ke sel Kapuas utama di sisi kota.",
        },
        "era5_snapped_grid": {
            "lat": era5_json.get("latitude"),
            "lon": era5_json.get("longitude"),
        },
        "total_rows_merged": int(len(df)),
        "total_rows_valid": int(len(df_clean)),
        "missing_values_dropped": {k: int(v) for k, v in missing_before.items()},
        "date_range_valid": {
            "start": df_clean["date_utc"].iloc[0],
            "end": df_clean["date_utc"].iloc[-1],
        },
        "grid_verification_around_sintang": grid_check,
        "attribution": {
            "river_discharge": "Open-Meteo Flood API (Copernicus GloFAS)",
            "precipitation": "ECMWF ERA5 via Open-Meteo Historical Weather API",
        },
    }
    meta_path = config.RAW_DIR / "metadata_sintang.json"
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    print("\n--- Ringkasan Data Nyata Sintang ---")
    print(f"Baris valid  : {len(df_clean)} hari ({metadata['date_range_valid']['start']} s.d. {metadata['date_range_valid']['end']})")
    print(f"Sel GloFAS   : ({metadata['glofas_snapped_grid']['lat']}, {metadata['glofas_snapped_grid']['lon']})")
    print(f"Output CSV   : {out_csv.relative_to(config.ROOT_DIR)}")
    print(f"Sample CSV   : {sample_csv.relative_to(config.ROOT_DIR)}")
    print("\nVerifikasi sel grid sekitar Sintang:")
    for item in grid_check:
        print(
            f"  - {item['nama_titik']}: grid=({item['grid_lat']}, {item['grid_lon']}), "
            f"mean={item['debit_mean_m3s']} m3/s, max={item['debit_max_m3s']} m3/s"
        )


if __name__ == "__main__":
    main()

