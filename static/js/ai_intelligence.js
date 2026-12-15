/**
 * Dual AI Intelligence controller:
 * 1) Damodar River-Basin map, AI-interpolated stretches, and anomaly alerts
 * 2) Relocation Water-Impact & Adaptation Predictor (From -> To)
 */

let riverMap = null;
let riverLayer = null;

function statusColor(status) {
  if (status === "within_acceptable") return "#15803d";
  if (status === "within_permissible") return "#d97706";
  if (status === "breach") return "#b91c1c";
  return "#475569";
}

function renderRiverModule(data) {
  const sub = document.getElementById("river-subtitle");
  if (sub) sub.textContent = data.river_name;

  const mapEl = document.getElementById("river-map");
  if (mapEl && typeof L !== "undefined") {
    if (!riverMap) {
      riverMap = L.map("river-map").setView([22.9, 87.6], 8);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 18,
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(riverMap);
      riverLayer = L.layerGroup().addTo(riverMap);
    }
    riverLayer.clearLayers();

    const coords = data.nodes.map((n) => [n.lat, n.lon]);
    L.polyline(coords, { color: "#38bdf8", weight: 4, opacity: 0.85 }).addTo(riverLayer);

    data.nodes.forEach((n) => {
      const marker = L.circleMarker([n.lat, n.lon], {
        radius: n.node_type === "Monitoring Station" ? 10 : 8,
        color: "#ffffff",
        weight: 2,
        fillColor: statusColor(n.overall_status),
        fillOpacity: 0.92,
      }).addTo(riverLayer);

      marker.bindPopup(`
        <div>
          <strong>${escapeHtml(n.name)}</strong> (${escapeHtml(n.km_from_origin)} km)<br>
          <em>${escapeHtml(n.provenance)}</em><br>
          Status: <strong>${escapeHtml(n.overall_label)}</strong><br>
          pH: ${escapeHtml(n.parameters.ph)} | TDS: ${escapeHtml(n.parameters.tds)} mg/L<br>
          Hardness: ${escapeHtml(n.parameters.total_hardness)} mg/L | Turbidity: ${escapeHtml(n.parameters.turbidity)} NTU
        </div>
      `);
    });
    if (coords.length) riverMap.fitBounds(coords, { padding: [25, 25] });
  }

  const anomEl = document.getElementById("river-anomalies");
  if (anomEl) {
    if (!data.anomalies.length) {
      anomEl.innerHTML = `<p class="muted-small">No pollution spikes or BIS breaches detected along the basin.</p>`;
    } else {
      anomEl.innerHTML = data.anomalies
        .map(
          (a) => `
          <div class="alert-item">
            <div class="alert-item-head">
              <strong>${escapeHtml(a.name)} (${escapeHtml(a.km_from_origin)} km)</strong>
              ${statusBadgeHtml("breach", a.status_label)}
            </div>
            <div class="muted-small">${escapeHtml(a.reason)} · TDS: ${escapeHtml(a.tds)} mg/L · Turbidity: ${escapeHtml(a.turbidity)} NTU</div>
          </div>
        `
        )
        .join("");
    }
  }

  const tbody = document.querySelector("#river-nodes-table tbody");
  if (tbody) {
    tbody.innerHTML = data.nodes
      .map(
        (n) => `
        <tr>
          <td><strong>${escapeHtml(n.name)}</strong><br><small class="muted-small">${escapeHtml(n.zone_context)}</small></td>
          <td class="mono">${escapeHtml(n.km_from_origin)} km</td>
          <td>${escapeHtml(n.provenance)}</td>
          <td>${escapeHtml(n.parameters.ph)}</td>
          <td>${escapeHtml(n.parameters.tds)} mg/L</td>
          <td>${escapeHtml(n.parameters.total_hardness)} mg/L</td>
          <td>${escapeHtml(n.parameters.turbidity)} NTU</td>
          <td>${escapeHtml(n.parameters.fluoride)} mg/L</td>
          <td>${statusBadgeHtml(n.overall_status, n.overall_label)}</td>
        </tr>
      `
      )
      .join("");
  }
}

function renderRelocationResult(data) {
  const chartEl = document.getElementById("chart-relocation");
  if (chartEl && typeof Plotly !== "undefined") {
    const keys = ["tds", "total_hardness", "calcium", "magnesium"];
    const labels = ["TDS", "Total Hardness", "Calcium", "Magnesium"];
    Plotly.newPlot(
      chartEl,
      [
        {
          x: labels,
          y: keys.map((k) => data.origin.means[k] ?? 0),
          name: `From: ${data.origin.locality}`,
          type: "bar",
          marker: { color: "#94a3b8" },
        },
        {
          x: labels,
          y: keys.map((k) => data.destination.means[k] ?? 0),
          name: `To: ${data.destination.locality}`,
          type: "bar",
          marker: { color: "#38bdf8" },
        },
      ],
      {
        barmode: "group",
        paper_bgcolor: "rgba(0,0,0,0)",
        plot_bgcolor: "#080e1a",
        font: { color: "#e2e8f0" },
        margin: { t: 20, r: 15, b: 45, l: 50 },
        yaxis: { title: "mg/L", gridcolor: "rgba(148,163,184,0.16)" },
        legend: { orientation: "h", y: 1.15 },
      },
      { responsive: true, displaylogo: false }
    );
  }

  const tbody = document.querySelector("#relocation-dimensions-table tbody");
  if (tbody) {
    tbody.innerHTML = data.dimensions
      .map(
        (d) => `
        <tr>
          <td><strong>${escapeHtml(d.dimension)}</strong></td>
          <td><span class="badge badge-live">${escapeHtml(d.level)}</span></td>
          <td>${escapeHtml(d.driver)}</td>
          <td>${escapeHtml(d.explanation)}</td>
        </tr>
      `
      )
      .join("");
  }

  const listEl = document.getElementById("relocation-guidance-list");
  if (listEl) {
    listEl.innerHTML = data.guidance.map((g) => `<li>${escapeHtml(g)}</li>`).join("");
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  try {
    const riverSelect = document.getElementById("river-select");
    const loadRiver = async (riverKey) => {
      const riverData = await apiFetch(`/api/ai/river?river=${encodeURIComponent(riverKey)}`);
      renderRiverModule(riverData);
    };

    const [riverData, meta] = await Promise.all([apiFetch("/api/ai/river?river=Damodar"), apiFetch("/api/meta")]);
    renderRiverModule(riverData);

    if (riverSelect) {
      riverSelect.addEventListener("change", () => loadRiver(riverSelect.value));
    }

    const origSel = document.getElementById("origin-select");
    const destSel = document.getElementById("dest-select");
    const optsHtml = meta.locations
      .map((l) => `<option value="${escapeHtml(l.id)}">${escapeHtml(l.city)} — ${escapeHtml(l.locality)}</option>`)
      .join("");
    origSel.innerHTML = optsHtml;
    destSel.innerHTML = optsHtml;
    if (meta.locations.length > 5) {
      origSel.selectedIndex = 0; // Kolkata Salt Lake
      destSel.selectedIndex = 5; // Haldia Durgachak
    }

    const runPredict = async () => {
      const res = await apiFetch(
        `/api/ai/relocation?origin_id=${encodeURIComponent(origSel.value)}&dest_id=${encodeURIComponent(destSel.value)}`
      );
      renderRelocationResult(res);
    };

    document.getElementById("predict-relocation-btn").addEventListener("click", runPredict);
    await runPredict();
  } catch (err) {
    console.error("AI Intelligence init error:", err);
  }
});
