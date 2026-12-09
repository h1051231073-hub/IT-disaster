/**
 * app.js — Controller Dashboard Command Center Kab. Sintang (Versi Ringkas)
 */

import { getDashboardSnapshot, fetchLiveDashboardSnapshot, formatClockWIB } from './data-service.js';
import { KapuasMapController } from './map.js?v=8';
import { renderEdgeWaterChart, renderForecastChart } from './charts.js';

const SEVERITY_META = {
  AWAS: { icon: '▲', classKey: 'awas', text: 'AWAS' },
  SIAGA: { icon: '◆', classKey: 'siaga', text: 'SIAGA' },
  WASPADA: { icon: '●', classKey: 'waspada', text: 'WASPADA' },
  NORMAL: { icon: '✓', classKey: 'normal', text: 'NORMAL' }
};

const state = {
  dataMode: 'MOCK',
  liveSnapshot: null,
  scenarioId: 'siaga_rising',
  alertFilter: 'all',
  queryTab: 'intersects',
  highlightedId: null,
  r5RecoveryNote: null
};

let mapCtrl = null;
let liveTimer = null;

function getActiveSnapshot() {
  if (state.dataMode === 'POSTGIS_API' && state.liveSnapshot) {
    return state.liveSnapshot;
  }
  return getDashboardSnapshot(state.scenarioId);
}

async function init() {
  const clockEl = document.getElementById('wib-clock');
  const updateClock = () => {
    clockEl.textContent = formatClockWIB(new Date());
  };
  updateClock();
  setInterval(updateClock, 1000);

  mapCtrl = new KapuasMapController('kapuas-map', (queryTab, featureId) => {
    state.queryTab = queryTab;
    state.highlightedId = featureId;
    syncQueryTabButtons();
    renderSpatialTable(getActiveSnapshot());
  });

  bindEvents();

  const live = await fetchLiveDashboardSnapshot();
  if (live.ok && live.snapshot) {
    activateLiveMode(live.snapshot);
  } else {
    renderAll(true);
  }
}

function activateLiveMode(snapshot) {
  state.dataMode = 'POSTGIS_API';
  state.liveSnapshot = snapshot;

  const scenSelect = document.getElementById('scenario-select');
  if (!scenSelect.querySelector('option[value="live"]')) {
    const opt = document.createElement('option');
    opt.value = 'live';
    opt.textContent = 'LIVE — PostGIS Real-Time (Sintang)';
    scenSelect.prepend(opt);
  }
  scenSelect.value = 'live';

  const modeBadge = document.getElementById('data-mode-badge');
  if (modeBadge) modeBadge.textContent = 'PostGIS Live • SRID 4326';

  const footerMeta = document.getElementById('footer-impl-status');
  if (footerMeta) {
    footerMeta.innerHTML =
      'Terhubung ke <strong>PostGIS Live (<code>/api/dashboard</code>)</strong> — perangkat ultrasonik tetap berlabel <code>SIMULASI</code>.';
  }

  renderAll(true);
  if (!liveTimer) {
    liveTimer = setInterval(async () => {
      if (state.dataMode !== 'POSTGIS_API') return;
      const refreshed = await fetchLiveDashboardSnapshot();
      if (refreshed.snapshot) {
        state.liveSnapshot = refreshed.snapshot;
        renderAll(false);
      }
    }, 3000);
  }
}

function bindEvents() {
  document.getElementById('scenario-select').addEventListener('change', async (e) => {
    state.scenarioId = e.target.value;
    state.r5RecoveryNote = null;
    if (state.scenarioId === 'live') {
      const live = await fetchLiveDashboardSnapshot();
      if (live.snapshot) {
        state.dataMode = 'POSTGIS_API';
        state.liveSnapshot = live.snapshot;
      }
    } else {
      state.dataMode = 'MOCK';
    }
    renderAll(false);
  });

  document.querySelectorAll('.layer-toggle input[data-layer]').forEach((chk) => {
    chk.addEventListener('change', (e) => {
      mapCtrl.setLayerVisibility(e.target.dataset.layer, e.target.checked);
    });
  });

  document.getElementById('btn-reset-map').addEventListener('click', () => {
    mapCtrl.resetZoom();
  });

  document.querySelectorAll('[data-alert-filter]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.alertFilter = btn.dataset.alertFilter;
      document.querySelectorAll('[data-alert-filter]').forEach((b) => {
        const active = b.dataset.alertFilter === state.alertFilter;
        b.classList.toggle('active', active);
        b.setAttribute('aria-selected', String(active));
      });
      renderAlerts(getActiveSnapshot());
    });
  });

  document.querySelectorAll('[data-query-tab]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.queryTab = btn.dataset.queryTab;
      state.highlightedId = null;
      syncQueryTabButtons();
      renderSpatialTable(getActiveSnapshot());
    });
  });

  document.getElementById('btn-recover-r5').addEventListener('click', () => {
    state.scenarioId = 'siaga_rising';
    document.getElementById('scenario-select').value = 'siaga_rising';
    state.r5RecoveryNote =
      'Pemulihan R5 Selesai: 2 pesan Alarm (P1) dikirim lebih dulu, lalu data terbaru & riwayat. 0 hilang, 0 duplikat.';
    renderAll(false);
  });
}

function syncQueryTabButtons() {
  document.querySelectorAll('[data-query-tab]').forEach((b) => {
    const active = b.dataset.queryTab === state.queryTab;
    b.classList.toggle('active', active);
    b.setAttribute('aria-selected', String(active));
  });
}

function renderAll(resetMapView) {
  const snapshot = getActiveSnapshot();
  renderHeaderAndFreshness(snapshot);
  renderKpis(snapshot);
  renderMapBadges(snapshot);
  mapCtrl.render(snapshot, resetMapView);
  renderAlerts(snapshot);
  renderTrack1Edge(snapshot);
  renderTrack2Forecast(snapshot);
  renderSpatialTable(snapshot);
}

function renderHeaderAndFreshness(snapshot) {
  const { scenario, computed } = snapshot;
  const meta = SEVERITY_META[scenario.overallStatus] || SEVERITY_META.SIAGA;

  const banner = document.getElementById('overall-decision-banner');
  banner.className = `decision-banner status-${meta.classKey}`;
  document.getElementById('overall-status-badge').innerHTML =
    `<span class="status-icon" aria-hidden="true">${meta.icon}</span><span>${meta.text}</span>`;
  document.getElementById('overall-decision-headline').textContent = scenario.decisionHeadline;
  document.getElementById('overall-decision-sub').textContent =
    `${scenario.decisionSub} Update: ${computed.lastUpdatedWib}.`;

  const pills = [
    scenario.mqttStatus,
    scenario.postgisStatus,
    scenario.glofasStatus,
    scenario.bmkgStatus
  ];
  document.getElementById('freshness-pills').innerHTML = pills
    .map((p) => {
      const sym = p.state === 'ok' ? '✓' : p.state === 'stale' ? '◷' : '✕';
      return `<span class="fresh-pill ${p.state}">${sym} ${p.label}</span>`;
    })
    .join('');

  const degBanner = document.getElementById('degraded-banner');
  const recoverBtn = document.getElementById('btn-recover-r5');
  const mapStaleChip = document.getElementById('map-stale-chip');

  if (scenario.degradedBanner) {
    degBanner.classList.remove('hidden');
    degBanner.style.background = '#fef2f2';
    degBanner.style.borderColor = '#dc2626';
    degBanner.style.color = '#7f1d1d';
    document.getElementById('degraded-title').textContent = scenario.degradedBanner.title;
    document.getElementById('degraded-message').textContent = scenario.degradedBanner.message;
    recoverBtn.classList.toggle('hidden', !scenario.degradedBanner.canRecover);

    mapStaleChip.classList.remove('hidden');
    document.getElementById('map-stale-text').textContent =
      `Data Terakhir (${computed.lastUpdatedWib}) — Peta Tetap Tampil`;
  } else if (state.r5RecoveryNote) {
    degBanner.classList.remove('hidden');
    degBanner.style.background = '#dcfce7';
    degBanner.style.borderColor = '#16a34a';
    degBanner.style.color = '#14532d';
    document.getElementById('degraded-title').textContent = 'Pemulihan Link & Verifikasi Data (R5)';
    document.getElementById('degraded-message').textContent = state.r5RecoveryNote;
    recoverBtn.classList.add('hidden');
    mapStaleChip.classList.add('hidden');
  } else {
    degBanner.classList.add('hidden');
    mapStaleChip.classList.add('hidden');
  }
}

function renderKpis(snapshot) {
  const { region, scenario, computed } = snapshot;
  const meta = SEVERITY_META[scenario.overallStatus];
  const nodeMeta = SEVERITY_META[
    computed.waterCm >= region.thresholdsCm.awas
      ? 'AWAS'
      : computed.waterCm >= region.thresholdsCm.siaga
        ? 'SIAGA'
        : computed.waterCm >= region.thresholdsCm.waspada
          ? 'WASPADA'
          : 'NORMAL'
  ];

  const probSev =
    computed.maxProb >= 75 ? 'awas' : computed.maxProb >= 50 ? 'siaga' : computed.maxProb >= 30 ? 'waspada' : 'normal';
  const nearestFac = region.facilities[0] || { name: '-', distanceM: 0 };
  const primaryVillage = region.villages[0] || { name: '-' };

  const cards = [
    {
      sevClass: `sev-${meta.classKey}`,
      label: 'Status Siaga Sintang',
      tagType: 'mock',
      tagText: 'Keputusan BPBD',
      value: `${meta.icon} ${meta.text}`,
      delta: scenario.overallStatus === 'NORMAL' ? 'Stabil' : 'Siaga Aktif',
      deltaClass: scenario.overallStatus === 'AWAS' ? 'up-crit' : scenario.overallStatus === 'SIAGA' ? 'up-warn' : scenario.overallStatus === 'WASPADA' ? 'watch' : 'stable',
      sub: `Fokus: Kota Sintang • ${computed.lastUpdatedWib}`
    },
    {
      sevClass: `sev-${nodeMeta.classKey}`,
      label: 'Muka Air Node Edge',
      tagType: 'sim',
      tagText: 'SIMULASI',
      value: `${computed.waterCm} cm`,
      delta: scenario.waterDeltaText,
      deltaClass: nodeMeta.classKey === 'awas' ? 'up-crit' : nodeMeta.classKey === 'siaga' ? 'up-warn' : nodeMeta.classKey === 'waspada' ? 'watch' : 'stable',
      sub: `Ambang Siaga: ${region.thresholdsCm.siaga} cm (${region.nodes[0].id})`
    },
    {
      sevClass: `sev-${probSev}`,
      label: 'Prediksi Banjir 3 Hari',
      tagType: 'mock',
      tagText: 'Model LogReg',
      value: `${computed.maxProb}%`,
      delta: `${computed.debitNow.toLocaleString('id-ID')} m³/s`,
      deltaClass: computed.maxProb >= 75 ? 'up-crit' : computed.maxProb >= 50 ? 'up-warn' : computed.maxProb >= 30 ? 'watch' : 'stable',
      sub: `Ambang P90: ${region.dischargeP90.toLocaleString('id-ID')} m³/s • Hujan ${scenario.rain24hMm} mm`
    },
    {
      sevClass: scenario.overallStatus === 'NORMAL' ? 'sev-normal' : 'sev-info',
      label: 'Dampak Spasial Sintang',
      tagType: 'mock',
      tagText: 'PostGIS',
      value: `${region.villages.length} Kelurahan`,
      delta: `±${computed.totalAffectedPop.toLocaleString('id-ID')} jiwa`,
      deltaClass: 'watch',
      sub: `Prioritas: ${primaryVillage.name} • Terdekat: ${nearestFac.name} (${nearestFac.distanceM} m)`
    }
  ];

  document.getElementById('kpi-grid').innerHTML = cards
    .map(
      (c) => `
      <article class="kpi-card ${c.sevClass}">
        <div class="kpi-top">
          <span class="kpi-label">${c.label}</span>
          <span class="kpi-source-tag ${c.tagType}">${c.tagText}</span>
        </div>
        <div class="kpi-value-row">
          <span class="kpi-value">${c.value}</span>
          <span class="kpi-delta ${c.deltaClass}">${c.delta}</span>
        </div>
        <div class="kpi-sub">${c.sub}</div>
      </article>`
    )
    .join('');
}

function renderMapBadges(snapshot) {
  const { scenario, computed } = snapshot;
  const sev = computed.maxProb >= 75 ? 'awas' : computed.maxProb >= 50 ? 'siaga' : computed.maxProb >= 30 ? 'waspada' : 'normal';
  document.getElementById('map-ml-overlay-pill').innerHTML = `
    <span class="map-ml-pill sev-${sev}">
      Prediksi 3 Hari: <strong>${computed.maxProb}%</strong>
    </span>
  `;
}

function renderAlerts(snapshot) {
  const allAlerts = snapshot.computed.alerts;
  const counts = {
    AWAS: allAlerts.filter((a) => a.severity === 'AWAS').length,
    SIAGA: allAlerts.filter((a) => a.severity === 'SIAGA').length,
    WASPADA: allAlerts.filter((a) => a.severity === 'WASPADA').length
  };

  document.getElementById('alert-total-badge').textContent = `${allAlerts.length}`;
  document.getElementById('alert-summary-bar').innerHTML = `
    <div class="sev-counter awas">▲ AWAS: ${counts.AWAS}</div>
    <div class="sev-counter siaga">◆ SIAGA: ${counts.SIAGA}</div>
    <div class="sev-counter waspada">● WASPADA: ${counts.WASPADA}</div>
  `;

  const filtered =
    state.alertFilter === 'all' ? allAlerts : allAlerts.filter((a) => a.track === state.alertFilter);

  const listEl = document.getElementById('alerts-list');
  if (!filtered.length) {
    listEl.innerHTML = `<p style="color:var(--text-muted);font-size:12.5px;margin:8px 0;">Tidak ada alert pada filter ini.</p>`;
    return;
  }

  listEl.innerHTML = filtered
    .map((a) => {
      const meta = SEVERITY_META[a.severity] || SEVERITY_META.WASPADA;
      const trackBadge =
        a.track === 'local'
          ? `<span class="badge-inline-sim">${a.trackLabel}</span>`
          : `<span class="tag-mock-api">${a.trackLabel}</span>`;
      return `
        <article class="alert-card sev-${meta.classKey}">
          <div class="alert-card-head">
            <div class="alert-badges">
              <span class="sev-pill ${meta.classKey}">${meta.icon} ${meta.text}</span>
              ${trackBadge}
            </div>
            <span class="agg-pill">${a.aggregation}</span>
          </div>
          <h3 class="alert-title">${a.title}</h3>
          <ul class="alert-five-parts">
            <li><strong>Apa:</strong> ${a.what}</li>
            <li><strong>Di mana:</strong> ${a.where}</li>
            <li><strong>Kapan:</strong> ${a.when}</li>
            <li><strong>Dampak:</strong> ${a.impact}</li>
            <li><strong>Tindakan:</strong> ${a.action}</li>
          </ul>
        </article>
      `;
    })
    .join('');
}

function renderTrack1Edge(snapshot) {
  const { region, scenario, computed } = snapshot;
  renderEdgeWaterChart(
    document.getElementById('edge-chart-container'),
    computed.edgeSeries,
    region.thresholdsCm
  );

  const q = scenario.bufferQueue;
  const pct1 = Math.min(100, (q.p1Alarm / q.p1Max) * 100);
  const pct2 = Math.min(100, (q.p2Latest / q.p2Max) * 100);
  const pct3 = Math.min(100, (q.p3History / q.p3Max) * 100);

  document.getElementById('edge-resilience-box').innerHTML = `
    <div class="subgrid-2">
      <div class="mini-stat">
        <div class="mini-stat-label">Alarm Lokal (SIMULASI)</div>
        <div class="mini-stat-value">${scenario.localAlarmText}</div>
      </div>
      <div class="mini-stat">
        <div class="mini-stat-label">Jalur MQTT QoS 1</div>
        <div class="mini-stat-value">${scenario.mqttStatus.label}</div>
      </div>
    </div>
    <div class="queue-bars">
      <div class="queue-row">
        <span>Antrean P1 (Alarm)</span>
        <div class="queue-track"><div class="queue-fill p1" style="width:${pct1}%"></div></div>
        <span class="num-cell">${q.p1Alarm} / ${q.p1Max}</span>
      </div>
      <div class="queue-row">
        <span>Antrean P2 (Terbaru)</span>
        <div class="queue-track"><div class="queue-fill p2" style="width:${pct2}%"></div></div>
        <span class="num-cell">${q.p2Latest} / ${q.p2Max}</span>
      </div>
      <div class="queue-row">
        <span>Antrean P3 (Riwayat)</span>
        <div class="queue-track"><div class="queue-fill p3" style="width:${pct3}%"></div></div>
        <span class="num-cell">${q.p3History} / ${q.p3Max}</span>
      </div>
    </div>
    <div class="honest-note">${q.note}</div>
  `;
}

function renderTrack2Forecast(snapshot) {
  const { region, scenario, computed } = snapshot;
  renderForecastChart(
    document.getElementById('forecast-chart-container'),
    computed.forecastSeries,
    region.dischargeP90
  );

  const probClass = (p) => (p >= 50 ? 'over-50' : p >= 30 ? 'over-30' : p >= 10 ? 'over-10' : '');
  const threshLabel = (p) => (p >= 50 ? '≥ 0.50' : p >= 30 ? '≥ 0.30' : p >= 10 ? '≥ 0.10' : '< 0.10');

  document.getElementById('forecast-model-box').innerHTML = `
    <div class="prob-horizon-grid">
      <div class="prob-card ${probClass(scenario.prob3d.h1)}">
        <div class="prob-day">H+1</div>
        <div class="prob-pct">${scenario.prob3d.h1}%</div>
        <div class="prob-thresh">${threshLabel(scenario.prob3d.h1)}</div>
      </div>
      <div class="prob-card ${probClass(scenario.prob3d.h2)}">
        <div class="prob-day">H+2</div>
        <div class="prob-pct">${scenario.prob3d.h2}%</div>
        <div class="prob-thresh">${threshLabel(scenario.prob3d.h2)}</div>
      </div>
      <div class="prob-card ${probClass(scenario.prob3d.h3)}">
        <div class="prob-day">H+3</div>
        <div class="prob-pct">${scenario.prob3d.h3}%</div>
        <div class="prob-thresh">${threshLabel(scenario.prob3d.h3)}</div>
      </div>
    </div>
    <div class="honest-note">
      <strong>Catatan:</strong> GloFAS beresolusi ±5 km (proksi sungai utama Sintang); data ultrasonik simulasi tidak masuk ke model. Pembanding persistensi: ${scenario.prob3d.persistence}%.
    </div>
  `;
}

function renderSpatialTable(snapshot) {
  const { region } = snapshot;
  const container = document.getElementById('spatial-table-container');

  if (state.queryTab === 'intersects') {
    container.innerHTML = `
      <table class="spatial-table">
        <thead>
          <tr>
            <th>Prioritas</th>
            <th>Kelurahan / Desa</th>
            <th>Luas Genangan</th>
            <th>Est. Terdampak</th>
            <th>Tindakan BPBD</th>
          </tr>
        </thead>
        <tbody>
          ${region.villages
            .map(
              (v) => `
            <tr data-row-type="villages" data-row-id="${v.id}" class="${state.highlightedId === v.id ? 'row-highlighted' : ''}">
              <td><span class="sev-pill ${v.priority === 1 ? 'siaga' : v.priority === 2 ? 'waspada' : 'normal'}">Prioritas ${v.priority}</span></td>
              <td><strong>${v.name}</strong></td>
              <td class="num-cell">${v.areaHa.toFixed(1)} ha</td>
              <td class="num-cell">±${v.population.toLocaleString('id-ID')} jiwa</td>
              <td>${v.action}</td>
            </tr>`
            )
            .join('')}
        </tbody>
      </table>`;
  } else if (state.queryTab === 'dwithin') {
    container.innerHTML = `
      <table class="spatial-table">
        <thead>
          <tr>
            <th>Nama Fasilitas</th>
            <th>Jenis</th>
            <th>Jarak (<code>ST_DWithin</code>)</th>
            <th>Kapasitas / Fungsi</th>
          </tr>
        </thead>
        <tbody>
          ${region.facilities
            .map(
              (f) => `
            <tr data-row-type="facilities" data-row-id="${f.id}" class="${state.highlightedId === f.id ? 'row-highlighted' : ''}">
              <td><strong>${f.name}</strong></td>
              <td>${f.type}</td>
              <td class="num-cell">${f.distanceM.toLocaleString('id-ID')} m</td>
              <td>${f.capacity}</td>
            </tr>`
            )
            .join('')}
        </tbody>
      </table>`;
  } else {
    container.innerHTML = `
      <table class="spatial-table">
        <thead>
          <tr>
            <th>Segmen Sungai</th>
            <th>Radius</th>
            <th>Kelurahan dalam Zona</th>
            <th>Rekomendasi</th>
          </tr>
        </thead>
        <tbody>
          ${region.bufferZones
            .map(
              (z) => `
            <tr>
              <td><strong>${z.segment}</strong></td>
              <td class="num-cell">${z.radiusM.toLocaleString('id-ID')} m</td>
              <td>${z.villagesText}</td>
              <td>${z.recommendation}</td>
            </tr>`
            )
            .join('')}
        </tbody>
      </table>`;
  }

  container.querySelectorAll('tbody tr[data-row-id]').forEach((row) => {
    row.addEventListener('click', () => {
      state.highlightedId = row.dataset.rowId;
      mapCtrl.focusFeature(row.dataset.rowType, row.dataset.rowId);
      renderSpatialTable(snapshot);
    });
  });
}

document.addEventListener('DOMContentLoaded', init);
