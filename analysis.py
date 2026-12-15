"""BIS IS 10500:2012 evaluation engine, statistical analytics, and Matplotlib Agg chart exports."""

from __future__ import annotations

import io
import json
import math
import sqlite3
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

from database import PARAMETER_KEYS

MIN_GROUP_SIZE = 5

NON_DIAGNOSTIC_DISCLAIMER = (
    "Exploratory research and environmental screening only — not a medical diagnosis "
    "and does not establish proof of causation."
)

TESTED_SCOPE_LABEL = (
    "Based on tested parameters only (microbial and heavy-metal tests are not covered)."
)

# Centralized BIS IS 10500:2012 (with current amendments) drinking-water limits.
# Stored in a single config dictionary so every route, validator, and chart reads one source of truth.
BIS_STANDARDS: dict[str, dict[str, Any]] = {
    "ph": {
        "key": "ph",
        "label": "pH",
        "unit": "pH units",
        "acceptable_min": 6.5,
        "acceptable_max": 8.5,
        "permissible_max": None,
        "no_relaxation": True,
        "record_only": False,
        "rule_text": "6.5–8.5 (no relaxation)",
    },
    "tds": {
        "key": "tds",
        "label": "Total Dissolved Solids (TDS)",
        "unit": "mg/L",
        "acceptable_min": None,
        "acceptable_max": 500.0,
        "permissible_max": 2000.0,
        "no_relaxation": False,
        "record_only": False,
        "rule_text": "500 acceptable / 2000 permissible mg/L",
    },
    "total_hardness": {
        "key": "total_hardness",
        "label": "Total Hardness (as CaCO3)",
        "unit": "mg/L",
        "acceptable_min": None,
        "acceptable_max": 200.0,
        "permissible_max": 600.0,
        "no_relaxation": False,
        "record_only": False,
        "rule_text": "200 acceptable / 600 permissible mg/L",
    },
    "calcium": {
        "key": "calcium",
        "label": "Calcium (as Ca)",
        "unit": "mg/L",
        "acceptable_min": None,
        "acceptable_max": 75.0,
        "permissible_max": 200.0,
        "no_relaxation": False,
        "record_only": False,
        "rule_text": "75 acceptable / 200 permissible mg/L",
    },
    "magnesium": {
        "key": "magnesium",
        "label": "Magnesium (as Mg)",
        "unit": "mg/L",
        "acceptable_min": None,
        "acceptable_max": 30.0,
        "permissible_max": 100.0,
        "no_relaxation": False,
        "record_only": False,
        "rule_text": "30 acceptable / 100 permissible mg/L",
    },
    "turbidity": {
        "key": "turbidity",
        "label": "Turbidity",
        "unit": "NTU",
        "acceptable_min": None,
        "acceptable_max": 1.0,
        "permissible_max": 5.0,
        "no_relaxation": False,
        "record_only": False,
        "rule_text": "1 acceptable / 5 permissible NTU",
    },
    "fluoride": {
        "key": "fluoride",
        "label": "Fluoride (as F)",
        "unit": "mg/L",
        "acceptable_min": None,
        "acceptable_max": 1.0,
        "permissible_max": 1.5,
        "no_relaxation": False,
        "record_only": False,
        "rule_text": "1.0 acceptable / 1.5 permissible mg/L",
    },
    "nitrate": {
        "key": "nitrate",
        "label": "Nitrate (as NO3)",
        "unit": "mg/L",
        "acceptable_min": None,
        "acceptable_max": 45.0,
        "permissible_max": None,
        "no_relaxation": True,
        "record_only": False,
        "rule_text": "45 mg/L (no relaxation)",
    },
    "temperature": {
        "key": "temperature",
        "label": "Temperature",
        "unit": "°C",
        "acceptable_min": None,
        "acceptable_max": None,
        "permissible_max": None,
        "no_relaxation": False,
        "record_only": True,
        "rule_text": "Record only (no BIS limit)",
    },
}


def evaluate_parameter(param_key: str, value: float | int | None) -> dict[str, Any]:
    """Evaluate a single parameter measurement against BIS IS 10500:2012.

    Status values:
      - 'not_tested' when value is None/NaN (never labelled 'safe')
      - 'recorded' for record-only parameters (temperature)
      - 'within_acceptable'
      - 'within_permissible'
      - 'breach'
    """
    if param_key not in BIS_STANDARDS:
        raise ValueError(f"Unknown BIS parameter: {param_key}")

    cfg = BIS_STANDARDS[param_key]
    base = {
        "key": param_key,
        "label": cfg["label"],
        "unit": cfg["unit"],
        "rule_text": cfg["rule_text"],
        "acceptable_min": cfg["acceptable_min"],
        "acceptable_max": cfg["acceptable_max"],
        "permissible_max": cfg["permissible_max"],
        "no_relaxation": cfg["no_relaxation"],
        "record_only": cfg["record_only"],
    }

    if value is None or (isinstance(value, float) and math.isnan(value)):
        return {
            **base,
            "value": None,
            "status": "not_tested",
            "status_label": "Not Tested",
            "interpretation": "Parameter not tested in this sample; cannot be assumed safe.",
        }

    num_val = float(value)

    if cfg["record_only"]:
        return {
            **base,
            "value": num_val,
            "status": "recorded",
            "status_label": "Recorded (No BIS Limit)",
            "interpretation": f"Recorded at {num_val:g} {cfg['unit']}. No BIS limit defined.",
        }

    acc_min = cfg["acceptable_min"]
    acc_max = cfg["acceptable_max"]
    perm_max = cfg["permissible_max"]

    # Range check (e.g. pH 6.5 - 8.5 with no relaxation)
    if acc_min is not None and acc_max is not None:
        if acc_min <= num_val <= acc_max:
            return {
                **base,
                "value": num_val,
                "status": "within_acceptable",
                "status_label": "Within Acceptable",
                "interpretation": f"{num_val:g} is within the BIS acceptable range ({acc_min}–{acc_max}).",
            }
        return {
            **base,
            "value": num_val,
            "status": "breach",
            "status_label": "BIS Breach",
            "interpretation": (
                f"{num_val:g} is outside the BIS limit ({acc_min}–{acc_max}, no relaxation). "
                "Recommend accredited lab verification."
            ),
        }

    # Upper-bounded parameter
    if acc_max is not None and num_val <= acc_max:
        return {
            **base,
            "value": num_val,
            "status": "within_acceptable",
            "status_label": "Within Acceptable",
            "interpretation": (
                f"{num_val:g} {cfg['unit']} is within the BIS acceptable limit (≤ {acc_max:g})."
            ),
        }

    if not cfg["no_relaxation"] and perm_max is not None and num_val <= perm_max:
        return {
            **base,
            "value": num_val,
            "status": "within_permissible",
            "status_label": "Within Permissible",
            "interpretation": (
                f"{num_val:g} {cfg['unit']} exceeds the acceptable limit ({acc_max:g}) "
                f"but is within the BIS permissible limit (≤ {perm_max:g}) in absence of an alternate source."
            ),
        }

    limit_desc = f"{acc_max:g}" if cfg["no_relaxation"] else f"{perm_max:g}"
    return {
        **base,
        "value": num_val,
        "status": "breach",
        "status_label": "BIS Breach",
        "interpretation": (
            f"{num_val:g} {cfg['unit']} breaches the BIS limit (> {limit_desc} {cfg['unit']}). "
            "Recommend treatment review and certified laboratory testing."
        ),
    }


def evaluate_sample(sample_row: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a complete water_samples row and attach per-parameter provenance & BIS status."""
    raw_overrides = sample_row.get("parameter_provenance_json") or "{}"
    if isinstance(raw_overrides, str):
        try:
            overrides = json.loads(raw_overrides)
        except json.JSONDecodeError:
            overrides = {}
    elif isinstance(raw_overrides, dict):
        overrides = raw_overrides
    else:
        overrides = {}

    default_prov = sample_row.get("provenance") or "Measured"
    parameters: dict[str, dict[str, Any]] = {}
    breached: list[str] = []
    permissible: list[str] = []
    acceptable: list[str] = []
    not_tested: list[str] = []

    for key in PARAMETER_KEYS:
        res = evaluate_parameter(key, sample_row.get(key))
        if res["status"] == "not_tested":
            res["provenance"] = "Not Tested"
            not_tested.append(key)
        else:
            res["provenance"] = overrides.get(key, default_prov)

        if res["status"] == "breach":
            breached.append(key)
        elif res["status"] == "within_permissible":
            permissible.append(key)
        elif res["status"] == "within_acceptable":
            acceptable.append(key)

        parameters[key] = res

    regulated_tested = len(breached) + len(permissible) + len(acceptable)
    if breached:
        overall_status = "breach"
        overall_label = "BIS Breach"
    elif permissible:
        overall_status = "within_permissible"
        overall_label = "Within Permissible"
    elif acceptable:
        overall_status = "within_acceptable"
        overall_label = "Within Acceptable"
    else:
        overall_status = "not_tested"
        overall_label = "Not Tested"

    return {
        "id": sample_row.get("id"),
        "sample_code": sample_row.get("sample_code"),
        "location_id": sample_row.get("location_id"),
        "city": sample_row.get("city"),
        "locality": sample_row.get("locality"),
        "zone_type": sample_row.get("zone_type"),
        "source_type": sample_row.get("source_type"),
        "sampled_at": sample_row.get("sampled_at"),
        "provenance": default_prov,
        "parameter_provenance_overrides": overrides,
        "is_synthetic": bool(sample_row.get("is_synthetic", 0)),
        "overall_status": overall_status,
        "overall_label": overall_label,
        "tested_regulated_count": regulated_tested,
        "breach_count": len(breached),
        "breached_parameters": breached,
        "permissible_parameters": permissible,
        "not_tested_parameters": not_tested,
        "assessment_scope": TESTED_SCOPE_LABEL,
        "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
        "parameters": parameters,
    }


def _wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Return 95% Wilson score interval (percentages 0-100) for binomial proportion."""
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    denom = 1 + (z**2) / total
    center = (p + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p * (1 - p) + (z**2) / (4 * total)) / total)) / denom
    return (round(max(0.0, (center - margin) * 100), 1), round(min(100.0, (center + margin) * 100), 1))


def _load_samples_df(conn: sqlite3.Connection, city: str | None = None) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    if city:
        rows = conn.execute(
            """
            SELECT ws.*, l.code AS location_code, l.city, l.locality, l.zone_type,
                   l.latitude, l.longitude
            FROM water_samples ws
            JOIN locations l ON l.id = ws.location_id
            WHERE l.city = ?
            ORDER BY ws.sampled_at DESC, ws.id DESC
            """,
            (city,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT ws.*, l.code AS location_code, l.city, l.locality, l.zone_type,
                   l.latitude, l.longitude
            FROM water_samples ws
            JOIN locations l ON l.id = ws.location_id
            ORDER BY ws.sampled_at DESC, ws.id DESC
            """
        ).fetchall()
    evaluated = [evaluate_sample(dict(r)) for r in rows]
    records = []
    for r, ev in zip(rows, evaluated):
        rec = dict(r)
        rec["overall_status"] = ev["overall_status"]
        rec["overall_label"] = ev["overall_label"]
        rec["breach_count"] = ev["breach_count"]
        rec["breached_parameters"] = ev["breached_parameters"]
        records.append(rec)
    return pd.DataFrame(records), evaluated


def _load_surveys_df(conn: sqlite3.Connection, city: str | None = None) -> pd.DataFrame:
    # Intentionally omit raw free-text `observations` from analytics dataframe so it is never exposed.
    if city:
        rows = conn.execute(
            """
            SELECT sr.id, sr.response_code, sr.location_id, sr.age_group, sr.guardian_consent,
                   sr.water_source, sr.treatment, sr.duration, sr.health_categories_json,
                   sr.is_synthetic, sr.submitted_at,
                   l.code AS location_code, l.city, l.locality
            FROM survey_responses sr
            JOIN locations l ON l.id = sr.location_id
            WHERE l.city = ?
            ORDER BY sr.submitted_at DESC, sr.id DESC
            """,
            (city,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT sr.id, sr.response_code, sr.location_id, sr.age_group, sr.guardian_consent,
                   sr.water_source, sr.treatment, sr.duration, sr.health_categories_json,
                   sr.is_synthetic, sr.submitted_at,
                   l.code AS location_code, l.city, l.locality
            FROM survey_responses sr
            JOIN locations l ON l.id = sr.location_id
            ORDER BY sr.submitted_at DESC, sr.id DESC
            """
        ).fetchall()
    records = []
    for r in rows:
        d = dict(r)
        cats = json.loads(d["health_categories_json"])
        d["health_categories"] = cats
        d["has_symptom"] = 0 if (cats == ["None reported"] or not cats) else 1
        records.append(d)
    return pd.DataFrame(records)


def compute_survey_analytics(conn: sqlite3.Connection, city: str | None = None) -> dict[str, Any]:
    """Compare symptom rates by water source and high-TDS/high-hardness areas.

    Suppresses any group with fewer than MIN_GROUP_SIZE (5) responses.
    """
    surveys_df = _load_surveys_df(conn, city=city)
    samples_df, _ = _load_samples_df(conn, city=city)

    if surveys_df.empty:
        return {
            "total_responses": 0,
            "min_group_size": MIN_GROUP_SIZE,
            "by_water_source": [],
            "water_source_test": None,
            "by_mineral_tier": [],
            "mineral_tier_test": None,
            "location_correlation": None,
            "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
        }

    # 1. Symptom rates by water source
    source_groups: list[dict[str, Any]] = []
    contingency_rows: list[list[int]] = []
    contingency_labels: list[str] = []

    for source, grp in surveys_df.groupby("water_source", sort=True):
        n = int(len(grp))
        if n < MIN_GROUP_SIZE:
            source_groups.append(
                {
                    "group": source,
                    "n": n,
                    "suppressed": True,
                    "suppression_note": f"Suppressed (n = {n} < {MIN_GROUP_SIZE})",
                    "symptom_count": None,
                    "symptom_rate_pct": None,
                    "ci_95": None,
                    "top_categories": [],
                }
            )
            continue

        sym_count = int(grp["has_symptom"].sum())
        no_sym_count = n - sym_count
        rate_pct = round((sym_count / n) * 100, 1)
        ci_low, ci_high = _wilson_ci(sym_count, n)
        contingency_rows.append([sym_count, no_sym_count])
        contingency_labels.append(source)

        cat_counts: dict[str, int] = {}
        for cats in grp["health_categories"]:
            for c in cats:
                if c != "None reported":
                    cat_counts[c] = cat_counts.get(c, 0) + 1

        top_cats = [
            {"category": k, "count": v, "rate_pct": round((v / n) * 100, 1)}
            for k, v in sorted(cat_counts.items(), key=lambda x: (-x[1], x[0]))
        ]

        source_groups.append(
            {
                "group": source,
                "n": n,
                "suppressed": False,
                "suppression_note": None,
                "symptom_count": sym_count,
                "symptom_rate_pct": rate_pct,
                "ci_95": [ci_low, ci_high],
                "top_categories": top_cats,
            }
        )

    source_test: dict[str, Any] | None = None
    if len(contingency_rows) >= 2:
        table = np.array(contingency_rows)
        if table.sum() > 0 and np.all(table.sum(axis=0) > 0):
            chi2, p_val, dof, _ = stats.chi2_contingency(table)
            source_test = {
                "test_name": "Chi-square test of independence (non-suppressed water sources)",
                "groups_compared": contingency_labels,
                "statistic": round(float(chi2), 3),
                "dof": int(dof),
                "p_value": round(float(p_val), 4),
                "significant_at_05": bool(p_val < 0.05),
                "note": "Tests whether self-reported symptom prevalence differs across water sources (association only).",
            }

    # 2. High-TDS / High-Hardness area comparison
    # Compute mean TDS & Total Hardness per location from water_samples
    if not samples_df.empty:
        loc_water = (
            samples_df.groupby("location_id")
            .agg(
                mean_tds=("tds", "mean"),
                mean_hardness=("total_hardness", "mean"),
            )
            .reset_index()
        )
        merged = surveys_df.merge(loc_water, on="location_id", how="left")
    else:
        merged = surveys_df.copy()
        merged["mean_tds"] = np.nan
        merged["mean_hardness"] = np.nan

    def _classify_tier(row: pd.Series) -> str:
        tds_val = row.get("mean_tds")
        hard_val = row.get("mean_hardness")
        if pd.isna(tds_val) and pd.isna(hard_val):
            return "Unclassified (Insufficient Water Data)"
        high_tds = not pd.isna(tds_val) and float(tds_val) > 500.0
        high_hard = not pd.isna(hard_val) and float(hard_val) > 200.0
        if high_tds or high_hard:
            return "High TDS / High Hardness Areas (>500 mg/L TDS or >200 mg/L Hardness)"
        return "Acceptable TDS & Hardness Areas (≤500 mg/L TDS and ≤200 mg/L Hardness)"

    merged["mineral_tier"] = merged.apply(_classify_tier, axis=1)

    tier_groups: list[dict[str, Any]] = []
    tier_contingency: list[list[int]] = []
    tier_labels: list[str] = []

    for tier, grp in merged.groupby("mineral_tier", sort=True):
        n = int(len(grp))
        if n < MIN_GROUP_SIZE:
            tier_groups.append(
                {
                    "group": tier,
                    "n": n,
                    "suppressed": True,
                    "suppression_note": f"Suppressed (n = {n} < {MIN_GROUP_SIZE})",
                    "symptom_count": None,
                    "symptom_rate_pct": None,
                    "ci_95": None,
                    "mean_area_tds": None,
                    "mean_area_hardness": None,
                }
            )
            continue

        sym_count = int(grp["has_symptom"].sum())
        no_sym_count = n - sym_count
        rate_pct = round((sym_count / n) * 100, 1)
        ci_low, ci_high = _wilson_ci(sym_count, n)
        if tier != "Unclassified (Insufficient Water Data)":
            tier_contingency.append([sym_count, no_sym_count])
            tier_labels.append(tier)

        mean_tds = grp["mean_tds"].dropna()
        mean_hard = grp["mean_hardness"].dropna()
        tier_groups.append(
            {
                "group": tier,
                "n": n,
                "suppressed": False,
                "suppression_note": None,
                "symptom_count": sym_count,
                "symptom_rate_pct": rate_pct,
                "ci_95": [ci_low, ci_high],
                "mean_area_tds": round(float(mean_tds.mean()), 1) if not mean_tds.empty else None,
                "mean_area_hardness": round(float(mean_hard.mean()), 1) if not mean_hard.empty else None,
            }
        )

    tier_test: dict[str, Any] | None = None
    if len(tier_contingency) == 2:
        table = np.array(tier_contingency)
        odds_ratio, p_val = stats.fisher_exact(table)
        tier_test = {
            "test_name": "Fisher's exact test (High TDS/Hardness vs Acceptable zones)",
            "groups_compared": tier_labels,
            "odds_ratio": round(float(odds_ratio), 3) if not math.isinf(odds_ratio) else None,
            "p_value": round(float(p_val), 4),
            "significant_at_05": bool(p_val < 0.05),
            "note": "Compares symptom prevalence between areas exceeding BIS acceptable TDS/hardness and acceptable areas.",
        }

    # 3. Locality-level Spearman rank correlation (only localities with n >= MIN_GROUP_SIZE)
    loc_corr: dict[str, Any] | None = None
    if not merged.empty:
        loc_stats = (
            merged.groupby(["location_id", "locality", "city"])
            .agg(
                n=("has_symptom", "count"),
                symptom_rate=("has_symptom", "mean"),
                mean_tds=("mean_tds", "first"),
                mean_hardness=("mean_hardness", "first"),
            )
            .reset_index()
        )
        valid_locs = loc_stats[(loc_stats["n"] >= MIN_GROUP_SIZE) & (~loc_stats["mean_tds"].isna())]
        if len(valid_locs) >= 4:
            rho_tds, p_tds = stats.spearmanr(valid_locs["mean_tds"], valid_locs["symptom_rate"])
            rho_hard, p_hard = stats.spearmanr(valid_locs["mean_hardness"], valid_locs["symptom_rate"])
            loc_corr = {
                "locations_included": int(len(valid_locs)),
                "tds_spearman_rho": round(float(rho_tds), 3) if not math.isnan(rho_tds) else None,
                "tds_p_value": round(float(p_tds), 4) if not math.isnan(p_tds) else None,
                "hardness_spearman_rho": round(float(rho_hard), 3) if not math.isnan(rho_hard) else None,
                "hardness_p_value": round(float(p_hard), 4) if not math.isnan(p_hard) else None,
                "note": "Spearman rank correlation across monitored localities with n ≥ 5 survey responses.",
            }

    return {
        "total_responses": int(len(surveys_df)),
        "min_group_size": MIN_GROUP_SIZE,
        "by_water_source": source_groups,
        "water_source_test": source_test,
        "by_mineral_tier": tier_groups,
        "mineral_tier_test": tier_test,
        "location_correlation": loc_corr,
        "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
    }


def get_dashboard_payload(conn: sqlite3.Connection, city: str | None = None) -> dict[str, Any]:
    """Assemble full dynamic payload for /dashboard from SQLite, optionally filtered by district/city."""
    clean_city = city.strip() if city and city.strip() else None
    if clean_city:
        locations = [
            dict(r)
            for r in conn.execute(
                "SELECT id, code, city, locality, zone_type, latitude, longitude, is_synthetic "
                "FROM locations WHERE city = ? ORDER BY city, locality",
                (clean_city,),
            ).fetchall()
        ]
    else:
        locations = [
            dict(r)
            for r in conn.execute(
                "SELECT id, code, city, locality, zone_type, latitude, longitude, is_synthetic "
                "FROM locations ORDER BY city, locality"
            ).fetchall()
        ]
    samples_df, evaluated_samples = _load_samples_df(conn, city=clean_city)
    surveys_df = _load_surveys_df(conn, city=clean_city)

    has_demo_data = any(loc["is_synthetic"] == 1 for loc in locations) or (
        not samples_df.empty and bool((samples_df["is_synthetic"] == 1).any())
    ) or (not surveys_df.empty and bool((surveys_df["is_synthetic"] == 1).any()))

    # Active BIS alerts: most recent sample per location or recent breaches
    eval_by_loc: dict[int, list[dict[str, Any]]] = {}
    for ev in evaluated_samples:
        eval_by_loc.setdefault(int(ev["location_id"]), []).append(ev)

    map_markers: list[dict[str, Any]] = []
    location_comparisons: list[dict[str, Any]] = []
    active_alerts: list[dict[str, Any]] = []

    for loc in locations:
        loc_id = int(loc["id"])
        loc_evals = eval_by_loc.get(loc_id, [])
        latest_eval = loc_evals[0] if loc_evals else None
        loc_samples = samples_df[samples_df["location_id"] == loc_id] if not samples_df.empty else pd.DataFrame()
        loc_survey_count = int((surveys_df["location_id"] == loc_id).sum()) if not surveys_df.empty else 0

        breach_samples = [e for e in loc_evals if e["overall_status"] == "breach"]

        def _col_mean(col: str) -> float | None:
            if loc_samples.empty or col not in loc_samples:
                return None
            ser = loc_samples[col].dropna()
            return round(float(ser.mean()), 2) if not ser.empty else None

        latest_status = latest_eval["overall_status"] if latest_eval else "not_tested"
        latest_label = latest_eval["overall_label"] if latest_eval else "Not Tested"

        map_markers.append(
            {
                "location_id": loc_id,
                "code": loc["code"],
                "city": loc["city"],
                "locality": loc["locality"],
                "zone_type": loc["zone_type"],
                "latitude": loc["latitude"],
                "longitude": loc["longitude"],
                "latest_status": latest_status,
                "latest_label": latest_label,
                "latest_sample_code": latest_eval["sample_code"] if latest_eval else None,
                "latest_sampled_at": latest_eval["sampled_at"] if latest_eval else None,
                "sample_count": len(loc_evals),
                "breach_count": len(breach_samples),
                "survey_count": loc_survey_count,
                "mean_tds": _col_mean("tds"),
                "mean_hardness": _col_mean("total_hardness"),
                "mean_ph": _col_mean("ph"),
                "mean_fluoride": _col_mean("fluoride"),
                "mean_nitrate": _col_mean("nitrate"),
            }
        )

        location_comparisons.append(
            {
                "location_id": loc_id,
                "label": f"{loc['city']} — {loc['locality']}",
                "city": loc["city"],
                "locality": loc["locality"],
                "sample_count": len(loc_evals),
                "breach_count": len(breach_samples),
                "latest_status": latest_status,
                "mean_ph": _col_mean("ph"),
                "mean_tds": _col_mean("tds"),
                "mean_hardness": _col_mean("total_hardness"),
                "mean_turbidity": _col_mean("turbidity"),
                "mean_fluoride": _col_mean("fluoride"),
                "mean_nitrate": _col_mean("nitrate"),
            }
        )

        if latest_eval and latest_eval["overall_status"] == "breach":
            breached_details = [
                {
                    "parameter": BIS_STANDARDS[k]["label"],
                    "value": latest_eval["parameters"][k]["value"],
                    "unit": latest_eval["parameters"][k]["unit"],
                    "rule_text": latest_eval["parameters"][k]["rule_text"],
                }
                for k in latest_eval["breached_parameters"]
            ]
            active_alerts.append(
                {
                    "location_id": loc_id,
                    "city": loc["city"],
                    "locality": loc["locality"],
                    "sample_code": latest_eval["sample_code"],
                    "sampled_at": latest_eval["sampled_at"],
                    "provenance": latest_eval["provenance"],
                    "breached_parameters": breached_details,
                    "assessment_scope": TESTED_SCOPE_LABEL,
                }
            )

    # Historical monthly trends across all cities
    trends: list[dict[str, Any]] = []
    if not samples_df.empty:
        df_t = samples_df.copy()
        df_t["month"] = df_t["sampled_at"].astype(str).str.slice(0, 7)
        grouped = (
            df_t.groupby(["month", "city"], sort=True)
            .agg(
                sample_count=("id", "count"),
                mean_tds=("tds", "mean"),
                mean_hardness=("total_hardness", "mean"),
                mean_ph=("ph", "mean"),
                mean_fluoride=("fluoride", "mean"),
                mean_nitrate=("nitrate", "mean"),
            )
            .reset_index()
        )
        for _, row in grouped.iterrows():
            trends.append(
                {
                    "month": row["month"],
                    "city": row["city"],
                    "sample_count": int(row["sample_count"]),
                    "mean_tds": round(float(row["mean_tds"]), 1) if not pd.isna(row["mean_tds"]) else None,
                    "mean_hardness": round(float(row["mean_hardness"]), 1)
                    if not pd.isna(row["mean_hardness"])
                    else None,
                    "mean_ph": round(float(row["mean_ph"]), 2) if not pd.isna(row["mean_ph"]) else None,
                    "mean_fluoride": round(float(row["mean_fluoride"]), 2)
                    if not pd.isna(row["mean_fluoride"])
                    else None,
                    "mean_nitrate": round(float(row["mean_nitrate"]), 1)
                    if not pd.isna(row["mean_nitrate"])
                    else None,
                }
            )

    survey_analytics = compute_survey_analytics(conn, city=clean_city)

    return {
        "selected_city": clean_city,
        "has_demo_data": has_demo_data,
        "demo_label": "Demo data (synthetic pilot dataset)" if has_demo_data else "Live dataset",
        "kpis": {
            "total_samples": int(len(samples_df)),
            "total_surveys": int(len(surveys_df)),
            "monitored_locations": int(len(locations)),
            "active_alerts": int(len(active_alerts)),
        },
        "map_markers": map_markers,
        "location_comparisons": location_comparisons,
        "historical_trends": trends,
        "active_alerts": active_alerts,
        "survey_analytics": survey_analytics,
        "bis_standards": BIS_STANDARDS,
        "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
    }


def render_chart_png(conn: sqlite3.Connection, chart_name: str, city: str | None = None) -> bytes:
    """Render an exportable PNG chart using Matplotlib Agg backend."""
    payload = get_dashboard_payload(conn, city=city)
    demo_banner = "DEMO DATA (SYNTHETIC)" if payload["has_demo_data"] else "LIVE DATA"

    fig, ax = plt.subplots(figsize=(10, 5.2), dpi=150)
    fig.patch.set_facecolor("#050811")
    ax.set_facecolor("#0b1220")
    ax.tick_params(colors="#cbd5e1")
    ax.xaxis.label.set_color("#e2e8f0")
    ax.yaxis.label.set_color("#e2e8f0")
    ax.title.set_color("#f8fafc")
    for spine in ax.spines.values():
        spine.set_color("#1e293b")

    if chart_name == "location_comparison":
        locs = payload["location_comparisons"]
        labels = [f"{x['locality']}\n({x['city']})" for x in locs]
        tds_vals = [x["mean_tds"] or 0 for x in locs]
        hard_vals = [x["mean_hardness"] or 0 for x in locs]

        x = np.arange(len(labels))
        width = 0.38
        ax.bar(x - width / 2, tds_vals, width, label="Mean TDS (mg/L)", color="#38bdf8")
        ax.bar(x + width / 2, hard_vals, width, label="Mean Hardness (mg/L)", color="#22d3ee")
        ax.axhline(500, color="#fbbf24", linestyle="--", linewidth=1.2, label="BIS TDS Acceptable (500)")
        ax.axhline(200, color="#2dd4bf", linestyle=":", linewidth=1.2, label="BIS Hardness Acceptable (200)")
        ax.set_xticks(x)
        ax.set_xticklabels(labels, rotation=25, ha="right", fontsize=8)
        ax.set_ylabel("Concentration (mg/L)")
        ax.set_title(f"AQUA LINK — Locality Water Quality Comparison [{demo_banner}]", fontsize=11, fontweight="bold")
        ax.legend(fontsize=8, loc="upper right", facecolor="#0b1220", edgecolor="#1e293b", labelcolor="#e2e8f0")
        ax.grid(axis="y", alpha=0.2, color="#64748b")

    elif chart_name == "historical_trends":
        trends = payload["historical_trends"]
        df = pd.DataFrame(trends)
        if not df.empty:
            palette = ["#38bdf8", "#22d3ee", "#a78bfa", "#4ade80"]
            for idx_c, (city, grp) in enumerate(df.groupby("city")):
                grp_sorted = grp.sort_values("month")
                ax.plot(
                    grp_sorted["month"],
                    grp_sorted["mean_tds"],
                    marker="o",
                    linewidth=2,
                    color=palette[idx_c % len(palette)],
                    label=city,
                )
        ax.axhline(500, color="#fbbf24", linestyle="--", linewidth=1.2, label="BIS Acceptable TDS (500 mg/L)")
        ax.axhline(2000, color="#f87171", linestyle="--", linewidth=1.2, label="BIS Permissible TDS (2000 mg/L)")
        ax.set_ylabel("Mean TDS (mg/L)")
        ax.set_xlabel("Month")
        ax.set_title(f"AQUA LINK — Historical TDS Trends by City [{demo_banner}]", fontsize=11, fontweight="bold")
        ax.legend(fontsize=8, facecolor="#0b1220", edgecolor="#1e293b", labelcolor="#e2e8f0")
        ax.grid(alpha=0.2, color="#64748b")

    elif chart_name == "survey_associations":
        groups = [g for g in payload["survey_analytics"]["by_water_source"] if not g["suppressed"]]
        if groups:
            labels = [f"{g['group']}\n(n={g['n']})" for g in groups]
            rates = [g["symptom_rate_pct"] for g in groups]
            bars = ax.bar(labels, rates, color="#38bdf8", width=0.55)
            for bar, rate in zip(bars, rates):
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    bar.get_height() + 1.2,
                    f"{rate}%",
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color="#f8fafc",
                )
        ax.set_ylim(0, 100)
        ax.set_ylabel("Self-Reported Symptom Rate (%)")
        ax.set_title(
            f"AQUA LINK — Exploratory Symptom Rates by Water Source (n ≥ 5) [{demo_banner}]",
            fontsize=10.5,
            fontweight="bold",
        )
        ax.grid(axis="y", alpha=0.2, color="#64748b")
    else:
        plt.close(fig)
        raise ValueError(f"Unknown chart name: {chart_name}")

    fig.text(
        0.5,
        0.01,
        f"{demo_banner} | {TESTED_SCOPE_LABEL} | {NON_DIAGNOSTIC_DISCLAIMER}",
        ha="center",
        fontsize=7,
        color="#94a3b8",
    )
    plt.tight_layout(rect=[0, 0.04, 1, 1])

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


# ----------------------------------------------------------------------
# Dual AI Intelligence Modules (River Tracking & Relocation Predictor)
# ----------------------------------------------------------------------

DAMODAR_BASIN_NODES = [
    {
        "node_id": "DAM-01",
        "name": "Panchet Reservoir (Upstream)",
        "km_from_origin": 0,
        "lat": 23.6765,
        "lon": 86.7460,
        "node_type": "Monitoring Station",
        "zone_context": "Upstream Dam & Reservoir",
        "city_link": None,
        "baseline": {"ph": 7.3, "tds": 210.0, "total_hardness": 115.0, "turbidity": 1.1, "fluoride": 0.42},
    },
    {
        "node_id": "DAM-02",
        "name": "Asansol–Raniganj Stretch",
        "km_from_origin": 38,
        "lat": 23.6210,
        "lon": 87.0320,
        "node_type": "AI-Interpolated Stretch",
        "zone_context": "Coal-Mining & Peri-Urban Belt",
        "city_link": None,
        "baseline": None,
    },
    {
        "node_id": "DAM-03",
        "name": "Durgapur Barrage (City Centre)",
        "km_from_origin": 72,
        "lat": 23.4850,
        "lon": 87.3050,
        "node_type": "Monitoring Station",
        "zone_context": "Industrial & Urban Intake",
        "city_link": "Durgapur",
        "baseline": {"ph": 7.5, "tds": 480.0, "total_hardness": 225.0, "turbidity": 1.8, "fluoride": 0.95},
    },
    {
        "node_id": "DAM-04",
        "name": "Bardhaman Agricultural Plain",
        "km_from_origin": 135,
        "lat": 23.2324,
        "lon": 87.8615,
        "node_type": "AI-Interpolated Stretch",
        "zone_context": "Agricultural Runoff & Canal Diversion",
        "city_link": None,
        "baseline": None,
    },
    {
        "node_id": "DAM-05",
        "name": "Hooghly–Damodar Confluence (Uluberia/Howrah)",
        "km_from_origin": 205,
        "lat": 22.4710,
        "lon": 88.1050,
        "node_type": "Monitoring Station",
        "zone_context": "Tributary Confluence & Tidal Mixing",
        "city_link": "Howrah",
        "baseline": {"ph": 7.4, "tds": 890.0, "total_hardness": 340.0, "turbidity": 3.1, "fluoride": 0.82},
    },
    {
        "node_id": "DAM-06",
        "name": "Haldia Estuarine Outlet",
        "km_from_origin": 255,
        "lat": 22.0550,
        "lon": 88.0950,
        "node_type": "Monitoring Station",
        "zone_context": "Port & Coastal Industrial Zone",
        "city_link": "Haldia",
        "baseline": {"ph": 7.9, "tds": 1680.0, "total_hardness": 510.0, "turbidity": 4.2, "fluoride": 1.05},
    },
]


RIVER_BASINS: dict[str, dict[str, Any]] = {
    "Damodar": {
        "title": "Damodar River Basin (Panchet → Durgapur → Hooghly → Haldia)",
        "nodes": DAMODAR_BASIN_NODES,
    },
    "Hooghly": {
        "title": "Hooghly (Ganga) River Basin (Bally → Kolkata → Shibpur → Haldia)",
        "nodes": [
            {
                "node_id": "HOO-01",
                "name": "Bally–Dakshineswar Stretch",
                "km_from_origin": 0,
                "lat": 22.6487,
                "lon": 88.3401,
                "node_type": "Monitoring Station",
                "zone_context": "Upstream Urban-Industrial Intake",
                "city_link": "Howrah",
                "baseline": {"ph": 7.4, "tds": 490.0, "total_hardness": 210.0, "turbidity": 2.2, "fluoride": 0.78},
            },
            {
                "node_id": "HOO-02",
                "name": "Central Kolkata Riverfront",
                "km_from_origin": 18,
                "lat": 22.5726,
                "lon": 88.3420,
                "node_type": "AI-Interpolated Stretch",
                "zone_context": "Dense Urban & Ferry Corridor",
                "city_link": None,
                "baseline": None,
            },
            {
                "node_id": "HOO-03",
                "name": "Shibpur–Behala Confluence",
                "km_from_origin": 32,
                "lat": 22.5350,
                "lon": 88.3160,
                "node_type": "Monitoring Station",
                "zone_context": "Urban Residential & Port Fringe",
                "city_link": "Kolkata",
                "baseline": {"ph": 7.3, "tds": 560.0, "total_hardness": 245.0, "turbidity": 1.9, "fluoride": 0.85},
            },
            {
                "node_id": "HOO-04",
                "name": "Diamond Harbour Tidal Stretch",
                "km_from_origin": 78,
                "lat": 22.1927,
                "lon": 88.1895,
                "node_type": "AI-Interpolated Stretch",
                "zone_context": "Estuarine Brackish Mixing Zone",
                "city_link": None,
                "baseline": None,
            },
            {
                "node_id": "HOO-05",
                "name": "Haldia Estuarine Mouth",
                "km_from_origin": 115,
                "lat": 22.0550,
                "lon": 88.0950,
                "node_type": "Monitoring Station",
                "zone_context": "Coastal Port & Industrial Belt",
                "city_link": "Haldia",
                "baseline": {"ph": 7.9, "tds": 1680.0, "total_hardness": 510.0, "turbidity": 4.2, "fluoride": 1.05},
            },
        ],
    },
    "Rupnarayan": {
        "title": "Rupnarayan River Basin (Ghatal → Kolaghat → Geonkhali → Haldia)",
        "nodes": [
            {
                "node_id": "RUP-01",
                "name": "Ghatal Upstream Basin",
                "km_from_origin": 0,
                "lat": 22.6680,
                "lon": 87.7190,
                "node_type": "Monitoring Station",
                "zone_context": "Agricultural Floodplain",
                "city_link": None,
                "baseline": {"ph": 7.2, "tds": 340.0, "total_hardness": 165.0, "turbidity": 1.7, "fluoride": 0.62},
            },
            {
                "node_id": "RUP-02",
                "name": "Kolaghat Thermal & Rail Stretch",
                "km_from_origin": 34,
                "lat": 22.4330,
                "lon": 87.8680,
                "node_type": "AI-Interpolated Stretch",
                "zone_context": "Power & Peri-Urban Corridor",
                "city_link": None,
                "baseline": None,
            },
            {
                "node_id": "RUP-03",
                "name": "Geonkhali–Haldia Confluence",
                "km_from_origin": 72,
                "lat": 22.2010,
                "lon": 88.0550,
                "node_type": "Monitoring Station",
                "zone_context": "Tidal Confluence near Haldia",
                "city_link": "Haldia",
                "baseline": {"ph": 7.8, "tds": 1420.0, "total_hardness": 460.0, "turbidity": 3.8, "fluoride": 0.98},
            },
        ],
    },
}


def get_river_intelligence_payload(conn: sqlite3.Connection, river_key: str = "Damodar") -> dict[str, Any]:
    """Build river-basin intelligence with spatial interpolation and anomaly flags."""
    selected_key = river_key if river_key in RIVER_BASINS else "Damodar"
    basin = RIVER_BASINS[selected_key]
    basin_nodes = basin["nodes"]
    samples_df, _ = _load_samples_df(conn)

    # 1. Populate measured station nodes from SQLite city aggregates (or baseline)
    known_x: list[float] = []
    known_params: dict[str, list[float]] = {k: [] for k in ("ph", "tds", "total_hardness", "turbidity", "fluoride")}

    station_metrics: dict[str, dict[str, Any]] = {}
    for node in basin_nodes:
        if node["node_type"] == "Monitoring Station":
            city = node["city_link"]
            vals = dict(node["baseline"])
            sample_n = 0
            if city and not samples_df.empty:
                city_df = samples_df[samples_df["city"] == city]
                if not city_df.empty:
                    sample_n = int(len(city_df))
                    for k in vals:
                        ser = city_df[k].dropna()
                        if not ser.empty:
                            vals[k] = round(float(ser.mean()), 2)
            station_metrics[node["node_id"]] = {"vals": vals, "sample_n": sample_n}
            known_x.append(float(node["km_from_origin"]))
            for k in known_params:
                known_params[k].append(float(vals[k]))

    # 2. Spatial interpolation (numpy.interp) for unmonitored stretches + BIS & anomaly check
    nodes_out: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []

    for node in basin_nodes:
        nid = node["node_id"]
        km = float(node["km_from_origin"])
        if node["node_type"] == "Monitoring Station":
            vals = station_metrics[nid]["vals"]
            sample_n = station_metrics[nid]["sample_n"]
            provenance = "Measured / Aggregated Station"
        else:
            vals = {
                k: round(float(np.interp(km, known_x, known_params[k])), 2)
                for k in known_params
            }
            sample_n = 0
            provenance = "AI Spatial Interpolation"

        eval_res = evaluate_sample(
            {
                "id": nid,
                "sample_code": nid,
                "location_id": 0,
                "city": node["city_link"] or "Damodar Basin",
                "locality": node["name"],
                "zone_type": node["zone_context"],
                "source_type": "Surface Water",
                "sampled_at": "Live Basin State",
                "provenance": "Estimated" if sample_n == 0 else "Measured",
                "is_synthetic": 1,
                **vals,
            }
        )

        # Anomaly / spike check: flag if TDS > 1000 or Turbidity > 3.5 or any BIS breach
        is_anomaly = eval_res["overall_status"] == "breach" or vals["tds"] > 1000 or vals["turbidity"] > 3.5
        if is_anomaly:
            anomalies.append(
                {
                    "node_id": nid,
                    "name": node["name"],
                    "km_from_origin": node["km_from_origin"],
                    "status_label": eval_res["overall_label"],
                    "tds": vals["tds"],
                    "turbidity": vals["turbidity"],
                    "reason": (
                        "BIS limit breach detected"
                        if eval_res["overall_status"] == "breach"
                        else "Elevated salinity / turbidity spike above upstream baseline"
                    ),
                }
            )

        nodes_out.append(
            {
                **node,
                "provenance": provenance,
                "sample_n": sample_n,
                "parameters": vals,
                "overall_status": eval_res["overall_status"],
                "overall_label": eval_res["overall_label"],
                "is_anomaly": is_anomaly,
            }
        )

    return {
        "selected_river": selected_key,
        "available_rivers": list(RIVER_BASINS.keys()),
        "river_name": basin["title"],
        "nodes": nodes_out,
        "anomalies": anomalies,
        "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
    }


def compute_relocation_impact(conn: sqlite3.Connection, origin_id: int, dest_id: int) -> dict[str, Any]:
    """Compute Origin-to-Destination water delta and community-informed adaptation guidance."""
    samples_df, _ = _load_samples_df(conn)
    surveys_df = _load_surveys_df(conn)

    def _loc_profile(loc_id: int) -> dict[str, Any]:
        loc = conn.execute("SELECT id, city, locality, zone_type FROM locations WHERE id = ?", (loc_id,)).fetchone()
        if not loc:
            raise ValueError(f"Unknown location_id: {loc_id}")
        loc_d = dict(loc)
        sub_s = samples_df[samples_df["location_id"] == loc_id] if not samples_df.empty else pd.DataFrame()
        sub_srv = surveys_df[surveys_df["location_id"] == loc_id] if not surveys_df.empty else pd.DataFrame()

        means: dict[str, float | None] = {}
        for k in ("ph", "tds", "total_hardness", "calcium", "magnesium", "fluoride"):
            if not sub_s.empty and k in sub_s:
                ser = sub_s[k].dropna()
                means[k] = round(float(ser.mean()), 2) if not ser.empty else None
            else:
                means[k] = None

        srv_n = int(len(sub_srv))
        sym_rate = round(float(sub_srv["has_symptom"].mean() * 100), 1) if srv_n >= MIN_GROUP_SIZE else None
        return {
            **loc_d,
            "sample_n": int(len(sub_s)),
            "survey_n": srv_n,
            "survey_symptom_rate_pct": sym_rate,
            "means": means,
        }

    origin = _loc_profile(origin_id)
    dest = _loc_profile(dest_id)

    deltas: dict[str, float | None] = {}
    for k in ("ph", "tds", "total_hardness", "calcium", "magnesium", "fluoride"):
        o_v, d_v = origin["means"][k], dest["means"][k]
        deltas[k] = round(d_v - o_v, 2) if (o_v is not None and d_v is not None) else None

    d_hard = deltas["total_hardness"] or 0.0
    d_tds = deltas["tds"] or 0.0

    # 1. Skin & Hair Adaptation Index
    if d_hard >= 150:
        skin_level = "High"
        skin_note = f"Destination hardness increases by +{d_hard:g} mg/L, which commonly requires hair/skin adjustment and may increase dryness."
    elif d_hard >= 50:
        skin_level = "Moderate"
        skin_note = f"Destination hardness increases by +{d_hard:g} mg/L; mild mineral buildup or soap-lathering changes may be noticed."
    else:
        skin_level = "Low"
        skin_note = "Hardness is similar or softer than your origin water; minimal skin/hair adaptation expected."

    # 2. Taste & Palatability
    if d_tds >= 300:
        taste_level = "Noticeably More Mineral-Rich"
        taste_note = f"TDS increases by +{d_tds:g} mg/L; water may taste noticeably saltier or heavier."
    elif d_tds <= -250:
        taste_level = "Softer / Lighter Taste"
        taste_note = f"TDS decreases by {d_tds:g} mg/L; water will likely taste lighter than your origin."
    else:
        taste_level = "Similar Palatability"
        taste_note = "TDS shift is modest; taste profile is broadly comparable to origin water."

    # 3. Household & Utility
    dest_hard = dest["means"]["total_hardness"] or 0.0
    if dest_hard > 300 or (dest["means"]["tds"] or 0.0) > 800:
        util_level = "High Scaling Potential"
        util_note = "Higher hardness/TDS at destination increases kettle scaling and reduces soap lathering."
    elif dest_hard > 180:
        util_level = "Moderate Scaling Potential"
        util_note = "Moderate hardness; periodic descaling of kettles and geysers is advisable."
    else:
        util_level = "Low Scaling Potential"
        util_note = "Low mineral scaling expected on household appliances."

    # 4. Actionable Adaptation Guidance
    guidance: list[str] = []
    if (dest["means"]["tds"] or 0.0) > 500:
        guidance.append("Consider RO/UV filtration for drinking water if municipal/borewell TDS exceeds 500 mg/L.")
    if dest_hard > 200:
        guidance.append("For bathing/hair care in hard-water zones, consider mild chelating shampoos or shower-head sediment/softener filters.")
    if (dest["means"]["fluoride"] or 0.0) > 1.0:
        guidance.append("Destination fluoride is above 1.0 mg/L; verify drinking-water fluoride with an accredited lab if using borewell water.")
    if not guidance:
        guidance.append("Destination water is within BIS acceptable ranges for tested parameters; standard safe storage and periodic checks are sufficient.")

    return {
        "origin": origin,
        "destination": dest,
        "deltas": deltas,
        "dimensions": [
            {"dimension": "Skin & Hair Adaptation", "level": skin_level, "driver": "Total Hardness, Ca, Mg, pH (Δ)", "explanation": skin_note},
            {"dimension": "Taste & Palatability", "level": taste_level, "driver": "TDS shift (Δ)", "explanation": taste_note},
            {"dimension": "Household & Utility", "level": util_level, "driver": "Destination Hardness & TDS", "explanation": util_note},
            {
                "dimension": "Data Confidence",
                "level": f"Origin n={origin['sample_n']} | Dest n={dest['sample_n']}",
                "driver": "Samples & Surveys",
                "explanation": f"Backed by {origin['sample_n']} origin / {dest['sample_n']} destination water samples and {origin['survey_n']} / {dest['survey_n']} survey responses.",
            },
        ],
        "guidance": guidance,
        "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
    }
