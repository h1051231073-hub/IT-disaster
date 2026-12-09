/**
 * map.js
 * ============================================================================
 * Peta Spasial Command Center EWS DAS Kapuas (PostGIS SRID 4326)
 * - Menggunakan Leaflet.js (OpenStreetMap) saat tersedia.
 * - Otomatis menyediakan mode Fallback SVG Taktis jika library/tile offline,
 *   sehingga peta TIDAK PERNAH kosong (sesuai aturan R4).
 * ============================================================================
 */

export class KapuasMapController {
  constructor(containerId, onSelectFeature) {
    this.container = document.getElementById(containerId);
    this.onSelectFeature = onSelectFeature || (() => {});
    this.map = null;
    this.isLeaflet = typeof window.L !== 'undefined';
    this.layers = {};
    this.visibleLayers = {
      nodes: true,
      glofas: true,
      buffer: true,
      inundation: true,
      villages: true,
      facilities: true
    };
    this.featureRefs = {
      villages: new Map(),
      facilities: new Map()
    };
    this.currentSnapshot = null;

    if (this.isLeaflet) {
      this._initLeaflet();
    }
  }

  _initLeaflet() {
    const L = window.L;
    this.map = L.map(this.container, {
      zoomControl: true,
      attributionControl: true
    }).setView([0.081, 111.486], 13);

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 18,
      attribution: '© OpenStreetMap contributors'
    }).addTo(this.map);

    // Urutan z-order layer spasial
    this.layers.buffer = L.layerGroup().addTo(this.map);
    this.layers.villages = L.layerGroup().addTo(this.map);
    this.layers.inundation = L.layerGroup().addTo(this.map);
    this.layers.rivers = L.layerGroup().addTo(this.map);
    this.layers.glofas = L.layerGroup().addTo(this.map);
    this.layers.facilities = L.layerGroup().addTo(this.map);
    this.layers.nodes = L.layerGroup().addTo(this.map);
  }

  render(snapshot, resetView = false) {
    this.currentSnapshot = snapshot;
    if (this.isLeaflet && this.map) {
      this._renderLeaflet(snapshot, resetView);
    } else {
      this._renderSvgFallback(snapshot);
    }
  }

  setLayerVisibility(layerKey, isVisible) {
    this.visibleLayers[layerKey] = isVisible;
    if (this.isLeaflet && this.map && this.layers[layerKey]) {
      if (isVisible) {
        this.layers[layerKey].addTo(this.map);
      } else {
        this.map.removeLayer(this.layers[layerKey]);
      }
    } else if (this.currentSnapshot) {
      this._renderSvgFallback(this.currentSnapshot);
    }
  }

  resetZoom() {
    if (!this.currentSnapshot) return;
    const { region } = this.currentSnapshot;
    if (this.isLeaflet && this.map) {
      this.map.setView(region.center, region.zoom, { animate: true });
    }
  }

  focusFeature(type, id) {
    if (!this.isLeaflet || !this.map) return;
    const ref = this.featureRefs[type]?.get(id);
    if (!ref) return;
    if (ref.getBounds) {
      this.map.fitBounds(ref.getBounds(), { maxZoom: 14, padding: [30, 30] });
    } else if (ref.getLatLng) {
      this.map.setView(ref.getLatLng(), 14, { animate: true });
    }
    if (ref.openPopup) ref.openPopup();
  }

  _getNodeLevel(waterCm, thresholds) {
    if (waterCm >= thresholds.awas) return { key: 'awas', label: 'AWAS' };
    if (waterCm >= thresholds.siaga) return { key: 'siaga', label: 'SIAGA' };
    if (waterCm >= thresholds.waspada) return { key: 'waspada', label: 'WASPADA' };
    return { key: 'normal', label: 'NORMAL' };
  }

  _renderLeaflet(snapshot, resetView) {
    const L = window.L;
    const { region, scenario, computed } = snapshot;

    Object.values(this.layers).forEach((grp) => grp.clearLayers());
    this.featureRefs.villages.clear();
    this.featureRefs.facilities.clear();

    if (resetView) {
      this.map.setView(region.center, region.zoom);
    }

    // 1. Zona ST_Buffer (1.000 m sekitar sungai)
    L.polygon(region.bufferPolygon, {
      color: '#0284c7',
      weight: 2,
      dashArray: '6, 6',
      fillColor: '#38bdf8',
      fillOpacity: 0.14
    })
      .bindPopup(
        `<strong>Zona Waspada (ST_Buffer 1.000 m)</strong><br>` +
        `Wilayah: ${region.shortName}<br>` +
        `Desa dalam zona: ${region.bufferZones.map((z) => z.villagesText).join('; ')}`
      )
      .addTo(this.layers.buffer);

    // 2. Batas Desa terdampak (ST_Intersects)
    const priorityStyles = {
      1: { color: '#c2410c', fillColor: '#fb923c', fillOpacity: 0.25 },
      2: { color: '#b45309', fillColor: '#fcd34d', fillOpacity: 0.22 },
      3: { color: '#1d4ed8', fillColor: '#93c5fd', fillOpacity: 0.18 }
    };

    region.villages.forEach((v) => {
      const style = priorityStyles[v.priority] || priorityStyles[3];
      const poly = L.polygon(v.coords, {
        color: style.color,
        weight: 2,
        fillColor: style.fillColor,
        fillOpacity: style.fillOpacity
      });

      poly.bindPopup(
        `<strong>${v.name}</strong> (Kec. ${v.kecamatan})<br>` +
        `Prioritas ST_Intersects: <strong>#${v.priority} (${v.statusLabel})</strong><br>` +
        `Luas genangan: <strong>${v.areaHa} ha</strong> (${v.affectedPct}% wilayah)<br>` +
        `Estimasi terdampak: ±${v.population.toLocaleString('id-ID')} jiwa<br>` +
        `<em>Tindakan: ${v.action}</em>`
      );

      poly.on('click', () => this.onSelectFeature('intersects', v.id));
      poly.addTo(this.layers.villages);
      this.featureRefs.villages.set(v.id, poly);
    });

    // 3. Poligon Genangan (tampil lebih intens saat bukan Normal, atau tetap tampil tipis saat Normal sebagai referensi)
    const floodOpacity = scenario.overallStatus === 'NORMAL' ? 0.12 : 0.42;
    region.inundationPolygons.forEach((g) => {
      L.polygon(g.coords, {
        color: '#b91c1c',
        weight: 2.2,
        dashArray: '4, 3',
        fillColor: '#ef4444',
        fillOpacity: floodOpacity
      })
        .bindPopup(
          `<strong>${g.name}</strong><br>` +
          `Sumber target: PetaBencana (CC BY-NC) / Poligon QGIS (Mock Pra-Ingest)<br>` +
          `Status skenario: <strong>${scenario.overallStatus}</strong>`
        )
        .addTo(this.layers.inundation);
    });

    // 4. Alur Sungai
    region.riverLines.forEach((rv) => {
      L.polyline(rv.coords, {
        color: '#0369a1',
        weight: 4.5,
        opacity: 0.85
      })
        .bindPopup(`<strong>${rv.name}</strong><br>${region.riverNote}`)
        .addTo(this.layers.rivers);
    });

    // 5. Titik Grid GloFAS (±5 km) + Probabilitas 3 Hari
    const g = region.glofasGrid;
    L.circle([g.lat, g.lng], {
      radius: 2500, // visualisasi ketelitian grid sekitar beberapa km
      color: '#0f766e',
      weight: 1.5,
      dashArray: '5, 5',
      fillColor: '#14b8a6',
      fillOpacity: 0.08
    }).addTo(this.layers.glofas);

    const glofasIcon = L.divIcon({
      className: 'ews-marker-wrap',
      html: `<div class="ews-pin glofas-pin">■ GloFAS · peluang ${computed.maxProb}% (3 hari)</div>`,
      iconSize: [220, 26],
      iconAnchor: [110, 13]
    });

    L.marker([g.lat, g.lng], { icon: glofasIcon })
      .bindPopup(
        `<strong>${g.label}</strong><br>` +
        `Debit saat ini: <strong>${computed.debitNow.toLocaleString('id-ID')} m³/s</strong> (P90: ${region.dischargeP90.toLocaleString('id-ID')} m³/s)<br>` +
        `Peluang melewati P90 dalam 3 hari (LogReg, hari t): <strong>${scenario.prob3d.h1}%</strong><br><small>Prakiraan t+1: ${scenario.prob3d.h2}% · t+2: ${scenario.prob3d.h3}% (belum dievaluasi)</small><br>` +
        `<small>Catatan jujur: resolusi sel GloFAS ±5 km bisa bergeser dari alur sungai nyata.</small>`
      )
      .addTo(this.layers.glofas);

    // 6. Fasilitas Evakuasi / Kesehatan (ST_DWithin)
    region.facilities.forEach((f) => {
      const iconSym = f.type === 'Posko BPBD' ? '⚑' : f.type === 'Sekolah' ? '⌂' : '✚';
      const facIcon = L.divIcon({
        className: 'ews-marker-wrap',
        html: `<div class="ews-pin facility-pin">${iconSym} ${f.type} (${f.distanceM}m)</div>`,
        iconSize: [148, 24],
        iconAnchor: [74, 12]
      });

      const marker = L.marker([f.lat, f.lng], { icon: facIcon })
        .bindPopup(
          `<strong>${f.name}</strong><br>` +
          `Jenis: ${f.type} (OSM)<br>` +
          `Jarak <code>ST_DWithin</code>: <strong>${f.distanceM} meter</strong><br>` +
          `Kapasitas: ${f.capacity} • Status: ${f.readiness}`
        );

      marker.on('click', () => this.onSelectFeature('dwithin', f.id));
      marker.addTo(this.layers.facilities);
      this.featureRefs.facilities.set(f.id, marker);
    });

    // 7. Sensor Node Edge (WAJIB BERLABEL SIMULASI)
    region.nodes.forEach((node) => {
      const levelCm = computed.waterCm + node.offsetCm;
      const lvl = this._getNodeLevel(levelCm, region.thresholdsCm);
      const nodeIcon = L.divIcon({
        className: 'ews-marker-wrap',
        html: `<div class="ews-pin node-${lvl.key}">● ${node.id}: ${levelCm} cm [SIMULASI]</div>`,
        iconSize: [195, 26],
        iconAnchor: [97, 13]
      });

      L.marker([node.lat, node.lng], { icon: nodeIcon })
        .bindPopup(
          `<strong>${node.name}</strong> <span style="background:#f59e0b;color:#0f172a;padding:1px 5px;border-radius:3px;font-weight:700;">SIMULASI</span><br>` +
          `Tinggi muka air: <strong>${levelCm} cm</strong> (Status: <strong>${lvl.label}</strong>)<br>` +
          `Ambang: Waspada ${region.thresholdsCm.waspada} / Siaga ${region.thresholdsCm.siaga} / Awas ${region.thresholdsCm.awas} cm<br>` +
          `Perangkat: ESP32 + HC-SR04 (Jalur Alarm Lokal; bukan input model ML)`
        )
        .addTo(this.layers.nodes);
    });

    // Pastikan layer visibility sesuai checkbox
    Object.keys(this.visibleLayers).forEach((key) => {
      if (!this.visibleLayers[key] && this.layers[key]) {
        this.map.removeLayer(this.layers[key]);
      }
    });
  }

  /**
   * Mode Fallback jika Leaflet CDN tidak dapat dimuat (offline total).
   * Memproyeksikan koordinat SRID 4326 langsung ke kanvas SVG agar peta tidak kosong.
   */
  _renderSvgFallback(snapshot) {
    const { region, scenario, computed } = snapshot;
    const allPts = [
      ...region.bufferPolygon,
      ...region.villages.flatMap((v) => v.coords),
      ...region.facilities.map((f) => [f.lat, f.lng])
    ];
    const lats = allPts.map((p) => p[0]);
    const lngs = allPts.map((p) => p[1]);
    const minLat = Math.min(...lats) - 0.008;
    const maxLat = Math.max(...lats) + 0.008;
    const minLng = Math.min(...lngs) - 0.01;
    const maxLng = Math.max(...lngs) + 0.01;

    const W = 900;
    const H = 560;
    const toXY = ([lat, lng]) => {
      const x = ((lng - minLng) / (maxLng - minLng)) * (W - 80) + 40;
      const y = H - (((lat - minLat) / (maxLat - minLat)) * (H - 80) + 40);
      return [x.toFixed(1), y.toFixed(1)];
    };
    const ptsStr = (arr) => arr.map((p) => toXY(p).join(',')).join(' ');

    const bufferSvg = this.visibleLayers.buffer
      ? `<polygon points="${ptsStr(region.bufferPolygon)}" fill="#38bdf8" fill-opacity="0.18" stroke="#0284c7" stroke-width="2" stroke-dasharray="6,6"/>`
      : '';

    const villagesSvg = this.visibleLayers.villages
      ? region.villages
          .map((v) => {
            const c = v.coords.reduce(
              (acc, p) => [acc[0] + p[0] / v.coords.length, acc[1] + p[1] / v.coords.length],
              [0, 0]
            );
            const [cx, cy] = toXY(c);
            const fill = v.priority === 1 ? '#fb923c' : v.priority === 2 ? '#fcd34d' : '#93c5fd';
            return `<polygon points="${ptsStr(v.coords)}" fill="${fill}" fill-opacity="0.28" stroke="#9a3412" stroke-width="1.8"/>
                    <text x="${cx}" y="${cy}" text-anchor="middle" font-size="11" font-weight="700" fill="#0f172a">${v.name}</text>`;
          })
          .join('')
      : '';

    const floodSvg = this.visibleLayers.inundation
      ? region.inundationPolygons
          .map(
            (g) =>
              `<polygon points="${ptsStr(g.coords)}" fill="#ef4444" fill-opacity="${
                scenario.overallStatus === 'NORMAL' ? '0.15' : '0.42'
              }" stroke="#b91c1c" stroke-width="2" stroke-dasharray="4,3"/>`
          )
          .join('')
      : '';

    const riversSvg = region.riverLines
      .map((rv) => `<polyline points="${ptsStr(rv.coords)}" fill="none" stroke="#0369a1" stroke-width="6" stroke-linecap="round"/>`)
      .join('');

    const glofasSvg = this.visibleLayers.glofas
      ? (() => {
          const [gx, gy] = toXY([region.glofasGrid.lat, region.glofasGrid.lng]);
          return `<circle cx="${gx}" cy="${gy}" r="42" fill="#14b8a6" fill-opacity="0.1" stroke="#0f766e" stroke-dasharray="5,5"/>
                  <rect x="${Number(gx) - 55}" y="${Number(gy) - 12}" width="110" height="22" rx="4" fill="#0f766e"/>
                  <text x="${gx}" y="${Number(gy) + 3}" text-anchor="middle" font-size="11" font-weight="700" fill="#fff">■ GloFAS ${computed.maxProb}%</text>`;
        })()
      : '';

    const facSvg = this.visibleLayers.facilities
      ? region.facilities
          .map((f) => {
            const [fx, fy] = toXY([f.lat, f.lng]);
            return `<rect x="${Number(fx) - 46}" y="${Number(fy) - 11}" width="92" height="20" rx="10" fill="#fff" stroke="#15803d" stroke-width="2"/>
                    <text x="${fx}" y="${Number(fy) + 3}" text-anchor="middle" font-size="10.5" font-weight="700" fill="#0f172a">✚ ${f.type}</text>`;
          })
          .join('')
      : '';

    const nodesSvg = this.visibleLayers.nodes
      ? region.nodes
          .map((n) => {
            const [nx, ny] = toXY([n.lat, n.lng]);
            const cm = computed.waterCm + n.offsetCm;
            return `<rect x="${Number(nx) - 72}" y="${Number(ny) - 12}" width="144" height="24" rx="12" fill="#c2410c" stroke="#fff" stroke-width="2"/>
                    <text x="${nx}" y="${Number(ny) + 4}" text-anchor="middle" font-size="11" font-weight="800" fill="#fff">● ${n.id}: ${cm}cm [SIM]</text>`;
          })
          .join('')
      : '';

    this.container.innerHTML = `
      <svg class="svg-fallback-map" viewBox="0 0 ${W} ${H}" role="img" aria-label="Peta vektor fallback DAS Kapuas">
        <rect width="${W}" height="${H}" fill="#e2ecf5"/>
        <text x="16" y="24" font-size="12" font-weight="700" fill="#334155">Mode Peta Vektor Offline (SRID 4326) — ${region.name}</text>
        ${bufferSvg}${villagesSvg}${floodSvg}${riversSvg}${glofasSvg}${facSvg}${nodesSvg}
      </svg>`;
  }
}

