# Sistem Peringatan Dini Banjir DAS Kapuas (SIMULASI) — Proyek Akhir SK3104

> **Catatan untuk AI/rekan yang membaca file ini:** dokumen ini adalah konteks lengkap proyek. Baca seluruhnya sebelum menjawab. Bagian "Keputusan desain" dan "Pertanyaan terbuka" adalah tempat diskusi yang paling dibutuhkan. Jangan menyarankan hal yang melanggar "Aturan keras".

> **Prototipe pembelajaran. Bukan sistem resmi dan tidak boleh dipakai sebagai dasar keputusan nyata.** Semua data/angka dari perangkat simulasi wajib berlabel **SIMULASI**.

---

## 1. Ringkasan proyek

- **Mata kuliah/tugas:** SK3104, Proyek Akhir Kelompok (3–4 orang).
- **Jalur:** **A — Banjir Daerah Aliran Sungai Kapuas** (Kalimantan Barat).
- **Tenggat/showcase:** 11 Desember 2026 (perlu dikonfirmasi ke dosen: tenggat laporan atau hari showcase).
- **Satu kalimat:** sistem simulasi yang mengambil data nyata, belajar memprediksi satu jenis kejadian banjir, tetap bekerja saat jaringan putus, dan menampilkan keputusan jelas di satu layar Command Center untuk BPBD.
- **Skenario:** kami tim IT Pusdalops BPBD Kabupaten di sekitar Sungai Kapuas/Landak (pilih satu: Sintang / Kapuas Hulu / Landak — **TBD**). Kepala Pelaksana ingin tahu apakah debit/tinggi muka air akan melewati ambang siaga dalam **3 hari** ke depan.
- **Keputusan yang didukung:** perlu/tidak menaikkan status siaga; desa dan fasilitas mana yang disiapkan lebih dulu.

## 2. Aturan keras (dari brief)

1. Tidak perlu perangkat keras; semua perangkat disimulasikan, tapi **logika ambang, buffer, antrean keluar, prioritas alert harus benar-benar berjalan**.
2. Minimal **satu sumber data nyata** dan minimal **dua Open API nyata** (dengan atribusi, cache, penanganan rate limit). Data sintetis harus berlabel dan tidak boleh jadi satu-satunya dasar klaim performa.
3. **MQTT** dipakai sebagai jalur kirim (QoS 1, backoff, hapus buffer hanya setelah ACK, penerima idempoten). Putus link harus sungguhan (hentikan broker/putuskan klien).
4. **Alarm lokal tidak boleh bergantung pada cloud.**
5. Peta/dashboard **membaca dari basis data sendiri (PostGIS)**, bukan memanggil API langsung dari browser.
6. PostGIS: SRID 4326, indeks GiST, waktu disimpan UTC (`timestamptz`), ditampilkan WIB.
7. Kunci/kredensial di variabel lingkungan; **jangan masuk repo, laporan, atau layar yang dibagikan**.
8. PetaBencana berlisensi CC BY-NC (nonkomersial). BMKG wajib dicantumkan. **Dilarang scraping SiPongi+ dan InaRISK.**
9. Semua alat bantu AI dicantumkan di laporan; setiap anggota harus bisa menjelaskan kode dan angkanya.
10. Hasil jelek boleh dilaporkan; **dilarang mengarang atau menyembunyikan**. Mengarang data lalu menyajikannya sebagai nyata = pelanggaran integritas akademik.

## 3. Lima komponen wajib dan status

| Kode | Komponen | Bukti | Status |
|---|---|---|---|
| R1 | Masalah dan keputusan (pengguna, horizon, ukuran sukses, format alert 5 hal) | Bab 1 laporan | ☐ |
| R2 | Data dan model dengan evaluasi jujur | Skrip rerun (seed tetap), tabel B1, Bab 2–3 | ☐ |
| R3 | Arsitektur tahan putus | Diagram 1 halaman, Bab 4, tabel B2–B4, backup 3-2-1 + uji restore | ☐ |
| R4 | Dashboard Command Center + 3 kueri PostGIS | Dashboard berjalan, Bab 5, uji 5 detik (2 orang luar) | ☐ |
| R5 | Uji gangguan 5 langkah | Log B5 + demo langsung + rekaman cadangan | ☐ |

## 4. Keputusan desain (hasil diskusi sejauh ini)

### 4.1 Dua jalur terpisah: alarm lokal vs prediksi 3 hari

| Jalur | Sumber | Pemroses | Keluaran |
|---|---|---|---|
| Alarm lokal (cepat) | Sensor ultrasonik HC-SR04 di ESP32 (**SIMULASI**, Wokwi) | Ambang di ESP32 | Waspada / Siaga / Awas (LED/buzzer) |
| Prediksi 3 hari | Debit GloFAS + hujan (API nyata) | Random Forest di server | Probabilitas debit melewati ambang dalam 3 hari |

Alasan: model memprediksi dari fitur lag/rolling debit dan hujan harian. Data ultrasonik adalah muka air per menit hasil simulasi, jadi **tidak dipakai sebagai masukan model** dan tidak boleh menjadi dasar klaim performa. Dashboard menampilkan keduanya berdampingan.

### 4.2 Simulator perangkat
- **Utama:** Wokwi (ESP32 + HC-SR04). Jarak sensor ke permukaan air dikonversi menjadi tinggi muka air.
- **Cadangan:** skrip Python (SQLite buffer + MQTT + ambang lokal). Wokwi hanya untuk memperagakan logika ambang.
- **Kendala Wokwi yang harus dicek:**
  - ESP32 Wokwi lewat WiFi virtual ke internet, tidak bisa menjangkau `localhost`. Broker harus di VPS/hosting sendiri, atau pakai Wokwi IoT Gateway (cek ketersediaan paket).
  - Broker publik (mis. HiveMQ) tidak bisa dimatikan sehingga kurang cocok untuk R5.
  - Cek apakah LittleFS/SPIFFS bertahan antar-restart simulasi (untuk bonus buffer persisten). Jika tidak, buffer di RAM tetap cukup untuk langkah wajib R5.

### 4.3 Arsitektur (edge / fog / cloud)

```
[EDGE — SIMULASI] ESP32 + HC-SR04 (Wokwi) atau skrip Python
   ukur → tulis buffer lokal (msg_id UUID + timestamp)
        → evaluasi ambang lokal → alarm LED/buzzer (tanpa cloud)
        → antrean keluar berprioritas: alarm > data terbaru > riwayat
        → publish MQTT QoS 1, retry backoff, hapus buffer hanya setelah ACK
              │
[FOG] Broker MQTT (Mosquitto)  +  Subscriber → PostGIS lokal
        INSERT ... ON CONFLICT (msg_id) DO NOTHING   (idempoten)
              │ sinkron
[CLOUD] PostGIS kedua (+ server model, boleh hosting)
        ▲
        └─ Job terjadwal: GloFAS + BMKG + ERA5 → fitur → Random Forest → probabilitas → DB
              │
[PRESENTASI] Dashboard (Grafana Geomap / Node-RED Dashboard 2.0 / Leaflet) membaca PostGIS
```

Aturan buffer penuh: buang telemetri lama dulu, **jangan pernah buang alarm yang belum terkirim**.

### 4.4 Model (R2)
- **Target:** "debit melewati ambang dalam 3 hari". Ambang mis. persentil ke-90 debit historis (kelompok yang menentukan dan membenarkan; **TBD**).
- **Fitur:** lag debit (1, 2, 3, 7 hari), rolling mean/max debit, selisih debit harian, jumlah hujan 1/3/7 hari. Fitur hari *t* hanya memakai informasi sampai hari *t*.
- **Split:** kronologis, **jeda 3 hari**; scaler/imputer hanya di-fit pada data latih (`Pipeline`).
- **Model:** Random Forest (atau Gradient Boosting) + Logistic Regression sebagai pembanding.
- **Baseline:** persistensi ("debit hari ini di atas ambang → 3 hari lagi juga"). Baseline ini kuat karena debit bergerak lambat; pertimbangkan evaluasi tambahan khusus kejadian ambang yang *baru* terlewati.
- **Evaluasi:** confusion matrix, precision, recall, F1 pada minimal 3 ambang probabilitas (0,5; 0,3; 0,1); tabel B1 dengan biaya total = FP × cFP + FN × cFN. Alasan biaya: kejadian terlewat (evakuasi terlambat) jauh lebih mahal daripada alarm palsu. Jelaskan jebakan akurasi (kelas jarang).
- **Catatan jujur:** data tinggi muka air lokal terbatas, debit GloFAS (±5 km) dipakai sebagai pengganti; titik sungai GloFAS bisa meleset dari lokasi nyata.

### 4.5 Data

| Data | Sumber | Catatan |
|---|---|---|
| Debit sungai | Open-Meteo Flood (GloFAS) | Open API #1 |
| Prakiraan cuaca per desa | BMKG | Open API #2, atribusi wajib |
| Hujan historis | ERA5 (Open-Meteo Historical) atau BMKG | Periksa ketersediaan |
| Batas desa | Sumber resmi yang dapat diunduh | TBD |
| Poligon genangan | Praktikum QGIS Minggu 9 atau PetaBencana (CC BY-NC) | |
| Fasilitas | OpenStreetMap | Sekolah, puskesmas, posko |
| Muka air node | Simulasi | **Berlabel SIMULASI** |

### 4.6 Tiga kueri PostGIS wajib (R4)

| Kueri | Keputusan yang dijawab |
|---|---|
| `ST_Intersects` (poligon genangan × batas desa) | Desa mana terdampak dan diprioritaskan |
| `ST_DWithin` (`geography`, meter) | Fasilitas terdekat dari area genangan (lokasi evakuasi/logistik) |
| `ST_Buffer` | Zona waspada sekitar titik sungai/area genangan dan desa di dalamnya |

Tiap kueri harus bisa ditunjukkan memakai indeks GiST (`EXPLAIN`).

### 4.7 Dashboard (R4)
- Tata letak: status + kesegaran data di atas; 4–6 KPI; peta ≥ separuh layar; alert berurutan prioritas; detail di bawah. Luaran model (probabilitas 3 hari) tampil di peta/KPI.
- Aksesibilitas: kontras teks ≥ 4,5:1; informasi tidak hanya lewat warna (tambah ikon/label); alert 3 tingkat dan teragregasi.
- Sumber gagal → tampilkan "data terakhir" + peringatan, **bukan peta kosong**.
- Tampilkan label SIMULASI dan catatan "bukan sistem resmi".
- Uji 5 detik pada 2 orang di luar kelompok, dicatat.

### 4.8 Uji gangguan (R5, dicatat di B5)
1. Kondisi normal: data mengalir dari node simulasi ke dashboard.
2. Putus link (hentikan broker) 5–10 menit.
3. Selama putus: alarm lokal tetap bekerja, buffer terisi, dashboard menampilkan "data terakhir" + peringatan.
4. Pulihkan: antrean terkirim ulang, alarm lebih dulu lalu riwayat.
5. Verifikasi: bandingkan `COUNT(*)` sebelum dan sesudah; tidak ada data hilang dan tidak ada duplikat.
- Opsional (nilai lebih): matikan lalu nyalakan proses node (buffer harus tetap di penyimpanan), atau blokir salah satu API.

### 4.9 Resiliensi dan hitungan (R3)
- B2 buffer 72 jam: `sensor × ukuran pesan (B) × pesan/menit × 60 × jam`.
- B3 power budget: `I_rata = I_aktif×D + I_tidur×(1−D)`; `umur = (kapasitas × derating) / I_rata`; nilai arus dari datasheet (cantumkan sumber) atau asumsi eksplisit.
- B4 availability: serial `A1×A2×…`, paralel `1−(1−A1)(1−A2)…` dengan syarat independensi.
- Backup 3-2-1 (`pg_dump`, 3 salinan, 2 media, 1 offline) + **satu kali uji restore yang dicatat**.
- Minimal 3 SPOF + mitigasi (mis. broker, daya, DB, link).
- RPO/RTO awal untuk fungsi alarm dan fungsi arsip.
- Checklist 8 pertanyaan review arsitektur (Lampiran D brief).

## 5. Struktur direktori (VS Code)

```
banjir-kapuas-ews/
├── README.md                   # file ini
├── .env.example                # contoh variabel lingkungan, tanpa kunci asli
├── .gitignore                  # wajib: .env, data/raw/, *.db, __pycache__/, .venv/
├── requirements.txt
├── docker-compose.yml          # Mosquitto + PostGIS lokal (fog) + PostGIS kedua (cloud)
│
├── data/
│   ├── raw/                    # debit, hujan, batas desa, genangan, OSM (jangan di-commit)
│   ├── processed/              # dataset fitur siap latih
│   └── sample/                 # data contoh kecil untuk dikumpulkan
│
├── ml/                         # R2
│   ├── 01_ambil_debit_hujan.py # Open-Meteo Flood + ERA5
│   ├── 02_fitur_label.py       # lag, rolling, label debit > ambang dalam 3 hari
│   ├── 03_latih_evaluasi.py    # split kronologis jeda 3 hari, Pipeline, baseline
│   ├── 04_tabel_ambang.py      # tabel B1
│   └── models/                 # .joblib
│
├── edge/                       # R3 + R5 (SIMULASI)
│   ├── node_muka_air.py        # simulator muka air, ID unik, label SIMULASI
│   ├── buffer.py               # SQLite persisten + antrean prioritas
│   ├── publisher.py            # MQTT QoS 1, backoff, hapus setelah ACK
│   └── config.py               # ambang Waspada/Siaga/Awas
├── wokwi/                      # proyek Wokwi (sketch ESP32 + diagram.json)
│   ├── sketch.ino
│   └── diagram.json
│
├── fog/
│   ├── subscriber.py           # MQTT → PostGIS, ON CONFLICT DO NOTHING
│   └── sync_to_cloud.py        # sinkron DB lokal → DB kedua
│
├── ingest/                     # R4: Open API terjadwal → DB (cache + rate limit)
│   ├── glofas_ingest.py
│   ├── bmkg_ingest.py
│   ├── osm_fasilitas.py
│   └── predict_job.py          # fitur terbaru → model → probabilitas ke DB
│
├── sql/                        # R4
│   ├── 01_schema.sql           # SRID 4326, timestamptz, indeks GiST
│   ├── 02_load_batas_genangan.sql
│   └── 03_queries.sql          # ST_Intersects, ST_DWithin, ST_Buffer + EXPLAIN
│
├── dashboard/
│   ├── grafana/                # provisioning + export JSON
│   └── geojson/
│
├── mosquitto/
│   └── mosquitto.conf
├── backup/
│   ├── backup.sh               # pg_dump
│   └── restore_test.md         # catatan uji restore
├── tests/
│   └── verifikasi_data.py      # COUNT(*) sebelum/sesudah, cek duplikat
├── notebooks/                  # eksplorasi (opsional)
└── docs/
    ├── laporan/                # draf Bab 1–8
    ├── diagram/                # .drawio + ekspor PNG/PDF
    ├── tabel/                  # B1–B6
    ├── log_uji_gangguan/       # B5 + bukti
    ├── uji_5_detik/
    └── screenshot/
```

## 6. Pembagian peran (isi nama)

| Peran | Folder utama | Anggota |
|---|---|---|
| Data & ML (R1–R2) | `ml/`, `notebooks/` | TBD |
| Edge/Resiliensi (R3, R5) | `edge/`, `wokwi/`, `fog/`, `tests/` | TBD |
| Database & Dashboard (R4) | `sql/`, `ingest/`, `dashboard/` | TBD |
| Laporan & integrasi | `docs/`, `backup/`, `docker-compose.yml` | TBD |

## 7. Rencana kerja

- **Hari 1:** putuskan kabupaten dan titik sungai; unduh debit/hujan/batas desa/genangan; `docker compose up` (Mosquitto + PostGIS); definisi ambang dan fitur; simulator + buffer awal.
- **Hari 2:** model + tabel B1; antrean prioritas dan subscriber idempoten; tiga kueri; dashboard dasar; uji gangguan pertama.
- **Hari 3:** hitungan B2–B4; backup + uji restore; uji 5 detik; diagram; latihan demo; rekaman cadangan 3–5 menit.
- **Hari tenggat:** finalisasi laporan (maks. 15 hal. di luar lampiran), README, ZIP kode tanpa API key, catatan kontribusi (B6).

## 8. Pertanyaan terbuka (untuk didiskusikan)

1. Kabupaten dan titik sungai mana yang dipilih, dan bagaimana memeriksa kecocokan sel grid GloFAS dengan lokasi sungai nyata?
2. Ambang target: persentil ke-90 debit atau ambang lain? Bagaimana membenarkannya?
3. Bagaimana menyusun evaluasi agar model terbukti lebih baik dari baseline persistensi (mis. fokus pada kejadian baru melewati ambang)?
4. Wokwi vs skrip Python sebagai simulator utama; bagaimana ESP32 Wokwi menjangkau broker (VPS sendiri atau IoT Gateway)?
5. Pilihan dashboard: Grafana Geomap, Node-RED Dashboard 2.0, atau Leaflet — mana yang paling cepat untuk 3 hari tersisa?
6. Bagaimana skema tabel PostGIS (sensor, pembacaan, prediksi, desa, genangan, fasilitas) dan sinkronisasi fog → cloud yang sederhana tapi dapat didemokan?
7. Nilai arus ESP32 dan sumber datasheet untuk tabel B3.

## 9. Penggunaan alat bantu AI (wajib dicantumkan di laporan)

Catat di sini setiap penggunaan AI (alat, tujuan, bagian yang dibantu, siapa yang memverifikasi):

| Alat AI | Tujuan | Bagian | Diverifikasi oleh |
|---|---|---|---|
| | | | |

## 10. Cara menjalankan (isi setelah kode siap)

```bash
cp .env.example .env        # isi kunci di .env, jangan di-commit
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
docker compose up -d
# TODO: urutan menjalankan ingest, model, simulator, subscriber, dashboard
```

## 11. Atribusi dan lisensi

- Debit: Open-Meteo Flood API (GloFAS). Hujan: ERA5 via Open-Meteo. Cuaca: BMKG. Fasilitas: © kontributor OpenStreetMap (ODbL). Genangan: PetaBencana.id (CC BY-NC, nonkomersial) bila dipakai.
