"""API validation, CSRF, ingest token, privacy, and rate-limiting tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app


@pytest.fixture()
def client(tmp_path: Path):
    db_file = tmp_path / "api_test.db"
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key",
            "AQUALINK_DB_PATH": str(db_file),
            "AQUALINK_INGEST_TOKEN": "test-ingest-token",
            "RATE_LIMIT_ENABLED": True,
            "RATE_LIMIT_WRITE_PER_MIN": 10,
            "RATE_LIMIT_READ_PER_MIN": 100,
        }
    )
    with app.test_client() as test_client:
        yield test_client


def _get_csrf(client) -> str:
    res = client.get("/api/meta")
    assert res.status_code == 200
    return res.get_json()["csrf_token"]


def test_sample_submission_requires_csrf_and_token(client) -> None:
    payload = {
        "location_id": 1,
        "source_type": "Municipal Tap",
        "sampled_at": "2026-12-10",
        "provenance": "Measured",
        "ph": 7.2,
        "tds": 410,
    }
    # Missing CSRF -> 403
    res = client.post("/api/samples", json=payload)
    assert res.status_code == 403

    csrf = _get_csrf(client)
    # Missing ingest token -> 401
    res = client.post("/api/samples", json=payload, headers={"X-CSRF-Token": csrf})
    assert res.status_code == 401

    # Valid CSRF + valid ingest token -> 201
    res = client.post(
        "/api/samples",
        json=payload,
        headers={"X-CSRF-Token": csrf, "X-Ingest-Token": "test-ingest-token"},
    )
    assert res.status_code == 201
    body = res.get_json()
    assert body["sample"]["overall_status"] == "within_acceptable"
    assert body["sample"]["is_synthetic"] is False
    assert body["sample"]["parameters"]["fluoride"]["status"] == "not_tested"


def test_survey_under18_and_none_reported_rules_and_no_pii_leak(client) -> None:
    csrf = _get_csrf(client)

    # Under 18 without guardian_consent -> 400
    bad_minor = {
        "consent_given": True,
        "age_group": "Under 18",
        "guardian_consent": False,
        "location_id": 1,
        "water_source": "Municipal Tap",
        "treatment": "None",
        "duration": "1–3 years",
        "health_categories": ["Skin"],
        "observations": "PRIVATE_SHOULD_NEVER_BE_PUBLIC",
    }
    res = client.post("/api/surveys", json=bad_minor, headers={"X-CSRF-Token": csrf})
    assert res.status_code == 400

    # 'None reported' combined with another category -> 400
    bad_cats = {
        **bad_minor,
        "age_group": "18–30",
        "health_categories": ["None reported", "Gastrointestinal"],
    }
    res = client.post("/api/surveys", json=bad_cats, headers={"X-CSRF-Token": csrf})
    assert res.status_code == 400

    # Valid Under 18 with guardian consent -> 201
    good_minor = {**bad_minor, "guardian_consent": True}
    res = client.post("/api/surveys", json=good_minor, headers={"X-CSRF-Token": csrf})
    assert res.status_code == 201

    # Verify raw observations text is NEVER exposed in public survey or dashboard endpoints
    srv_get = client.get("/api/surveys")
    assert "PRIVATE_SHOULD_NEVER_BE_PUBLIC" not in srv_get.get_data(as_text=True)
    dash_get = client.get("/api/dashboard")
    assert "PRIVATE_SHOULD_NEVER_BE_PUBLIC" not in dash_get.get_data(as_text=True)


def test_rate_limiting_returns_429(client) -> None:
    csrf = _get_csrf(client)
    valid_survey = {
        "consent_given": True,
        "age_group": "31–45",
        "guardian_consent": False,
        "location_id": 1,
        "water_source": "Municipal Tap",
        "treatment": "Boiling",
        "duration": "3+ years",
        "health_categories": ["None reported"],
    }
    statuses = []
    for _ in range(12):
        r = client.post("/api/surveys", json=valid_survey, headers={"X-CSRF-Token": csrf})
        statuses.append(r.status_code)
    assert 429 in statuses


def test_png_and_csv_exports(client) -> None:
    for chart in ("location_comparison", "historical_trends", "survey_associations"):
        res = client.get(f"/api/charts/{chart}.png")
        assert res.status_code == 200
        assert res.mimetype == "image/png"
        assert res.data[:8] == b"\x89PNG\r\n\x1a\n"

    csv_res = client.get("/api/export/samples.csv")
    assert csv_res.status_code == 200
    text = csv_res.get_data(as_text=True)
    assert "Demo data included" in text
    assert "Based on tested parameters only" in text
