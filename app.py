"""AQUA LINK Flask application — REST JSON APIs, page routes, security, and exports."""

from __future__ import annotations

import csv
import hmac
import io
import json
import math
import os
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from functools import wraps
from typing import Any

from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    g,
    jsonify,
    render_template,
    request,
    session,
)

from analysis import (
    BIS_STANDARDS,
    NON_DIAGNOSTIC_DISCLAIMER,
    TESTED_SCOPE_LABEL,
    compute_relocation_impact,
    compute_survey_analytics,
    evaluate_sample,
    get_dashboard_payload,
    get_river_intelligence_payload,
    render_chart_png,
)
from database import (
    AGE_GROUPS,
    HEALTH_CATEGORIES,
    PARAMETER_KEYS,
    PROVENANCE_TYPES,
    TREATMENT_METHODS,
    USAGE_DURATIONS,
    WATER_SOURCES,
    ensure_database,
    get_connection,
)

load_dotenv()


class SlidingWindowRateLimiter:
    """Simple thread-safe-enough in-memory sliding-window rate limiter per IP + bucket."""

    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def reset(self) -> None:
        self._hits.clear()

    def is_allowed(self, client_ip: str, bucket: str, limit: int, window_sec: int = 60) -> tuple[bool, int]:
        now = time.monotonic()
        q = self._hits[(client_ip, bucket)]
        cutoff = now - window_sec
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= limit:
            retry_after = max(1, int(math.ceil(q[0] + window_sec - now)))
            return False, retry_after
        q.append(now)
        return True, 0


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Application factory for AQUA LINK."""
    app = Flask(__name__)

    secret_key = os.environ.get("FLASK_SECRET_KEY")
    if not secret_key:
        secret_key = secrets.token_hex(32)

    app.config.update(
        SECRET_KEY=secret_key,
        DEBUG=os.environ.get("FLASK_DEBUG", "0") == "1",
        AQUALINK_DB_PATH=os.environ.get("AQUALINK_DB_PATH") or None,
        AQUALINK_INGEST_TOKEN=os.environ.get("AQUALINK_INGEST_TOKEN", ""),
        RATE_LIMIT_ENABLED=True,
        RATE_LIMIT_WRITE_PER_MIN=30,
        RATE_LIMIT_READ_PER_MIN=240,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        JSON_SORT_KEYS=False,
    )

    if test_config:
        app.config.update(test_config)

    ensure_database(app.config.get("AQUALINK_DB_PATH"))
    limiter = SlidingWindowRateLimiter()
    app.extensions["rate_limiter"] = limiter

    def _db():
        if "db_conn" not in g:
            g.db_conn = get_connection(app.config.get("AQUALINK_DB_PATH"))
        return g.db_conn

    @app.teardown_appcontext
    def _close_db(_exc: BaseException | None) -> None:
        conn = g.pop("db_conn", None)
        if conn is not None:
            conn.close()

    def _get_csrf_token() -> str:
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return str(session["csrf_token"])

    @app.context_processor
    def _inject_globals() -> dict[str, Any]:
        conn = _db()
        has_demo = bool(
            conn.execute(
                "SELECT EXISTS(SELECT 1 FROM water_samples WHERE is_synthetic = 1) "
                "OR EXISTS(SELECT 1 FROM survey_responses WHERE is_synthetic = 1)"
            ).fetchone()[0]
        )
        return {
            "csrf_token": _get_csrf_token(),
            "has_demo_data": has_demo,
            "demo_label": "Demo data (synthetic pilot dataset)" if has_demo else "Live dataset",
            "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
            "tested_scope_label": TESTED_SCOPE_LABEL,
        }

    @app.after_request
    def _security_headers(resp: Response) -> Response:
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' https://cdn.plot.ly https://unpkg.com 'unsafe-inline'; "
            "style-src 'self' https://unpkg.com https://fonts.googleapis.com 'unsafe-inline'; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' data: blob: https://*.tile.openstreetmap.org https://unpkg.com; "
            "connect-src 'self';"
        )
        return resp

    def rate_limit(bucket: str):
        def decorator(fn):
            @wraps(fn)
            def wrapper(*args, **kwargs):
                if app.config.get("RATE_LIMIT_ENABLED", True):
                    limit = (
                        int(app.config.get("RATE_LIMIT_WRITE_PER_MIN", 30))
                        if bucket == "write"
                        else int(app.config.get("RATE_LIMIT_READ_PER_MIN", 240))
                    )
                    client_ip = request.remote_addr or "unknown"
                    allowed, retry_after = limiter.is_allowed(client_ip, bucket, limit)
                    if not allowed:
                        return (
                            jsonify({"error": "Rate limit exceeded. Please retry shortly.", "retry_after": retry_after}),
                            429,
                            {"Retry-After": str(retry_after)},
                        )
                return fn(*args, **kwargs)

            return wrapper

        return decorator

    def require_csrf():
        expected = session.get("csrf_token", "")
        provided = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token") or ""
        if not expected or not provided or not hmac.compare_digest(str(expected), str(provided)):
            return jsonify({"error": "Invalid or missing CSRF token."}), 403
        return None

    # ------------------------------------------------------------------
    # Page Routes
    # ------------------------------------------------------------------
    @app.get("/")
    def page_index() -> str:
        return render_template("index.html", active_page="home")

    @app.get("/dashboard")
    def page_dashboard() -> str:
        return render_template("dashboard.html", active_page="dashboard")

    @app.get("/water-analysis")
    def page_water_analysis() -> str:
        return render_template("water_analysis.html", active_page="water_analysis")

    @app.get("/survey")
    def page_survey() -> str:
        return render_template("survey.html", active_page="survey")

    @app.get("/ai-intelligence")
    def page_ai_intelligence() -> str:
        return render_template("ai_intelligence.html", active_page="ai_intelligence")

    @app.get("/hardware")
    def page_hardware() -> str:
        return render_template("hardware.html", active_page="hardware")

    # ------------------------------------------------------------------
    # REST API Routes
    # ------------------------------------------------------------------
    @app.get("/api/meta")
    @rate_limit("read")
    def api_meta() -> Response:
        conn = _db()
        locations = [
            dict(r)
            for r in conn.execute(
                "SELECT id, code, city, locality, zone_type, latitude, longitude, is_synthetic "
                "FROM locations ORDER BY city, locality"
            ).fetchall()
        ]
        has_demo = bool(
            conn.execute(
                "SELECT EXISTS(SELECT 1 FROM water_samples WHERE is_synthetic = 1) "
                "OR EXISTS(SELECT 1 FROM survey_responses WHERE is_synthetic = 1)"
            ).fetchone()[0]
        )
        return jsonify(
            {
                "csrf_token": _get_csrf_token(),
                "has_demo_data": has_demo,
                "demo_label": "Demo data (synthetic pilot dataset)" if has_demo else "Live dataset",
                "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
                "tested_scope_label": TESTED_SCOPE_LABEL,
                "locations": locations,
                "bis_standards": BIS_STANDARDS,
                "options": {
                    "provenance": list(PROVENANCE_TYPES),
                    "age_groups": list(AGE_GROUPS),
                    "water_sources": list(WATER_SOURCES),
                    "treatments": list(TREATMENT_METHODS),
                    "durations": list(USAGE_DURATIONS),
                    "health_categories": list(HEALTH_CATEGORIES),
                },
            }
        )

    @app.get("/api/dashboard")
    @rate_limit("read")
    def api_dashboard() -> Response:
        conn = _db()
        city = (request.args.get("city") or "").strip() or None
        return jsonify(get_dashboard_payload(conn, city=city))

    @app.get("/api/ai/river")
    @rate_limit("read")
    def api_ai_river() -> Response:
        conn = _db()
        river = (request.args.get("river") or "Damodar").strip()
        return jsonify(get_river_intelligence_payload(conn, river_key=river))

    @app.get("/api/ai/relocation")
    @rate_limit("read")
    def api_ai_relocation() -> tuple[Response, int] | Response:
        conn = _db()
        origin_id = request.args.get("origin_id", type=int)
        dest_id = request.args.get("dest_id", type=int)
        if not origin_id or not dest_id:
            return jsonify({"error": "Both origin_id and dest_id are required."}), 400
        try:
            return jsonify(compute_relocation_impact(conn, origin_id, dest_id))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 404

    @app.get("/api/samples")
    @rate_limit("read")
    def api_list_samples() -> Response:
        conn = _db()
        q = (request.args.get("q") or "").strip().lower()
        city = (request.args.get("city") or "").strip()
        location_id = (request.args.get("location_id") or "").strip()
        status_filter = (request.args.get("status") or "").strip()
        provenance_filter = (request.args.get("provenance") or "").strip()

        where_clauses = ["1=1"]
        params: list[Any] = []
        if city:
            where_clauses.append("l.city = ?")
            params.append(city)
        if location_id.isdigit():
            where_clauses.append("ws.location_id = ?")
            params.append(int(location_id))
        if provenance_filter in PROVENANCE_TYPES:
            where_clauses.append("ws.provenance = ?")
            params.append(provenance_filter)
        if q:
            like_q = f"%{q}%"
            where_clauses.append(
                "(LOWER(ws.sample_code) LIKE ? OR LOWER(l.city) LIKE ? "
                "OR LOWER(l.locality) LIKE ? OR LOWER(ws.source_type) LIKE ? "
                "OR LOWER(ws.notes) LIKE ?)"
            )
            params.extend([like_q, like_q, like_q, like_q, like_q])

        sql = f"""
            SELECT ws.*, l.code AS location_code, l.city, l.locality, l.zone_type
            FROM water_samples ws
            JOIN locations l ON l.id = ws.location_id
            WHERE {' AND '.join(where_clauses)}
            ORDER BY ws.sampled_at DESC, ws.id DESC
        """
        rows = conn.execute(sql, params).fetchall()
        evaluated = [evaluate_sample(dict(r)) for r in rows]

        if status_filter in ("within_acceptable", "within_permissible", "breach", "not_tested"):
            evaluated = [e for e in evaluated if e["overall_status"] == status_filter]

        has_demo = any(e["is_synthetic"] for e in evaluated) or bool(
            conn.execute("SELECT EXISTS(SELECT 1 FROM water_samples WHERE is_synthetic = 1)").fetchone()[0]
        )

        return jsonify(
            {
                "total": len(evaluated),
                "has_demo_data": has_demo,
                "demo_label": "Demo data (synthetic pilot dataset)" if has_demo else "Live dataset",
                "tested_scope_label": TESTED_SCOPE_LABEL,
                "samples": evaluated,
            }
        )

    @app.get("/api/samples/<int:sample_id>")
    @rate_limit("read")
    def api_get_sample(sample_id: int) -> tuple[Response, int] | Response:
        conn = _db()
        row = conn.execute(
            """
            SELECT ws.*, l.code AS location_code, l.city, l.locality, l.zone_type
            FROM water_samples ws
            JOIN locations l ON l.id = ws.location_id
            WHERE ws.id = ?
            """,
            (sample_id,),
        ).fetchone()
        if not row:
            return jsonify({"error": "Sample not found."}), 404
        return jsonify(evaluate_sample(dict(row)))

    @app.post("/api/samples")
    @rate_limit("write")
    def api_create_sample() -> tuple[Response, int]:
        csrf_err = require_csrf()
        if csrf_err:
            return csrf_err

        configured_token = str(app.config.get("AQUALINK_INGEST_TOKEN") or "")
        if not configured_token:
            return jsonify({"error": "Ingestion token is not configured on the server."}), 503

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "Expected JSON request body."}), 400

        auth_header = request.headers.get("Authorization", "")
        bearer_token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else ""
        provided_token = (
            request.headers.get("X-Ingest-Token")
            or bearer_token
            or str(data.get("ingest_token") or "")
        )
        if not provided_token or not hmac.compare_digest(configured_token, provided_token):
            return jsonify({"error": "Invalid or missing submission access token."}), 401

        conn = _db()
        errors: list[str] = []

        # Location check
        loc_id = data.get("location_id")
        try:
            loc_id_int = int(loc_id)
        except (TypeError, ValueError):
            loc_id_int = -1
        loc_row = conn.execute("SELECT id, code, city, locality FROM locations WHERE id = ?", (loc_id_int,)).fetchone()
        if not loc_row:
            errors.append("Valid monitored locality (location_id) is required.")

        source_type = str(data.get("source_type") or "").strip()
        if source_type not in WATER_SOURCES:
            errors.append(f"source_type must be one of: {', '.join(WATER_SOURCES)}.")

        sampled_at = str(data.get("sampled_at") or "").strip()
        try:
            datetime.strptime(sampled_at, "%Y-%m-%d")
        except ValueError:
            errors.append("sampled_at must be a valid YYYY-MM-DD date.")

        provenance = str(data.get("provenance") or "").strip()
        if provenance not in PROVENANCE_TYPES:
            errors.append(f"provenance must be one of: {', '.join(PROVENANCE_TYPES)}.")

        raw_param_prov = data.get("parameter_provenance") or {}
        param_prov: dict[str, str] = {}
        if not isinstance(raw_param_prov, dict):
            errors.append("parameter_provenance must be an object.")
        else:
            for k, v in raw_param_prov.items():
                if k not in PARAMETER_KEYS:
                    errors.append(f"Unknown parameter in parameter_provenance: {k}")
                elif v not in PROVENANCE_TYPES:
                    errors.append(f"Invalid provenance '{v}' for {k}.")
                elif v != provenance:
                    param_prov[k] = v

        parsed_params: dict[str, float | None] = {}
        tested_any = False
        for key in PARAMETER_KEYS:
            raw_val = data.get(key)
            if raw_val is None or raw_val == "":
                parsed_params[key] = None
                continue
            try:
                num = float(raw_val)
            except (TypeError, ValueError):
                errors.append(f"{key} must be a valid number.")
                continue
            if math.isnan(num) or math.isinf(num):
                errors.append(f"{key} must be a finite number.")
                continue
            if key == "ph" and not (0.0 <= num <= 14.0):
                errors.append("pH must be between 0 and 14.")
            elif key == "temperature" and not (-5.0 <= num <= 100.0):
                errors.append("Temperature must be between -5 and 100 °C.")
            elif key not in ("ph", "temperature") and not (0.0 <= num <= 100000.0):
                errors.append(f"{key} must be non-negative and ≤ 100,000.")
            parsed_params[key] = round(num, 3)
            tested_any = True

        if not tested_any:
            errors.append("Provide at least one water-quality measurement.")

        notes = str(data.get("notes") or "").strip()
        if len(notes) > 500:
            errors.append("notes cannot exceed 500 characters.")

        if errors:
            return jsonify({"error": "Validation failed.", "details": errors}), 400

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        next_num = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM water_samples").fetchone()[0]
        sample_code = f"AL-{loc_row['code']}-{int(next_num):04d}"

        cur = conn.execute(
            """
            INSERT INTO water_samples (
                sample_code, location_id, source_type, sampled_at, provenance,
                parameter_provenance_json, ph, tds, total_hardness, calcium,
                magnesium, turbidity, fluoride, nitrate, temperature, notes,
                is_synthetic, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                sample_code,
                loc_id_int,
                source_type,
                sampled_at,
                provenance,
                json.dumps(param_prov),
                parsed_params["ph"],
                parsed_params["tds"],
                parsed_params["total_hardness"],
                parsed_params["calcium"],
                parsed_params["magnesium"],
                parsed_params["turbidity"],
                parsed_params["fluoride"],
                parsed_params["nitrate"],
                parsed_params["temperature"],
                notes,
                now_iso,
            ),
        )
        conn.commit()
        new_id = int(cur.lastrowid)

        created_row = conn.execute(
            """
            SELECT ws.*, l.code AS location_code, l.city, l.locality, l.zone_type
            FROM water_samples ws
            JOIN locations l ON l.id = ws.location_id
            WHERE ws.id = ?
            """,
            (new_id,),
        ).fetchone()
        return jsonify({"message": "Water sample recorded and evaluated.", "sample": evaluate_sample(dict(created_row))}), 201

    @app.get("/api/surveys")
    @rate_limit("read")
    def api_get_surveys() -> Response:
        conn = _db()
        analytics = compute_survey_analytics(conn)
        has_demo = bool(
            conn.execute("SELECT EXISTS(SELECT 1 FROM survey_responses WHERE is_synthetic = 1)").fetchone()[0]
        )
        # Never expose raw observations free text publicly.
        by_city = [
            dict(r)
            for r in conn.execute(
                """
                SELECT l.city, COUNT(sr.id) AS count
                FROM survey_responses sr
                JOIN locations l ON l.id = sr.location_id
                GROUP BY l.city
                ORDER BY count DESC
                """
            ).fetchall()
        ]
        return jsonify(
            {
                "has_demo_data": has_demo,
                "demo_label": "Demo data (synthetic pilot dataset)" if has_demo else "Live dataset",
                "analytics": analytics,
                "by_city": by_city,
            }
        )

    @app.post("/api/surveys")
    @rate_limit("write")
    def api_create_survey() -> tuple[Response, int]:
        csrf_err = require_csrf()
        if csrf_err:
            return csrf_err

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "Expected JSON request body."}), 400

        conn = _db()
        errors: list[str] = []

        consent_given = bool(data.get("consent_given"))
        if not consent_given:
            errors.append("Informed consent confirmation is required.")

        age_group = str(data.get("age_group") or "").strip()
        if age_group not in AGE_GROUPS:
            errors.append(f"age_group must be one of: {', '.join(AGE_GROUPS)}.")

        guardian_consent = bool(data.get("guardian_consent"))
        if age_group == "Under 18" and not guardian_consent:
            errors.append("Parent or guardian consent confirmation is required for participants Under 18.")

        loc_id = data.get("location_id")
        try:
            loc_id_int = int(loc_id)
        except (TypeError, ValueError):
            loc_id_int = -1
        loc_row = conn.execute("SELECT id, code FROM locations WHERE id = ?", (loc_id_int,)).fetchone()
        if not loc_row:
            errors.append("Valid monitored locality (location_id) is required.")

        water_source = str(data.get("water_source") or "").strip()
        if water_source not in WATER_SOURCES:
            errors.append(f"water_source must be one of: {', '.join(WATER_SOURCES)}.")

        treatment = str(data.get("treatment") or "").strip()
        if treatment not in TREATMENT_METHODS:
            errors.append(f"treatment must be one of: {', '.join(TREATMENT_METHODS)}.")

        duration = str(data.get("duration") or "").strip()
        if duration not in USAGE_DURATIONS:
            errors.append(f"duration must be one of: {', '.join(USAGE_DURATIONS)}.")

        raw_cats = data.get("health_categories")
        clean_cats: list[str] = []
        if not isinstance(raw_cats, list) or not raw_cats:
            errors.append("Select at least one health category or 'None reported'.")
        else:
            seen = set()
            for c in raw_cats:
                c_str = str(c).strip()
                if c_str not in HEALTH_CATEGORIES:
                    errors.append(f"Invalid health category: {c_str}")
                elif c_str not in seen:
                    seen.add(c_str)
                    clean_cats.append(c_str)
            if "None reported" in seen and len(seen) > 1:
                errors.append("'None reported' cannot be combined with other health categories.")

        observations = str(data.get("observations") or "").strip()
        if len(observations) > 1000:
            errors.append("observations cannot exceed 1000 characters.")

        if errors:
            return jsonify({"error": "Validation failed.", "details": errors}), 400

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        next_num = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM survey_responses").fetchone()[0]
        response_code = f"SRV-{loc_row['code']}-{int(next_num):04d}"

        conn.execute(
            """
            INSERT INTO survey_responses (
                response_code, location_id, age_group, guardian_consent,
                consent_given, water_source, treatment, duration,
                health_categories_json, observations, is_synthetic, submitted_at
            ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                response_code,
                loc_id_int,
                age_group,
                1 if guardian_consent else 0,
                water_source,
                treatment,
                duration,
                json.dumps(clean_cats),
                observations,
                now_iso,
            ),
        )
        conn.commit()

        return (
            jsonify(
                {
                    "message": "Thank you. Your anonymised community survey response has been recorded.",
                    "response_code": response_code,
                    "submitted_at": now_iso,
                    "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
                }
            ),
            201,
        )

    # ------------------------------------------------------------------
    # Export Endpoints (PNG via Matplotlib Agg + CSV)
    # ------------------------------------------------------------------
    @app.get("/api/charts/<chart_name>.png")
    @rate_limit("read")
    def api_chart_png(chart_name: str) -> tuple[Response, int] | Response:
        conn = _db()
        city = (request.args.get("city") or "").strip() or None
        try:
            png_bytes = render_chart_png(conn, chart_name, city=city)
        except ValueError:
            return jsonify({"error": "Unknown chart requested."}), 404
        return Response(
            png_bytes,
            mimetype="image/png",
            headers={"Content-Disposition": f'attachment; filename="aqualink_{chart_name}.png"'},
        )

    @app.get("/api/export/samples.csv")
    @rate_limit("read")
    def api_export_samples_csv() -> Response:
        conn = _db()
        city = (request.args.get("city") or "").strip() or None
        if city:
            rows = conn.execute(
                """
                SELECT ws.*, l.code AS location_code, l.city, l.locality, l.zone_type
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
                SELECT ws.*, l.code AS location_code, l.city, l.locality, l.zone_type
                FROM water_samples ws
                JOIN locations l ON l.id = ws.location_id
                ORDER BY ws.sampled_at DESC, ws.id DESC
                """
            ).fetchall()
        evaluated = [evaluate_sample(dict(r)) for r in rows]
        has_demo = any(e["is_synthetic"] for e in evaluated)

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            f"# AQUA LINK Water Samples Export | {'Demo data included (synthetic pilot records)' if has_demo else 'Live records'} | {TESTED_SCOPE_LABEL} | {NON_DIAGNOSTIC_DISCLAIMER}"
        ])
        headers = [
            "sample_code",
            "city",
            "locality",
            "source_type",
            "sampled_at",
            "sample_provenance",
            "data_origin",
            "overall_status",
            "assessment_scope",
        ]
        for k in PARAMETER_KEYS:
            headers.extend([f"{k}_value", f"{k}_status", f"{k}_provenance"])
        writer.writerow(headers)

        for ev in evaluated:
            row_vals: list[Any] = [
                ev["sample_code"],
                ev["city"],
                ev["locality"],
                ev["source_type"],
                ev["sampled_at"],
                ev["provenance"],
                "Demo data (synthetic)" if ev["is_synthetic"] else "User submitted",
                ev["overall_label"],
                ev["assessment_scope"],
            ]
            for k in PARAMETER_KEYS:
                p = ev["parameters"][k]
                row_vals.extend([p["value"] if p["value"] is not None else "", p["status_label"], p["provenance"]])
            writer.writerow(row_vals)

        return Response(
            output.getvalue(),
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="aqualink_water_samples.csv"'},
        )

    return app


if __name__ == "__main__":
    application = create_app()
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    application.run(host="127.0.0.1", port=port, debug=debug)
