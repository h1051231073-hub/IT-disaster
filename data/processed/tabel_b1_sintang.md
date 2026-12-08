# Tabel B1 — Evaluasi Ambang Probabilitas & Biaya (Kab. Sintang, Horizon 3 Hari)

- **Bobot biaya:** `cFP = 1` (alarm palsu), `cFN = 10` (evakuasi terlambat / banjir terlewat)
- **Rumus:** `Biaya Total = FP × 1 + FN × 10`
- **Ambang target P90 (dari latih):** `4414.7 m³/s`
- **Kelas uji:** 216 hari positif dari 1085 hari uji (19.91%); menebak semua 0 memberi akurasi 80.09% (**jebakan akurasi**).

| Model | Ambang | TP | FP | TN | FN | Precision | Recall | F1 | Akurasi | Recall Onset Baru (TP) | Biaya Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Random Forest | 0.5 | 183 | 10 | 859 | 33 | 0.948 | 0.847 | 0.895 | 0.960 | 0.275 (11) | **340** |
| Random Forest | 0.3 | 201 | 37 | 832 | 15 | 0.845 | 0.931 | 0.885 | 0.952 | 0.625 (25) | **187** |
| Random Forest | 0.1 | 211 | 118 | 751 | 5 | 0.641 | 0.977 | 0.774 | 0.887 | 0.875 (35) | **168** |
| Logistic Regression | 0.5 | 192 | 18 | 851 | 24 | 0.914 | 0.889 | 0.901 | 0.961 | 0.525 (21) | **258** |
| Logistic Regression | 0.3 | 201 | 39 | 830 | 15 | 0.838 | 0.931 | 0.882 | 0.950 | 0.650 (26) | **189** |
| Logistic Regression | 0.1 | 210 | 91 | 778 | 6 | 0.698 | 0.972 | 0.812 | 0.911 | 0.850 (34) | **151** |
| Baseline Persistensi | debit_t > P90 | 176 | 14 | 855 | 40 | 0.926 | 0.815 | 0.867 | 0.950 | 0.000 (0) | **414** |

**Ringkasan biaya terendah:** `Logistic Regression` pada ambang `0.1` dengan `Biaya Total = 151` (`FN = 6`, `FP = 91`).

> **Catatan jujur:** Baseline persistensi kuat pada hari ketika debit sudah melampaui P90, tetapi selalu gagal (`Recall Onset Baru = 0.000`) ketika debit hari ini masih di bawah ambang dan baru akan naik dalam 3 hari. Selain itu, debit GloFAS beresolusi ±5 km merupakan proksi dan tidak memakai data ultrasonik simulasi.