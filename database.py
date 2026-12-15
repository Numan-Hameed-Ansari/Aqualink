"""SQLite3 schema, connection helpers, and deterministic synthetic seed data for AQUA LINK."""

from __future__ import annotations

import json
import os
import random
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = str(Path(__file__).resolve().parent / "aqualink.db")

PROVENANCE_TYPES = ("Measured", "Laboratory-Tested", "Estimated")

AGE_GROUPS = ("Under 18", "18–30", "31–45", "46–60", "60+")

WATER_SOURCES = (
    "Municipal Tap",
    "Borewell/Groundwater",
    "Dug Well",
    "Surface Water",
    "RO/Filtered",
    "Packaged",
)

TREATMENT_METHODS = (
    "None",
    "Boiling",
    "RO/UV",
    "Chlorination",
    "Ceramic/Sand Filter",
)

USAGE_DURATIONS = (
    "<6 months",
    "6–12 months",
    "1–3 years",
    "3+ years",
)

HEALTH_CATEGORIES = (
    "Gastrointestinal",
    "Skin",
    "Dental/Skeletal fluorosis symptoms",
    "Kidney/Renal",
    "Recurrent fatigue/general",
    "None reported",
)

PARAMETER_KEYS = (
    "ph",
    "tds",
    "total_hardness",
    "calcium",
    "magnesium",
    "turbidity",
    "fluoride",
    "nitrate",
    "temperature",
)

PILOT_LOCATIONS = [
    {
        "code": "KOL-SALT",
        "city": "Kolkata",
        "locality": "Salt Lake Sector V",
        "zone_type": "Urban Residential & Tech Hub",
        "latitude": 22.5797,
        "longitude": 88.4310,
        "profile": "good",
    },
    {
        "code": "KOL-JAD",
        "city": "Kolkata",
        "locality": "Jadavpur",
        "zone_type": "Urban Residential",
        "latitude": 22.4989,
        "longitude": 88.3684,
        "profile": "moderate",
    },
    {
        "code": "KOL-BEH",
        "city": "Kolkata",
        "locality": "Behala",
        "zone_type": "Peri-Urban Residential",
        "latitude": 22.4995,
        "longitude": 88.3137,
        "profile": "moderate_high",
    },
    {
        "code": "HOW-SHIB",
        "city": "Howrah",
        "locality": "Shibpur",
        "zone_type": "Dense Urban & Riverfront",
        "latitude": 22.5641,
        "longitude": 88.3186,
        "profile": "breach_nitrate_tds",
    },
    {
        "code": "HOW-BAL",
        "city": "Howrah",
        "locality": "Bally",
        "zone_type": "Urban Industrial",
        "latitude": 22.6487,
        "longitude": 88.3401,
        "profile": "moderate",
    },
    {
        "code": "HAL-DUR",
        "city": "Haldia",
        "locality": "Durgachak",
        "zone_type": "Industrial & Coastal Port",
        "latitude": 22.0715,
        "longitude": 88.1322,
        "profile": "breach_saline",
    },
    {
        "code": "HAL-TWN",
        "city": "Haldia",
        "locality": "Haldia Township",
        "zone_type": "Planned Port Township",
        "latitude": 22.0352,
        "longitude": 88.0758,
        "profile": "moderate_high",
    },
    {
        "code": "DUR-CC",
        "city": "Durgapur",
        "locality": "City Centre",
        "zone_type": "Planned Urban",
        "latitude": 23.5416,
        "longitude": 87.3095,
        "profile": "good",
    },
    {
        "code": "DUR-BEN",
        "city": "Durgapur",
        "locality": "Benachity",
        "zone_type": "Dense Commercial & Residential",
        "latitude": 23.5535,
        "longitude": 87.2837,
        "profile": "breach_fluoride",
    },
    {
        "code": "DUR-MUC",
        "city": "Durgapur",
        "locality": "Muchipara",
        "zone_type": "Industrial Fringe",
        "latitude": 23.5186,
        "longitude": 87.3452,
        "profile": "moderate",
    },
]


def get_db_path(db_path: str | None = None) -> str:
    """Resolve the active SQLite database path."""
    if db_path:
        return db_path
    return os.environ.get("AQUALINK_DB_PATH") or DEFAULT_DB_PATH


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Open a SQLite3 connection with row factory and foreign keys enabled."""
    conn = sqlite3.connect(get_db_path(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """Create database tables and indexes if they do not exist."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            city TEXT NOT NULL,
            locality TEXT NOT NULL,
            zone_type TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            is_synthetic INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS water_samples (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sample_code TEXT UNIQUE NOT NULL,
            location_id INTEGER NOT NULL,
            source_type TEXT NOT NULL,
            sampled_at TEXT NOT NULL,
            provenance TEXT NOT NULL CHECK(provenance IN ('Measured', 'Laboratory-Tested', 'Estimated')),
            parameter_provenance_json TEXT NOT NULL DEFAULT '{}',
            ph REAL,
            tds REAL,
            total_hardness REAL,
            calcium REAL,
            magnesium REAL,
            turbidity REAL,
            fluoride REAL,
            nitrate REAL,
            temperature REAL,
            notes TEXT DEFAULT '',
            is_synthetic INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            FOREIGN KEY (location_id) REFERENCES locations(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS survey_responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            response_code TEXT UNIQUE NOT NULL,
            location_id INTEGER NOT NULL,
            age_group TEXT NOT NULL CHECK(age_group IN ('Under 18', '18–30', '31–45', '46–60', '60+')),
            guardian_consent INTEGER NOT NULL DEFAULT 0,
            consent_given INTEGER NOT NULL CHECK(consent_given = 1),
            water_source TEXT NOT NULL CHECK(water_source IN (
                'Municipal Tap', 'Borewell/Groundwater', 'Dug Well',
                'Surface Water', 'RO/Filtered', 'Packaged'
            )),
            treatment TEXT NOT NULL CHECK(treatment IN (
                'None', 'Boiling', 'RO/UV', 'Chlorination', 'Ceramic/Sand Filter'
            )),
            duration TEXT NOT NULL CHECK(duration IN (
                '<6 months', '6–12 months', '1–3 years', '3+ years'
            )),
            health_categories_json TEXT NOT NULL,
            observations TEXT DEFAULT '',
            is_synthetic INTEGER NOT NULL DEFAULT 1,
            submitted_at TEXT NOT NULL,
            FOREIGN KEY (location_id) REFERENCES locations(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_samples_location_date
            ON water_samples(location_id, sampled_at DESC);
        CREATE INDEX IF NOT EXISTS idx_surveys_location
            ON survey_responses(location_id, water_source);
        """
    )
    conn.commit()


def _generate_sample_values(rng: random.Random, profile: str, idx: int) -> dict[str, Any]:
    """Generate realistic synthetic water-quality measurements for a locality profile."""
    # Base values by zone profile
    if profile == "good":
        ph = round(rng.uniform(7.0, 7.7), 2)
        tds = round(rng.uniform(190, 420), 1)
        hardness = round(rng.uniform(95, 180), 1)
        ca = round(rng.uniform(28, 58), 1)
        mg = round(rng.uniform(8, 22), 1)
        turbidity = round(rng.uniform(0.3, 0.9), 2)
        fluoride = round(rng.uniform(0.25, 0.72), 2)
        nitrate = round(rng.uniform(4.0, 18.0), 1)
        source_type = rng.choice(["Municipal Tap", "RO/Filtered", "Municipal Tap"])
    elif profile == "moderate":
        ph = round(rng.uniform(6.8, 8.1), 2)
        tds = round(rng.uniform(420, 880), 1)
        hardness = round(rng.uniform(175, 340), 1)
        ca = round(rng.uniform(52, 115), 1)
        mg = round(rng.uniform(18, 46), 1)
        turbidity = round(rng.uniform(0.7, 2.4), 2)
        fluoride = round(rng.uniform(0.45, 1.15), 2)
        nitrate = round(rng.uniform(12.0, 34.0), 1)
        source_type = rng.choice(["Municipal Tap", "Borewell/Groundwater", "Dug Well"])
    elif profile == "moderate_high":
        ph = round(rng.uniform(7.1, 8.35), 2)
        tds = round(rng.uniform(650, 1420), 1)
        hardness = round(rng.uniform(240, 480), 1)
        ca = round(rng.uniform(70, 150), 1)
        mg = round(rng.uniform(28, 68), 1)
        turbidity = round(rng.uniform(1.1, 3.8), 2)
        fluoride = round(rng.uniform(0.65, 1.32), 2)
        nitrate = round(rng.uniform(18.0, 41.0), 1)
        source_type = rng.choice(["Borewell/Groundwater", "Municipal Tap", "Dug Well"])
    elif profile == "breach_saline":
        # Coastal / industrial Haldia profile with intermittent TDS/hardness/turbidity breaches
        is_peak = idx % 3 != 0
        ph = round(rng.uniform(7.4, 8.65 if is_peak else 8.3), 2)
        tds = round(rng.uniform(1750, 2480) if is_peak else rng.uniform(1100, 1650), 1)
        hardness = round(rng.uniform(520, 740) if is_peak else rng.uniform(360, 520), 1)
        ca = round(rng.uniform(135, 225) if is_peak else rng.uniform(95, 165), 1)
        mg = round(rng.uniform(62, 118) if is_peak else rng.uniform(42, 82), 1)
        turbidity = round(rng.uniform(3.2, 6.8) if is_peak else rng.uniform(1.4, 3.5), 2)
        fluoride = round(rng.uniform(0.75, 1.38), 2)
        nitrate = round(rng.uniform(20.0, 43.0), 1)
        source_type = rng.choice(["Borewell/Groundwater", "Dug Well", "Borewell/Groundwater"])
    elif profile == "breach_fluoride":
        is_peak = idx % 2 == 0
        ph = round(rng.uniform(7.3, 8.4), 2)
        tds = round(rng.uniform(580, 1180), 1)
        hardness = round(rng.uniform(210, 410), 1)
        ca = round(rng.uniform(55, 125), 1)
        mg = round(rng.uniform(24, 58), 1)
        turbidity = round(rng.uniform(0.8, 2.9), 2)
        fluoride = round(rng.uniform(1.52, 2.15) if is_peak else rng.uniform(1.05, 1.45), 2)
        nitrate = round(rng.uniform(16.0, 39.0), 1)
        source_type = rng.choice(["Borewell/Groundwater", "Dug Well"])
    else:  # breach_nitrate_tds
        is_peak = idx % 2 == 0
        ph = round(rng.uniform(6.42 if is_peak else 6.75, 7.9), 2)
        tds = round(rng.uniform(920, 1780), 1)
        hardness = round(rng.uniform(310, 560), 1)
        ca = round(rng.uniform(85, 175), 1)
        mg = round(rng.uniform(32, 74), 1)
        turbidity = round(rng.uniform(2.0, 5.6) if is_peak else rng.uniform(1.2, 3.1), 2)
        fluoride = round(rng.uniform(0.55, 1.22), 2)
        nitrate = round(rng.uniform(46.0, 68.0) if is_peak else rng.uniform(28.0, 44.0), 1)
        source_type = rng.choice(["Dug Well", "Borewell/Groundwater", "Municipal Tap"])

    temp = round(rng.uniform(23.5, 31.8), 1)

    # Simulate realistic portable-sensor vs lab split:
    # ~35% are field Measured where fluoride/nitrate/calcium/magnesium may be untested OR Lab-Tested override
    param_provenance: dict[str, str] = {}
    if idx % 3 == 0:
        provenance = "Laboratory-Tested"
    elif idx % 3 == 1:
        provenance = "Measured"
        # Field kit measures pH, TDS, temp; hardness/Ca/Mg estimated; F/NO3 either Lab-Tested or not tested
        param_provenance["total_hardness"] = "Estimated"
        if idx % 6 == 1:
            fluoride = None
            nitrate = None
            calcium = None
            magnesium = None
            ca = calcium
            mg = magnesium
        else:
            param_provenance["fluoride"] = "Laboratory-Tested"
            param_provenance["nitrate"] = "Laboratory-Tested"
            param_provenance["calcium"] = "Laboratory-Tested"
            param_provenance["magnesium"] = "Laboratory-Tested"
    else:
        provenance = "Measured"
        if idx % 5 == 0:
            turbidity = None
        param_provenance["fluoride"] = "Laboratory-Tested"
        param_provenance["nitrate"] = "Laboratory-Tested"

    return {
        "source_type": source_type,
        "provenance": provenance,
        "parameter_provenance": param_provenance,
        "ph": ph,
        "tds": tds,
        "total_hardness": hardness,
        "calcium": ca,
        "magnesium": mg,
        "turbidity": turbidity,
        "fluoride": fluoride,
        "nitrate": nitrate,
        "temperature": temp,
    }


def seed_database(conn: sqlite3.Connection, force: bool = False) -> bool:
    """Seed synthetic locations, multi-month samples, and survey responses if empty.

    Returns True if seeding ran, False if data already existed.
    """
    existing = conn.execute("SELECT COUNT(*) FROM locations").fetchone()[0]
    if existing > 0 and not force:
        return False

    if force:
        conn.execute("DELETE FROM survey_responses;")
        conn.execute("DELETE FROM water_samples;")
        conn.execute("DELETE FROM locations;")
        conn.commit()

    rng = random.Random(20260911)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    location_ids: dict[str, int] = {}
    for loc in PILOT_LOCATIONS:
        cur = conn.execute(
            """
            INSERT INTO locations (code, city, locality, zone_type, latitude, longitude, is_synthetic, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                loc["code"],
                loc["city"],
                loc["locality"],
                loc["zone_type"],
                loc["latitude"],
                loc["longitude"],
                now_iso,
            ),
        )
        location_ids[loc["code"]] = int(cur.lastrowid)

    # Seed 9 monthly/bi-monthly samples per location (June 2026 to Dec 2026) -> 90 samples
    base_start = datetime(2026, 6, 5, 9, 30, tzinfo=timezone.utc)
    sample_counter = 1
    for loc in PILOT_LOCATIONS:
        loc_id = location_ids[loc["code"]]
        for i in range(9):
            days_offset = i * 21 + rng.randint(0, 5)
            sampled_dt = base_start + timedelta(days=days_offset)
            vals = _generate_sample_values(rng, loc["profile"], i)
            sample_code = f"AL-{loc['code']}-{sample_counter:04d}"
            sample_counter += 1
            conn.execute(
                """
                INSERT INTO water_samples (
                    sample_code, location_id, source_type, sampled_at, provenance,
                    parameter_provenance_json, ph, tds, total_hardness, calcium,
                    magnesium, turbidity, fluoride, nitrate, temperature, notes,
                    is_synthetic, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    sample_code,
                    loc_id,
                    vals["source_type"],
                    sampled_dt.strftime("%Y-%m-%d"),
                    vals["provenance"],
                    json.dumps(vals["parameter_provenance"]),
                    vals["ph"],
                    vals["tds"],
                    vals["total_hardness"],
                    vals["calcium"],
                    vals["magnesium"],
                    vals["turbidity"],
                    vals["fluoride"],
                    vals["nitrate"],
                    vals["temperature"],
                    f"Synthetic baseline monitoring sample ({loc['locality']}).",
                    now_iso,
                ),
            )

    # Seed 140 synthetic survey responses across locations & water sources
    # Keep Surface Water intentionally at n=3 to demonstrate <5 group suppression cleanly.
    survey_counter = 1
    surface_water_remaining = 3

    for loc in PILOT_LOCATIONS:
        loc_id = location_ids[loc["code"]]
        profile = loc["profile"]
        is_high_mineral = profile in ("moderate_high", "breach_saline", "breach_fluoride", "breach_nitrate_tds")

        for j in range(14):
            age_group = rng.choices(
                AGE_GROUPS, weights=[0.08, 0.30, 0.32, 0.20, 0.10], k=1
            )[0]
            guardian_consent = 1 if age_group == "Under 18" else 0

            if surface_water_remaining > 0 and profile in ("breach_saline", "breach_nitrate_tds", "breach_fluoride") and j == 0:
                water_source = "Surface Water"
                surface_water_remaining -= 1
            elif profile == "good":
                water_source = rng.choices(
                    ["Municipal Tap", "RO/Filtered", "Packaged", "Borewell/Groundwater"],
                    weights=[0.42, 0.38, 0.12, 0.08],
                    k=1,
                )[0]
            elif profile in ("breach_saline", "breach_fluoride", "breach_nitrate_tds"):
                water_source = rng.choices(
                    ["Borewell/Groundwater", "Dug Well", "Municipal Tap", "RO/Filtered", "Packaged"],
                    weights=[0.44, 0.22, 0.18, 0.10, 0.06],
                    k=1,
                )[0]
            else:
                water_source = rng.choices(
                    ["Municipal Tap", "Borewell/Groundwater", "RO/Filtered", "Dug Well", "Packaged"],
                    weights=[0.35, 0.28, 0.20, 0.10, 0.07],
                    k=1,
                )[0]

            if water_source == "RO/Filtered":
                treatment = "RO/UV"
            elif water_source == "Packaged":
                treatment = "None"
            else:
                treatment = rng.choices(
                    TREATMENT_METHODS, weights=[0.36, 0.24, 0.18, 0.12, 0.10], k=1
                )[0]

            duration = rng.choices(USAGE_DURATIONS, weights=[0.12, 0.22, 0.34, 0.32], k=1)[0]

            # Association signal: untreated groundwater/dug well in high-TDS/hardness zones
            # reports more skin/GI/fluorosis experiences than treated RO/packaged water.
            symptom_prob = 0.16
            if is_high_mineral:
                symptom_prob += 0.22
            if water_source in ("Borewell/Groundwater", "Dug Well", "Surface Water"):
                symptom_prob += 0.18
            if treatment in ("RO/UV", "Boiling"):
                symptom_prob -= 0.10
            if water_source in ("RO/Filtered", "Packaged"):
                symptom_prob -= 0.08
            symptom_prob = max(0.08, min(0.72, symptom_prob))

            categories: list[str] = []
            if rng.random() < symptom_prob:
                if profile == "breach_fluoride" and rng.random() < 0.48:
                    categories.append("Dental/Skeletal fluorosis symptoms")
                if rng.random() < 0.55:
                    categories.append("Gastrointestinal")
                if rng.random() < (0.58 if is_high_mineral else 0.25):
                    categories.append("Skin")
                if rng.random() < 0.25:
                    categories.append("Recurrent fatigue/general")
                if is_high_mineral and rng.random() < 0.12:
                    categories.append("Kidney/Renal")
                if not categories:
                    categories.append(rng.choice(["Gastrointestinal", "Skin"]))
            else:
                categories = ["None reported"]

            submitted_dt = base_start + timedelta(days=rng.randint(10, 185))
            response_code = f"SRV-{loc['code']}-{survey_counter:04d}"
            survey_counter += 1

            conn.execute(
                """
                INSERT INTO survey_responses (
                    response_code, location_id, age_group, guardian_consent,
                    consent_given, water_source, treatment, duration,
                    health_categories_json, observations, is_synthetic, submitted_at
                ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    response_code,
                    loc_id,
                    age_group,
                    guardian_consent,
                    water_source,
                    treatment,
                    duration,
                    json.dumps(categories),
                    "Synthetic pilot survey record (private internal note).",
                    submitted_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                ),
            )

    conn.commit()
    return True


def ensure_database(db_path: str | None = None) -> None:
    """Initialize schema and seed synthetic data if database is empty."""
    conn = get_connection(db_path)
    try:
        init_schema(conn)
        seed_database(conn, force=False)
    finally:
        conn.close()
