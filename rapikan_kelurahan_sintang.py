"""
Memperbarui nama dan poligon skematis dua kelurahan aman (biru) pada tabel
`batas_desa` di PostGIS (database `kapuas_fog`) agar selaras dengan label
wilayah pada peta dasar OpenStreetMap Kota Sintang:

- DESA-STG-4 -> Kel. Kedabang   (barat Mengkurai, di luar poligon genangan)
- DESA-STG-5 -> Kel. Sungai Ana (tenggara Taman Wisata Alam Baning, utara
                                 Sungai Melawi, di luar poligon genangan)

Skrip otomatis mendeteksi tipe kolom geometri (`POLYGON` vs `MULTIPOLYGON`)
dan memverifikasi hasil kueri `ST_Intersects` terhadap `poligon_genangan`.
"""

import subprocess
import sys


DB_USER = "postgres"
DB_NAME = "kapuas_fog"

# Poligon skematis (lon_min, lat_min, lon_max, lat_max) yang sejajar label OSM
UPDATES = [
    {
        "desa_id": "DESA-STG-4",
        "nama_desa": "Kel. Kedabang",
        "bbox": (111.438, 0.080, 111.454, 0.091),
    },
    {
        "desa_id": "DESA-STG-5",
        "nama_desa": "Kel. Sungai Ana",
        "bbox": (111.503, 0.060, 111.521, 0.0785),
    },
]


def run_psql(sql: str, capture: bool = False) -> str:
    """Menjalankan perintah SQL ke database PostGIS melalui CLI `psql`."""
    cmd = ["psql", "-U", DB_USER, "-d", DB_NAME, "-v", "ON_ERROR_STOP=1"]
    if capture:
        cmd.extend(["-t", "-A"])
    cmd.extend(["-c", sql])

    result = subprocess.run(
        cmd,
        check=True,
        text=True,
        capture_output=capture,
    )
    return result.stdout.strip() if capture else ""


def detect_geometry_type() -> str:
    """Mendeteksi apakah kolom `batas_desa.geom` bertipe POLYGON atau MULTIPOLYGON."""
    geom_type = run_psql(
        "SELECT GeometryType(geom) FROM batas_desa LIMIT 1;",
        capture=True,
    )
    return geom_type.upper() if geom_type else "POLYGON"


def bbox_to_wkt(bbox: tuple[float, float, float, float]) -> str:
    """Mengonversi kotak batas (lon_min, lat_min, lon_max, lat_max) ke WKT POLYGON."""
    lon_min, lat_min, lon_max, lat_max = bbox
    return (
        f"POLYGON(({lon_min} {lat_min}, {lon_max} {lat_min}, "
        f"{lon_max} {lat_max}, {lon_min} {lat_max}, {lon_min} {lat_min}))"
    )


def update_kelurahan() -> None:
    """Memperbarui DESA-STG-4 dan DESA-STG-5 lalu memverifikasi hasil ST_Intersects."""
    geom_type = detect_geometry_type()
    use_multi = "MULTI" in geom_type
    print(f"[INFO] Tipe geometri terdeteksi di `batas_desa`: {geom_type}")

    statements = ["BEGIN;"]
    for item in UPDATES:
        wkt = bbox_to_wkt(item["bbox"])
        geom_expr = (
            f"ST_Multi(ST_GeomFromText('{wkt}', 4326))"
            if use_multi
            else f"ST_GeomFromText('{wkt}', 4326)"
        )
        statements.append(
            f"UPDATE batas_desa "
            f"SET nama_desa = '{item['nama_desa']}', geom = {geom_expr} "
            f"WHERE desa_id = '{item['desa_id']}';"
        )
    statements.append("COMMIT;")

    # Verifikasi otomatis daftar kelurahan, titik tengah, dan status ST_Intersects
    statements.append(
        """
        SELECT
            b.desa_id,
            b.nama_desa,
            ROUND(ST_X(ST_Centroid(b.geom))::numeric, 4) AS lon_tengah,
            ROUND(ST_Y(ST_Centroid(b.geom))::numeric, 4) AS lat_tengah,
            EXISTS (
                SELECT 1
                FROM poligon_genangan p
                WHERE ST_Intersects(b.geom, p.geom)
            ) AS terdampak_genangan
        FROM batas_desa b
        ORDER BY b.desa_id;
        """
    )

    run_psql("\n".join(statements), capture=False)


def main() -> None:
    try:
        update_kelurahan()
        print("\n[OK] Nama dan posisi Kel. Kedabang & Kel. Sungai Ana berhasil diperbarui.")
        print("     Silakan muat ulang dashboard di browser dengan Ctrl+F5.")
    except subprocess.CalledProcessError as exc:
        print(f"[ERROR] Gagal menjalankan psql: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"[ERROR] Terjadi kesalahan: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()