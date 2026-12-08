"""
Konfigurasi modul Edge Simulator (SIMULASI — Kab. Sintang).
Memuat pengaturan dari `.env` tanpa menyimpan kredensial di kode.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent


def load_dotenv() -> None:
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip())


load_dotenv()

EDGE_NODE_ID = os.getenv("EDGE_NODE_ID", "NODE-STG-01")
SENSOR_MOUNT_HEIGHT_CM = float(os.getenv("SENSOR_MOUNT_HEIGHT_CM", "600.0"))

# Ambang lokal muka air (cm) — dievaluasi langsung di edge tanpa cloud
THRESH_WASPADA_CM = float(os.getenv("THRESH_WASPADA_CM", "380.0"))
THRESH_SIAGA_CM = float(os.getenv("THRESH_SIAGA_CM", "420.0"))
THRESH_AWAS_CM = float(os.getenv("THRESH_AWAS_CM", "480.0"))

# Pengaturan Buffer SQLite persisten
_sqlite_rel = os.getenv("EDGE_SQLITE_PATH", "edge/edge_buffer.db")
SQLITE_PATH = (ROOT_DIR / _sqlite_rel) if not Path(_sqlite_rel).is_absolute() else Path(_sqlite_rel)
BUFFER_MAX_ROWS = int(os.getenv("EDGE_BUFFER_MAX_ROWS", "500"))

# Pengaturan Broker MQTT (VPS)
MQTT_BROKER_HOST = os.getenv("MQTT_BROKER_HOST", "localhost")
MQTT_BROKER_PORT = int(os.getenv("MQTT_BROKER_PORT", "1883"))
MQTT_USERNAME = os.getenv("MQTT_USERNAME", "")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "")
MQTT_TOPIC_PREFIX = os.getenv("MQTT_TOPIC_PREFIX", "kapuas/ews/sintang")


def evaluate_local_alarm(water_level_cm: float) -> tuple[str, bool, str]:
    """
    Evaluasi ambang lokal secara mandiri (tanpa cloud).
    Mengembalikan (status, is_alarm, keterangan_led_buzzer).
    """
    if water_level_cm >= THRESH_AWAS_CM:
        return "AWAS", True, "LED MERAH + Sirine Buzzer Kontinu (LOKAL)"
    if water_level_cm >= THRESH_SIAGA_CM:
        return "SIAGA", True, "LED ORANYE + Buzzer Interval Cepat (LOKAL)"
    if water_level_cm >= THRESH_WASPADA_CM:
        return "WASPADA", True, "LED KUNING + Beep Peringatan (LOKAL)"
    return "NORMAL", False, "LED HIJAU + Buzzer Mati (LOKAL)"

