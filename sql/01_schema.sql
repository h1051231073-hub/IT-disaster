-- ============================================================================
-- 01_schema.sql — Skema PostGIS EWS Banjir DAS Kapuas (Fokus Kab. Sintang)
-- Aturan keras (README):
--   - SRID 4326 untuk seluruh geometri
--   - Indeks GiST pada kolom geometri
--   - Waktu disimpan dalam UTC (`TIMESTAMPTZ`), ditampilkan WIB lewat view/UI
--   - Idempotensi subscriber MQTT via `msg_id UUID UNIQUE`
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS postgis;

-- 1. Metadata Node Sensor Ultrasonik (WAJIB berlabel SIMULASI)
CREATE TABLE IF NOT EXISTS sensor_nodes (
    node_id            TEXT PRIMARY KEY,
    nama_pos           TEXT NOT NULL,
    kabupaten          TEXT NOT NULL,
    is_simulated       BOOLEAN NOT NULL DEFAULT TRUE,
    ambang_waspada_cm  INTEGER NOT NULL DEFAULT 380,
    ambang_siaga_cm    INTEGER NOT NULL DEFAULT 420,
    ambang_awas_cm     INTEGER NOT NULL DEFAULT 480,
    geom               GEOMETRY(Point, 4326) NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sensor_nodes_geom
    ON sensor_nodes USING GIST (geom);

-- 2. Pembacaan Telemetri & Alarm Edge (Idempoten via msg_id UUID)
CREATE TABLE IF NOT EXISTS sensor_readings (
    id                 BIGSERIAL PRIMARY KEY,
    msg_id             UUID NOT NULL UNIQUE,
    node_id            TEXT NOT NULL REFERENCES sensor_nodes(node_id),
    recorded_at        TIMESTAMPTZ NOT NULL,
    received_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    distance_cm        NUMERIC(8, 2) NOT NULL,
    water_level_cm     NUMERIC(8, 2) NOT NULL,
    local_status       TEXT NOT NULL CHECK (local_status IN ('NORMAL', 'WASPADA', 'SIAGA', 'AWAS')),
    priority           SMALLINT NOT NULL CHECK (priority IN (1, 2, 3)), -- 1=Alarm, 2=Terbaru, 3=Riwayat
    is_alarm           BOOLEAN NOT NULL DEFAULT FALSE,
    is_simulated       BOOLEAN NOT NULL DEFAULT TRUE,
    source_device      TEXT NOT NULL DEFAULT 'python-sim',
    synced_to_cloud    BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS idx_sensor_readings_node_time
    ON sensor_readings (node_id, recorded_at DESC);

CREATE INDEX IF NOT EXISTS idx_sensor_readings_unsynced
    ON sensor_readings (synced_to_cloud, id)
    WHERE synced_to_cloud = FALSE;

-- 3. Debit Sungai GloFAS & Hujan Harian (Open API #1)
CREATE TABLE IF NOT EXISTS glofas_forecasts (
    id                   BIGSERIAL PRIMARY KEY,
    point_id             TEXT NOT NULL,
    forecast_date        DATE NOT NULL,
    issued_at            TIMESTAMPTZ NOT NULL,
    river_discharge_m3s  NUMERIC(10, 2) NOT NULL,
    rain_24h_mm          NUMERIC(8, 2),
    geom                 GEOMETRY(Point, 4326) NOT NULL,
    UNIQUE (point_id, forecast_date)
);

CREATE INDEX IF NOT EXISTS idx_glofas_forecasts_geom
    ON glofas_forecasts USING GIST (geom);

-- 3b. Prakiraan Cuaca per Desa/Kelurahan BMKG (Open API #2)
CREATE TABLE IF NOT EXISTS bmkg_forecasts (
    id              BIGSERIAL PRIMARY KEY,
    adm4            TEXT NOT NULL,
    desa_nama       TEXT NOT NULL,
    forecast_utc    TIMESTAMPTZ NOT NULL,
    issued_at       TIMESTAMPTZ NOT NULL,
    temp_c          NUMERIC(5, 2),
    humidity_pct    NUMERIC(5, 2),
    rain_mm         NUMERIC(6, 2),
    weather_desc    TEXT,
    geom            GEOMETRY(Point, 4326) NOT NULL,
    UNIQUE (adm4, forecast_utc)
);

CREATE INDEX IF NOT EXISTS idx_bmkg_forecasts_geom
    ON bmkg_forecasts USING GIST (geom);

-- 3c. Status Kesehatan & Kesegaran Job Ingest
CREATE TABLE IF NOT EXISTS ingest_runs (
    source_name       TEXT PRIMARY KEY,
    last_success_utc  TIMESTAMPTZ,
    last_attempt_utc  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status            TEXT NOT NULL CHECK (status IN ('ok', 'stale', 'failed')),
    rows_written      INTEGER NOT NULL DEFAULT 0,
    detail            TEXT
);

-- 4. Keluaran Prediksi ML 3 Hari
CREATE TABLE IF NOT EXISTS ml_predictions_3d (
    id                   BIGSERIAL PRIMARY KEY,
    kabupaten            TEXT NOT NULL,
    target_date          DATE NOT NULL,
    issued_at            TIMESTAMPTZ NOT NULL,
    model_name           TEXT NOT NULL,
    prob_h1              NUMERIC(6, 4) NOT NULL,
    prob_h2              NUMERIC(6, 4) NOT NULL,
    prob_h3              NUMERIC(6, 4) NOT NULL,
    prob_max_3d          NUMERIC(6, 4) NOT NULL,
    persistence_pred     BOOLEAN NOT NULL DEFAULT FALSE,
    threshold_p90_m3s    NUMERIC(10, 2) NOT NULL,
    UNIQUE (kabupaten, target_date, model_name)
);

-- 5. Layer Spasial untuk 3 Kueri Wajib R4 (ST_Intersects, ST_DWithin, ST_Buffer)
CREATE TABLE IF NOT EXISTS batas_desa (
    desa_id         TEXT PRIMARY KEY,
    nama_desa       TEXT NOT NULL,
    kecamatan       TEXT NOT NULL,
    kabupaten       TEXT NOT NULL,
    estimasi_jiwa   INTEGER NOT NULL DEFAULT 0,
    geom            GEOMETRY(MultiPolygon, 4326) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_batas_desa_geom
    ON batas_desa USING GIST (geom);

CREATE TABLE IF NOT EXISTS poligon_genangan (
    genangan_id     TEXT PRIMARY KEY,
    nama_area       TEXT NOT NULL,
    sumber          TEXT NOT NULL,
    recorded_at     TIMESTAMPTZ NOT NULL,
    status_aktif    BOOLEAN NOT NULL DEFAULT TRUE,
    geom            GEOMETRY(MultiPolygon, 4326) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_poligon_genangan_geom
    ON poligon_genangan USING GIST (geom);

CREATE TABLE IF NOT EXISTS fasilitas_osm (
    fasilitas_id    TEXT PRIMARY KEY,
    nama_fasilitas  TEXT NOT NULL,
    jenis           TEXT NOT NULL,
    kapasitas       TEXT,
    geom            GEOMETRY(Point, 4326) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_fasilitas_osm_geom
    ON fasilitas_osm USING GIST (geom);

CREATE TABLE IF NOT EXISTS segmen_sungai (
    segmen_id       TEXT PRIMARY KEY,
    nama_segmen     TEXT NOT NULL,
    geom            GEOMETRY(LineString, 4326) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_segmen_sungai_geom
    ON segmen_sungai USING GIST (geom);

-- 6. View Tampilan Waktu WIB (Data inti tetap tersimpan UTC di kolom timestamptz)
CREATE OR REPLACE VIEW v_sensor_readings_wib AS
SELECT
    id,
    msg_id,
    node_id,
    recorded_at AS recorded_at_utc,
    (recorded_at AT TIME ZONE 'Asia/Jakarta') AS recorded_at_wib,
    distance_cm,
    water_level_cm,
    local_status,
    priority,
    is_alarm,
    CASE WHEN is_simulated THEN 'SIMULASI' ELSE 'NYATA' END AS label_sumber,
    source_device,
    synced_to_cloud
FROM sensor_readings;

-- 7. Hak akses untuk role aplikasi `ews_user` (saat tabel dibuat oleh `postgres`)
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ews_user') THEN
        GRANT USAGE ON SCHEMA public TO ews_user;
        GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO ews_user;
        GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO ews_user;
    END IF;
END
$$;

