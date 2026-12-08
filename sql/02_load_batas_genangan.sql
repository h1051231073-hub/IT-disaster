-- ============================================================================
-- 02_load_batas_genangan.sql — Data Spasial Fokus Kabupaten Sintang (SRID 4326)
-- Disesuaikan dengan titik pertemuan Sungai Kapuas & Sungai Melawi (Saka Tiga
-- ~0.085 LU, 111.475 BT) serta posisi kelurahan/fasilitas Sintang sebenarnya.
-- Menggunakan ON CONFLICT DO UPDATE agar aman dijalankan ulang saat pembaruan.
-- ============================================================================

INSERT INTO sensor_nodes (node_id, nama_pos, kabupaten, is_simulated, ambang_waspada_cm, ambang_siaga_cm, ambang_awas_cm, geom)
VALUES
    ('NODE-STG-01', 'Pos Saka Tiga / Muara Melawi (Sintang-01) [SIMULASI]', 'Kabupaten Sintang', TRUE, 380, 420, 480, ST_SetSRID(ST_MakePoint(111.4760, 0.0840), 4326)),
    ('NODE-STG-02', 'Pos Tanjung Puri / Kapuas (Sintang-02) [SIMULASI]', 'Kabupaten Sintang', TRUE, 380, 420, 480, ST_SetSRID(ST_MakePoint(111.4980, 0.0880), 4326))
ON CONFLICT (node_id) DO UPDATE SET
    nama_pos = EXCLUDED.nama_pos,
    geom = EXCLUDED.geom;

INSERT INTO segmen_sungai (segmen_id, nama_segmen, geom)
VALUES
    ('SEG-KPS-STG', 'Sungai Kapuas (Segmen Kota Sintang)', ST_SetSRID(ST_GeomFromText('LINESTRING(111.545 0.106, 111.515 0.094, 111.495 0.088, 111.475 0.085, 111.452 0.082, 111.425 0.078)'), 4326)),
    ('SEG-MLW-STG', 'Sungai Melawi (Muara Saka Tiga Sintang)', ST_SetSRID(ST_GeomFromText('LINESTRING(111.505 0.036, 111.492 0.055, 111.484 0.070, 111.475 0.085)'), 4326))
ON CONFLICT (segmen_id) DO UPDATE SET
    nama_segmen = EXCLUDED.nama_segmen,
    geom = EXCLUDED.geom;

INSERT INTO batas_desa (desa_id, nama_desa, kecamatan, kabupaten, estimasi_jiwa, geom)
VALUES
    ('DESA-STG-1', 'Kel. Kapuas Kanan Hulu', 'Sintang', 'Kabupaten Sintang', 1420,
     ST_Multi(ST_SetSRID(ST_GeomFromText('POLYGON((111.460 0.082, 111.482 0.082, 111.482 0.062, 111.460 0.062, 111.460 0.082))'), 4326))),
    ('DESA-STG-2', 'Kel. Ladang', 'Sintang', 'Kabupaten Sintang', 980,
     ST_Multi(ST_SetSRID(ST_GeomFromText('POLYGON((111.482 0.076, 111.500 0.076, 111.500 0.056, 111.482 0.056, 111.482 0.076))'), 4326))),
    ('DESA-STG-3', 'Kel. Tanjung Puri', 'Sintang', 'Kabupaten Sintang', 610,
     ST_Multi(ST_SetSRID(ST_GeomFromText('POLYGON((111.488 0.092, 111.522 0.096, 111.522 0.076, 111.488 0.076, 111.488 0.092))'), 4326))),
    ('DESA-STG-4', 'Kel. Kapuas Kanan Hilir', 'Sintang', 'Kabupaten Sintang', 540,
     ST_Multi(ST_SetSRID(ST_GeomFromText('POLYGON((111.442 0.083, 111.460 0.083, 111.460 0.067, 111.442 0.067, 111.442 0.083))'), 4326))),
    ('DESA-STG-5', 'Kel. Kapuas Kiri Hulu', 'Sintang', 'Kabupaten Sintang', 410,
     ST_Multi(ST_SetSRID(ST_GeomFromText('POLYGON((111.475 0.126, 111.515 0.126, 111.515 0.092, 111.475 0.092, 111.475 0.126))'), 4326)))
ON CONFLICT (desa_id) DO UPDATE SET
    nama_desa = EXCLUDED.nama_desa,
    estimasi_jiwa = EXCLUDED.estimasi_jiwa,
    geom = EXCLUDED.geom;

INSERT INTO poligon_genangan (genangan_id, nama_area, sumber, recorded_at, status_aktif, geom)
VALUES
    ('GEN-STG-01', 'Zona Genangan Pertemuan Kapuas-Melawi (Saka Tiga)', 'Praktikum QGIS / PetaBencana Template', '2026-12-08T02:00:00Z', TRUE,
     ST_Multi(ST_SetSRID(ST_GeomFromText('POLYGON((111.454 0.084, 111.484 0.088, 111.489 0.069, 111.464 0.065, 111.454 0.084))'), 4326))),
    ('GEN-STG-02', 'Genangan Bantaran Tanjung Puri - Kota Sintang', 'Praktikum QGIS / PetaBencana Template', '2026-12-08T02:00:00Z', TRUE,
     ST_Multi(ST_SetSRID(ST_GeomFromText('POLYGON((111.488 0.089, 111.514 0.093, 111.514 0.079, 111.488 0.077, 111.488 0.089))'), 4326)))
ON CONFLICT (genangan_id) DO UPDATE SET
    nama_area = EXCLUDED.nama_area,
    geom = EXCLUDED.geom;

INSERT INTO fasilitas_osm (fasilitas_id, nama_fasilitas, jenis, kapasitas, geom)
VALUES
    ('FAS-STG-1', 'RSUD Ade Moehamad Djoen Sintang', 'Rumah Sakit', 'IGD & Rujukan Banjir', ST_SetSRID(ST_MakePoint(111.49632, 0.07828), 4326)),
    ('FAS-STG-2', 'SMAN 1 Sintang (Titik Evakuasi)', 'Sekolah', '450 jiwa (Lantai 2)', ST_SetSRID(ST_MakePoint(111.49592, 0.07689), 4326)),
    ('FAS-STG-3', 'Kantor Kesbangpol / Posko Koordinasi Sintang', 'Posko Pemerintah/BPBD', 'Pusdalops & Logistik', ST_SetSRID(ST_MakePoint(111.50391, 0.07753), 4326)),
    ('FAS-STG-4', 'SMP Negeri 2 Sintang (Evakuasi Selatan)', 'Sekolah', '300 jiwa', ST_SetSRID(ST_MakePoint(111.47874, 0.06925), 4326)),
    ('FAS-STG-5', 'SD Negeri 06 Sintang', 'Sekolah', '220 jiwa', ST_SetSRID(ST_MakePoint(111.50544, 0.07744), 4326))
ON CONFLICT (fasilitas_id) DO UPDATE SET
    nama_fasilitas = EXCLUDED.nama_fasilitas,
    jenis = EXCLUDED.jenis,
    kapasitas = EXCLUDED.kapasitas,
    geom = EXCLUDED.geom;

ANALYZE sensor_nodes;
ANALYZE batas_desa;
ANALYZE poligon_genangan;
ANALYZE fasilitas_osm;
ANALYZE segmen_sungai;
