"""
02_fitur_label.py
===============================================================================
Membentuk fitur lag/rolling debit & hujan serta label target:
"Apakah debit melewati ambang P90 dalam 3 hari ke depan (t+1..t+3)?"

Aturan anti-kebocoran (README bagian 4.4):
1. Fitur pada hari t HANYA memakai informasi sampai hari t (debit <= t, hujan <= t).
2. Data ultrasonik node simulasi TIDAK dipakai sebagai masukan model.
3. Split kronologis dilakukan dengan jeda 3 hari (GAP_DAYS = 3) antara akhir
   data latih dan awal data uji agar label latih (t+3) tidak tumpang tindih
   dengan data uji.
4. Nilai ambang Persentil-90 (P90) dihitung HANYA dari data latih.
===============================================================================
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402


def build_features_and_labels(raw_df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Susun fitur kausal (<= t), split kronologis jeda 3 hari, dan label P90."""
    df = raw_df.copy()
    df["date"] = pd.to_datetime(df["date_utc"], utc=True)
    df = df.sort_values("date").drop_duplicates(subset=["date"]).reset_index(drop=True)

    # Cek apakah ada lompatan tanggal harian pada seri mentah
    date_diffs = df["date"].diff().dropna().dt.days
    non_consecutive_days = int((date_diffs != 1).sum())

    # Fitur kausal sampai hari t (tanpa informasi masa depan)
    df["debit_t"] = df["debit_m3s"]
    df["debit_lag1"] = df["debit_m3s"].shift(1)
    df["debit_lag2"] = df["debit_m3s"].shift(2)
    df["debit_lag3"] = df["debit_m3s"].shift(3)
    df["debit_lag7"] = df["debit_m3s"].shift(7)

    df["debit_diff1"] = df["debit_m3s"] - df["debit_m3s"].shift(1)
    df["debit_diff3"] = df["debit_m3s"] - df["debit_m3s"].shift(3)

    df["debit_roll_mean_3"] = df["debit_m3s"].rolling(window=3, min_periods=3).mean()
    df["debit_roll_mean_7"] = df["debit_m3s"].rolling(window=7, min_periods=7).mean()
    df["debit_roll_max_3"] = df["debit_m3s"].rolling(window=3, min_periods=3).max()
    df["debit_roll_max_7"] = df["debit_m3s"].rolling(window=7, min_periods=7).max()

    df["hujan_1h"] = df["precipitation_mm"]
    df["hujan_3h"] = df["precipitation_mm"].rolling(window=3, min_periods=3).sum()
    df["hujan_7h"] = df["precipitation_mm"].rolling(window=7, min_periods=7).sum()

    # Maksimum debit dalam horizon 3 hari ke depan: t+1, t+2, t+3
    future_cols = [df["debit_m3s"].shift(-k) for k in range(1, config.ML_HORIZON_DAYS + 1)]
    df["max_debit_3h_depan"] = pd.concat(future_cols, axis=1).max(axis=1)

    # Buang baris awal (lag 7 hari) dan akhir (horizon 3 hari) yang NaN
    required_cols = config.FEATURE_COLUMNS + ["max_debit_3h_depan"]
    df = df.dropna(subset=required_cols).reset_index(drop=True)

    n_total = len(df)
    train_end = int(n_total * config.ML_TRAIN_RATIO)
    gap_end = train_end + config.ML_GAP_DAYS

    if gap_end >= n_total:
        raise ValueError("Jumlah data tidak cukup untuk melakukan split dengan jeda 3 hari.")

    # Hitung ambang P90 HANYA dari data latih agar tidak bocor dari data uji
    ambang_p90 = float(np.quantile(df.loc[: train_end - 1, "debit_t"], config.ML_THRESH_QUANTILE))

    df["split"] = "test"
    df.loc[: train_end - 1, "split"] = "train"
    df.loc[train_end : gap_end - 1, "split"] = "gap"

    df["target_banjir_3h"] = (df["max_debit_3h_depan"] > ambang_p90).astype(int)
    df["debit_t_di_atas_ambang"] = (df["debit_t"] > ambang_p90).astype(int)

    train_df = df[df["split"] == "train"]
    test_df = df[df["split"] == "test"]
    gap_df = df[df["split"] == "gap"]

    meta = {
        "kabupaten": "Kabupaten Sintang",
        "non_consecutive_date_gaps_raw": non_consecutive_days,
        "horizon_days": config.ML_HORIZON_DAYS,
        "gap_days": config.ML_GAP_DAYS,
        "threshold_quantile": config.ML_THRESH_QUANTILE,
        "ambang_debit_p90_m3s": round(ambang_p90, 3),
        "threshold_justification": (
            "Persentil ke-90 debit historis GloFAS pada periode latih dipakai sebagai proksi ambang banjir "
            "(sekitar 10% hari debit tertinggi musiman) karena seri tinggi muka air lokal terkalibrasi belum tersedia."
        ),
        "counts": {
            "total_valid": int(n_total),
            "train": int(len(train_df)),
            "gap_excluded": int(len(gap_df)),
            "test": int(len(test_df)),
        },
        "date_ranges": {
            "train": [train_df["date_utc"].iloc[0], train_df["date_utc"].iloc[-1]],
            "gap": [gap_df["date_utc"].iloc[0], gap_df["date_utc"].iloc[-1]],
            "test": [test_df["date_utc"].iloc[0], test_df["date_utc"].iloc[-1]],
        },
        "positive_rate": {
            "train": round(float(train_df["target_banjir_3h"].mean()), 4),
            "test": round(float(test_df["target_banjir_3h"].mean()), 4),
        },
        "feature_columns": config.FEATURE_COLUMNS,
    }
    return df, meta


def main() -> None:
    raw_csv = config.RAW_DIR / "sintang_debit_hujan_raw.csv"
    if not raw_csv.exists():
        raise FileNotFoundError(
            f"File mentah belum ada: {raw_csv}. Jalankan `python ml/01_ambil_debit_hujan.py` lebih dulu."
        )

    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    raw_df = pd.read_csv(raw_csv)
    processed_df, meta = build_features_and_labels(raw_df)

    out_cols = (
        ["date_utc", "split"]
        + config.FEATURE_COLUMNS
        + ["max_debit_3h_depan", "debit_t_di_atas_ambang", "target_banjir_3h"]
    )
    out_csv = config.PROCESSED_DIR / "sintang_fitur_label.csv"
    processed_df[out_cols].to_csv(out_csv, index=False)

    meta_path = config.PROCESSED_DIR / "sintang_split_meta.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print("=== Penyusunan Fitur & Label Selesai ===")
    print(f"Ambang P90 (dari train): {meta['ambang_debit_p90_m3s']} m3/s")
    print(
        f"Train: {meta['counts']['train']} baris ({meta['date_ranges']['train'][0]} s.d. {meta['date_ranges']['train'][1]}) "
        f"| proporsi positif: {meta['positive_rate']['train']:.2%}"
    )
    print(
        f"Jeda : {meta['counts']['gap_excluded']} hari ({meta['date_ranges']['gap'][0]} s.d. {meta['date_ranges']['gap'][1]})"
    )
    print(
        f"Test : {meta['counts']['test']} baris ({meta['date_ranges']['test'][0]} s.d. {meta['date_ranges']['test'][1]}) "
        f"| proporsi positif: {meta['positive_rate']['test']:.2%}"
    )
    print(f"Output: {out_csv.relative_to(config.ROOT_DIR)}")


if __name__ == "__main__":
    main()

