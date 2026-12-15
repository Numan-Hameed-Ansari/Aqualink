/**
 * Dashboard controller: KPIs, Leaflet map, BIS alerts, Plotly charts, and survey statistics.
 */

let dashboardData = null;
let leafletMap = null;
let markerLayer = null;

function markerColor(status) {
  if (status === "within_acceptable") return "#15803d";
  if (status === "within_permissible") return "#d97706";
  if (status === "breach") return "#b91c1c";
  return "#475569";
}

function renderMap(markers) {
  const mapEl = document.getElementById("monitoring-map");
  if (!mapEl || typeof L === "undefined") return;

  if (!leafletMap) {
    leafletMap = L.map("monitoring-map").setView([22.75, 88.0], 8);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(leafletMap);
    markerLayer = L.layerGroup().addTo(leafletMap);
  }
  markerLayer.clearLayers();

  const bounds = [];
  markers.forEach((m) => {
    const color = markerColor(m.latest_status);
    bounds.push([m.latitude, m.longitude]);
    const circle = L.circleMarker([m.latitude, m.longitude], {
      radius: 10,
      color: "#ffffff",
      weight: 2,
      fillColor: color,
      fillOpacity: 0.9,
    }).addTo(markerLayer);

    const popupHtml = `
      <div>
        <strong>${escapeHtml(m.locality)} (${escapeHtml(m.city)})</strong><br>
        Status: <strong>${escapeHtml(m.latest_label)}</strong><br>
        Latest sample: <span class="mono">${escapeHtml(m.latest_sample_code || "—")}</span> (${escapeHtml(m.latest_sampled_at || "—")})<br>
        Samples: ${escapeHtml(m.sample_count)} | Breaches: ${escapeHtml(m.breach_count)} | Surveys: ${escapeHtml(m.survey_count)}<br>
        Mean TDS: ${m.mean_tds !== null ? escapeHtml(m.mean_tds) + " mg/L" : "Not Tested"}<br>
        Mean Hardness: ${m.mean_hardness !== null ? escapeHtml(m.mean_hardness) + " mg/L" : "Not Tested"}
      </div>
    `;
    circle.bindPopup(popupHtml);
  });

  if (bounds.length > 0) {
    leafletMap.fitBounds(bounds, { padding: [25, 25] });
  }
}

function renderAlerts(alerts) {
  const container = document.getElementById("alerts-list");
  if (!container) return;
  if (!alerts.length) {
    container.innerHTML = `<p class="muted-small">No active BIS limit breaches in latest locality readings.</p>`;
    return;
  }
  container.innerHTML = alerts
    .map((a) => {
      const items = a.breached_parameters
        .map(
          (b) =>
            `<li><strong>${escapeHtml(b.parameter)}:</strong> ${escapeHtml(b.value)} ${escapeHtml(b.unit)} (BIS: ${escapeHtml(b.rule_text)})</li>`
        )
        .join("");
      return `
        <div class="alert-item">
          <div class="alert-item-head">
            <strong>${escapeHtml(a.locality)}, ${escapeHtml(a.city)}</strong>
            ${statusBadgeHtml("breach", "BIS Breach")}
          </div>
          <div class="muted-small">
            Sample <span class="mono">${escapeHtml(a.sample_code)}</span> · ${escapeHtml(a.sampled_at)} · Provenance: ${escapeHtml(a.provenance)}
          </div>
          <ul>${items}</ul>
        </div>
      `;
    })
    .join("");
}

function renderLocationComparisonChart(locations, metricKey = "mean_tds") {
  const el = document.getElementById("chart-location-comparison");
  if (!el || typeof Plotly === "undefined") return;

  const meta = {
    mean_tds: { label: "Mean TDS (mg/L)", unit: "mg/L", lines: [{ y: 500, color: "#fbbf24", dash: "dash" }, { y: 2000, color: "#f87171", dash: "dot" }] },
    mean_hardness: { label: "Mean Total Hardness (mg/L)", unit: "mg/L", lines: [{ y: 200, color: "#22d3ee", dash: "dash" }, { y: 600, color: "#f87171", dash: "dot" }] },
    mean_ph: { label: "Mean pH", unit: "pH", lines: [{ y: 6.5, color: "#4ade80", dash: "dash" }, { y: 8.5, color: "#4ade80", dash: "dash" }] },
    mean_fluoride: { label: "Mean Fluoride (mg/L)", unit: "mg/L", lines: [{ y: 1.0, color: "#fbbf24", dash: "dash" }, { y: 1.5, color: "#f87171", dash: "dot" }] },
    mean_nitrate: { label: "Mean Nitrate (mg/L)", unit: "mg/L", lines: [{ y: 45, color: "#f87171", dash: "dash" }] },
  }[metricKey] || { label: "Mean TDS (mg/L)", unit: "mg/L", lines: [] };

  const titleEl = document.getElementById("loc-chart-title");
  if (titleEl) titleEl.textContent = `Locality Comparison (${meta.label})`;

  const labels = locations.map((l) => `${l.locality} (${l.city})`);
  const vals = locations.map((l) => l[metricKey]);

  Plotly.newPlot(
    el,
    [
      {
        x: labels,
        y: vals,
        name: meta.label,
        type: "bar",
        marker: { color: "#38bdf8" },
      },
    ],
    {
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "#080e1a",
      font: { color: "#e2e8f0" },
      margin: { t: 20, r: 20, b: 95, l: 55 },
      yaxis: { title: meta.unit, gridcolor: "rgba(148,163,184,0.16)" },
      xaxis: { tickangle: -25, gridcolor: "rgba(148,163,184,0.08)" },
      shapes: meta.lines.map((ln) => ({
        type: "line",
        xref: "paper",
        x0: 0,
        x1: 1,
        y0: ln.y,
        y1: ln.y,
        line: { color: ln.color, width: 1.5, dash: ln.dash },
      })),
    },
    { responsive: true, displaylogo: false }
  );
}

function renderHistoricalTrends(trends, metricKey) {
  const el = document.getElementById("chart-historical-trends");
  if (!el || typeof Plotly === "undefined") return;

  const cities = [...new Set(trends.map((t) => t.city))];
  const traces = cities.map((city) => {
    const pts = trends.filter((t) => t.city === city).sort((a, b) => a.month.localeCompare(b.month));
    return {
      x: pts.map((p) => p.month),
      y: pts.map((p) => p[metricKey]),
      mode: "lines+markers",
      name: city,
    };
  });

  const metricLabels = {
    mean_tds: "Mean TDS (mg/L)",
    mean_hardness: "Mean Total Hardness (mg/L)",
    mean_ph: "Mean pH",
    mean_fluoride: "Mean Fluoride (mg/L)",
    mean_nitrate: "Mean Nitrate (mg/L)",
  };

  Plotly.newPlot(
    el,
    traces,
    {
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "#080e1a",
      font: { color: "#e2e8f0" },
      margin: { t: 20, r: 20, b: 55, l: 55 },
      yaxis: { title: metricLabels[metricKey] || metricKey, gridcolor: "rgba(148,163,184,0.16)" },
      xaxis: { title: "Month", gridcolor: "rgba(148,163,184,0.08)" },
      legend: { orientation: "h", y: 1.12 },
    },
    { responsive: true, displaylogo: false }
  );
}

function renderSurveyAnalytics(analytics) {
  const sourceChartEl = document.getElementById("chart-survey-source");
  const visibleSources = analytics.by_water_source.filter((g) => !g.suppressed);

  if (sourceChartEl && typeof Plotly !== "undefined") {
    Plotly.newPlot(
      sourceChartEl,
      [
        {
          x: visibleSources.map((g) => `${g.group} (n=${g.n})`),
          y: visibleSources.map((g) => g.symptom_rate_pct),
          type: "bar",
          marker: { color: "#38bdf8" },
          text: visibleSources.map((g) => `${g.symptom_rate_pct}%`),
          textposition: "outside",
        },
      ],
      {
        paper_bgcolor: "rgba(0,0,0,0)",
        plot_bgcolor: "#080e1a",
        font: { color: "#e2e8f0" },
        margin: { t: 20, r: 15, b: 75, l: 48 },
        yaxis: { title: "Symptom Rate (%)", range: [0, 100], gridcolor: "rgba(148,163,184,0.16)" },
        xaxis: { gridcolor: "rgba(148,163,184,0.08)" },
      },
      { responsive: true, displaylogo: false }
    );
  }

  const srcTestEl = document.getElementById("source-test-summary");
  if (srcTestEl) {
    const st = analytics.water_source_test;
    srcTestEl.innerHTML = st
      ? `<strong>${escapeHtml(st.test_name)}:</strong> χ² = ${escapeHtml(st.statistic)} (df=${escapeHtml(st.dof)}), p = ${escapeHtml(st.p_value)}. ${escapeHtml(st.note)}`
      : "Insufficient non-suppressed groups for statistical comparison.";
  }

  const tierBody = document.querySelector("#mineral-tier-table tbody");
  if (tierBody) {
    tierBody.innerHTML = analytics.by_mineral_tier
      .map((t) => {
        if (t.suppressed) {
          return `<tr>
            <td>${escapeHtml(t.group)}</td>
            <td>${escapeHtml(t.n)}</td>
            <td colspan="2" class="muted-small">${escapeHtml(t.suppression_note)}</td>
          </tr>`;
        }
        return `<tr>
          <td><strong>${escapeHtml(t.group)}</strong></td>
          <td>${escapeHtml(t.n)}</td>
          <td>${escapeHtml(t.symptom_rate_pct)}% (${escapeHtml(t.ci_95[0])}–${escapeHtml(t.ci_95[1])}%)</td>
          <td>${t.mean_area_tds ?? "—"} mg/L / ${t.mean_area_hardness ?? "—"} mg/L</td>
        </tr>`;
      })
      .join("");
  }

  const tierTestEl = document.getElementById("tier-test-summary");
  if (tierTestEl) {
    const tt = analytics.mineral_tier_test;
    tierTestEl.innerHTML = tt
      ? `<strong>${escapeHtml(tt.test_name)}:</strong> OR = ${escapeHtml(tt.odds_ratio ?? "—")}, p = ${escapeHtml(tt.p_value)}. ${escapeHtml(tt.note)}`
      : "Insufficient groups for high-TDS/hardness comparison.";
  }

  const corrEl = document.getElementById("location-corr-summary");
  if (corrEl) {
    const lc = analytics.location_correlation;
    corrEl.innerHTML = lc
      ? `<strong>Locality Spearman Rank Correlation (n=${escapeHtml(lc.locations_included)} zones with ≥5 surveys):</strong> TDS ρ = ${escapeHtml(lc.tds_spearman_rho)} (p=${escapeHtml(lc.tds_p_value)}), Hardness ρ = ${escapeHtml(lc.hardness_spearman_rho)} (p=${escapeHtml(lc.hardness_p_value)}).`
      : "Need at least 4 zones with ≥5 surveys for locality correlation.";
  }

  const srcTableBody = document.querySelector("#source-breakdown-table tbody");
  if (srcTableBody) {
    srcTableBody.innerHTML = analytics.by_water_source
      .map((g) => {
        if (g.suppressed) {
          return `<tr>
            <td><strong>${escapeHtml(g.group)}</strong></td>
            <td>${escapeHtml(g.n)}</td>
            <td colspan="3" class="muted-small">${escapeHtml(g.suppression_note)}</td>
          </tr>`;
        }
        const catsText = g.top_categories.length
          ? g.top_categories.map((c) => `${c.category} (${c.count})`).join(", ")
          : "No symptoms reported";
        return `<tr>
          <td><strong>${escapeHtml(g.group)}</strong></td>
          <td>${escapeHtml(g.n)}</td>
          <td>${escapeHtml(g.symptom_rate_pct)}% (${escapeHtml(g.symptom_count)}/${escapeHtml(g.n)})</td>
          <td>${escapeHtml(g.ci_95[0])}–${escapeHtml(g.ci_95[1])}%</td>
          <td>${escapeHtml(catsText)}</td>
        </tr>`;
      })
      .join("");
  }
}

function updateExportLinks(city) {
  const qs = city ? `?city=${encodeURIComponent(city)}` : "";
  const csvBtn = document.getElementById("export-csv-btn");
  const locPng = document.getElementById("export-locations-png-btn");
  const trdPng = document.getElementById("export-trends-png-btn");
  const srvPng = document.getElementById("export-survey-png-btn");
  if (csvBtn) csvBtn.href = `/api/export/samples.csv${qs}`;
  if (locPng) locPng.href = `/api/charts/location_comparison.png${qs}`;
  if (trdPng) trdPng.href = `/api/charts/historical_trends.png${qs}`;
  if (srvPng) srvPng.href = `/api/charts/survey_associations.png${qs}`;
}

async function loadDashboard(city = "") {
  const qs = city ? `?city=${encodeURIComponent(city)}` : "";
  dashboardData = await apiFetch(`/api/dashboard${qs}`);

  const regionLabel = document.getElementById("selected-region-label");
  if (regionLabel) {
    regionLabel.innerHTML = city
      ? `Showing water quality &amp; health insights for: <strong>${escapeHtml(city)}, West Bengal</strong>`
      : `Showing water quality &amp; health insights for: <strong>All Districts (West Bengal)</strong>`;
  }
  updateExportLinks(city);

  document.getElementById("kpi-samples").textContent = dashboardData.kpis.total_samples;
  document.getElementById("kpi-surveys").textContent = dashboardData.kpis.total_surveys;
  document.getElementById("kpi-locations").textContent = dashboardData.kpis.monitored_locations;
  document.getElementById("kpi-alerts").textContent = dashboardData.kpis.active_alerts;

  renderMap(dashboardData.map_markers);
  renderAlerts(dashboardData.active_alerts);
  const trendSelect = document.getElementById("trend-metric-select");
  const activeMetric = trendSelect ? trendSelect.value : "mean_tds";
  renderLocationComparisonChart(dashboardData.location_comparisons, activeMetric);
  renderHistoricalTrends(dashboardData.historical_trends, activeMetric);
  renderSurveyAnalytics(dashboardData.survey_analytics);
}

document.addEventListener("DOMContentLoaded", async () => {
  try {
    const meta = await apiFetch("/api/meta");
    const citySelect = document.getElementById("dashboard-city");
    if (citySelect && meta.locations) {
      const cities = [...new Set(meta.locations.map((l) => l.city))].sort();
      citySelect.innerHTML =
        `<option value="">All Districts (West Bengal)</option>` +
        cities.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
      citySelect.addEventListener("change", () => loadDashboard(citySelect.value));
    }

    const resetBtn = document.getElementById("dashboard-reset-filter");
    if (resetBtn && citySelect) {
      resetBtn.addEventListener("click", () => {
        citySelect.value = "";
        loadDashboard("");
      });
    }

    const trendSelect = document.getElementById("trend-metric-select");
    if (trendSelect) {
      trendSelect.addEventListener("change", () => {
        if (dashboardData) {
          renderLocationComparisonChart(dashboardData.location_comparisons, trendSelect.value);
          renderHistoricalTrends(dashboardData.historical_trends, trendSelect.value);
        }
      });
    }

    await loadDashboard("");
  } catch (err) {
    console.error("Dashboard load error:", err);
  }
});
