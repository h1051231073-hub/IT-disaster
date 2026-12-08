-- ============================================================================
-- 03_queries.sql — Tiga Kueri Spasial Wajib PostGIS (R4) + Uji Indeks GiST
-- 1. ST_Intersects : Desa terdampak dan prioritas
-- 2. ST_DWithin    : Fasilitas terdekat dari genangan (geography, meter)
-- 3. ST_Buffer     : Zona waspada sekitar sungai dan desa di dalamnya
-- ============================================================================

-- Kueri 1: ST_Intersects (Poligon Genangan x Batas Desa)
SELECT
    d.desa_id,
    d.nama_desa,
    d.kecamatan,
    ROUND((ST_Area(ST_Intersection(d.geom, g.geom)::geography) / 10000.0)::numeric, 2) AS luas_genangan_ha,
    d.estimasi_jiwa
FROM batas_desa d
JOIN poligon_genangan g
    ON ST_Intersects(d.geom, g.geom)
WHERE g.status_aktif = TRUE
ORDER BY luas_genangan_ha DESC;

-- Kueri 2: ST_DWithin (geography, meter) — Fasilitas terdekat dari area genangan
SELECT
    f.fasilitas_id,
    f.nama_fasilitas,
    f.jenis,
    f.kapasitas,
    ROUND(MIN(ST_Distance(f.geom::geography, g.geom::geography))::numeric, 0) AS jarak_meter
FROM fasilitas_osm f
JOIN poligon_genangan g
    ON ST_DWithin(f.geom::geography, g.geom::geography, 2500)
WHERE g.status_aktif = TRUE
GROUP BY f.fasilitas_id, f.nama_fasilitas, f.jenis, f.kapasitas
ORDER BY jarak_meter ASC;

-- Kueri 3: ST_Buffer — Zona waspada 1.000 m sekitar alur sungai & desa terdampak
WITH zona_waspada AS (
    SELECT
        segmen_id,
        nama_segmen,
        ST_Buffer(geom::geography, 1000)::geometry AS geom_buffer
    FROM segmen_sungai
)
SELECT
    z.nama_segmen,
    1000 AS radius_meter,
    d.nama_desa,
    d.kecamatan
FROM zona_waspada z
JOIN batas_desa d
    ON ST_Intersects(d.geom, z.geom_buffer)
ORDER BY z.nama_segmen, d.nama_desa;

-- ============================================================================
-- VERIFIKASI PENGGUNAAN INDEKS GiST (EXPLAIN ANALYZE)
-- Catatan: pada tabel kecil (< beberapa ratus baris), planner PostgreSQL kadang
-- memilih Seq Scan karena lebih cepat; gunakan `SET enable_seqscan = off;`
-- sementara hanya saat pembuktian rencana indeks GiST untuk lampiran laporan.
-- ============================================================================
EXPLAIN (ANALYZE, BUFFERS)
SELECT d.nama_desa, g.nama_area
FROM batas_desa d
JOIN poligon_genangan g ON ST_Intersects(d.geom, g.geom);

EXPLAIN (ANALYZE, BUFFERS)
SELECT f.nama_fasilitas
FROM fasilitas_osm f
JOIN poligon_genangan g ON ST_DWithin(f.geom::geography, g.geom::geography, 2500);

