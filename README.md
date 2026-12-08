# Sistem Peringatan Dini Banjir DAS Kapuas — Kabupaten Sintang (SIMULASI) | Proyek Akhir SK3104

> **Status Prototipe:** Prototipe pembelajaran SK3104. **Bukan sistem resmi dan tidak boleh dipakai sebagai dasar keputusan nyata.** Seluruh angka dari perangkat sensor ultrasonik wajib berlabel **SIMULASI**.

> **Catatan khusus untuk AI penulis laporan (mis. Claude):** Baca dokumen ini secara utuh sebelum menulis draf laporan. **Gunakan hanya angka, nama file, dan hasil pengujian yang tercantum di dokumen ini atau di file hasil yang dirujuk.** Bagian yang ditandai **`[BELUM DIUJI / PLACEHOLDER]`** **TIDAK BOLEH dikarang atau diisi angka fiktif** — biarkan sebagai placeholder yang jelas agar diisi setelah uji nyata di VPS selesai.

---

## 1. Ringkasan Proyek & Keputusan yang Didukung (R1)

- **Mata Kuliah / Jalur:** SK3104 — Jalur A (Banjir Daerah Aliran Sungai Kapuas, Kalimantan Barat).
- **Wilayah Fokus Terpilih:** **Kabupaten Sintang** (pertemuan Sungai Kapuas dan Sungai Melawi; koordinat acuan Kota Sintang `0.0802° LU, 111.4955° BT`).
- **Pengguna Utama:** Tim IT & Operator **Pusdalops BPBD Kabupaten Sintang** serta Kepala Pelaksana BPBD.
- **Pertanyaan Operasional:** Apakah debit Sungai Kapuas di Sintang akan melampaui ambang siaga dalam **3 hari ke depan**?
- **Keputusan yang Didukung:**
  1. Perlu atau tidak menaikkan status kesiapsiagaan (`NORMAL` / `WASPADA` / `SIAGA` / `AWAS`).
  2. Desa/kelurahan mana yang diprioritaskan lebih dulu (`ST_Intersects`).
  3. Fasilitas kesehatan/evakuasi terdekat mana yang disiapkan (`ST_DWithin`) dan desa mana dalam zona penyangga (`ST_Buffer`).
- **Format Alert 5 Hal (di Dashboard):** Setiap alert di antrean terprioritas memuat: **(1) Apa & Tingkat**, **(2) Di mana**, **(3) Kapan / Horizon**, **(4) Dampak**, dan **(5) Tindakan yang disarankan**.

---

## 2. Arsitektur Dua Jalur Terpisah & Tahan Putus Jaringan (R3)

Sistem **tidak memakai Docker** dan dirancang agar dapat dijalankan secara *native* di **VPS Linux** (co-hosted terisolasi dari aplikasi lain dengan port/DB/environment terpisah) maupun diuji di lokal.

### 2.1 Pemisahan Dua Jalur (Penting!)

| Jalur | Sumber Data | Pemroses | Keluaran | Keterlibatan Data Wokwi |
|---|---|---|---|---|
| **Jalur 1 — Alarm Lokal Cepat (R3, R5)** | Sensor ultrasonik HC-SR04 di ESP32 (**Wokwi / Python Edge**, berlabel **SIMULASI**) | Logika ambang langsung di ESP32 / Python Edge (`Waspada ≥ 380 cm`, `Siaga ≥ 420 cm`, `Awas ≥ 480 cm`, tinggi sensor acuan `600 cm`) | LED + Buzzer lokal (**tanpa cloud**) & grafik muka air per menit di dashboard | Ya (sumber perangkat **SIMULASI**) |
| **Jalur 2 — Prediksi Banjir 3 Hari (R2, R4)** | **Data nyata** debit harian **Open-Meteo Flood (GloFAS)** + hujan harian **ERA5 / Open-Meteo Forecast** + prakiraan cuaca **BMKG** | Pipeline ML (`Random Forest` & `Logistic Regression`) di server | Probabilitas debit melewati ambang Persentil-90 (`4.414,7 m³/s`) dalam **3 hari ke depan** | **TIDAK DIPAKAI** (data ultrasonik simulasi dilarang menjadi masukan maupun dasar klaim performa model ML) |

### 2.2 Alur Data End-to-End

```text
[EDGE — SIMULASI]
  1) Wokwi ESP32 + HC-SR04 (`wokwi/sketch.ino`)  atau  2) Python Edge (`edge/node_muka_air.py`)
     → ukur jarak → konversi tinggi muka air (cm) → evaluasi ambang lokal (LED/buzzer tanpa cloud)
     → bungkus JSON (`msg_id` UUIDv4 + `recorded_at_utc` + `"is_simulated": true`)
     → simpan ke buffer berprioritas: P1 Alarm > P2 Telemetri Terbaru > P3 Riwayat
       (bila penuh: buang P3/P2 non-alarm tertua; JANGAN PERNAH membuang P1 Alarm)
     → kirim MQTT QoS 1 dengan exponential backoff; hapus dari buffer HANYA setelah PUBACK
           │
           ▼
[FOG / BROKER VPS]
  Eclipse Mosquitto (`mosquitto/mosquitto.conf`, auth + ACL, tanpa anonymous)
     → Subscriber Python (`fog/subscriber.py`)
     → `INSERT INTO sensor_readings ... ON CONFLICT (msg_id) DO NOTHING` (idempoten)
     → PostGIS #1 `kapuas_fog` (SRID 4326, indeks GiST, waktu UTC `timestamptz`)
           │  sinkron (`fog/sync_to_cloud.py`)
           ▼
[CLOUD / SERVER ANALITIK]
  PostGIS #2 `kapuas_cloud`
     ▲
     └─ Ingest terjadwal (`ingest/`):
          - `glofas_ingest.py` (Open-Meteo Flood + Forecast Rain, cache TTL + retry backoff)
          - `bmkg_ingest.py` (BMKG `adm4`: 61.05.01.1001, .1002, .1003, .1006, atribusi wajib)
          - `osm_fasilitas.py` (OpenStreetMap Overpass API, ODbL, mirror + cache)
          - `predict_job.py` (memuat `.joblib` terlatih → tulis probabilitas 3 hari ke `ml_predictions_3d`)
           │
           ▼
[PRESENTASI — COMMAND CENTER R4]
  Backend API internal (`api/server.py`, membaca HANYA dari PostGIS, menjalankan ST_Intersects/ST_DWithin/ST_Buffer)
     → Dashboard Web (`frontend/index.html` + Leaflet + grafik SVG; waktu ditampilkan WIB)
     → Jika sumber gagal/putus, tampilkan "data terakhir" + peringatan (BUKAN peta kosong)
```

---

## 3. Data, Metodologi Model ML & Evaluasi Jujur (R2 — Terverifikasi)

Seluruh skrip berada di `ml/` dengan `RANDOM_SEED = 42` agar dapat diulang persis (*reproducible*).

### 3.1 Sumber Data Nyata & Pemeriksaan Grid GloFAS (±5 km)
- **Skrip:** `ml/01_ambil_debit_hujan.py`
- **Rentang Data Nyata:** `2015-01-01` s.d. `2026-12-05` UTC (**4.357 hari** valid tanpa selang tanggal kosong; nilai hilang `0` untuk debit maupun hujan).
- **Sumber:**
  1. **Open-Meteo Flood API (Copernicus GloFAS)** (`river_discharge` harian, `m³/s`).
  2. **ECMWF ERA5 via Open-Meteo Historical Weather API** (`precipitation_sum` harian, `mm`).
- **Temuan Penting Verifikasi Grid GloFAS di Sekitar Sintang** (`data/raw/metadata_sintang.json`, rentang probe `2024-01-01` s.d. `2026-12-05`):
  - Titik Kota Sintang `(0.0802, 111.4955)` memetakan ke sel grid `(0.07500076, 111.475006)` → `min = 183,08`, `mean = 2.889,45`, `max = 7.210,08 m³/s` (alur Kapuas sisi kota).
  - ~5 km barat `(0.0800, 111.4500)` → grid `(0.07500076, 111.42502)` → `mean = 4.245,75`, `max = 10.255,52 m³/s` (hilir pertemuan Kapuas + Melawi).
  - Selatan Sintang `(0.0500, 111.4950)` → grid `(0.025001526, 111.475006)` → `mean = 1.350,57`, `max = 3.740,11 m³/s` (cabang Sungai Melawi).
  - Sisi timur `(0.0850, 111.5150)` → grid `(0.07500076, 111.525024)` → `mean = 3,26`, `max = 10,43 m³/s` (**bukti nyata bahwa pergeseran 1 sel ±5 km bisa meleset ke anak sungai kecil**).

### 3.2 Fitur Kausal, Target & Pembagian Data Bebas Kebocoran
- **Skrip:** `ml/02_fitur_label.py` (`data/processed/sintang_split_meta.json`)
- **14 Fitur Kausal (hari `t` hanya memakai informasi `<= t`):**
  `debit_t`, `debit_lag1`, `debit_lag2`, `debit_lag3`, `debit_lag7`, `debit_diff1`, `debit_diff3`, `debit_roll_mean_3`, `debit_roll_mean_7`, `debit_roll_max_3`, `debit_roll_max_7`, `hujan_1h`, `hujan_3h`, `hujan_7h`.
- **Target:** `1` bila `max(debit[t+1], debit[t+2], debit[t+3]) > ambang_P90`, selain itu `0`.
- **Ambang Target:** Persentil ke-90 debit historis dihitung **hanya pada periode latih** = **`4.414,7 m³/s`** (proksi ~10% hari debit tertinggi musiman karena data tinggi muka air lokal terkalibrasi belum tersedia).
- **Split Kronologis dengan Jeda 3 Hari (`gap = 3` hari):**
  - **Train:** `3.261` baris (`2015-01-08` s.d. `2023-12-12`), proporsi positif **`12,20%`**.
  - **Gap (dikeluarkan):** `3` hari (`2023-12-13` s.d. `2023-12-15`) agar target `t+3` data latih tidak tumpang tindih dengan data uji.
  - **Test:** `1.085` baris (`2023-12-16` s.d. `2026-12-04`), proporsi positif **`19,91%`** (`216` hari positif).

### 3.3 Hasil Evaluasi & Tabel B1 (Terverifikasi dari `ml/models/evaluasi_sintang.json` & `data/processed/tabel_b1_sintang.md`)
- **Pipeline Scikit-Learn (`ml/03_latih_evaluasi.py`):** `SimpleImputer(strategy="median")` → `StandardScaler()` (di-*fit* hanya pada data latih) → `RandomForestClassifier(n_estimators=400, max_depth=8, min_samples_leaf=10, random_state=42)` dan pembanding `LogisticRegression(max_iter=1000, random_state=42)`.
- **Jebakan Akurasi:** Karena kelas positif pada data uji hanya `19,91%`, menebak `0` terus-menerus sudah memberi akurasi **`80,09%`** meski tidak mendeteksi satu pun banjir.
- **Diskriminasi Peringkat:** `ROC-AUC` Random Forest = **`0,9898`** (`PR-AUC = 0,9676`); `ROC-AUC` Logistic Regression = **`0,9899`** (`PR-AUC = 0,9654`).
- **Top 5 Fitur Random Forest:** `debit_t` (`0,2425`), `debit_roll_max_3` (`0,1812`), `debit_roll_mean_3` (`0,1348`), `debit_lag1` (`0,1163`), `debit_roll_max_7` (`0,0745`).
- **Bobot Biaya Tabel B1 (`ml/04_tabel_ambang.py`):** `Biaya Total = FP × 1 + FN × 10` (evakuasi terlambat / `FN` dinilai 10× lebih mahal dari alarm palsu / `FP`).

| Model | Ambang | TP | FP | TN | FN | Precision | Recall | F1 | Akurasi | Recall Onset Baru (`debit_t ≤ P90`, 40 kejadian) | Biaya Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Random Forest | `0.5` | 183 | 10 | 859 | 33 | 0.948 | 0.847 | 0.895 | 0.960 | 0.275 (`11/40`) | **340** |
| Random Forest | `0.3` | 201 | 37 | 832 | 15 | 0.845 | 0.931 | 0.885 | 0.952 | 0.625 (`25/40`) | **187** |
| Random Forest | `0.1` | 211 | 118 | 751 | 5 | 0.641 | **0.977** | 0.774 | 0.887 | **0.875 (`35/40`)** | **168** |
| Logistic Regression | `0.5` | 192 | 18 | 851 | 24 | 0.914 | 0.889 | **0.901** | 0.961 | 0.525 (`21/40`) | **258** |
| Logistic Regression | `0.3` | 201 | 39 | 830 | 15 | 0.838 | 0.931 | 0.882 | 0.950 | 0.650 (`26/40`) | **189** |
| Logistic Regression | `0.1` | 210 | 91 | 778 | 6 | 0.698 | 0.972 | 0.812 | 0.911 | 0.850 (`34/40`) | **151** |
| Baseline Persistensi | `debit_t > P90` | 176 | 14 | 855 | 40 | 0.926 | 0.815 | 0.867 | 0.950 | **0.000 (`0/40`)** | **414** |

- **Analisis Jujur (Temuan Penting untuk Bab 3):**
  1. Baseline persistensi kuat secara keseluruhan (`F1 = 0,867`, `Biaya = 414`) karena debit sungai besar bergerak lambat, namun **gagal total (`0/40` = `0%`) pada 40 kejadian *onset* baru** ketika debit hari ini masih `<= P90` lalu melewati ambang dalam 3 hari.
  2. Pada ambang `0.1`, Random Forest menangkap **`35/40` (`87,5%`)** kejadian baru (`Biaya = 168`) dan Logistic Regression menangkap **`34/40` (`85,0%`)** dengan biaya terendah **`151`**.
  3. **Hasil jujur:** Logistic Regression sangat kompetitif bahkan sedikit lebih hemat biaya dibanding Random Forest pada ambang `0.1` karena hubungan kenaikan debit jangka pendek terhadap pelampauan ambang bersifat mendekati linear/monoton.

---

## 4. Struktur Direktori Implementasi Aktual

```text
banjir-kapuas-ews/
├── README.md                        # Dokumen ini
├── Rencana Awal IT Disaster.md      # Catatan rancangan awal kelompok
├── .env.example                     # Template variabel lingkungan (tanpa rahasia asli)
├── .gitignore                       # Wajib mengecualikan .env, data/raw/, *.db, wokwi/secrets.h
├── requirements.txt
│
├── frontend/                        # Dashboard Command Center (R4)
│   ├── index.html                   # Layout: status+kesegaran, 6 KPI, peta >=50%, alert 5 hal, 2 jalur, 3 kueri
│   ├── css/                         # tokens.css (kontras >=4.5:1), dashboard.css
│   └── js/                          # app.js, map.js (Leaflet + fallback SVG), charts.js, data-service.js, mock-data.js
│
├── api/
│   └── server.py                    # Server HTTP ringan melayani frontend/ + /api/health + /api/dashboard (PostGIS)
│
├── ml/                              # Pipeline ML 3 hari (R2)
│   ├── config.py
│   ├── 01_ambil_debit_hujan.py      # Open-Meteo GloFAS + ERA5 + probe grid ±5 km
│   ├── 02_fitur_label.py            # 14 fitur kausal, ambang P90 train-only, split jeda 3 hari
│   ├── 03_latih_evaluasi.py         # Pipeline RF & LogReg vs Baseline Persistensi (all & onset)
│   ├── 04_tabel_ambang.py           # Generator Tabel B1 (CSV & Markdown)
│   └── models/                      # rf_sintang_3h.joblib, logreg_sintang_3h.joblib, evaluasi_sintang.json
│
├── ingest/                          # Job terjadwal Open API & prediksi ke PostGIS (R4)
│   ├── common.py                    # Cache TTL, retry backoff (429/5xx), log ke tabel ingest_runs
│   ├── glofas_ingest.py             # GloFAS + Open-Meteo Forecast rain -> glofas_forecasts
│   ├── bmkg_ingest.py               # BMKG adm4 (4 kelurahan Sintang) -> bmkg_forecasts
│   ├── osm_fasilitas.py             # Overpass API fasilitas Sintang (ODbL) -> fasilitas_osm
│   └── predict_job.py               # Fitur terbaru -> .joblib -> ml_predictions_3d
│
├── sql/                             # Skema & Kueri PostGIS SRID 4326 (R4)
│   ├── 01_schema.sql                # Tabel, indeks GiST, timestamptz UTC, view WIB, UNIQUE(msg_id)
│   ├── 02_load_batas_genangan.sql   # Seed spasial awal Kab. Sintang (node, sungai, desa/genangan contoh, fasilitas)
│   └── 03_queries.sql               # ST_Intersects, ST_DWithin (geography m), ST_Buffer + EXPLAIN ANALYZE
│
├── wokwi/                           # Simulator ESP32 + HC-SR04 (R3, R5 — SIMULASI)
│   ├── sketch.ino                   # Alarm lokal non-blocking, ring buffer prioritas, MQTT QoS 1 (256dpi/MQTT)
│   ├── diagram.json                 # ESP32, HC-SR04, 4 LED (Normal/Waspada/Siaga/Awas), buzzer
│   ├── libraries.txt                # MQTT (256dpi/arduino-mqtt)
│   ├── secrets.h.example            # Template WiFi & broker VPS (salin jadi secrets.h, di-gitignore)
│   └── wokwi.toml
│
├── edge/                            # Simulator Python cadangan & buffer persisten (R3, R5 — SIMULASI)
│   ├── config.py                    # Ambang lokal & parameter .env
│   ├── buffer.py                    # SQLite WAL persisten, prioritas 1>2>3, anti-buang alarm
│   ├── publisher.py                 # MQTT QoS 1 (paho-mqtt) + exponential backoff
│   └── node_muka_air.py             # CLI simulator (normal/rising/wave/manual, --dry-run)
│
├── fog/                             # Subscriber idempoten & sinkronisasi Fog -> Cloud (R3)
│   ├── db.py                        # Helper koneksi PostgreSQL (psycopg2 / psycopg)
│   ├── subscriber.py                # Subscribe kapuas/ews/# QoS 1 -> ON CONFLICT (msg_id) DO NOTHING
│   └── sync_to_cloud.py             # Sinkronisasi kapuas_fog -> kapuas_cloud
│
├── mosquitto/                       # Konfigurasi Mosquitto native (tanpa Docker)
│   ├── mosquitto_local.conf           # Konfigurasi aman khusus Windows lokal (127.0.0.1)
│   ├── setup_lokal_windows.md         # Panduan lengkap jalan 100% lokal di Windows
│   ├── mosquitto.conf                 # Konfigurasi VPS (allow_anonymous false + ACL)
│   ├── acl.conf                       # Pembatasan topik write/read per user
│   └── setup_vps.md                   # Panduan setup opsional jika memakai VPS
│
├── backup/                            # Backup 3-2-1 (R3)
│   ├── backup_local.ps1               # pg_dump PowerShell untuk Windows lokal
│   ├── backup.sh                      # pg_dump Bash untuk Linux/VPS
│   └── restore_test.md                # Prosedur & log uji restore (belum diisi)
│
├── test/                            # Pengujian otomatis & verifikasi R5
│   ├── test_buffer_priority.py      # Unit test SQLite priority queue & alarm lokal (3 test)
│   └── verifikasi_data.py           # Cek COUNT(*), COUNT(DISTINCT msg_id), baseline vs compare R5
│
└── data/
    ├── raw/                         # Cache API & data mentah (di-gitignore)
    ├── processed/                   # sintang_fitur_label.csv, prediksi_uji_sintang.csv, tabel_b1_sintang.*
    └── sample/                      # sintang_sample_90hari.csv
```

---

## 5. Status Pengujian yang Sudah Dijalankan vs Belum Dijalankan

### 5.1 Pengujian yang SUDAH Berjalan dan Terverifikasi (di Mesin Lokal, `2026-12-08`)
1. **Pipeline ML (`ml/01_ambil_debit_hujan.py` s.d. `ml/04_tabel_ambang.py`):** Selesai dengan exit code `0`; menghasilkan model `.joblib` dan Tabel B1 di atas dari 4.357 hari data nyata Sintang.
2. **Ingest Open API & Prediksi (`--dry-run` hari `2026-12-08`):**
   - `python ingest/glofas_ingest.py --dry-run` → `19` hari (`2026-11-24` s.d. `2026-12-12`), debit terakhir `3.792,15 m³/s`.
   - `python ingest/bmkg_ingest.py --dry-run` → `80` slot prakiraan cuaca dari 4 kelurahan Sintang (`Ladang`, `Kapuas Kanan Hulu`, `Tanjung Puri`, `Kapuas Kiri Hulu`).
   - `python ingest/osm_fasilitas.py --dry-run` → `21` fasilitas bernamakan di Sintang (ODbL).
   - `python ingest/predict_job.py --dry-run` → untuk `t = 2026-12-08` (debit `4.044,8 m³/s` vs P90 `4.414,7 m³/s`), prediksi `RF max3h = 10,02%`, `LogReg max3h = 24,40%`.
3. **Unit Test Edge Buffer & Dry-Run Simulator:**
   - `python -m unittest discover -s test -v` → **3/3 lulus** (verifikasi ambang lokal, persistensi SQLite lintas restart, urutan prioritas `Alarm > Terbaru > Riwayat`, serta eviksi buffer penuh tidak pernah membuang alarm).
   - `python edge/node_muka_air.py --dry-run --mode rising --count 4 --interval 0.1` → transisi `NORMAL -> WASPADA` + buffer `P1=1, P2=1, P3=2`.
4. **Validasi Sintaks & Struktur Frontend:**
   - `py_compile` (seluruh script Python), `node --check` (`frontend/js/*`), `diagram.json` JSON valid, dan `getDashboardSnapshot` untuk modul mock frontend lulus.

### 5.2 Yang BELUM Dijalankan (`[BELUM DIUJI / PLACEHOLDER — JANGAN DIKARANG]`)
1. **`[BELUM DIUJI]` Verifikasi visual browser Chrome otomatis:** DevTools Chrome remote debugging tidak aktif di mesin lokal saat pengujian UI; tampilan perlu dicek manual di browser & diuji dengan **Uji 5 Detik pada 2 orang di luar kelompok (R4)**.
2. **`[BELUM DIUJI]` Eksekusi Penuh Lokal (PostgreSQL/PostGIS + Mosquitto + `api/server.py` + `fog/`):** Dipilih berjalan **100% lokal di Windows** (tanpa Docker & tanpa VPS); pengirim MQTT QoS 1 menggunakan `edge/node_muka_air.py` (SQLite buffer), sedangkan `wokwi/` memperagakan logika sensor & alarm lokal secara visual. Masih menunggu pemasangan Mosquitto + PostgreSQL/PostGIS di Windows lokal.
3. **`[BELUM DIUJI]` Log Uji Gangguan 5 Langkah R5 (Tabel B5) & `test/verifikasi_data.py`:** Angka `COUNT(*)` sebelum/sesudah pemutusan Mosquitto lokal 5–10 menit belum ada karena belum diuji terhadap broker + DB hidup.
4. **`[BELUM DIUJI]` Bukti `EXPLAIN (ANALYZE, BUFFERS)` indeks GiST (`sql/03_queries.sql`) dan Uji Restore (`backup/restore_test.md`):** Belum dijalankan di PostgreSQL/PostGIS aktif.
5. **`[BELUM DIISI]` Hitungan R3 Tabel B2, B3, B4, SPOF/RPO/RTO & Tabel B6 (Kontribusi Anggota):**
   - Parameter teknis yang tersedia di kode untuk membantu hitungan B2:
     - Payload JSON Wokwi dialokasikan maksimal `360` byte (`char payload[360]` di `wokwi/sketch.ino`; ukuran aktual pesan JSON sekitar `~260–310` byte tanpa header TCP/MQTT).
     - Kapasitas buffer RAM Wokwi = `MAX_QUEUE_SIZE = 80` pesan; kapasitas buffer SQLite Python default = `EDGE_BUFFER_MAX_ROWS = 500` (dapat diperbesar sesuai disk/skenario 72 jam).
   - Untuk **B3 (Power Budget)**, **nilai arus aktif/tidur ESP32 + HC-SR04 harus merujuk datasheet resmi** (cantumkan sumber/link datasheet) atau nyatakan sebagai asumsi eksplisit.
   - Untuk **B4 (Availability)**, gunakan rumus serial/paralel dengan syarat independensi yang dinyatakan jelas.
6. **`[BELUM FINAL]` Data Batas Desa & Poligon Genangan Resmi:** `sql/02_load_batas_genangan.sql` saat ini menggunakan poligon contoh kota Sintang.

---

## 6. Cara Menjalankan (Tanpa Docker)

### A. Menjalankan Ulang Pipeline ML (R2) di Lokal
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux: source .venv/bin/activate
pip install -r requirements.txt

python ml/01_ambil_debit_hujan.py
python ml/02_fitur_label.py
python ml/03_latih_evaluasi.py
python ml/04_tabel_ambang.py
```

### B. Pratinjau UI Dashboard (Mode Mock) di Lokal
```bash
python -m http.server 8090 --directory frontend
# Buka http://localhost:8090
```

### C. Menjalankan Penuh 100% Lokal di Windows (Tanpa Docker & Tanpa VPS)
1. Ikuti panduan lengkap di `mosquitto/setup_lokal_windows.md`:
   - `pip install paho-mqtt psycopg2-binary`
   - Pasang Mosquitto (`winget install --id EclipseFoundation.Mosquitto`) dan PostgreSQL 16 + ekstensi PostGIS via Stack Builder.
2. Buat DB `kapuas_fog` & `kapuas_cloud`, lalu jalankan `sql/01_schema.sql` dan `sql/02_load_batas_genangan.sql` pada keduanya.
3. Salin `.env.example` menjadi `.env` (default `MQTT_BROKER_HOST=127.0.0.1`), lalu isi `ingest/` & prediksi awal:
   ```powershell
   python ingest/glofas_ingest.py --db both
   python ingest/bmkg_ingest.py --db both
   python ingest/osm_fasilitas.py --db both
   python ingest/predict_job.py --db both
   ```
4. Jalankan Mosquitto lokal (`mosquitto -v -c mosquitto/mosquitto_local.conf`), `fog/subscriber.py`, `edge/node_muka_air.py --mode rising`, dan `api/server.py --host 127.0.0.1 --port 8080 --db fog` lalu buka `http://127.0.0.1:8080`.
5. Lakukan uji gangguan R5 (hentikan Mosquitto lokal 5–10 menit → nyalakan ulang) dan verifikasi dengan `python test/verifikasi_data.py --save-baseline` / `--compare`.
6. Jalankan backup lokal via `backup/backup_local.ps1` (salin hasilnya ke media eksternal/offline) dan catat uji restore di `backup/restore_test.md`.

*(Catatan: apabila di kemudian hari dipindahkan ke VPS Linux agar Wokwi dapat mengirim MQTT langsung tanpa tunnel, panduan tersedia di `mosquitto/setup_vps.md`.)*

---

## 7. Daftar Pertanyaan / Tempat Kosong untuk Dilengkapi Kelompok (Saat Penyusunan Laporan)

- **Identitas Kelompok & Pembagian Peran (Tabel B6):** Isi nama anggota untuk peran Data & ML (R1–R2), Edge/Resiliensi (R3, R5), Database & Dashboard (R4), serta Laporan & Integrasi.
- **Pencatatan Alat Bantu AI (Aturan Keras #9):**
  - *Antigravity (Google Deepmind / Gemini)* digunakan untuk membantu perancangan antarmuka dashboard (`frontend/`), skrip pipeline ML (`ml/`), skrip ingest & API (`ingest/`, `api/`), firmware/simulator (`wokwi/`, `edge/`, `fog/`, `test/`), serta skema SQL & backup (`sql/`, `backup/`). Seluruh kode, angka evaluasi, dan klaim laporan **wajib diverifikasi oleh anggota kelompok** sebelum dikumpulkan.
  - Tambahkan *Claude AI* di tabel alat bantu AI apabila dipakai untuk menyusun redaksi laporan.

---

## 8. Atribusi & Lisensi Sumber Data

- **Debit Sungai:** Open-Meteo Flood API (Copernicus GloFAS).
- **Hujan Historis & Prakiraan Jangka Pendek:** ECMWF ERA5 & Weather Forecast via Open-Meteo.
- **Prakiraan Cuaca per Kelurahan:** Badan Meteorologi, Klimatologi, dan Geofisika (**BMKG**).
- **Data Fasilitas:** © Kontributor **OpenStreetMap** (ODbL).
- **Poligon Genangan (bila diintegrasikan):** Praktikum QGIS / PetaBencana.id (CC BY-NC, nonkomersial).
- **Sensor Tinggi Muka Air Node:** Data **SIMULASI** perangkat ESP32 + HC-SR04 (Wokwi / Python Edge).
