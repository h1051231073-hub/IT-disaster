"""
predict_job.py
===============================================================================
Job prediksi terjadwal (R4):
1. Membaca seri debit & hujan harian terbaru dari PostGIS (`glofas_forecasts`)
   atau cache JSON bila `--dry-run`.
2. Menyusun 14 fitur kausal yang persis sama dengan `ml/02_fitur_label.py`
   (TANPA data ultrasonik simulasi!).
3. Menjalankan model terlatih (`rf_sintang_3h.joblib` & `logreg_sintang_3h.joblib`)
   dan baseline persistensi, lalu menyimpan probabilitas ke `ml_predictions_3d`.
===============================================================================
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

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

UPSERT_PRED_SQL = """
INSERT INTO ml_predictions_3d (
    kabupaten, target_date, issued_at, model_name,
    prob_h1, prob_h2, prob_h3, prob_max_3d,
    persistence_pred, threshold_p90_m3s
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (kabupaten, target_date, model_name) DO UPDATE SET
    issued_at = EXCLUDED.issued_at,
    prob_h1 = EXCLUDED.prob_h1,
    prob_h2 = EXCLUDED.prob_h2,
    prob_h3 = EXCLUDED.prob_h3,
    prob_max_3d = EXCLUDED.prob_max_3d,
    persistence_pred = EXCLUDED.persistence_pred,
    threshold_p90_m3s = EXCLUDED.threshold_p90_m3s;
"""


def _load_recent_series_from_cache() -> pd.DataFrame:
    flood_path = common.RAW_DIR / "ingest_glofas_latest.json"
    rain_path = common.RAW_DIR / "ingest_openmeteo_rain_latest.json"
    if not flood_path.exists() or not rain_path.exists():
        raise FileNotFoundError(
            "Cache `ingest_glofas_latest.json` belum ada. Jalankan `python ingest/glofas_ingest.py --dry-run` dulu."
        )
    flood_json = json.loads(flood_path.read_text(encoding="utf-8"))
    rain_json = json.loads(rain_path.read_text(encoding="utf-8"))
    rain_map = dict(zip(rain_json["daily"]["time"], rain_json["daily"]["precipitation_sum"]))
    rows = []
    for d_str, q_val in zip(flood_json["daily"]["time"], flood_json["daily"]["river_discharge"]):
        if q_val is None:
            continue
        rows.append(
            {
                "forecast_date": d_str,
                "debit_m3s": float(q_val),
                "rain_mm": float(rain_map.get(d_str) or 0.0),
            }
        )
    return pd.DataFrame(rows)


def _load_recent_series_from_db(db_target: str) -> pd.DataFrame:
    conn = common.fog_db.connect_postgis(db_target)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT forecast_date::text, river_discharge_m3s::float, COALESCE(rain_24h_mm, 0)::float
                FROM glofas_forecasts
                WHERE point_id = 'GLOFAS-STG-01'
                ORDER BY forecast_date ASC
                LIMIT 30;
                """
            )
            rows = cur.fetchall()
    finally:
        conn.close()
    return pd.DataFrame(rows, columns=["forecast_date", "debit_m3s", "rain_mm"])


def compute_latest_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values("forecast_date").reset_index(drop=True)
    feat = pd.DataFrame()
    feat["forecast_date"] = df["forecast_date"]
    feat["debit_t"] = df["debit_m3s"]
    feat["debit_lag1"] = df["debit_m3s"].shift(1)
    feat["debit_lag2"] = df["debit_m3s"].shift(2)
    feat["debit_lag3"] = df["debit_m3s"].shift(3)
    feat["debit_lag7"] = df["debit_m3s"].shift(7)
    feat["debit_diff1"] = df["debit_m3s"] - df["debit_m3s"].shift(1)
    feat["debit_diff3"] = df["debit_m3s"] - df["debit_m3s"].shift(3)
    feat["debit_roll_mean_3"] = df["debit_m3s"].rolling(3).mean()
    feat["debit_roll_mean_7"] = df["debit_m3s"].rolling(7).mean()
    feat["debit_roll_max_3"] = df["debit_m3s"].rolling(3).max()
    feat["debit_roll_max_7"] = df["debit_m3s"].rolling(7).max()
    feat["hujan_1h"] = df["rain_mm"]
    feat["hujan_3h"] = df["rain_mm"].rolling(3).sum()
    feat["hujan_7h"] = df["rain_mm"].rolling(7).sum()
    return feat.dropna(subset=FEATURE_COLUMNS).reset_index(drop=True)


def run_predict_job(dry_run: bool = False, db_target: str = "fog") -> dict:
    meta_path = common.PROCESSED_DIR / "sintang_split_meta.json"
    rf_path = common.MODELS_DIR / "rf_sintang_3h.joblib"
    logreg_path = common.MODELS_DIR / "logreg_sintang_3h.joblib"

    if not rf_path.exists() or not meta_path.exists():
        raise FileNotFoundError("Model `.joblib` belum ada. Jalankan `ml/01` s.d. `ml/03` lebih dulu.")

    split_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    threshold_p90 = float(split_meta["ambang_debit_p90_m3s"])
    rf_model = joblib.load(rf_path)
    logreg_model = joblib.load(logreg_path)

    df_raw = _load_recent_series_from_cache() if dry_run else _load_recent_series_from_db(db_target)
    feat_df = compute_latest_features(df_raw)
    if feat_df.empty:
        raise RuntimeError("Data debit harian kurang dari 8 hari untuk membentuk fitur lag-7.")

    # Gunakan tanggal hari ini (UTC) atau baris terakhir yang tersedia <= hari ini sebagai titik t
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    hist_candidates = feat_df[feat_df["forecast_date"] <= today_utc]
    anchor_idx = int(hist_candidates.index[-1]) if not hist_candidates.empty else len(feat_df) - 1

    # Hitung probabilitas 3 hari untuk titik hari ini (t), serta sinyal bergeser pada prakiraan t+1, t+2
    slice_end = min(len(feat_df), anchor_idx + 3)
    eval_rows = feat_df.iloc[anchor_idx:slice_end]
    X_eval = eval_rows[FEATURE_COLUMNS]

    rf_probs = rf_model.predict_proba(X_eval)[:, 1]
    lr_probs = logreg_model.predict_proba(X_eval)[:, 1]

    def pad3(arr):
        vals = [round(float(x), 4) for x in arr]
        while len(vals) < 3:
            vals.append(vals[-1])
        return vals[:3]

    rf_h1, rf_h2, rf_h3 = pad3(rf_probs)
    lr_h1, lr_h2, lr_h3 = pad3(lr_probs)
    anchor_date = str(feat_df.loc[anchor_idx, "forecast_date"])
    debit_today = float(feat_df.loc[anchor_idx, "debit_t"])
    persistence_flag = debit_today > threshold_p90
    issued_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    result = {
        "kabupaten": "Kabupaten Sintang",
        "target_date": anchor_date,
        "issued_at": issued_at,
        "debit_today_m3s": round(debit_today, 2),
        "threshold_p90_m3s": threshold_p90,
        "persistence_pred": persistence_flag,
        "random_forest": {"h1": rf_h1, "h2": rf_h2, "h3": rf_h3, "max_3d": max(rf_h1, rf_h2, rf_h3)},
        "logistic_regression": {"h1": lr_h1, "h2": lr_h2, "h3": lr_h3, "max_3d": max(lr_h1, lr_h2, lr_h3)},
    }

    print(
        f"[PREDICT] Tanggal t={anchor_date} | Debit={debit_today:.1f} m3/s (P90={threshold_p90:.1f}) "
        f"| RF max3h={result['random_forest']['max_3d']:.2%} | LogReg max3h={result['logistic_regression']['max_3d']:.2%}"
    )

    if dry_run:
        return result

    for target in common.get_target_dbs(db_target):
        conn = common.fog_db.connect_postgis(target)
        try:
            with conn:
                with conn.cursor() as cur:
                    for model_key, vals in [
                        ("random_forest", result["random_forest"]),
                        ("logistic_regression", result["logistic_regression"]),
                    ]:
                        cur.execute(
                            UPSERT_PRED_SQL,
                            (
                                result["kabupaten"],
                                anchor_date,
                                issued_at,
                                model_key,
                                vals["h1"],
                                vals["h2"],
                                vals["h3"],
                                vals["max_3d"],
                                persistence_flag,
                                threshold_p90,
                            ),
                        )
            common.record_ingest_status(
                conn,
                "ml_predict",
                "ok",
                2,
                f"Prediksi RF & LogReg untuk t={anchor_date}",
            )
            print(f"[PREDICT -> {target.upper()}] Hasil prediksi tersimpan ke PostGIS.")
        finally:
            conn.close()

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Jalankan prediksi ML 3 hari untuk Kab. Sintang.")
    parser.add_argument("--dry-run", action="store_true", help="Baca cache lokal tanpa tulis DB.")
    parser.add_argument("--db", choices=["fog", "cloud", "both"], default="fog")
    args = parser.parse_args()
    run_predict_job(dry_run=args.dry_run, db_target=args.db)


if __name__ == "__main__":
    main()

