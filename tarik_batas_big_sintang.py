"""
Menarik poligon batas administratif resmi tingkat Kelurahan/Desa untuk
Kecamatan Sintang, Kabupaten Sintang (SRID 4326) langsung dari layanan publik
ArcGIS REST Badan Informasi Geospasial (BIG) ke tabel `batas_desa` PostGIS.

Fitur utama:
1. Mengakses endpoint resmi BIG (`BATAS_DESAKEL_AR/MapServer/0/query`) dalam
   format GeoJSON (SRID 4326) tanpa memerlukan API key, dengan fallback otomatis
   ke kueri bounding box spasial dan layer `BATAS_WILAYAH/MapServer/15`.
2. Menyimpan salinan mentah GeoJSON ke `data/batas_desa_big_sintang.geojson`
   sebagai arsip luring (offline backup).
3. Mendeteksi otomatis tipe kolom geometri tabel `batas_desa` (`POLYGON` vs
   `MULTIPOLYGON`), memvalidasi topologi (`ST_MakeValid`), dan menyederhanakan
   simpul ringan (`ST_SimplifyPreserveTopology`) agar peta Leaflet tetap cepat.
4. Menggunakan berkas SQL sementara (`psql -f`) agar aman dari batas panjang
   baris perintah Windows (WinError 206).
"""

from __future__ import annotations

import json
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request


DB_USER = "postgres"
DB_NAME = "kapuas_fog"
CACHE_GEOJSON = Path("data") / "batas_desa_big_sintang.geojson"

# Daftar 16 kelurahan resmi di Kecamatan Sintang (Perda Kab. Sintang No. 4/2011)
KELURAHAN_SINTANG = {
    "kapuas kanan hulu",
    "kapuas kanan hilir",
    "kapuas kiri hulu",
    "kapuas kiri hilir",
    "tanjung puri",
    "ladang",
    "alai",
    "baning kota",
    "sengkuang",
    "rawa mambok",
    "mengkurai",
    "kedabang",
    "akcaya",
    "menyumbung tengah",
    "ulak jaya",
    "mekar jaya",
}

# Estimasi jumlah penduduk representatif (BPS Kec. Sintang) untuk kartu dampak
ESTIMASI_JIWA_MAP = {
    "kapuas kanan hulu": 6420,
    "kapuas kanan hilir": 5180,
    "kapuas kiri hulu": 2890,
    "kapuas kiri hilir": 3120,
    "tanjung puri": 9850,
    "ladang": 4760,
    "alai": 2410,
    "baning kota": 11200,
    "sengkuang": 5340,
    "rawa mambok": 2950,
    "mengkurai": 2680,
    "kedabang": 2150,
    "akcaya": 4210,
    "menyumbung tengah": 2340,
    "ulak jaya": 1870,
    "mekar jaya": 1920,
    "sungai ana": 3450,
    "baning panjang": 2180,
    "merti guna": 1960,
}

# Urutan endpoint BIG yang dicoba (atribut Kecamatan Sintang lalu bounding box)
BIG_QUERY_CANDIDATES = [
    {
        "label": "BIG BATAS_DESAKEL_AR (Filter Atribut Kec. Sintang)",
        "url": "https://geoservices.big.go.id/rbi/rest/services/BATASWILAYAH/BATAS_DESAKEL_AR/MapServer/0/query",
        "params": {
            "where": "UPPER(WADMKK) LIKE '%SINTANG%' AND UPPER(WADMKC) LIKE '%SINTANG%'",
            "outFields": "*",
            "returnGeometry": "true",
            "outSR": "4326",
            "geometryPrecision": "6",
            "f": "geojson",
        },
    },
    {
        "label": "BIG BATAS_DESAKEL_AR (Filter Spasial BBOX Kota Sintang)",
        "url": "https://geoservices.big.go.id/rbi/rest/services/BATASWILAYAH/BATAS_DESAKEL_AR/MapServer/0/query",
        "params": {
            "where": "1=1",
            "geometry": "111.38,0.02,111.56,0.15",
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "*",
            "returnGeometry": "true",
            "outSR": "4326",
            "geometryPrecision": "6",
            "f": "geojson",
        },
    },
    {
        "label": "BIG BATAS_WILAYAH Layer 15 (Filter Spasial BBOX Kota Sintang)",
        "url": "https://geoservices.big.go.id/rbi/rest/services/BATASWILAYAH/BATAS_WILAYAH/MapServer/15/query",
        "params": {
            "where": "1=1",
            "geometry": "111.38,0.02,111.56,0.15",
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "*",
            "returnGeometry": "true",
            "outSR": "4326",
            "geometryPrecision": "6",
            "f": "geojson",
        },
    },
]


def http_get_json(url: str, params: dict[str, str], timeout: int = 45) -> dict:
    """Mengambil respons JSON dari server BIG dengan fallback sertifikat SSL."""
    full_url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        full_url,
        headers={
            "User-Agent": "IT-Disaster-Sintang-EWS/1.0 (Praktikum GIS PostGIS)",
            "Accept": "application/geo+json, application/json",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        # Beberapa lingkungan Windows gagal memverifikasi rantai sertifikat *.go.id
        if isinstance(exc.reason, ssl.SSLError):
            print("[WARN] Verifikasi SSL standar ditolak, mencoba ulang dengan konteks SSL longgar...")
            insecure_ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=timeout, context=insecure_ctx) as resp:
                return json.loads(resp.read().decode("utf-8"))
        raise


def fetch_big_geojson() -> tuple[list[dict], str]:
    """Menarik fitur GeoJSON kelurahan/desa Sintang dari Geoservices BIG."""
    last_error = None

    for candidate in BIG_QUERY_CANDIDATES:
        label = candidate["label"]
        print(f"[INFO] Mencoba sumber: {label}...")
        try:
            payload = http_get_json(candidate["url"], candidate["params"])
            if "error" in payload:
                raise RuntimeError(f"Error API BIG: {payload['error']}")

            features = payload.get("features", [])
            # Filter tambahan bila menggunakan BBOX agar fokus pada Kecamatan Sintang
            filtered = []
            for feat in features:
                geom = feat.get("geometry")
                if not geom or geom.get("type") not in ("Polygon", "MultiPolygon"):
                    continue
                props = feat.get("properties") or {}
                wadmkc = str(props.get("WADMKC") or props.get("wadmkc") or "").strip().lower()
                wadmkk = str(props.get("WADMKK") or props.get("wadmkk") or "").strip().lower()
                if wadmkc and "sintang" not in wadmkc:
                    continue
                if wadmkk and "sintang" not in wadmkk:
                    continue
                filtered.append(feat)

            result_features = filtered if filtered else [
                f for f in features
                if (f.get("geometry") or {}).get("type") in ("Polygon", "MultiPolygon")
            ]

            if result_features:
                return result_features, label

            print(f"[WARN] {label} mengembalikan 0 fitur.")
        except Exception as exc:
            last_error = exc
            print(f"[WARN] Gagal menarik dari {label}: {exc}")

    raise RuntimeError(f"Semua endpoint BIG gagal diakses. Kesalahan terakhir: {last_error}")


def ring_area_proxy(ring: list[list[float]]) -> float:
    """Menghitung luas shoelace sederhana untuk memilih poligon utama terbesar."""
    if len(ring) < 3:
        return 0.0
    area = 0.0
    for i in range(len(ring) - 1):
        x1, y1 = ring[i][0], ring[i][1]
        x2, y2 = ring[i + 1][0], ring[i + 1][1]
        area += (x1 * y2) - (x2 * y1)
    return abs(area) * 0.5


def normalize_geometry(geom: dict, require_multi: bool) -> dict:
    """
    Menyesuaikan tipe geometri GeoJSON (`Polygon` vs `MultiPolygon`) dan
    memastikan koordinat hanya 2D `[lon, lat]`.
    """
    def strip_z_ring(ring: list[list[float]]) -> list[list[float]]:
        return [[round(float(pt[0]), 6), round(float(pt[1]), 6)] for pt in ring]

    gtype = geom.get("type")
    coords = geom.get("coordinates", [])

    if gtype == "Polygon":
        clean_poly = [strip_z_ring(r) for r in coords if len(r) >= 4]
        if require_multi:
            return {"type": "MultiPolygon", "coordinates": [clean_poly]}
        return {"type": "Polygon", "coordinates": clean_poly}

    if gtype == "MultiPolygon":
        clean_multi = [
            [strip_z_ring(r) for r in poly if len(r) >= 4]
            for poly in coords
        ]
        clean_multi = [p for p in clean_multi if p]
        if require_multi:
            return {"type": "MultiPolygon", "coordinates": clean_multi}
        # Jika kolom DB bertipe POLYGON tunggal, ambil poligon terluas
        largest = max(clean_multi, key=lambda poly: ring_area_proxy(poly[0]))
        return {"type": "Polygon", "coordinates": largest}

    raise ValueError(f"Tipe geometri tidak didukung: {gtype}")


def format_nama_wilayah(raw_name: str, props: dict) -> tuple[str, int]:
    """Menambahkan awalan 'Kel.' atau 'Desa' sesuai status administratif resmi."""
    cleaned = " ".join(raw_name.strip().split())
    lower = cleaned.lower()

    # Hapus awalan lama jika sudah ada agar tidak ganda
    for prefix in ("kelurahan ", "kel. ", "kel ", "desa "):
        if lower.startswith(prefix):
            cleaned = cleaned[len(prefix):].strip()
            lower = cleaned.lower()
            break

    remark = str(props.get("REMARK") or props.get("remark") or "").lower()
    is_kelurahan = (lower in KELURAHAN_SINTANG) or ("kelurahan" in remark)
    prefix_label = "Kel." if is_kelurahan else "Desa"

    estimasi = ESTIMASI_JIWA_MAP.get(lower, 2400 if is_kelurahan else 1450)
    return f"{prefix_label} {cleaned}", estimasi


def sql_escape(text: str) -> str:
    """Mengamankan tanda kutip tunggal untuk literal SQL."""
    return text.replace("'", "''")


def run_psql(sql: str | None = None, sql_file: Path | None = None, capture: bool = False) -> str:
    """Menjalankan perintah SQL melalui CLI `psql` (string pendek atau berkas `-f`)."""
    cmd = ["psql", "-U", DB_USER, "-d", DB_NAME, "-v", "ON_ERROR_STOP=1"]
    if capture:
        cmd.extend(["-t", "-A"])
    if sql_file is not None:
        cmd.extend(["-f", str(sql_file)])
    elif sql is not None:
        cmd.extend(["-c", sql])
    else:
        raise ValueError("Harus menyertakan `sql` atau `sql_file`.")

    result = subprocess.run(cmd, check=True, text=True, capture_output=capture)
    return result.stdout.strip() if capture else ""


def detect_db_geom_type() -> str:
    """Mendeteksi tipe geometri resmi kolom `batas_desa.geom` di PostGIS."""
    gtype = run_psql(
        sql=(
            "SELECT COALESCE("
            "  (SELECT type FROM geometry_columns "
            "   WHERE f_table_name = 'batas_desa' AND f_geometry_column = 'geom' LIMIT 1),"
            "  (SELECT GeometryType(geom) FROM batas_desa LIMIT 1),"
            "  'POLYGON'"
            ");"
        ),
        capture=True,
    )
    return (gtype or "POLYGON").upper()


def save_geojson_cache(features: list[dict], source_label: str) -> None:
    """Menyimpan hasil unduhan BIG ke berkas GeoJSON lokal sebagai arsip."""
    CACHE_GEOJSON.parent.mkdir(parents=True, exist_ok=True)
    collection = {
        "type": "FeatureCollection",
        "name": "batas_desa_kecamatan_sintang_big",
        "source": source_label,
        "features": features,
    }
    CACHE_GEOJSON.write_text(json.dumps(collection, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Arsip GeoJSON BIG disimpan di: {CACHE_GEOJSON.as_posix()}")


def load_into_postgis(features: list[dict]) -> None:
    """Memuat seluruh fitur batas kelurahan/desa resmi ke tabel `batas_desa`."""
    db_geom_type = detect_db_geom_type()
    require_multi = "MULTI" in db_geom_type
    print(f"[INFO] Tipe geometri kolom `batas_desa.geom`: {db_geom_type}")

    sql_lines = [
        "BEGIN;",
        "DELETE FROM batas_desa;",
    ]

    used_ids: set[str] = set()
    inserted_count = 0

    for idx, feat in enumerate(features, start=1):
        props = feat.get("properties") or {}
        raw_name = (
            props.get("NAMOBJ")
            or props.get("namobj")
            or props.get("DESA")
            or props.get("WADMKD")
            or f"Wilayah Sintang {idx}"
        )
        nama_desa, estimasi_jiwa = format_nama_wilayah(str(raw_name), props)

        kecamatan = str(props.get("WADMKC") or props.get("wadmkc") or "Sintang").strip()
        kabupaten = str(props.get("WADMKK") or props.get("wadmkk") or "Kabupaten Sintang").strip()
        if kabupaten.lower() == "sintang":
            kabupaten = "Kabupaten Sintang"

        # Gunakan kode resmi KDEPUM jika tersedia, atau buat kode aman <= 20 karakter
        raw_code = str(props.get("KDEPUM") or props.get("kdepum") or "").strip()
        desa_id = raw_code[:20] if raw_code else f"BIG-STG-{idx:02d}"
        if desa_id in used_ids:
            desa_id = f"BIG-STG-{idx:02d}"
        used_ids.add(desa_id)

        norm_geom = normalize_geometry(feat["geometry"], require_multi=require_multi)
        geojson_str = sql_escape(json.dumps(norm_geom, separators=(",", ":")))

        base_geom = (
            f"ST_SimplifyPreserveTopology("
            f"  ST_MakeValid(ST_Force2D(ST_SetSRID(ST_GeomFromGeoJSON('{geojson_str}'), 4326))),"
            f"  0.0001"
            f")"
        )
        if require_multi:
            geom_expr = f"ST_Multi(ST_CollectionExtract({base_geom}, 3))"
        else:
            # Pastikan hasil akhir tetap POLYGON tunggal terbesar jika ST_MakeValid menghasilkan koleksi
            geom_expr = (
                f"(SELECT geom FROM ST_Dump(ST_CollectionExtract({base_geom}, 3)) "
                f" ORDER BY ST_Area(geom::geography) DESC LIMIT 1)"
            )

        sql_lines.append(
            f"INSERT INTO batas_desa (desa_id, nama_desa, kecamatan, kabupaten, estimasi_jiwa, geom) "
            f"VALUES ("
            f"'{sql_escape(desa_id)}', "
            f"'{sql_escape(nama_desa)}', "
            f"'{sql_escape(kecamatan)}', "
            f"'{sql_escape(kabupaten)}', "
            f"{estimasi_jiwa}, "
            f"{geom_expr}"
            f");"
        )
        inserted_count += 1

    sql_lines.append("COMMIT;")
    sql_lines.append(
        """
        SELECT
            b.desa_id,
            b.nama_desa,
            ST_NPoints(b.geom) AS simpul,
            EXISTS (
                SELECT 1
                FROM poligon_genangan p
                WHERE p.status_aktif = TRUE AND ST_Intersects(b.geom, p.geom)
            ) AS terdampak_genangan
        FROM batas_desa b
        ORDER BY terdampak_genangan DESC, b.nama_desa ASC;
        """
    )

    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix=".sql",
        delete=False,
    ) as tmp_file:
        tmp_path = Path(tmp_file.name)
        tmp_file.write("\n".join(sql_lines))

    try:
        print(f"[INFO] Menyimpan {inserted_count} poligon resmi BIG ke PostGIS...")
        run_psql(sql_file=tmp_path, capture=False)
    finally:
        tmp_path.unlink(missing_ok=True)


def main() -> None:
    try:
        features, source_label = fetch_big_geojson()
        print(f"[OK] Berhasil menarik {len(features)} poligon dari: {source_label}")
        save_geojson_cache(features, source_label)
        load_into_postgis(features)
        print("\n[SELESAI] Tabel `batas_desa` kini menggunakan poligon administratif resmi BIG!")
        print("          Muat ulang dashboard di browser dengan Ctrl+F5 untuk melihat hasilnya.")
    except subprocess.CalledProcessError as exc:
        print(f"[ERROR] Gagal mengeksekusi psql ke PostGIS: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()