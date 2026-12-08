# Catatan Uji Restore Backup PostgreSQL / PostGIS (Komponen R3)

> Jalankan minimal **1 kali uji restore** di VPS setelah database berisi data, lalu catat hasilnya pada tabel di bawah ini untuk bukti laporan Bab 4.

## 1. Langkah Uji Restore
1. Buat backup terbaru:
   ```bash
   bash backup/backup.sh
   ```
2. Periksa integritas checksum:
   ```bash
   sha256sum -c /var/backups/kapuas_ews/kapuas_fog_<TIMESTAMP>.dump.sha256
   ```
3. Catat jumlah baris sumber sebelum restore:
   ```bash
   psql -U ews_user -d kapuas_fog -c "SELECT COUNT(*), COUNT(DISTINCT msg_id) FROM sensor_readings;"
   ```
4. Buat database uji kosong dan lakukan `pg_restore`:
   ```bash
   sudo -u postgres createdb -O ews_user kapuas_restore_test
   sudo -u postgres psql -d kapuas_restore_test -c "CREATE EXTENSION IF NOT EXISTS postgis;"
   pg_restore -U ews_user -d kapuas_restore_test --no-owner /var/backups/kapuas_ews/kapuas_fog_<TIMESTAMP>.dump
   ```
5. Verifikasi jumlah baris dan kueri spasial di `kapuas_restore_test`:
   ```bash
   psql -U ews_user -d kapuas_restore_test -c "SELECT COUNT(*), COUNT(DISTINCT msg_id) FROM sensor_readings;"
   psql -U ews_user -d kapuas_restore_test -f sql/03_queries.sql
   ```
6. Hapus database uji setelah selesai (opsional):
   ```bash
   sudo -u postgres dropdb kapuas_restore_test
   ```

## 1B. Langkah Uji Restore (Windows PowerShell Lokal)
1. Buat backup terbaru:
   ```powershell
   powershell -ExecutionPolicy Bypass -File backup\backup_local.ps1
   ```
2. Catat jumlah baris sumber:
   ```powershell
   $env:Path += ";C:\Program Files\PostgreSQL\16\bin"
   psql -U ews_user -d kapuas_fog -c "SELECT COUNT(*), COUNT(DISTINCT msg_id) FROM sensor_readings;"
   ```
3. Buat DB uji kosong lalu restore (ganti `<NAMA_FILE.dump>` dengan file terbaru di `backup\archives\`):
   ```powershell
   createdb -U postgres -O ews_user kapuas_restore_test
   psql -U postgres -d kapuas_restore_test -c "CREATE EXTENSION IF NOT EXISTS postgis;"
   pg_restore -U postgres -d kapuas_restore_test --no-owner backup\archives\<NAMA_FILE.dump>
   ```
4. Verifikasi jumlah baris dan kueri spasial di `kapuas_restore_test`:
   ```powershell
   psql -U postgres -d kapuas_restore_test -c "SELECT COUNT(*), COUNT(DISTINCT msg_id) FROM sensor_readings;"
   psql -U postgres -d kapuas_restore_test -f sql\03_queries.sql
   ```
5. Hapus database uji (opsional): `dropdb -U postgres kapuas_restore_test`

## 2. Log Hasil Uji Restore (Isi Setelah Dijalankan)
| Parameter | Nilai |
|---|---|
| Tanggal & Waktu Uji (WIB) | *(isi setelah uji)* |
| Penguji | *(isi nama anggota)* |
| File Backup yang Diuji | *(nama file .dump)* |
| Ukuran File Backup | *(MB/KB)* |
| Waktu Restore (`real` time) | *(detik)* |
| `COUNT(*)` Sumber vs Hasil Restore | *(mis. 120 vs 120)* |
| Status Kueri PostGIS (`03_queries.sql`) | *(Lulus / Catatan)* |

