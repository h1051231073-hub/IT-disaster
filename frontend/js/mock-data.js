/**
 * mock-data.js
 * ============================================================================
 * DATA CONTOH LOKAL — FOKUS KABUPATEN SINTANG (PERTEMUAN KAPUAS–MELAWI)
 * Koordinat disesuaikan dengan pertemuan Sungai Kapuas & Melawi (Saka Tiga ~0.085, 111.475),
 * koordinat kelurahan BMKG Sintang, serta fasilitas OpenStreetMap Sintang.
 * ============================================================================
 */

export const REGIONS = {
  sintang: {
    id: 'sintang',
    name: 'Kabupaten Sintang (Kapuas–Melawi)',
    shortName: 'Sintang',
    center: [0.081, 111.486],
    zoom: 13,
    riverNote: 'Pertemuan Sungai Kapuas & Sungai Melawi (Saka Tiga, Kota Sintang)',
    thresholdsCm: { waspada: 380, siaga: 420, awas: 480 },
    dischargeP90: 4414.7,
    riverLines: [
      {
        name: 'Sungai Kapuas (Segmen Kota Sintang)',
        coords: [
          [0.106, 111.545],
          [0.094, 111.515],
          [0.088, 111.495],
          [0.085, 111.475],
          [0.082, 111.452],
          [0.078, 111.425]
        ]
      },
      {
        name: 'Sungai Melawi (Muara Saka Tiga)',
        coords: [
          [0.036, 111.505],
          [0.055, 111.492],
          [0.070, 111.484],
          [0.085, 111.475]
        ]
      }
    ],
    glofasGrid: {
      id: 'GLOFAS-STG-01',
      label: 'Sel Grid GloFAS ±5 km (Sintang)',
      lat: 0.0750,
      lng: 111.4750
    },
    nodes: [
      {
        id: 'NODE-STG-01',
        name: 'Pos Saka Tiga / Muara Melawi (Sintang-01)',
        lat: 0.0840,
        lng: 111.4760,
        offsetCm: 0
      },
      {
        id: 'NODE-STG-02',
        name: 'Pos Tanjung Puri / Kapuas (Sintang-02)',
        lat: 0.0880,
        lng: 111.4980,
        offsetCm: -22
      }
    ],
    bufferPolygon: [
      [0.114, 111.540],
      [0.102, 111.495],
      [0.095, 111.474],
      [0.089, 111.426],
      [0.070, 111.426],
      [0.074, 111.468],
      [0.038, 111.494],
      [0.038, 111.515],
      [0.077, 111.493],
      [0.096, 111.545]
    ],
    inundationPolygons: [
      {
        id: 'GEN-STG-01',
        name: 'Zona Genangan Pertemuan Kapuas–Melawi (Saka Tiga)',
        coords: [
          [0.084, 111.454],
          [0.088, 111.484],
          [0.069, 111.489],
          [0.065, 111.464]
        ]
      },
      {
        id: 'GEN-STG-02',
        name: 'Genangan Bantaran Tanjung Puri – Kota Sintang',
        coords: [
          [0.089, 111.488],
          [0.093, 111.514],
          [0.079, 111.514],
          [0.077, 111.488]
        ]
      }
    ],
    villages: [
      {
        id: 'DESA-STG-1',
        name: 'Kel. Kapuas Kanan Hulu',
        kecamatan: 'Sintang',
        priority: 1,
        areaHa: 48.6,
        affectedPct: 34,
        population: 1420,
        statusLabel: 'Siaga Tinggi',
        action: 'Siapkan perahu evakuasi & posko kelurahan',
        coords: [
          [0.082, 111.460],
          [0.082, 111.482],
          [0.062, 111.482],
          [0.062, 111.460]
        ]
      },
      {
        id: 'DESA-STG-3',
        name: 'Kel. Tanjung Puri',
        kecamatan: 'Sintang',
        priority: 1,
        areaHa: 36.2,
        affectedPct: 26,
        population: 610,
        statusLabel: 'Siaga Tinggi',
        action: 'Pantau bantaran kota & siagakan titik pengungsian sekolah',
        coords: [
          [0.092, 111.488],
          [0.096, 111.522],
          [0.076, 111.522],
          [0.076, 111.488]
        ]
      },
      {
        id: 'DESA-STG-2',
        name: 'Kel. Ladang',
        kecamatan: 'Sintang',
        priority: 2,
        areaHa: 24.1,
        affectedPct: 19,
        population: 980,
        statusLabel: 'Waspada',
        action: 'Amankan jalur evakuasi warga bantaran Melawi',
        coords: [
          [0.076, 111.482],
          [0.076, 111.500],
          [0.056, 111.500],
          [0.056, 111.482]
        ]
      },
      {
        id: 'DESA-STG-4',
        name: 'Kel. Kapuas Kanan Hilir',
        kecamatan: 'Sintang',
        priority: 3,
        areaHa: 15.8,
        affectedPct: 12,
        population: 540,
        statusLabel: 'Pantau',
        action: 'Sebarkan informasi peringatan dini ke ketua RT bantaran',
        coords: [
          [0.083, 111.442],
          [0.083, 111.460],
          [0.067, 111.460],
          [0.067, 111.442]
        ]
      }
    ],
    facilities: [
      {
        id: 'FAS-STG-1',
        name: 'RSUD Ade Moehamad Djoen Sintang',
        type: 'Rumah Sakit',
        distanceM: 120,
        capacity: 'IGD & Rujukan Banjir',
        readiness: 'Siap Rujukan',
        access: 'Dekat pusat kota Sintang',
        lat: 0.07828,
        lng: 111.49632
      },
      {
        id: 'FAS-STG-2',
        name: 'SMAN 1 Sintang (Titik Evakuasi)',
        type: 'Sekolah',
        distanceM: 180,
        capacity: '450 jiwa (Lantai 2)',
        readiness: 'Siap Tampung',
        access: 'Akses jalan utama kota',
        lat: 0.07689,
        lng: 111.49592
      },
      {
        id: 'FAS-STG-3',
        name: 'Kantor Kesbangpol / Posko Koordinasi',
        type: 'Posko BPBD',
        distanceM: 260,
        capacity: 'Posko & Logistik',
        readiness: 'Aktif 24 Jam',
        access: 'Akses koridor timur',
        lat: 0.07753,
        lng: 111.50391
      },
      {
        id: 'FAS-STG-4',
        name: 'SMP Negeri 2 Sintang',
        type: 'Sekolah',
        distanceM: 490,
        capacity: '300 jiwa',
        readiness: 'Siap Tampung',
        access: 'Koridor Kapuas Kanan Hulu',
        lat: 0.06925,
        lng: 111.47874
      },
      {
        id: 'FAS-STG-5',
        name: 'SD Negeri 06 Sintang',
        type: 'Sekolah',
        distanceM: 540,
        capacity: '220 jiwa',
        readiness: 'Siaga Cadangan',
        access: 'Dekat Tanjung Puri',
        lat: 0.07744,
        lng: 111.50544
      }
    ],
    bufferZones: [
      {
        segment: 'Sungai Kapuas (Segmen Kota Sintang)',
        radiusM: 1000,
        villagesCount: 4,
        villagesText: 'Kapuas Kanan Hulu, Kapuas Kanan Hilir, Tanjung Puri, Kapuas Kiri Hulu',
        criticalPoints: 5,
        recommendation: 'Prioritas patroli bantaran & kesiapsiagaan perahu evakuasi'
      },
      {
        segment: 'Sungai Melawi (Muara Saka Tiga Sintang)',
        radiusM: 1000,
        villagesCount: 3,
        villagesText: 'Kapuas Kanan Hulu, Ladang, Tanjung Puri',
        criticalPoints: 3,
        recommendation: 'Pantau luapan kiriman hulu Melawi & jalur permukiman tepi sungai'
      }
    ]
  }
};

export const SCENARIOS = {
  siaga_rising: {
    id: 'siaga_rising',
    label: 'Simulasi: Siaga (Kenaikan Debit)',
    overallStatus: 'SIAGA',
    decisionHeadline: 'Pertimbangkan status SIAGA — siapkan kelurahan prioritas & titik evakuasi Sintang',
    decisionSub: 'Node SIMULASI melampaui ambang Siaga dan prediksi 3 hari menunjukkan tren naik mendekati P90.',
    waterLevelOffsetFromSiaga: 18,
    waterDeltaText: '+16 cm/jam ▲',
    waterSeriesPattern: [-42, -35, -28, -21, -14, -6, 2, 7, 11, 14, 16, 18],
    dischargeRatioP90: 1.03,
    dischargePattern: [0.74, 0.78, 0.82, 0.87, 0.92, 0.98, 1.03, 1.08, 1.12, 1.05],
    rainPatternMm: [14, 22, 31, 48, 39, 55, 64, 52, 34, 18],
    rain24hMm: 64,
    rainDesc: 'Lebat (BMKG Sintang)',
    prob3d: { h1: 58, h2: 72, h3: 64, persistence: 45 },
    mqttStatus: { state: 'ok', label: 'MQTT: Terhubung', ageMin: 1 },
    postgisStatus: { state: 'ok', label: 'PostGIS: Aktif', ageMin: 1 },
    glofasStatus: { state: 'ok', label: 'GloFAS: Segar', ageMin: 18 },
    bmkgStatus: { state: 'ok', label: 'BMKG: Segar', ageMin: 12 },
    bufferQueue: { p1Alarm: 0, p1Max: 5, p2Latest: 0, p2Max: 20, p3History: 0, p3Max: 100, note: 'Antrean kosong — seluruh pesan telah mendapat ACK.' },
    localAlarmText: 'AKTIF LOKAL (LED Oranye + Buzzer)',
    degradedBanner: null,
    lastUpdatedUtc: '2026-12-08T09:10:00Z'
  },

  normal: {
    id: 'normal',
    label: 'Simulasi: Normal (Stabil)',
    overallStatus: 'NORMAL',
    decisionHeadline: 'Kondisi stabil — lanjutkan pemantauan rutin di Kabupaten Sintang',
    decisionSub: 'Muka air node SIMULASI dan proyeksi debit 3 hari berada di bawah ambang siaga.',
    waterLevelOffsetFromSiaga: -95,
    waterDeltaText: '-3 cm/jam ●',
    waterSeriesPattern: [-90, -91, -91, -92, -92, -93, -93, -94, -94, -95, -95, -95],
    dischargeRatioP90: 0.65,
    dischargePattern: [0.60, 0.61, 0.62, 0.63, 0.64, 0.65, 0.65, 0.64, 0.63, 0.62],
    rainPatternMm: [4, 8, 2, 0, 12, 6, 9, 10, 5, 4],
    rain24hMm: 9,
    rainDesc: 'Hujan Ringan',
    prob3d: { h1: 8, h2: 11, h3: 9, persistence: 10 },
    mqttStatus: { state: 'ok', label: 'MQTT: Terhubung', ageMin: 1 },
    postgisStatus: { state: 'ok', label: 'PostGIS: Aktif', ageMin: 1 },
    glofasStatus: { state: 'ok', label: 'GloFAS: Segar', ageMin: 15 },
    bmkgStatus: { state: 'ok', label: 'BMKG: Segar', ageMin: 10 },
    bufferQueue: { p1Alarm: 0, p1Max: 5, p2Latest: 0, p2Max: 20, p3History: 0, p3Max: 100, note: 'Tidak ada antrean tertahan di perangkat edge.' },
    localAlarmText: 'AMAN (LED Hijau)',
    degradedBanner: null,
    lastUpdatedUtc: '2026-12-08T09:10:00Z'
  },

  r5_mqtt_down: {
    id: 'r5_mqtt_down',
    label: 'Simulasi Uji R5: Putus Link MQTT',
    overallStatus: 'SIAGA',
    decisionHeadline: 'PUTUS LINK MQTT (Uji R5) — Menampilkan DATA TERAKHIR; alarm lokal tetap menyala',
    decisionSub: 'Broker terputus 8 menit. Edge mengisi buffer SQLite berprioritas tanpa kehilangan alarm.',
    waterLevelOffsetFromSiaga: 22,
    waterDeltaText: '+18 cm/jam (Terakhir)',
    waterSeriesPattern: [-34, -27, -20, -13, -7, 0, 6, 12, 16, 19, 21, 22],
    dischargeRatioP90: 1.04,
    dischargePattern: [0.75, 0.79, 0.84, 0.89, 0.95, 0.99, 1.04, 1.09, 1.11, 1.06],
    rainPatternMm: [15, 21, 30, 46, 40, 52, 61, 49, 31, 16],
    rain24hMm: 61,
    rainDesc: 'Lebat (Cache Terakhir)',
    prob3d: { h1: 60, h2: 74, h3: 65, persistence: 46 },
    mqttStatus: { state: 'down', label: 'MQTT: PUTUS (8 mnt)', ageMin: 8 },
    postgisStatus: { state: 'stale', label: 'PostGIS: Data Terakhir', ageMin: 8 },
    glofasStatus: { state: 'ok', label: 'GloFAS: Segar', ageMin: 20 },
    bmkgStatus: { state: 'ok', label: 'BMKG: Segar', ageMin: 14 },
    bufferQueue: {
      p1Alarm: 2,
      p1Max: 5,
      p2Latest: 8,
      p2Max: 20,
      p3History: 24,
      p3Max: 100,
      note: 'Putus link aktif: 34 pesan tersimpan di SQLite (2 alarm P1 aman tidak dibuang).'
    },
    localAlarmText: 'AKTIF MANDIRI TANPA CLOUD',
    degradedBanner: {
      title: 'Koneksi Broker MQTT Putus (Uji R5)',
      message: 'Peta & data terakhir tetap ditampilkan (tidak kosong). Saat broker pulih, 2 alarm P1 akan dikirim lebih dulu.',
      canRecover: true
    },
    lastUpdatedUtc: '2026-12-08T09:02:00Z'
  },

  api_source_failed: {
    id: 'api_source_failed',
    label: 'Simulasi: API GloFAS/BMKG Timeout',
    overallStatus: 'WASPADA',
    decisionHeadline: 'API Eksternal Timeout — Menampilkan cache terakhir PostGIS (bukan peta kosong)',
    decisionSub: 'Ingest GloFAS/BMKG tertunda; jalur MQTT edge SIMULASI tetap berjalan normal.',
    waterLevelOffsetFromSiaga: -18,
    waterDeltaText: '+6 cm/jam ▲',
    waterSeriesPattern: [-46, -43, -41, -38, -35, -32, -29, -26, -24, -22, -20, -18],
    dischargeRatioP90: 0.93,
    dischargePattern: [0.68, 0.72, 0.77, 0.82, 0.86, 0.90, 0.93, 0.96, 0.95, 0.91],
    rainPatternMm: [10, 18, 25, 33, 28, 41, 38, 30, 22, 14],
    rain24hMm: 38,
    rainDesc: 'Sedang (Cache)',
    prob3d: { h1: 38, h2: 47, h3: 41, persistence: 34 },
    mqttStatus: { state: 'ok', label: 'MQTT: Terhubung', ageMin: 1 },
    postgisStatus: { state: 'ok', label: 'PostGIS: Cache Aktif', ageMin: 1 },
    glofasStatus: { state: 'down', label: 'GloFAS: Timeout', ageMin: 185 },
    bmkgStatus: { state: 'stale', label: 'BMKG: Tertunda', ageMin: 185 },
    bufferQueue: { p1Alarm: 0, p1Max: 5, p2Latest: 0, p2Max: 20, p3History: 0, p3Max: 100, note: 'Jalur MQTT lokal tetap normal.' },
    localAlarmText: 'AKTIF LOKAL (LED Kuning WASPADA)',
    degradedBanner: {
      title: 'Sumber Open API Tertunda — Mode Cache Aktif',
      message: 'Peta dan proyeksi 3 hari tetap ditampilkan dari cache PostGIS terakhir.',
      canRecover: false
    },
    lastUpdatedUtc: '2026-12-08T09:10:00Z'
  },

  awas_critical: {
    id: 'awas_critical',
    label: 'Simulasi: Awas (Risiko Tinggi)',
    overallStatus: 'AWAS',
    decisionHeadline: 'STATUS AWAS — Segera aktivasi evakuasi bantaran & posko Kota Sintang',
    decisionSub: 'Muka air SIMULASI melampaui ambang Awas dan peluang 3 hari mencapai 89%.',
    waterLevelOffsetFromSiaga: 74,
    waterDeltaText: '+28 cm/jam ▲▲',
    waterSeriesPattern: [-10, 2, 12, 22, 31, 40, 48, 55, 61, 66, 70, 74],
    dischargeRatioP90: 1.24,
    dischargePattern: [0.82, 0.89, 0.96, 1.04, 1.11, 1.18, 1.24, 1.31, 1.28, 1.19],
    rainPatternMm: [28, 35, 52, 68, 74, 88, 96, 82, 54, 30],
    rain24hMm: 96,
    rainDesc: 'Sangat Lebat',
    prob3d: { h1: 82, h2: 89, h3: 79, persistence: 68 },
    mqttStatus: { state: 'ok', label: 'MQTT: Terhubung', ageMin: 1 },
    postgisStatus: { state: 'ok', label: 'PostGIS: Aktif', ageMin: 1 },
    glofasStatus: { state: 'ok', label: 'GloFAS: Segar', ageMin: 15 },
    bmkgStatus: { state: 'ok', label: 'BMKG: Segar', ageMin: 10 },
    bufferQueue: { p1Alarm: 0, p1Max: 5, p2Latest: 0, p2Max: 20, p3History: 0, p3Max: 100, note: 'Alarm P1 terkirim instan dengan ACK.' },
    localAlarmText: 'DARURAT LOKAL (LED Merah + Sirine)',
    degradedBanner: null,
    lastUpdatedUtc: '2026-12-08T09:10:00Z'
  }
};
