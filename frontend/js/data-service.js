/**
 * data-service.js
 * ============================================================================
 * Lapisan abstraksi data dashboard Kabupaten Sintang.
 * - Otomatis terhubung ke `/api/dashboard` (PostGIS Live) bila dilayani oleh
 *   `api/server.py`.
 * - Bila dibuka statis tanpa backend, memakai data pratinjau lokal `mock-data.js`.
 * - Bila refresh API gagal setelah pernah tersambung, mempertahankan snapshot
 *   terakhir agar peta TIDAK pernah kosong (aturan R4).
 * ============================================================================
 */

import { REGIONS, SCENARIOS } from './mock-data.js';

export let DATA_MODE = 'MOCK';
let lastLiveSnapshot = null;

export function formatWIB(utcIsoString) {
  const date = new Date(utcIsoString);
  if (Number.isNaN(date.getTime())) return '-- WIB';
  const formatter = new Intl.DateTimeFormat('id-ID', {
    timeZone: 'Asia/Jakarta',
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  });
  return `${formatter.format(date)} WIB`;
}

export function formatClockWIB(date = new Date()) {
  const formatter = new Intl.DateTimeFormat('id-ID', {
    timeZone: 'Asia/Jakarta',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false
  });
  return `${formatter.format(date)} WIB`;
}

export async function fetchLiveDashboardSnapshot() {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 4500);
  try {
    const resp = await fetch('/api/dashboard?region=sintang', {
      cache: 'no-store',
      signal: controller.signal
    });
    clearTimeout(timer);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const payload = await resp.json();
    if (!payload || !payload.region || !payload.scenario) {
      throw new Error('Respons API tidak lengkap');
    }
    DATA_MODE = 'POSTGIS_API';
    const snapshot = {
      ...payload,
      computed: {
        ...payload.computed,
        lastUpdatedWib: formatWIB(payload.scenario.lastUpdatedUtc)
      }
    };
    lastLiveSnapshot = snapshot;
    return { ok: true, snapshot };
  } catch (err) {
    clearTimeout(timer);
    if (lastLiveSnapshot) {
      const fallback = structuredClone(lastLiveSnapshot);
      fallback.scenario.postgisStatus = {
        state: 'down',
        label: 'API PostGIS: Gagal Refresh',
        ageMin: 99
      };
      fallback.scenario.degradedBanner = {
        title: 'Gagal Menyegarkan Data dari API PostGIS',
        message: `Menampilkan data terakhir (${fallback.computed.lastUpdatedWib}) — peta tidak dikosongkan. (${err.message})`,
        canRecover: false
      };
      return { ok: false, snapshot: fallback };
    }
    return { ok: false, snapshot: null };
  }
}

function buildAlerts(region, scenario) {
  const primaryNode = region.nodes[0];
  const primaryVillage = region.villages[0];
  const secondaryVillage = region.villages[1] || region.villages[0];
  const primaryFacility = region.facilities[0];
  const poskoFacility = region.facilities.find((f) => f.type === 'Posko BPBD') || region.facilities[0];

  const waterCm = region.thresholdsCm.siaga + scenario.waterLevelOffsetFromSiaga;
  const maxProb = Math.max(scenario.prob3d.h1, scenario.prob3d.h2, scenario.prob3d.h3);
  const debitNow = Math.round(region.dischargeP90 * scenario.dischargeRatioP90);
  const wibUpdated = formatWIB(scenario.lastUpdatedUtc);
  const alerts = [];

  if (scenario.overallStatus === 'AWAS') {
    alerts.push({
      id: 'ALT-1',
      severity: 'AWAS',
      rank: 1,
      track: 'local',
      trackLabel: 'Lokal • SIMULASI',
      aggregation: 'Agregasi 18 mnt > ambang Awas',
      title: `Muka Air AWAS (${waterCm} cm) — ${primaryNode.id}`,
      what: `Melebihi batas Awas (${region.thresholdsCm.awas} cm) pada sensor SIMULASI`,
      where: `${primaryNode.name} (${primaryVillage.name})`,
      when: `${wibUpdated} • ${scenario.waterDeltaText}`,
      impact: `±${primaryVillage.population + secondaryVillage.population} jiwa di zona genangan`,
      action: `Aktivasi sirine lokal & evakuasi ke ${poskoFacility.name}`
    });
    alerts.push({
      id: 'ALT-2',
      severity: 'AWAS',
      rank: 1,
      track: 'forecast',
      trackLabel: 'Prediksi 3 Hari',
      aggregation: 'Horizon H+1 s.d. H+3',
      title: `Peluang Banjir 3 Hari Tinggi (${maxProb}%)`,
      what: `Peluang ${maxProb}% debit > P90 (${region.dischargeP90.toLocaleString('id-ID')} m³/s)`,
      where: `DAS Kapuas–Melawi Sintang`,
      when: `Puncak H+2 • Debit ${debitNow.toLocaleString('id-ID')} m³/s`,
      impact: `${region.villages.length} kelurahan terdampak ST_Intersects`,
      action: `Tetapkan status siaga darurat & siapkan logistik 72 jam`
    });
  } else if (scenario.overallStatus === 'SIAGA') {
    alerts.push({
      id: 'ALT-1',
      severity: 'SIAGA',
      rank: 2,
      track: 'local',
      trackLabel: 'Lokal • SIMULASI',
      aggregation: 'Agregasi 12 pembacaan > 420 cm',
      title: `Muka Air SIAGA (${waterCm} cm) — ${primaryNode.id}`,
      what: `Melewati batas Siaga (${region.thresholdsCm.siaga} cm) pada sensor SIMULASI`,
      where: `${primaryNode.name} (${primaryVillage.name})`,
      when: `${wibUpdated} • ${scenario.waterDeltaText}`,
      impact: `±${primaryVillage.population} jiwa di zona buffer 1 km`,
      action: `Siagakan tim & perahu di ${poskoFacility.name}`
    });
    alerts.push({
      id: 'ALT-2',
      severity: 'SIAGA',
      rank: 2,
      track: 'forecast',
      trackLabel: 'Prediksi 3 Hari',
      aggregation: 'Melewati ambang 0,50',
      title: `Peluang Banjir 3 Hari ${maxProb}%`,
      what: `Model LogReg memprediksi peluang ${maxProb}% melewati P90`,
      where: `Kota Sintang (Sel GloFAS ±5 km)`,
      when: `Puncak H+2 • Hujan ${scenario.rain24hMm} mm`,
      impact: `Risiko perluasan ke ${secondaryVillage.name} (akses ${primaryFacility.name})`,
      action: `Pertimbangkan naikkan status SIAGA & siapkan titik pengungsian`
    });
  } else if (scenario.overallStatus === 'WASPADA') {
    alerts.push({
      id: 'ALT-1',
      severity: 'WASPADA',
      rank: 3,
      track: 'forecast',
      trackLabel: 'Prediksi 3 Hari',
      aggregation: 'Cache PostGIS terakhir',
      title: `Peluang Moderat 3 Hari (${maxProb}%)`,
      what: `Peluang ${maxProb}% mendekati ambang P90`,
      where: `Kabupaten Sintang`,
      when: `Horizon 3 hari (cache ${scenario.glofasStatus.ageMin} mnt lalu)`,
      impact: `${primaryVillage.name} dalam pemantauan`,
      action: `Validasi curah hujan lokal & cek konektivitas ingest`
    });
    alerts.push({
      id: 'ALT-2',
      severity: 'WASPADA',
      rank: 3,
      track: 'local',
      trackLabel: 'Lokal • SIMULASI',
      aggregation: 'Tren kenaikan bertahap',
      title: `Muka Air Naik (${waterCm} cm) — ${primaryNode.id}`,
      what: `Level WASPADA pada node SIMULASI`,
      where: `${primaryNode.name}`,
      when: `${wibUpdated}`,
      impact: `Belum menggenangi fasilitas kesehatan utama`,
      action: `Lanjutkan pemantauan jalur MQTT lokal`
    });
  } else {
    alerts.push({
      id: 'ALT-1',
      severity: 'NORMAL',
      rank: 4,
      track: 'local',
      trackLabel: 'Lokal • SIMULASI',
      aggregation: 'Stabil 60 menit terakhir',
      title: `Kondisi Normal (${waterCm} cm) — Sintang Aman`,
      what: `Muka air di bawah ambang Waspada (${region.thresholdsCm.waspada} cm)`,
      where: `Pertemuan Kapuas–Melawi, Sintang`,
      when: `${wibUpdated}`,
      impact: `Tidak ada genangan aktif di permukiman maupun fasilitas`,
      action: `Pertahankan pemantauan rutin & uji berkala`
    });
  }

  return alerts.sort((a, b) => a.rank - b.rank);
}

export function getDashboardSnapshot(scenarioId) {
  const region = REGIONS.sintang;
  const scenario = SCENARIOS[scenarioId] || SCENARIOS.siaga_rising;

  const waterCm = region.thresholdsCm.siaga + scenario.waterLevelOffsetFromSiaga;
  const debitNow = Math.round(region.dischargeP90 * scenario.dischargeRatioP90);
  const maxProb = Math.max(scenario.prob3d.h1, scenario.prob3d.h2, scenario.prob3d.h3);

  const baseDate = new Date(scenario.lastUpdatedUtc);
  const edgeSeries = scenario.waterSeriesPattern.map((offset, idx) => {
    const t = new Date(baseDate.getTime() - (11 - idx) * 5 * 60000);
    const label = new Intl.DateTimeFormat('id-ID', {
      timeZone: 'Asia/Jakarta',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false
    }).format(t);
    return { timeLabel: label, cm: region.thresholdsCm.siaga + offset };
  });

  const dayLabels = ['H-6', 'H-5', 'H-4', 'H-3', 'H-2', 'H-1', 'Hari Ini', 'H+1', 'H+2', 'H+3'];
  const forecastSeries = scenario.dischargePattern.map((ratio, idx) => ({
    label: dayLabels[idx],
    isForecast: idx >= 7,
    discharge: Math.round(region.dischargeP90 * ratio),
    rainMm: scenario.rainPatternMm[idx]
  }));

  return {
    mode: DATA_MODE,
    region,
    scenario,
    computed: {
      waterCm,
      debitNow,
      maxProb,
      totalAffectedPop: region.villages.reduce((acc, v) => acc + v.population, 0),
      lastUpdatedWib: formatWIB(scenario.lastUpdatedUtc),
      edgeSeries,
      forecastSeries,
      alerts: buildAlerts(region, scenario)
    }
  };
}
