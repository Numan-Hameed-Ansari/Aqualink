"""End-to-end tests covering all HTML pages, static assets, and dashboard KPI updates."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app


@pytest.fixture()
def e2e_client(tmp_path: Path):
    db_file = tmp_path / "e2e.db"
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "e2e-test-secret",
            "AQUALINK_DB_PATH": str(db_file),
            "AQUALINK_INGEST_TOKEN": "e2e-ingest-token",
            "RATE_LIMIT_ENABLED": False,
        }
    )
    with app.test_client() as client:
        yield client


def test_all_pages_render_cleanly_without_external_branding(e2e_client) -> None:
    pages = [
        ("/", "Understand Water. Understand Health."),
        ("/dashboard", "Water Quality &amp; Health Awareness Dashboard"),
        ("/water-analysis", "Water Quality Analysis &amp; Sample Registry"),
        ("/survey", "Community Water &amp; Health Awareness Survey"),
    ]
    for path, expected_heading in pages:
        res = e2e_client.get(path)
        assert res.status_code == 200
        html = res.get_data(as_text=True)
        assert expected_heading in html
        assert "Demo data" in html
        assert "aqualink.org" not in html.lower()

    for asset in (
        "/static/css/styles.css",
        "/static/images/aqualink-logo.jpg",
        "/static/js/main.js",
        "/static/js/dashboard.js",
        "/static/js/water_analysis.js",
        "/static/js/survey.js",
    ):
        res = e2e_client.get(asset)
        assert res.status_code == 200


def test_new_sample_and_survey_update_dashboard_kpis(e2e_client) -> None:
    dash_before = e2e_client.get("/api/dashboard").get_json()
    assert dash_before["kpis"]["total_samples"] == 90
    assert dash_before["kpis"]["total_surveys"] == 140
    assert dash_before["kpis"]["monitored_locations"] == 10
    assert dash_before["has_demo_data"] is True

    csrf = e2e_client.get("/api/meta").get_json()["csrf_token"]

    # Submit a new water sample with per-parameter provenance override & untested fields
    sample_res = e2e_client.post(
        "/api/samples",
        json={
            "location_id": 1,
            "source_type": "Municipal Tap",
            "sampled_at": "2026-12-15",
            "provenance": "Measured",
            "parameter_provenance": {"fluoride": "Laboratory-Tested"},
            "ph": 7.3,
            "tds": 380,
            "total_hardness": 155,
            "fluoride": 0.65,
            "notes": "E2E verification sample",
        },
        headers={"X-CSRF-Token": csrf, "X-Ingest-Token": "e2e-ingest-token"},
    )
    assert sample_res.status_code == 201
    created_sample = sample_res.get_json()["sample"]
    assert created_sample["parameters"]["fluoride"]["provenance"] == "Laboratory-Tested"
    assert created_sample["parameters"]["nitrate"]["status"] == "not_tested"
    assert "based on tested parameters only" in created_sample["assessment_scope"].lower()

    # Submit a new survey response with private free text
    survey_res = e2e_client.post(
        "/api/surveys",
        json={
            "consent_given": True,
            "age_group": "18–30",
            "guardian_consent": False,
            "location_id": 1,
            "water_source": "Municipal Tap",
            "treatment": "RO/UV",
            "duration": "1–3 years",
            "health_categories": ["None reported"],
            "observations": "E2E_CONFIDENTIAL_FREE_TEXT",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert survey_res.status_code == 201

    dash_after = e2e_client.get("/api/dashboard").get_json()
    assert dash_after["kpis"]["total_samples"] == 91
    assert dash_after["kpis"]["total_surveys"] == 141
    assert "E2E_CONFIDENTIAL_FREE_TEXT" not in str(dash_after)

    # Searchable history finds the new sample
    search_res = e2e_client.get("/api/samples?q=E2E%20verification").get_json()
    assert search_res["total"] == 1
    assert search_res["samples"][0]["sample_code"] == created_sample["sample_code"]


def test_dashboard_district_filter_isolates_data(e2e_client) -> None:
    kol = e2e_client.get("/api/dashboard?city=Kolkata").get_json()
    assert kol["selected_city"] == "Kolkata"
    assert kol["kpis"]["monitored_locations"] == 3
    assert kol["kpis"]["total_samples"] == 27
    assert all(m["city"] == "Kolkata" for m in kol["map_markers"])
    assert all(t["city"] == "Kolkata" for t in kol["historical_trends"])
    assert all(a["city"] == "Kolkata" for a in kol["active_alerts"])


def test_ai_intelligence_river_and_relocation_endpoints(e2e_client) -> None:
    page = e2e_client.get("/ai-intelligence")
    assert page.status_code == 200
    assert "River-Basin Intelligence" in page.get_data(as_text=True)

    river = e2e_client.get("/api/ai/river").get_json()
    assert len(river["nodes"]) == 6
    assert any(n["provenance"] == "AI Spatial Interpolation" for n in river["nodes"])

    reloc = e2e_client.get("/api/ai/relocation?origin_id=1&dest_id=6").get_json()
    assert len(reloc["dimensions"]) == 4
    assert len(reloc["guidance"]) >= 1

    hw = e2e_client.get("/hardware")
    assert hw.status_code == 200
    assert "Multi-Parameter Water Quality Sonde" in hw.get_data(as_text=True)
