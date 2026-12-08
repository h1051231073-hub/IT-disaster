"""
db.py
===============================================================================
Helper koneksi PostgreSQL/PostGIS bersama untuk modul `fog/` dan `test/`.
Mendukung `psycopg2` maupun `psycopg` (v3) dan memuat konfigurasi dari `.env`.
===============================================================================
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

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


def get_db_params(target: str = "fog") -> dict[str, Any]:
    load_dotenv()
    prefix = "FOG_DB_" if target.lower() == "fog" else "CLOUD_DB_"
    params: dict[str, Any] = {
        "host": os.getenv(f"{prefix}HOST", "localhost"),
        "port": int(os.getenv(f"{prefix}PORT", "5432")),
        "dbname": os.getenv(f"{prefix}NAME", "kapuas_fog" if target == "fog" else "kapuas_cloud"),
        "user": os.getenv(f"{prefix}USER", "ews_user"),
    }
    password = os.getenv(f"{prefix}PASSWORD", "")
    if password:
        params["password"] = password
    return params


def connect_postgis(target: str = "fog"):
    """Buka koneksi ke PostGIS (`fog` atau `cloud`)."""
    params = get_db_params(target)
    try:
        import psycopg2  # type: ignore

        return psycopg2.connect(**params)
    except ImportError:
        try:
            import psycopg  # type: ignore

            return psycopg.connect(**params)
        except ImportError as exc:
            raise RuntimeError(
                "Driver PostgreSQL belum terpasang (`psycopg2-binary` atau `psycopg`). "
                "Jalankan `pip install -r requirements.txt`."
            ) from exc

