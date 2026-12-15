/**
 * Water Analysis controller: metadata, token-protected submission, diagnostic view,
 * searchable sample history, and parameter distribution chart.
 */

let metaConfig = null;
let currentSamples = [];
let currentPage = 1;
const PAGE_SIZE = 10;

function buildParameterInputs(bisStandards, provenanceOptions) {
  const grid = document.getElementById("param-input-grid");
  if (!grid) return;

  grid.innerHTML = Object.values(bisStandards)
    .map((cfg) => {
      const provOpts = provenanceOptions
        .map((p) => `<option value="${escapeHtml(p)}">${escapeHtml(p)}</option>`)
        .join("");
      const unitTxt = cfg.unit ? ` (${cfg.unit})` : "";
      const minAttr = cfg.key === "temperature" ? "-5" : "0";
      const maxAttr = cfg.key === "ph" ? "14" : "100000";
      return `
        <div class="param-item">
          <div class="param-item-head">
            <label for="param-${escapeHtml(cfg.key)}">${escapeHtml(cfg.label)}${escapeHtml(unitTxt)}</label>
            <span class="muted-small">${escapeHtml(cfg.rule_text)}</span>
          </div>
          <div class="param-item-controls">
            <input type="number" step="any" min="${minAttr}" max="${maxAttr}" id="param-${escapeHtml(cfg.key)}" name="${escapeHtml(cfg.key)}" placeholder="Not tested">
            <select id="prov-${escapeHtml(cfg.key)}" aria-label="Provenance override for ${escapeHtml(cfg.label)}">
              <option value="">Default provenance</option>
              ${provOpts}
            </select>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderDiagnostic(sample) {
  const container = document.getElementById("diagnostic-content");
  if (!container || !sample) return;

  const originBadge = sample.is_synthetic
    ? `<span class="badge badge-demo">Demo data</span>`
    : `<span class="badge badge-live">Live submission</span>`;

  const rowsHtml = Object.values(sample.parameters)
    .map((p) => {
      const valDisplay = p.value !== null ? `${escapeHtml(p.value)} ${escapeHtml(p.unit)}` : "—";
      return `
        <tr>
          <td><strong>${escapeHtml(p.label)}</strong><br><small class="muted-small">${escapeHtml(p.rule_text)}</small></td>
          <td class="mono">${valDisplay}</td>
          <td>${statusBadgeHtml(p.status, p.status_label)}</td>
          <td>${escapeHtml(p.provenance)}</td>
          <td>${escapeHtml(p.interpretation)}</td>
        </tr>
      `;
    })
    .join("");

  container.innerHTML = `
    <div class="diagnostic-meta">
      <strong class="mono">${escapeHtml(sample.sample_code)}</strong>
      ${statusBadgeHtml(sample.overall_status, sample.overall_label)}
      ${originBadge}
      <span class="muted-small">${escapeHtml(sample.locality)}, ${escapeHtml(sample.city)} · ${escapeHtml(sample.sampled_at)} · ${escapeHtml(sample.source_type)}</span>
    </div>
    <div class="scope-pill">
      <strong>Screening Scope:</strong> ${escapeHtml(sample.assessment_scope)}
      <br><strong>Default Sample Provenance:</strong> ${escapeHtml(sample.provenance)}
    </div>
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th>Parameter</th>
            <th>Value</th>
            <th>BIS Status</th>
            <th>Provenance</th>
            <th>Interpretation</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    </div>
  `;
}

function renderSampleChart(samples, paramKey) {
  const el = document.getElementById("chart-sample-dist");
  if (!el || typeof Plotly === "undefined") return;

  const cfg = metaConfig && metaConfig.bis_standards[paramKey];
  const filtered = samples.filter((s) => s.parameters[paramKey] && s.parameters[paramKey].value !== null);

  if (!filtered.length) {
    el.innerHTML = `<p class="muted-small">No tested values for ${escapeHtml(paramKey)} in current filter.</p>`;
    return;
  }

  const byCity = {};
  filtered.forEach((s) => {
    byCity[s.city] = byCity[s.city] || [];
    byCity[s.city].push(s.parameters[paramKey].value);
  });

  const traces = Object.entries(byCity).map(([city, vals]) => ({
    y: vals,
    name: city,
    type: "box",
    boxpoints: "all",
    jitter: 0.35,
  }));

  const shapes = [];
  if (cfg && cfg.acceptable_max !== null) {
    shapes.push({
      type: "line",
      xref: "paper",
      x0: 0,
      x1: 1,
      y0: cfg.acceptable_max,
      y1: cfg.acceptable_max,
      line: { color: "#d97706", width: 1.5, dash: "dash" },
    });
  }
  if (cfg && cfg.permissible_max !== null) {
    shapes.push({
      type: "line",
      xref: "paper",
      x0: 0,
      x1: 1,
      y0: cfg.permissible_max,
      y1: cfg.permissible_max,
      line: { color: "#b91c1c", width: 1.5, dash: "dot" },
    });
  }

  Plotly.newPlot(
    el,
    traces,
    {
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "#080e1a",
      font: { color: "#e2e8f0" },
      margin: { t: 20, r: 20, b: 45, l: 55 },
      yaxis: {
        title: cfg ? `${cfg.label} (${cfg.unit})` : paramKey,
        gridcolor: "rgba(148,163,184,0.16)",
      },
      xaxis: { gridcolor: "rgba(148,163,184,0.08)" },
      shapes,
    },
    { responsive: true, displaylogo: false }
  );
}

function renderHistoryTable(samples) {
  const tbody = document.querySelector("#samples-history-table tbody");
  const countEl = document.getElementById("sample-count-label");
  const pageInfoEl = document.getElementById("pagination-info");
  const prevBtn = document.getElementById("prev-page-btn");
  const nextBtn = document.getElementById("next-page-btn");

  const total = samples.length;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  if (currentPage > totalPages) currentPage = totalPages;
  if (currentPage < 1) currentPage = 1;

  const startIdx = (currentPage - 1) * PAGE_SIZE;
  const pageRows = samples.slice(startIdx, startIdx + PAGE_SIZE);

  if (countEl) {
    if (total === 0) {
      countEl.textContent = "Showing 0 evaluated water sample(s) (based on tested parameters only).";
    } else {
      countEl.textContent = `Showing ${startIdx + 1}–${startIdx + pageRows.length} of ${total} evaluated water sample(s) (based on tested parameters only).`;
    }
  }
  if (pageInfoEl) {
    pageInfoEl.textContent = `Page ${currentPage} of ${totalPages}`;
  }
  if (prevBtn) prevBtn.disabled = currentPage <= 1;
  if (nextBtn) nextBtn.disabled = currentPage >= totalPages;

  if (!tbody) return;

  if (!pageRows.length) {
    tbody.innerHTML = `<tr><td colspan="12" class="muted-cell">No matching water samples found.</td></tr>`;
    return;
  }

  const fmtVal = (s, k) => {
    const p = s.parameters[k];
    return p && p.value !== null ? escapeHtml(p.value) : `<span class="muted-small">Not Tested</span>`;
  };

  tbody.innerHTML = pageRows
    .map((s) => {
      const origin = s.is_synthetic ? `<span class="badge badge-demo">Demo</span>` : `<span class="badge badge-live">Live</span>`;
      return `
        <tr>
          <td class="mono">${escapeHtml(s.sample_code)} ${origin}</td>
          <td>${escapeHtml(s.sampled_at)}</td>
          <td>${escapeHtml(s.locality)}, ${escapeHtml(s.city)}</td>
          <td>${escapeHtml(s.source_type)}</td>
          <td>${escapeHtml(s.provenance)}</td>
          <td>${fmtVal(s, "ph")}</td>
          <td>${fmtVal(s, "tds")}</td>
          <td>${fmtVal(s, "total_hardness")}</td>
          <td>${fmtVal(s, "fluoride")}</td>
          <td>${fmtVal(s, "nitrate")}</td>
          <td>${statusBadgeHtml(s.overall_status, s.overall_label)}</td>
          <td><button type="button" class="btn btn-outline btn-sm inspect-btn" data-sample-id="${escapeHtml(s.id)}">Inspect</button></td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll(".inspect-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.getAttribute("data-sample-id");
      try {
        const detail = await apiFetch(`/api/samples/${encodeURIComponent(id)}`);
        renderDiagnostic(detail);
        document.getElementById("diagnostic-panel").scrollIntoView({ behavior: "smooth", block: "nearest" });
      } catch (err) {
        console.error(err);
      }
    });
  });
}

async function fetchSamplesAndRender() {
  currentPage = 1;
  const params = new URLSearchParams();
  const q = document.getElementById("filter-search")?.value.trim() || "";
  const city = document.getElementById("filter-city")?.value || "";
  const status = document.getElementById("filter-status")?.value || "";
  const provenance = document.getElementById("filter-provenance")?.value || "";
  if (q) params.set("q", q);
  if (city) params.set("city", city);
  if (status) params.set("status", status);
  if (provenance) params.set("provenance", provenance);

  const data = await apiFetch(`/api/samples?${params.toString()}`);
  currentSamples = data.samples || [];
  renderHistoryTable(currentSamples);

  const chartParam = document.getElementById("sample-chart-param")?.value || "tds";
  renderSampleChart(currentSamples, chartParam);

  return currentSamples;
}

function showFeedback(el, type, htmlMessage) {
  el.className = `form-feedback show ${type}`;
  el.innerHTML = htmlMessage;
}

document.addEventListener("DOMContentLoaded", async () => {
  try {
    metaConfig = await apiFetch("/api/meta");

    const locSelect = document.getElementById("sample-location");
    locSelect.innerHTML =
      `<option value="">Select locality...</option>` +
      metaConfig.locations
        .map((l) => `<option value="${escapeHtml(l.id)}">${escapeHtml(l.city)} — ${escapeHtml(l.locality)}</option>`)
        .join("");

    const srcSelect = document.getElementById("sample-source");
    srcSelect.innerHTML = metaConfig.options.water_sources
      .map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`)
      .join("");

    const provSelect = document.getElementById("sample-provenance");
    provSelect.innerHTML = metaConfig.options.provenance
      .map((p) => `<option value="${escapeHtml(p)}">${escapeHtml(p)}</option>`)
      .join("");

    const dateInput = document.getElementById("sample-date");
    if (dateInput && !dateInput.value) {
      dateInput.value = new Date().toISOString().slice(0, 10);
    }

    buildParameterInputs(metaConfig.bis_standards, metaConfig.options.provenance);

    const initialSamples = await fetchSamplesAndRender();
    if (initialSamples.length > 0) {
      renderDiagnostic(initialSamples[0]);
    }

    ["filter-search", "filter-city", "filter-status", "filter-provenance"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener("input", fetchSamplesAndRender);
    });

    const prevBtn = document.getElementById("prev-page-btn");
    const nextBtn = document.getElementById("next-page-btn");
    if (prevBtn) {
      prevBtn.addEventListener("click", () => {
        if (currentPage > 1) {
          currentPage -= 1;
          renderHistoryTable(currentSamples);
        }
      });
    }
    if (nextBtn) {
      nextBtn.addEventListener("click", () => {
        const totalPages = Math.max(1, Math.ceil(currentSamples.length / PAGE_SIZE));
        if (currentPage < totalPages) {
          currentPage += 1;
          renderHistoryTable(currentSamples);
        }
      });
    }

    const chartSelect = document.getElementById("sample-chart-param");
    if (chartSelect) {
      chartSelect.addEventListener("change", () => {
        renderSampleChart(currentSamples, chartSelect.value);
      });
    }

    const form = document.getElementById("sample-form");
    const feedback = document.getElementById("sample-form-feedback");

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      feedback.className = "form-feedback";

      const ingestToken = document.getElementById("ingest-token").value.trim();
      const locationId = document.getElementById("sample-location").value;
      const sourceType = document.getElementById("sample-source").value;
      const sampledAt = document.getElementById("sample-date").value;
      const provenance = document.getElementById("sample-provenance").value;
      const notes = document.getElementById("sample-notes").value.trim();

      if (!ingestToken || !locationId || !sourceType || !sampledAt || !provenance) {
        showFeedback(feedback, "error", "Please fill in the access token, locality, source, date, and provenance.");
        return;
      }

      const payload = {
        location_id: Number(locationId),
        source_type: sourceType,
        sampled_at: sampledAt,
        provenance,
        notes,
        parameter_provenance: {},
      };

      let hasAnyValue = false;
      Object.keys(metaConfig.bis_standards).forEach((key) => {
        const inputEl = document.getElementById(`param-${key}`);
        const provEl = document.getElementById(`prov-${key}`);
        const raw = inputEl ? inputEl.value.trim() : "";
        if (raw !== "") {
          payload[key] = Number(raw);
          hasAnyValue = true;
          if (provEl && provEl.value) {
            payload.parameter_provenance[key] = provEl.value;
          }
        }
      });

      if (!hasAnyValue) {
        showFeedback(feedback, "error", "Enter at least one tested water parameter before submitting.");
        return;
      }

      try {
        const result = await apiFetch("/api/samples", {
          method: "POST",
          headers: { "X-Ingest-Token": ingestToken },
          body: JSON.stringify(payload),
        });
        showFeedback(
          feedback,
          "success",
          `Sample <strong>${escapeHtml(result.sample.sample_code)}</strong> saved and evaluated as <strong>${escapeHtml(result.sample.overall_label)}</strong>.`
        );
        renderDiagnostic(result.sample);
        await fetchSamplesAndRender();
      } catch (err) {
        const detailHtml =
          err.details && err.details.length
            ? `<ul>${err.details.map((d) => `<li>${escapeHtml(d)}</li>`).join("")}</ul>`
            : "";
        showFeedback(feedback, "error", `${escapeHtml(err.message)}${detailHtml}`);
      }
    });
  } catch (err) {
    console.error("Water Analysis init error:", err);
  }
});
