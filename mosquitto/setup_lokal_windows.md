# Panduan Menjalankan 100% Lokal di Windows (Tanpa Docker & Tanpa VPS)

## 1. Pasang Dependensi yang Belum Ada di Windows
1. **Paket Python (MQTT & PostgreSQL):**
   ```powershell
   pip install paho-mqtt psycopg2-binary
   ```
2. **Eclipse Mosquitto (Broker MQTT Lokal):**
   ```powershell
   winget install --id EclipseFoundation.Mosquitto
   ```
   *(Jika service Windows Mosquitto otomatis berjalan di background, matikan dulu di Services atau via PowerShell Admin `Stop-Service mosquitto` agar Anda bisa menyalakan/mematikannya manual dari terminal saat Uji R5.)*
3. **PostgreSQL + PostGIS (Database Spasial Lokal):**
   ```powershell
   winget install --id PostgreSQL.PostgreSQL.16
   ```
   - Saat instalasi selesai, jalankan **Application Stack Builder** → pilih instance PostgreSQL Anda → kategori **Spatial Extensions** → centang **PostGIS**.
   - Pastikan `C:\Program Files\PostgreSQL\16\bin` masuk ke `PATH` (atau panggil lewat path penuh).

---

## 2. Siapkan Database `kapuas_fog` & `kapuas_cloud` Lokal (Tanpa Password di `127.0.0.1`)
Secara bawaan di Windows, PostgreSQL memakai `scram-sha-256` (wajib ketik password di setiap perintah). Agar **tidak perlu password sama sekali saat dijalankan di komputer lokal (`127.0.0.1`)**:

1. Buka **PowerShell sebagai Administrator**, ubah `scram-sha-256` menjadi `trust` di `pg_hba.conf`, lalu restart service PostgreSQL:
   ```powershell
   $hba = "C:\Program Files\PostgreSQL\16\data\pg_hba.conf"
   (Get-Content $hba) -replace 'scram-sha-256', 'trust' | Set-Content $hba
   Restart-Service postgresql-x64-16
   ```
   *(Aman untuk pengembangan lokal karena PostgreSQL hanya mendengar di `localhost` / `127.0.0.1`.)*

2. Setelah itu, di PowerShell biasa (di folder proyek), jalankan perintah berikut **tanpa perlu memasukkan password**:
   ```powershell
   cd d:\Documents\banjir-kapuas-ews
   $env:Path += ";C:\Program Files\PostgreSQL\16\bin"

   psql -U postgres -c "CREATE USER ews_user;"
   createdb -U postgres -O ews_user kapuas_fog
   createdb -U postgres -O ews_user kapuas_cloud

   psql -U postgres -d kapuas_fog -f sql\01_schema.sql
   psql -U postgres -d kapuas_fog -f sql\02_load_batas_genangan.sql
   psql -U postgres -d kapuas_cloud -f sql\01_schema.sql
   psql -U postgres -d kapuas_cloud -f sql\02_load_batas_genangan.sql
   ```

---

## 3. Siapkan `.env` dari `.env.example`
Salin `.env.example` menjadi `.env` (keduanya sudah disetel **tanpa password** untuk mode lokal `127.0.0.1`):
- `FOG_DB_PASSWORD=` dan `CLOUD_DB_PASSWORD=` (kosong)
- `MQTT_BROKER_HOST=127.0.0.1`
- `MQTT_BROKER_PORT=1883`
- `MQTT_USERNAME=` dan `MQTT_PASSWORD=` (kosong untuk `mosquitto_local.conf`)

---

## 4. Urutan Menjalankan Sistem Secara Lokal (4 Terminal PowerShell)
1. **Isi data Open API & Prediksi ML ke PostGIS (sekali di awal / berkala):**
   ```powershell
   python ingest\glofas_ingest.py --db both
   python ingest\bmkg_ingest.py --db both
   python ingest\osm_fasilitas.py --db both
   python ingest\predict_job.py --db both
   ```
2. **Terminal 1 — Broker Mosquitto Lokal:**
   ```powershell
   & "C:\Program Files\mosquitto\mosquitto.exe" -v -c mosquitto\mosquitto_local.conf
   ```
3. **Terminal 2 — Subscriber Fog & Sinkron Cloud:**
   ```powershell
   python fog\subscriber.py
   ```
   *(Jalankan juga `python fog\sync_to_cloud.py` di terminal terpisah atau jalankan `python fog\sync_to_cloud.py --once` setelah uji selesai.)*
4. **Terminal 3 — Simulator Edge Python (Pengirim MQTT QoS 1 & SQLite Buffer):**
   ```powershell
   python edge\node_muka_air.py --mode rising --interval 5
   ```
5. **Terminal 4 — Dashboard Command Center (PostGIS Live):**
   ```powershell
   python api\server.py --host 127.0.0.1 --port 8080 --db fog
   ```
   Buka browser ke `http://127.0.0.1:8080`.
   *(Untuk peraga sensor ultrasonik + LED/buzzer visual di Wokwi, buka folder `wokwi/` di simulator web Wokwi secara terpisah.)*

---

## 5. Cara Melakukan Uji Gangguan 5 Langkah (R5) Secara Lokal
1. **Normal:** biarkan Terminal 1–4 berjalan; catat baseline dengan `python test\verifikasi_data.py --save-baseline`.
2. **Putus link:** tekan `Ctrl+C` di **Terminal 1 (Mosquitto)** selama 5–10 menit.
3. **Selama putus:** perhatikan Terminal 3 (`node_muka_air.py`) tetap mengevaluasi alarm lokal (`WASPADA`/`SIAGA`/`AWAS`) dan mengisi antrean SQLite (`P1 Alarm`, `P2 Terbaru`, `P3 Riwayat`); di browser `http://127.0.0.1:8080`, dashboard tetap menampilkan peta dan data terakhir + banner peringatan.
4. **Pulihkan:** jalankan ulang **Terminal 1 (Mosquitto)**. Terminal 3 otomatis mengirim ulang antrean dengan prioritas **Alarm lebih dulu**.
5. **Verifikasi akhir:** jalankan `python fog\sync_to_cloud.py --once` lalu `python test\verifikasi_data.py --compare` untuk membuktikan `0` duplikat dan tidak ada data hilang.

---

## 6. Backup 3-2-1 & Uji Restore Lokal (R3)
```powershell
powershell -ExecutionPolicy Bypass -File backup\backup_local.ps1
```
Salin file `.dump` ke flashdisk / drive eksternal sebagai salinan offline ke-3, lalu uji restore ke database `kapuas_restore_test` seperti panduan di `backup\restore_test.md`.

