"""
04_tabel_ambang.py
===============================================================================
Menghasilkan Tabel B1: perbandingan metrik evaluasi dan total biaya
(Biaya Total = FP * cFP + FN * cFN) pada minimal 3 ambang probabilitas
(0.5, 0.3, 0.1) untuk Random Forest, Logistic Regression, dan Baseline Persistensi.

Menyimpan hasil dalam format CSV dan Markdown siap lampiran laporan:
- data/processed/tabel_b1_sintang.csv
- data/processed/tabel_b1_sintang.md
===============================================================================
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402
from importlib import import_module

eval_mod = import_module("03_latih_evaluasi")


def build_b1_dataframe(pred_df: pd.DataFrame, c_fp: int, c_fn: int) -> pd.DataFrame:
    y_true = pred_df["target_banjir_3h"].to_numpy()
    onset_mask = (pred_df["debit_t_di_atas_ambang"].to_numpy() == 0)
    y_onset = y_true[onset_mask]

    rows: list[dict] = []

    def add_row(model_name: str, th_label: str, y_pred: np.ndarray) -> None:
        m_all = eval_mod.compute_binary_metrics(y_true, y_pred, c_fp, c_fn)
        m_onset = eval_mod.compute_binary_metrics(y_onset, y_pred[onset_mask], c_fp, c_fn)
        rows.append(
            {
                "Model": model_name,
                "Ambang": th_label,
                "TP": m_all["tp"],
                "FP": m_all["fp"],
                "TN": m_all["tn"],
                "FN": m_all["fn"],
                "Precision": m_all["precision"],
                "Recall": m_all["recall"],
                "F1": m_all["f1"],
                "Akurasi": m_all["accuracy"],
                "Recall_Onset_Baru": m_onset["recall"],
                "TP_Onset": m_onset["tp"],
                "Biaya_Total": m_all["total_cost"],
            }
        )

    for model_label, col in [("Random Forest", "prob_rf"), ("Logistic Regression", "prob_logreg")]:
        probs = pred_df[col].to_numpy()
        for th in config.PROBA_THRESHOLDS:
            add_row(model_label, f"{th:.1f}", (probs >= th).astype(int))

    add_row("Baseline Persistensi", "debit_t > P90", pred_df["pred_persistensi"].to_numpy())

    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Buat Tabel B1 ambang probabilitas & biaya (R2).")
    parser.add_argument("--cfp", type=int, default=config.COST_FP, help="Biaya False Positive (alarm palsu).")
    parser.add_argument("--cfn", type=int, default=config.COST_FN, help="Biaya False Negative (banjir terlewat).")
    args = parser.parse_args()

    pred_csv = config.PROCESSED_DIR / "prediksi_uji_sintang.csv"
    eval_json = config.MODELS_DIR / "evaluasi_sintang.json"
    if not pred_csv.exists():
        raise FileNotFoundError("File prediksi belum ada. Jalankan `python ml/03_latih_evaluasi.py` lebih dulu.")

    pred_df = pd.read_csv(pred_csv)
    eval_meta = json.loads(eval_json.read_text(encoding="utf-8")) if eval_json.exists() else {}
    b1_df = build_b1_dataframe(pred_df, args.cfp, args.cfn)

    csv_out = config.PROCESSED_DIR / "tabel_b1_sintang.csv"
    md_out = config.PROCESSED_DIR / "tabel_b1_sintang.md"
    b1_df.to_csv(csv_out, index=False)

    best_idx = int(b1_df["Biaya_Total"].idxmin())
    best_row = b1_df.loc[best_idx]

    # Susun dokumen Markdown Tabel B1
    lines = [
        "# Tabel B1 — Evaluasi Ambang Probabilitas & Biaya (Kab. Sintang, Horizon 3 Hari)",
        "",
        f"- **Bobot biaya:** `cFP = {args.cfp}` (alarm palsu), `cFN = {args.cfn}` (evakuasi terlambat / banjir terlewat)",
        f"- **Rumus:** `Biaya Total = FP × {args.cfp} + FN × {args.cfn}`",
        f"- **Ambang target P90 (dari latih):** `{eval_meta.get('ambang_debit_p90_m3s', 'N/A')} m³/s`",
        (
            f"- **Kelas uji:** {int(pred_df['target_banjir_3h'].sum())} hari positif dari {len(pred_df)} hari uji "
            f"({pred_df['target_banjir_3h'].mean():.2%}); menebak semua 0 memberi akurasi {1 - pred_df['target_banjir_3h'].mean():.2%} (**jebakan akurasi**)."
        ),
        "",
        "| Model | Ambang | TP | FP | TN | FN | Precision | Recall | F1 | Akurasi | Recall Onset Baru (TP) | Biaya Total |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for _, r in b1_df.iterrows():
        lines.append(
            f"| {r['Model']} | {r['Ambang']} | {r['TP']} | {r['FP']} | {r['TN']} | {r['FN']} | "
            f"{r['Precision']:.3f} | {r['Recall']:.3f} | {r['F1']:.3f} | {r['Akurasi']:.3f} | "
            f"{r['Recall_Onset_Baru']:.3f} ({r['TP_Onset']}) | **{r['Biaya_Total']}** |"
        )

    lines.extend(
        [
            "",
            f"**Ringkasan biaya terendah:** `{best_row['Model']}` pada ambang `{best_row['Ambang']}` "
            f"dengan `Biaya Total = {best_row['Biaya_Total']}` (`FN = {best_row['FN']}`, `FP = {best_row['FP']}`).",
            "",
            "> **Catatan jujur:** Baseline persistensi kuat pada hari ketika debit sudah melampaui P90, "
            "tetapi selalu gagal (`Recall Onset Baru = 0.000`) ketika debit hari ini masih di bawah ambang dan baru akan naik dalam 3 hari. "
            "Selain itu, debit GloFAS beresolusi ±5 km merupakan proksi dan tidak memakai data ultrasonik simulasi.",
        ]
    )

    md_out.write_text("\n".join(lines), encoding="utf-8")

    print("\n=== TABEL B1 (Kabupaten Sintang) ===")
    print(b1_df.to_string(index=False))
    print(
        f"\nBiaya terendah (cFP={args.cfp}, cFN={args.cfn}): {best_row['Model']} @ {best_row['Ambang']} "
        f"-> Biaya={best_row['Biaya_Total']}"
    )
    print(f"Tersimpan ke: {csv_out.relative_to(config.ROOT_DIR)} & {md_out.relative_to(config.ROOT_DIR)}")


if __name__ == "__main__":
    main()

