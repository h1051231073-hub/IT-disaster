"""
common.py
===============================================================================
Helper bersama untuk modul `ingest/`:
- Cache HTTP dengan TTL agar tidak memukul Open API secara berlebihan.
- Retry exponential backoff untuk HTTP 429 (rate limit) dan 5xx/timeout.
- Pencatatan status kesegaran ingest ke tabel `ingest_runs` di PostGIS.
===============================================================================
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "fog"))
import db as fog_db  # noqa: E402

USER_AGENT = "SK3104-Kapuas-EWS-Sintang/1.0 (Academic Prototype)"
RAW_DIR = ROOT_DIR / "data" / "raw"
MODELS_DIR = ROOT_DIR / "ml" / "models"
PROCESSED_DIR = ROOT_DIR / "data" / "processed"


def fetch_json_cached(
    url: str,
    cache_path: Path,
    *,
    ttl_seconds: int = 3600,
    refresh: bool = False,
    post_data: bytes | None = None,
    timeout: int = 25,
    max_retries: int = 3,
) -> tuple[dict[str, Any], bool]:
    """
    Ambil JSON dari URL dengan cache berbasis TTL dan retry backoff.
    Mengembalikan `(payload_dict, used_stale_cache_on_error)`.
    """
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    if cache_path.exists() and not refresh:
        age_sec = time.time() - cache_path.stat().st_mtime
        if age_sec <= ttl_seconds:
            return json.loads(cache_path.read_text(encoding="utf-8")), False

    last_err: Exception | None = None
    for attempt in range(max_retries):
        req = urllib.request.Request(
            url,
            data=post_data,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            cache_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            return data, False
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_err = exc
            if attempt < max_retries - 1:
                time.sleep(2 ** (attempt + 1))

    # Jika API gagal tetapi cache lama masih tersedia, kembalikan cache dengan tanda stale
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8")), True

    raise RuntimeError(f"Gagal memanggil {url} dan cache tidak tersedia: {last_err}")


def get_target_dbs(db_arg: str = "fog") -> list[str]:
    if db_arg == "both":
        return ["fog", "cloud"]
    return [db_arg]


def record_ingest_status(
    conn,
    source_name: str,
    status: str,
    rows_written: int,
    detail: str,
) -> None:
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with conn:
        with conn.cursor() as cur:
            if status == "ok":
                cur.execute(
                    """
                    INSERT INTO ingest_runs (source_name, last_success_utc, last_attempt_utc, status, rows_written, detail)
                    VALUES (%s, %s, %s, 'ok', %s, %s)
                    ON CONFLICT (source_name) DO UPDATE SET
                        last_success_utc = EXCLUDED.last_success_utc,
                        last_attempt_utc = EXCLUDED.last_attempt_utc,
                        status = 'ok',
                        rows_written = EXCLUDED.rows_written,
                        detail = EXCLUDED.detail;
                    """,
                    (source_name, now_utc, now_utc, rows_written, detail),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO ingest_runs (source_name, last_attempt_utc, status, rows_written, detail)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (source_name) DO UPDATE SET
                        last_attempt_utc = EXCLUDED.last_attempt_utc,
                        status = EXCLUDED.status,
                        rows_written = EXCLUDED.rows_written,
                        detail = EXCLUDED.detail;
                    """,
                    (source_name, now_utc, status, rows_written, detail),
                )

