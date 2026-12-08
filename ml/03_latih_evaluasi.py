"""
03_latih_evaluasi.py
===============================================================================
Melatih dan mengevaluasi model prediksi banjir 3 hari (Kab. Sintang):
1. Random Forest Classifier (dalam Pipeline: SimpleImputer + StandardScaler + RF)
2. Logistic Regression (pembanding linear dalam Pipeline)
3. Baseline Persistensi ("debit hari ini di atas ambang -> 3 hari lagi juga")

Evaluasi jujur (README bagian 4.4):
- Split kronologis dengan jeda 3 hari (hanya baris `train` & `test`).
- Evaluasi pada 3 ambang probabilitas: 0.5, 0.3, 0.1.
- Menyertakan evaluasi khusus "kejadian baru melewati ambang" (hari uji saat
  debit_t <= ambang P90) untuk menguji kemampuan menangkap awal banjir ketika
  baseline persistensi selalu memprediksi 0.
===============================================================================
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402


def compute_binary_metrics(y_true: np.ndarray, y_pred: np.ndarray, c_fp: int, c_fn: int) -> dict:
    """Hitung confusion matrix dan metrik klasifikasi standar + total biaya."""
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    return {
        "tp": int(tp),
        "fp": int(fp),
        "tn": int(tn),
        "fn": int(fn),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "total_cost": int(fp * c_fp + fn * c_fn),
    }


def evaluate_model_thresholds(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    onset_mask: np.ndarray,
    thresholds: tuple[float, ...],
    c_fp: int,
    c_fn: int,
) -> dict:
    """Evaluasi model pada beberapa ambang probabilitas (seluruh uji & subset onset)."""
    by_threshold = {}
    y_onset_true = y_true[onset_mask]

    for th in thresholds:
        y_pred = (y_prob >= th).astype(int)
        metrics_all = compute_binary_metrics(y_true, y_pred, c_fp, c_fn)
        metrics_onset = compute_binary_metrics(y_onset_true, y_pred[onset_mask], c_fp, c_fn)
        by_threshold[f"{th:.1f}"] = {
            "all_test": metrics_all,
            "onset_below_thresh": metrics_onset,
        }

    return {
        "roc_auc": round(float(roc_auc_score(y_true, y_prob)), 4),
        "pr_auc": round(float(average_precision_score(y_true, y_prob)), 4),
        "thresholds": by_threshold,
    }


def main() -> None:
    feat_csv = config.PROCESSED_DIR / "sintang_fitur_label.csv"
    meta_json = config.PROCESSED_DIR / "sintang_split_meta.json"
    if not feat_csv.exists() or not meta_json.exists():
        raise FileNotFoundError("Data fitur belum tersedia. Jalankan `python ml/02_fitur_label.py` lebih dulu.")

    config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(feat_csv)
    split_meta = json.loads(meta_json.read_text(encoding="utf-8"))

    train_df = df[df["split"] == "train"].copy()
    test_df = df[df["split"] == "test"].copy()

    X_train = train_df[config.FEATURE_COLUMNS]
    y_train = train_df["target_banjir_3h"].to_numpy()
    X_test = test_df[config.FEATURE_COLUMNS]
    y_test = test_df["target_banjir_3h"].to_numpy()

    # Mask hari uji ketika debit hari ini masih <= ambang (untuk uji kejadian baru / onset)
    onset_mask = (test_df["debit_t_di_atas_ambang"].to_numpy() == 0)

    # 1. Pipeline Random Forest (scaler/imputer fit HANYA di train)
    rf_pipeline = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            (
                "clf",
                RandomForestClassifier(
                    n_estimators=400,
                    max_depth=8,
                    min_samples_leaf=10,
                    random_state=config.ML_RANDOM_SEED,
                    n_jobs=-1,
                ),
            ),
        ]
    )
    rf_pipeline.fit(X_train, y_train)
    rf_prob_test = rf_pipeline.predict_proba(X_test)[:, 1]

    # 2. Pipeline Logistic Regression (pembanding linear)
    logreg_pipeline = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            (
                "clf",
                LogisticRegression(
                    max_iter=1000,
                    random_state=config.ML_RANDOM_SEED,
                ),
            ),
        ]
    )
    logreg_pipeline.fit(X_train, y_train)
    logreg_prob_test = logreg_pipeline.predict_proba(X_test)[:, 1]

    # 3. Baseline Persistensi ("debit hari ini di atas ambang -> 3 hari lagi juga")
    y_pred_persist = test_df["debit_t_di_atas_ambang"].to_numpy()
    persist_all = compute_binary_metrics(y_test, y_pred_persist, config.COST_FP, config.COST_FN)
    persist_onset = compute_binary_metrics(y_test[onset_mask], y_pred_persist[onset_mask], config.COST_FP, config.COST_FN)

    rf_eval = evaluate_model_thresholds(
        y_test, rf_prob_test, onset_mask, config.PROBA_THRESHOLDS, config.COST_FP, config.COST_FN
    )
    logreg_eval = evaluate_model_thresholds(
        y_test, logreg_prob_test, onset_mask, config.PROBA_THRESHOLDS, config.COST_FP, config.COST_FN
    )

    # Feature importance Random Forest
    rf_clf = rf_pipeline.named_steps["clf"]
    importances = sorted(
        [
            {"fitur": col, "importance": round(float(imp), 4)}
            for col, imp in zip(config.FEATURE_COLUMNS, rf_clf.feature_importances_)
        ],
        key=lambda x: x["importance"],
        reverse=True,
    )

    # Simpan model & prediksi uji
    rf_path = config.MODELS_DIR / "rf_sintang_3h.joblib"
    logreg_path = config.MODELS_DIR / "logreg_sintang_3h.joblib"
    joblib.dump(rf_pipeline, rf_path)
    joblib.dump(logreg_pipeline, logreg_path)

    pred_df = pd.DataFrame(
        {
            "date_utc": test_df["date_utc"].values,
            "debit_t": test_df["debit_t"].values,
            "hujan_1h": test_df["hujan_1h"].values,
            "debit_t_di_atas_ambang": test_df["debit_t_di_atas_ambang"].values,
            "target_banjir_3h": y_test,
            "prob_rf": np.round(rf_prob_test, 6),
            "prob_logreg": np.round(logreg_prob_test, 6),
            "pred_persistensi": y_pred_persist,
        }
    )
    pred_csv = config.PROCESSED_DIR / "prediksi_uji_sintang.csv"
    pred_df.to_csv(pred_csv, index=False)

    eval_summary = {
        "random_seed": config.ML_RANDOM_SEED,
        "ambang_debit_p90_m3s": split_meta["ambang_debit_p90_m3s"],
        "cost_weights": {"cFP": config.COST_FP, "cFN": config.COST_FN},
        "test_summary": {
            "n_test_days": int(len(test_df)),
            "n_positive_test": int(y_test.sum()),
            "positive_rate_test": round(float(y_test.mean()), 4),
            "n_onset_candidate_days": int(onset_mask.sum()),
            "n_onset_positive_events": int(y_test[onset_mask].sum()),
            "always_zero_accuracy_baseline": round(float(1.0 - y_test.mean()), 4),
        },
        "models": {
            "random_forest": rf_eval,
            "logistic_regression": logreg_eval,
            "persistence_baseline": {
                "all_test": persist_all,
                "onset_below_thresh": persist_onset,
            },
        },
        "rf_feature_importances": importances,
    }
    eval_path = config.MODELS_DIR / "evaluasi_sintang.json"
    eval_path.write_text(json.dumps(eval_summary, indent=2), encoding="utf-8")

    print("=== Pelatihan & Evaluasi Model Selesai (Kab. Sintang) ===")
    print(
        f"Data uji: {len(test_df)} hari | positif: {int(y_test.sum())} ({y_test.mean():.2%}) "
        f"| tebak selalu 0 memberi akurasi {1.0 - y_test.mean():.2%} (jebakan akurasi!)"
    )
    print(
        f"Subset onset (hari saat debit_t <= P90): {int(onset_mask.sum())} hari, "
        f"kejadian baru melewati ambang dalam 3 hari = {int(y_test[onset_mask].sum())} hari"
    )
    print(f"ROC-AUC  | RF: {rf_eval['roc_auc']:.4f} | LogReg: {logreg_eval['roc_auc']:.4f}")
    print(f"PR-AUC   | RF: {rf_eval['pr_auc']:.4f} | LogReg: {logreg_eval['pr_auc']:.4f}")
    print(
        f"Persistensi (All)  : P={persist_all['precision']:.3f}, R={persist_all['recall']:.3f}, "
        f"F1={persist_all['f1']:.3f}, Biaya={persist_all['total_cost']}"
    )
    print(
        f"Persistensi (Onset): R={persist_onset['recall']:.3f} (selalu 0 untuk kejadian baru!)"
    )
    print("\nTop 5 Fitur Random Forest:")
    for item in importances[:5]:
        print(f"  - {item['fitur']}: {item['importance']:.4f}")


if __name__ == "__main__":
    main()

