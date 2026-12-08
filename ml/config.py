"""
Konfigurasi terpusat untuk pipeline Machine Learning (R2) — Kabupaten Sintang.
Membaca variabel lingkungan jika tersedia tanpa membutuhkan dependensi dotenv eksternal.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv_if_exists() -> None:
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_dotenv_if_exists()

DATA_DIR = ROOT_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
SAMPLE_DIR = DATA_DIR / "sample"
MODELS_DIR = ROOT_DIR / "ml" / "models"

TARGET_KABUPATEN = os.getenv("TARGET_KABUPATEN", "sintang")
SINTANG_LAT = float(os.getenv("SINTANG_LAT", "0.0802"))
SINTANG_LON = float(os.getenv("SINTANG_LON", "111.4955"))

ML_START_DATE = os.getenv("ML_START_DATE", "2015-01-01")
ML_END_DATE = os.getenv("ML_END_DATE", "2026-12-05")
ML_HORIZON_DAYS = int(os.getenv("ML_HORIZON_DAYS", "3"))
ML_GAP_DAYS = int(os.getenv("ML_GAP_DAYS", "3"))
ML_TRAIN_RATIO = float(os.getenv("ML_TRAIN_RATIO", "0.75"))
ML_THRESH_QUANTILE = float(os.getenv("ML_THRESH_QUANTILE", "0.90"))
ML_RANDOM_SEED = int(os.getenv("ML_RANDOM_SEED", "42"))

PROBA_THRESHOLDS = (0.5, 0.3, 0.1)
COST_FP = int(os.getenv("COST_FP", "1"))
COST_FN = int(os.getenv("COST_FN", "10"))

# Titik kontrol grid GloFAS di sekitar Sintang untuk verifikasi kecocokan sel ±5 km
GLOFAS_VERIFICATION_POINTS = [
    {"name": "Kota Sintang (Target Utama)", "lat": SINTANG_LAT, "lon": SINTANG_LON},
    {"name": "Hilir Pertemuan Kapuas-Melawi (~5 km Barat)", "lat": 0.0800, "lon": 111.4500},
    {"name": "Segmen Sungai Melawi (Selatan Sintang)", "lat": 0.0500, "lon": 111.4950},
    {"name": "Sisi Timur Sintang (Kontrol Grid Melenceng)", "lat": 0.0850, "lon": 111.5150},
]

FEATURE_COLUMNS = [
    "debit_t",
    "debit_lag1",
    "debit_lag2",
    "debit_lag3",
    "debit_lag7",
    "debit_diff1",
    "debit_diff3",
    "debit_roll_mean_3",
    "debit_roll_mean_7",
    "debit_roll_max_3",
    "debit_roll_max_7",
    "hujan_1h",
    "hujan_3h",
    "hujan_7h",
]

