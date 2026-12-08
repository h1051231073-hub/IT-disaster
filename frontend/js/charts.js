/**
 * charts.js
 * ============================================================================
 * Grafik SVG ringkas, tajam, dan aksesibel tanpa ketergantungan eksternal:
 * 1. Grafik Jalur 1: Tinggi muka air node edge (SIMULASI) + ambang Waspada/Siaga/Awas
 * 2. Grafik Jalur 2: Debit sungai 7 hari historis + 3 hari prakiraan vs P90 + hujan
 * ============================================================================
 */

/**
 * Render grafik muka air per 5 menit (60 menit terakhir) — Jalur 1 SIMULASI.
 */
export function renderEdgeWaterChart(container, series, thresholds) {
  const W = 560;
  const H = 215;
  const pad = { top: 18, right: 20, bottom: 32, left: 48 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;

  const values = series.map((d) => d.cm);
  const minVal = Math.min(...values, thresholds.waspada - 45, 260);
  const maxVal = Math.max(...values, thresholds.awas + 25);

  const xOf = (idx) => pad.left + (idx / Math.max(1, series.length - 1)) * innerW;
  const yOf = (val) => pad.top + ((maxVal - val) / Math.max(1, maxVal - minVal)) * innerH;

  const linePoints = series.map((d, i) => `${xOf(i).toFixed(1)},${yOf(d.cm).toFixed(1)}`).join(' ');
  const areaPath =
    `M ${xOf(0).toFixed(1)},${(pad.top + innerH).toFixed(1)} ` +
    series.map((d, i) => `L ${xOf(i).toFixed(1)},${yOf(d.cm).toFixed(1)}`).join(' ') +
    ` L ${xOf(series.length - 1).toFixed(1)},${(pad.top + innerH).toFixed(1)} Z`;

  const thresholdLine = (val, color, label) => {
    const y = yOf(val);
    return `
      <line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${W - pad.right}" y2="${y.toFixed(1)}"
            stroke="${color}" stroke-width="1.5" stroke-dasharray="5,4"/>
      <text x="${W - pad.right - 2}" y="${(y - 4).toFixed(1)}" text-anchor="end"
            font-size="10" font-weight="700" fill="${color}">${label} (${val})</text>
    `;
  };

  // Y grid ticks
  const step = 50;
  const yStart = Math.ceil(minVal / step) * step;
  let yTicks = '';
  for (let v = yStart; v <= maxVal; v += step) {
    const y = yOf(v);
    yTicks += `
      <line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${W - pad.right}" y2="${y.toFixed(1)}" stroke="#e2e8f0" stroke-width="1"/>
      <text x="${pad.left - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-size="10.5" fill="#475569">${v}</text>
    `;
  }

  // X ticks (setiap 2 titik = 10 menit)
  const xTicks = series
    .map((d, i) => {
      if (i % 2 !== 0 && i !== series.length - 1) return '';
      return `<text x="${xOf(i).toFixed(1)}" y="${H - 10}" text-anchor="middle" font-size="10" fill="#475569">${d.timeLabel}</text>`;
    })
    .join('');

  const points = series
    .map((d, i) => {
      const cx = xOf(i).toFixed(1);
      const cy = yOf(d.cm).toFixed(1);
      return `<circle cx="${cx}" cy="${cy}" r="3.6" fill="#4338ca" stroke="#ffffff" stroke-width="1.4">
                <title>${d.timeLabel} WIB: ${d.cm} cm (SIMULASI)</title>
              </circle>`;
    })
    .join('');

  container.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Grafik tinggi muka air simulasi 60 menit terakhir">
      ${yTicks}
      ${thresholdLine(thresholds.waspada, '#b45309', 'Waspada')}
      ${thresholdLine(thresholds.siaga, '#c2410c', 'Siaga')}
      ${thresholdLine(thresholds.awas, '#b91c1c', 'Awas')}
      <path d="${areaPath}" fill="#6366f1" fill-opacity="0.14"/>
      <polyline points="${linePoints}" fill="none" stroke="#4338ca" stroke-width="2.5" stroke-linejoin="round"/>
      ${points}
      ${xTicks}
      <text x="12" y="${pad.top + innerH / 2}" transform="rotate(-90 12 ${pad.top + innerH / 2})" text-anchor="middle" font-size="10" font-weight="700" fill="#475569">cm</text>
    </svg>
  `;
}

/**
 * Render grafik debit GloFAS 7 hari historis + 3 hari prakiraan + hujan harian.
 */
export function renderForecastChart(container, series, p90Threshold) {
  const W = 560;
  const H = 215;
  const pad = { top: 20, right: 42, bottom: 32, left: 52 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;

  const discharges = series.map((d) => d.discharge);
  const minD = Math.min(...discharges, p90Threshold * 0.45);
  const maxD = Math.max(...discharges, p90Threshold * 1.25);
  const maxRain = Math.max(...series.map((d) => d.rainMm), 100);

  const xOf = (idx) => pad.left + (idx / Math.max(1, series.length - 1)) * innerW;
  const yD = (val) => pad.top + ((maxD - val) / Math.max(1, maxD - minD)) * innerH;
  const yRainH = (mm) => (mm / maxRain) * (innerH * 0.42);

  // Zona latar belakang khusus prakiraan 3 hari (H+1 .. H+3)
  const splitX = (xOf(6) + xOf(7)) / 2;
  const forecastBg = `
    <rect x="${splitX.toFixed(1)}" y="${pad.top}" width="${(W - pad.right - splitX).toFixed(1)}" height="${innerH}"
          fill="#eff6ff" stroke="#bfdbfe" stroke-dasharray="3,3"/>
    <text x="${(splitX + 6).toFixed(1)}" y="${pad.top + 12}" font-size="10" font-weight="800" fill="#1d4ed8">HORIZON PREDIKSI 3 HARI</text>
  `;

  // Batang curah hujan harian
  const rainBars = series
    .map((d, i) => {
      const h = yRainH(d.rainMm);
      const x = xOf(i) - 9;
      const y = pad.top + innerH - h;
      return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="18" height="${h.toFixed(1)}" rx="2" fill="#0f766e" fill-opacity="0.28">
                <title>${d.label}: Hujan ${d.rainMm} mm</title>
              </rect>`;
    })
    .join('');

  // Garis historis & garis putus-putus prakiraan
  const histPts = series.slice(0, 7).map((d, i) => `${xOf(i).toFixed(1)},${yD(d.discharge).toFixed(1)}`).join(' ');
  const predPts = series.slice(6).map((d, i) => `${xOf(i + 6).toFixed(1)},${yD(d.discharge).toFixed(1)}`).join(' ');

  const yP90 = yD(p90Threshold);
  const p90Line = `
    <line x1="${pad.left}" y1="${yP90.toFixed(1)}" x2="${W - pad.right}" y2="${yP90.toFixed(1)}"
          stroke="#b91c1c" stroke-width="1.6" stroke-dasharray="5,4"/>
    <text x="${pad.left + 4}" y="${(yP90 - 4).toFixed(1)}" font-size="10" font-weight="800" fill="#b91c1c">Ambang P90 (${p90Threshold.toLocaleString('id-ID')} m³/s)</text>
  `;

  // Y ticks (4 garis)
  let yTicks = '';
  for (let i = 0; i <= 3; i++) {
    const val = Math.round(minD + ((maxD - minD) * i) / 3);
    const y = yD(val);
    yTicks += `
      <line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${W - pad.right}" y2="${y.toFixed(1)}" stroke="#e2e8f0" stroke-width="1"/>
      <text x="${pad.left - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-size="10" fill="#475569">${val.toLocaleString('id-ID')}</text>
    `;
  }

  const xTicks = series
    .map(
      (d, i) =>
        `<text x="${xOf(i).toFixed(1)}" y="${H - 10}" text-anchor="middle" font-size="10" font-weight="${
          d.isForecast ? '800' : '500'
        }" fill="${d.isForecast ? '#1d4ed8' : '#475569'}">${d.label}</text>`
    )
    .join('');

  const dots = series
    .map((d, i) => {
      const cx = xOf(i).toFixed(1);
      const cy = yD(d.discharge).toFixed(1);
      const fill = d.isForecast ? '#c2410c' : '#1d4ed8';
      return `<circle cx="${cx}" cy="${cy}" r="3.8" fill="${fill}" stroke="#ffffff" stroke-width="1.4">
                <title>${d.label}: Debit ${d.discharge.toLocaleString('id-ID')} m³/s | Hujan ${d.rainMm} mm</title>
              </circle>`;
    })
    .join('');

  container.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Grafik debit sungai historis dan prediksi 3 hari">
      ${forecastBg}
      ${yTicks}
      ${rainBars}
      ${p90Line}
      <polyline points="${histPts}" fill="none" stroke="#1d4ed8" stroke-width="2.6" stroke-linejoin="round"/>
      <polyline points="${predPts}" fill="none" stroke="#c2410c" stroke-width="2.6" stroke-dasharray="6,4" stroke-linejoin="round"/>
      ${dots}
      ${xTicks}
      <text x="12" y="${pad.top + innerH / 2}" transform="rotate(-90 12 ${pad.top + innerH / 2})" text-anchor="middle" font-size="10" font-weight="700" fill="#475569">m³/s</text>
      <text x="${W - 10}" y="${pad.top + innerH / 2}" transform="rotate(90 ${W - 10} ${pad.top + innerH / 2})" text-anchor="middle" font-size="10" font-weight="700" fill="#0f766e">Hujan (mm)</text>
    </svg>
  `;
}

