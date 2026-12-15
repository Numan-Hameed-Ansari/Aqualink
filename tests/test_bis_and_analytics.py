"""Pytest suite for BIS IS 10500:2012 boundary logic, analytics suppression, and security."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from analysis import (
    MIN_GROUP_SIZE,
    TESTED_SCOPE_LABEL,
    compute_survey_analytics,
    evaluate_parameter,
    evaluate_sample,
)
from database import get_connection, init_schema, seed_database


@pytest.mark.parametrize(
    "param,value,expected_status",
    [
        # pH: 6.5 - 8.5, no relaxation
        ("ph", 6.49, "breach"),
        ("ph", 6.5, "within_acceptable"),
        ("ph", 7.4, "within_acceptable"),
        ("ph", 8.5, "within_acceptable"),
        ("ph", 8.51, "breach"),
        ("ph", None, "not_tested"),
        # TDS: 500 acceptable / 2000 permissible
        ("tds", 0.0, "within_acceptable"),
        ("tds", 500.0, "within_acceptable"),
        ("tds", 500.01, "within_permissible"),
        ("tds", 2000.0, "within_permissible"),
        ("tds", 2000.01, "breach"),
        ("tds", None, "not_tested"),
        # Total hardness: 200 acceptable / 600 permissible
        ("total_hardness", 200.0, "within_acceptable"),
        ("total_hardness", 200.01, "within_permissible"),
        ("total_hardness", 600.0, "within_permissible"),
        ("total_hardness", 600.01, "breach"),
        ("total_hardness", None, "not_tested"),
        # Calcium: 75 acceptable / 200 permissible
        ("calcium", 75.0, "within_acceptable"),
        ("calcium", 75.01, "within_permissible"),
        ("calcium", 200.0, "within_permissible"),
        ("calcium", 200.01, "breach"),
        ("calcium", None, "not_tested"),
        # Magnesium: 30 acceptable / 100 permissible
        ("magnesium", 30.0, "within_acceptable"),
        ("magnesium", 30.01, "within_permissible"),
        ("magnesium", 100.0, "within_permissible"),
        ("magnesium", 100.01, "breach"),
        ("magnesium", None, "not_tested"),
        # Turbidity: 1 acceptable / 5 permissible
        ("turbidity", 1.0, "within_acceptable"),
        ("turbidity", 1.01, "within_permissible"),
        ("turbidity", 5.0, "within_permissible"),
        ("turbidity", 5.01, "breach"),
        ("turbidity", None, "not_tested"),
        # Fluoride: 1.0 acceptable / 1.5 permissible
        ("fluoride", 1.0, "within_acceptable"),
        ("fluoride", 1.01, "within_permissible"),
        ("fluoride", 1.5, "within_permissible"),
        ("fluoride", 1.51, "breach"),
        ("fluoride", None, "not_tested"),
        # Nitrate: 45 acceptable, no relaxation
        ("nitrate", 45.0, "within_acceptable"),
        ("nitrate", 45.01, "breach"),
        ("nitrate", None, "not_tested"),
        # Temperature: record only
        ("temperature", 28.4, "recorded"),
        ("temperature", None, "not_tested"),
    ],
)
def test_bis_exact_boundaries(param: str, value: float | None, expected_status: str) -> None:
    result = evaluate_parameter(param, value)
    assert result["status"] == expected_status
    if value is None:
        assert "safe" not in result["status_label"].lower()


def test_sample_provenance_overrides_and_tested_scope() -> None:
    sample = {
        "id": 1,
        "sample_code": "TEST-001",
        "location_id": 1,
        "city": "Kolkata",
        "locality": "Salt Lake Sector V",
        "zone_type": "Urban",
        "source_type": "Municipal Tap",
        "sampled_at": "2026-11-01",
        "provenance": "Measured",
        "parameter_provenance_json": json.dumps(
            {"fluoride": "Laboratory-Tested", "total_hardness": "Estimated"}
        ),
        "ph": 7.2,
        "tds": 480.0,
        "total_hardness": 220.0,
        "calcium": None,
        "magnesium": None,
        "turbidity": 0.8,
        "fluoride": 1.1,
        "nitrate": None,
        "temperature": 26.5,
        "is_synthetic": 1,
    }
    ev = evaluate_sample(sample)
    assert ev["overall_status"] == "within_permissible"
    assert ev["assessment_scope"] == TESTED_SCOPE_LABEL
    assert ev["parameters"]["ph"]["provenance"] == "Measured"
    assert ev["parameters"]["fluoride"]["provenance"] == "Laboratory-Tested"
    assert ev["parameters"]["total_hardness"]["provenance"] == "Estimated"
    assert ev["parameters"]["calcium"]["status"] == "not_tested"
    assert ev["parameters"]["calcium"]["provenance"] == "Not Tested"
    assert ev["parameters"]["nitrate"]["status"] == "not_tested"


def test_survey_suppression_below_five(tmp_path: Path) -> None:
    db_file = tmp_path / "test_aqualink.db"
    conn = get_connection(str(db_file))
    init_schema(conn)
    seed_database(conn, force=True)

    analytics = compute_survey_analytics(conn)
    conn.close()

    assert analytics["min_group_size"] == MIN_GROUP_SIZE == 5
    by_source = {g["group"]: g for g in analytics["by_water_source"]}
    # Surface Water was seeded with n=3 (< 5) so it must be suppressed
    assert "Surface Water" in by_source
    assert by_source["Surface Water"]["n"] == 3
    assert by_source["Surface Water"]["suppressed"] is True
    assert by_source["Surface Water"]["symptom_rate_pct"] is None
    assert by_source["Surface Water"]["symptom_count"] is None

    # Municipal Tap has >= 5 responses so it must not be suppressed
    assert by_source["Municipal Tap"]["suppressed"] is False
    assert by_source["Municipal Tap"]["n"] >= 5
    assert by_source["Municipal Tap"]["symptom_rate_pct"] is not None
