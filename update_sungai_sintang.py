"""
Memperbarui geometri tabel `segmen_sungai` di PostGIS (database `kapuas_fog`)
agar mengikuti alur asli Sungai Kapuas dan Sungai Melawi di Kota Sintang.

Metode:
1. Mengambil garis tengah (`waterway=river`) langsung dari OpenStreetMap
   melalui Overpass API (mencoba beberapa mirror otomatis) dan menyusun
   jalur utama tanpa percabangan menggunakan algoritma 2-pass BFS.
2. Jika Overpass API tidak dapat dijangkau, otomatis menggunakan koordinat
   kalibrasi presisi pada kelokan Teluk Kelansam, Ulak Jaya, dan Melawi.
"""

from collections import defaultdict, deque
import json
import subprocess
import sys
import urllib.parse
import urllib.request


# Daftar server mirror Overpass API untuk ketahanan koneksi
OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# Query OSM untuk mengambil way dan relation sungai di area Kota Sintang
OVERPASS_QUERY = """
[out:json][timeout:20];
(
  way["waterway"="river"](0.040,111.390,0.142,111.540);
  relation["waterway"="river"](0.040,111.390,0.142,111.540);
);
out body geom;
"""

# Koordinat cadangan terkalibrasi (mengikuti lekukan peta dasar OSM Sintang)
KAPUAS_FALLBACK = [
    (111.4210, 0.0640), (111.4252, 0.0715), (111.4265, 0.0805),
    (111.4250, 0.0895), (111.4215, 0.0975), (111.4165, 0.1032),
    (111.4085, 0.1055), (111.4028, 0.1112), (111.4002, 0.1195),
    (111.4000, 0.1275), (111.4035, 0.1340), (111.4105, 0.1368),
    (111.4165, 0.1362), (111.4205, 0.1310), (111.4235, 0.1245),
    (111.4278, 0.1175), (111.4332, 0.1112), (111.4385, 0.1065),
    (111.4435, 0.1035), (111.4535, 0.0980), (111.4645, 0.0930),
    (111.4742, 0.0886), (111.4825, 0.0836), (111.4914, 0.0794),
    (111.5015, 0.0818), (111.5118, 0.0870), (111.5205, 0.0942),
    (111.5238, 0.1035), (111.5205, 0.1118), (111.5142, 0.1188),
    (111.5060, 0.1235), (111.4995, 0.1278),
]

MELAWI_FALLBACK = [
    (111.4914, 0.0794), (111.4888, 0.0756), (111.4858, 0.0706),
    (111.4832, 0.0655), (111.4822, 0.0618), (111.4824, 0.0578),
    (111.4852, 0.0548), (111.4895, 0.0540), (111.4945, 0.0548),
    (111.5000, 0.0568), (111.5065, 0.0586), (111.5135, 0.0596),
    (111.5182, 0.0586), (111.5222, 0.0564), (111.5268, 0.0512),
    (111.5325, 0.0432),
]


def fetch_osm_rivers():
    """Mengambil data JSON sungai dari Overpass API dengan dukungan mirror."""
    encoded = urllib.parse.urlencode({"data": OVERPASS_QUERY}).encode("utf-8")
    last_error = None

    for url in OVERPASS_MIRRORS:
        try:
            print(f"[INFO] Mengambil alur sungai dari OpenStreetMap ({url})...")
            req = urllib.request.Request(
                url,
                data=encoded,
                headers={"User-Agent": "IT-Disaster-Sintang-EWS/1.0"},
            )
            with urllib.request.urlopen(req, timeout=22) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_error = exc
            print(f"[WARN] Mirror gagal ({exc}), mencoba mirror berikutnya...")

    raise RuntimeError(f"Semua mirror Overpass gagal: {last_error}")


def extract_longest_path(way_segments, lat_min, lat_max, lon_min, lon_max):
    """
    Menyusun satu LINESTRING utama yang mulus dari sekumpulan segmen OSM.
    Menggunakan 2-pass BFS pada komponen graf terbesar agar cabang/pulau
    kecil tidak menimbulkan garis zig-zag.
    """
    adj = defaultdict(set)

    # Bangun graf simpul yang berada di dalam batas wilayah tampilan Sintang
    for seg in way_segments:
        clipped = [
            (round(pt["lon"], 6), round(pt["lat"], 6))
            for pt in seg
            if lat_min <= pt["lat"] <= lat_max and lon_min <= pt["lon"] <= lon_max
        ]
        for i in range(len(clipped) - 1):
            u, v = clipped[i], clipped[i + 1]
            if u != v:
                adj[u].add(v)
                adj[v].add(u)

    if len(adj) < 5:
        return None

    # Temukan komponen terhubung terbesar (alur sungai utama)
    visited = set()
    largest_component = []

    for node in adj:
        if node in visited:
            continue
        comp = []
        queue = deque([node])
        visited.add(node)
        while queue:
            curr = queue.popleft()
            comp.append(curr)
            for nxt in adj[curr]:
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)
        if len(comp) > len(largest_component):
            largest_component = comp

    def bfs_farthest(start_node):
        """Mencari simpul terjauh beserta peta induk untuk rekonstruksi jalur."""
        parent = {start_node: None}
        queue = deque([start_node])
        farthest = start_node
        while queue:
            curr = queue.popleft()
            farthest = curr
            for nxt in adj[curr]:
                if nxt not in parent:
                    parent[nxt] = curr
                    queue.append(nxt)
        return farthest, parent

    # 2-pass BFS untuk mendapatkan jalur terpanjang dari hulu ke hilir
    end_a, _ = bfs_farthest(largest_component[0])
    end_b, parents = bfs_farthest(end_a)

    path = []
    curr = end_b
    while curr is not None:
        path.append(curr)
        curr = parents[curr]
    path.reverse()

    return path if len(path) >= 8 else None


def build_river_geometries():
    """Menghasilkan daftar koordinat Kapuas & Melawi (OSM live atau fallback)."""
    try:
        osm_data = fetch_osm_rivers()
        kapuas_ways = []
        melawi_ways = []

        for el in osm_data.get("elements", []):
            el_type = el.get("type")
            name = el.get("tags", {}).get("name", "").lower()

            if el_type == "way" and "geometry" in el:
                if "kapuas" in name:
                    kapuas_ways.append(el["geometry"])
                elif "melawi" in name:
                    melawi_ways.append(el["geometry"])

            elif el_type == "relation":
                for member in el.get("members", []):
                    if member.get("type") == "way" and "geometry" in member:
                        if "kapuas" in name:
                            kapuas_ways.append(member["geometry"])
                        elif "melawi" in name:
                            melawi_ways.append(member["geometry"])

        kapuas_pts = extract_longest_path(
            kapuas_ways, lat_min=0.062, lat_max=0.140, lon_min=111.392, lon_max=111.535
        )
        melawi_pts = extract_longest_path(
            melawi_ways, lat_min=0.042, lat_max=0.085, lon_min=111.475, lon_max=111.538
        )

        if kapuas_pts and melawi_pts:
            return kapuas_pts, melawi_pts, "OpenStreetMap Live (Overpass API)"

        print("[WARN] Data OSM tidak lengkap untuk kedua sungai, memakai kalibrasi presisi.")
    except Exception as exc:
        print(f"[WARN] Gagal mengambil data OSM ({exc}), memakai kalibrasi presisi.")

    return KAPUAS_FALLBACK, MELAWI_FALLBACK, "Kalibrasi Presisi Sintang (OSM Basemap)"


def to_linestring_wkt(points):
    """Mengonversi daftar tuple (lon, lat) menjadi teks WKT LINESTRING."""
    coord_text = ", ".join(f"{lon} {lat}" for lon, lat in points)
    return f"LINESTRING({coord_text})"


def update_postgis(kapuas_pts, melawi_pts):
    """Menyimpan geometri terbaru ke tabel `segmen_sungai` di PostGIS."""
    wkt_kapuas = to_linestring_wkt(kapuas_pts)
    wkt_melawi = to_linestring_wkt(melawi_pts)

    sql = f"""
    BEGIN;
    DELETE FROM segmen_sungai;
    INSERT INTO segmen_sungai (segmen_id, nama_segmen, geom) VALUES
      ('SEG-KAPUAS-01', 'Sungai Kapuas (Sintang)', ST_GeomFromText('{wkt_kapuas}', 4326)),
      ('SEG-MELAWI-01', 'Sungai Melawi (Muara Sintang)', ST_GeomFromText('{wkt_melawi}', 4326));
    COMMIT;
    SELECT segmen_id, nama_segmen, ST_NPoints(geom) AS jumlah_titik FROM segmen_sungai;
    """

    subprocess.run(
        ["psql", "-U", "postgres", "-d", "kapuas_fog", "-c", sql],
        check=True,
    )


def main():
    try:
        kapuas_pts, melawi_pts, sumber = build_river_geometries()
        update_postgis(kapuas_pts, melawi_pts)
        print(f"\n[OK] Alur sungai berhasil diperbarui dari: {sumber}")
        print(f"     - Sungai Kapuas : {len(kapuas_pts)} titik")
        print(f"     - Sungai Melawi : {len(melawi_pts)} titik")
        print("     Silakan muat ulang dashboard dengan Ctrl+F5.")
    except subprocess.CalledProcessError as exc:
        print(f"[ERROR] Gagal menjalankan psql: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"[ERROR] Terjadi kesalahan: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()