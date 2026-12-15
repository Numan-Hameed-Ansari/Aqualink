/**
 * Community Survey controller: Under-18 guardian consent toggle, 'None reported' mutual exclusivity,
 * client/server validation, submission, and aggregated summary display (zero raw text).
 */

function renderLiveSummary(data) {
  const container = document.getElementById("survey-live-summary");
  if (!container) return;

  const analytics = data.analytics;
  const cityList = (data.by_city || [])
    .map((c) => `<li><strong>${escapeHtml(c.city)}:</strong> ${escapeHtml(c.count)} responses</li>`)
    .join("");

  const sourceRows = (analytics.by_water_source || [])
    .map((g) => {
      if (g.suppressed) {
        return `<tr><td>${escapeHtml(g.group)}</td><td>${escapeHtml(g.n)}</td><td class="muted-small">${escapeHtml(g.suppression_note)}</td></tr>`;
      }
      return `<tr><td>${escapeHtml(g.group)}</td><td>${escapeHtml(g.n)}</td><td>${escapeHtml(g.symptom_rate_pct)}%</td></tr>`;
    })
    .join("");

  container.innerHTML = `
    <div class="snapshot-grid">
      <div class="snapshot-item">
        <span class="snapshot-label">Total Responses</span>
        <strong class="snapshot-value">${escapeHtml(analytics.total_responses)}</strong>
      </div>
      <div class="snapshot-item">
        <span class="snapshot-label">Suppression Threshold</span>
        <strong class="snapshot-value">n &lt; ${escapeHtml(analytics.min_group_size)}</strong>
      </div>
    </div>
    <h3>Responses by Pilot City</h3>
    <ul>${cityList}</ul>
    <h3 class="mt-md">Symptom Rate by Water Source</h3>
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr><th>Water Source</th><th>n</th><th>Rate</th></tr>
        </thead>
        <tbody>${sourceRows}</tbody>
      </table>
    </div>
    <p class="muted-small mt-md">${escapeHtml(analytics.disclaimer)}</p>
  `;
}

function showSurveyFeedback(el, type, htmlMsg) {
  el.className = `form-feedback show ${type}`;
  el.innerHTML = htmlMsg;
}

document.addEventListener("DOMContentLoaded", async () => {
  try {
    const meta = await apiFetch("/api/meta");

    const ageSel = document.getElementById("survey-age");
    ageSel.innerHTML =
      `<option value="">Select age group...</option>` +
      meta.options.age_groups.map((a) => `<option value="${escapeHtml(a)}">${escapeHtml(a)}</option>`).join("");

    const locSel = document.getElementById("survey-location");
    locSel.innerHTML =
      `<option value="">Select monitored locality...</option>` +
      meta.locations
        .map((l) => `<option value="${escapeHtml(l.id)}">${escapeHtml(l.city)} — ${escapeHtml(l.locality)}</option>`)
        .join("");

    const srcSel = document.getElementById("survey-source");
    srcSel.innerHTML =
      `<option value="">Select source...</option>` +
      meta.options.water_sources.map((s) => `<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join("");

    const trtSel = document.getElementById("survey-treatment");
    trtSel.innerHTML =
      `<option value="">Select treatment...</option>` +
      meta.options.treatments.map((t) => `<option value="${escapeHtml(t)}">${escapeHtml(t)}</option>`).join("");

    const durSel = document.getElementById("survey-duration");
    durSel.innerHTML =
      `<option value="">Select duration...</option>` +
      meta.options.durations.map((d) => `<option value="${escapeHtml(d)}">${escapeHtml(d)}</option>`).join("");

    const catGrid = document.getElementById("health-categories-grid");
    catGrid.innerHTML = meta.options.health_categories
      .map(
        (c) => `
      <label class="checkbox-card">
        <input type="checkbox" name="health_categories" value="${escapeHtml(c)}">
        <span>${escapeHtml(c)}</span>
      </label>
    `
      )
      .join("");

    // Conditional Under-18 guardian consent
    const guardianWrap = document.getElementById("guardian-consent-wrap");
    const guardianBox = document.getElementById("guardian-consent");
    ageSel.addEventListener("change", () => {
      const isMinor = ageSel.value === "Under 18";
      guardianWrap.classList.toggle("hidden", !isMinor);
      guardianBox.required = isMinor;
      if (!isMinor) guardianBox.checked = false;
    });

    // Mutual exclusivity for "None reported"
    const catInputs = [...catGrid.querySelectorAll('input[name="health_categories"]')];
    catInputs.forEach((cb) => {
      cb.addEventListener("change", () => {
        if (cb.value === "None reported" && cb.checked) {
          catInputs.forEach((other) => {
            if (other !== cb) other.checked = false;
          });
        } else if (cb.value !== "None reported" && cb.checked) {
          const noneBox = catInputs.find((x) => x.value === "None reported");
          if (noneBox) noneBox.checked = false;
        }
      });
    });

    const refreshSummary = async () => {
      const summary = await apiFetch("/api/surveys");
      renderLiveSummary(summary);
    };
    await refreshSummary();

    const form = document.getElementById("survey-form");
    const feedback = document.getElementById("survey-form-feedback");

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      feedback.className = "form-feedback";

      const ageGroup = ageSel.value;
      const locationId = locSel.value;
      const waterSource = srcSel.value;
      const treatment = trtSel.value;
      const duration = durSel.value;
      const guardianConsent = guardianBox.checked;
      const consentGiven = document.getElementById("survey-consent").checked;
      const observations = document.getElementById("survey-observations").value.trim();
      const selectedCats = catInputs.filter((c) => c.checked).map((c) => c.value);

      if (!ageGroup || !locationId || !waterSource || !treatment || !duration) {
        showSurveyFeedback(feedback, "error", "Please complete all required dropdown selections.");
        return;
      }
      if (ageGroup === "Under 18" && !guardianConsent) {
        showSurveyFeedback(feedback, "error", "Parent or guardian consent confirmation is required for Under 18.");
        return;
      }
      if (!selectedCats.length) {
        showSurveyFeedback(feedback, "error", "Select at least one health category or 'None reported'.");
        return;
      }
      if (!consentGiven) {
        showSurveyFeedback(feedback, "error", "Please confirm voluntary informed consent before submitting.");
        return;
      }

      try {
        const res = await apiFetch("/api/surveys", {
          method: "POST",
          body: JSON.stringify({
            age_group: ageGroup,
            guardian_consent: guardianConsent,
            consent_given: consentGiven,
            location_id: Number(locationId),
            water_source: waterSource,
            treatment,
            duration,
            health_categories: selectedCats,
            observations,
          }),
        });
        showSurveyFeedback(
          feedback,
          "success",
          `${escapeHtml(res.message)} Reference ID: <span class="mono">${escapeHtml(res.response_code)}</span>.`
        );
        form.reset();
        guardianWrap.classList.add("hidden");
        await refreshSummary();
      } catch (err) {
        const detailHtml =
          err.details && err.details.length
            ? `<ul>${err.details.map((d) => `<li>${escapeHtml(d)}</li>`).join("")}</ul>`
            : "";
        showSurveyFeedback(feedback, "error", `${escapeHtml(err.message)}${detailHtml}`);
      }
    });
  } catch (err) {
    console.error("Survey init error:", err);
  }
});
