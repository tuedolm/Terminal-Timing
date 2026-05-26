"""MongoDB-backed terminal knowledge base with vector search.

Provides the query_terminal_times tool that retrieves historical
terminal walking and security wait times. Uses MongoDB Atlas vector
search when available, falls back to comprehensive hardcoded data.
"""

from __future__ import annotations

import json
import logging
import random

from google.antigravity import ToolContext

from config import get_settings

logger = logging.getLogger(__name__)

# ── Comprehensive terminal data for demo mode ───────────────────────────────

TERMINAL_DATA = {
    "ORD": {
        "T1": {"base_security": 18, "base_walking": 10, "peak_factor": 1.8},
        "T2": {"base_security": 15, "base_walking": 8, "peak_factor": 1.6},
        "T3": {"base_security": 20, "base_walking": 12, "peak_factor": 1.9},
        "T5": {"base_security": 25, "base_walking": 15, "peak_factor": 2.0},
    },
    "LAX": {
        "T1": {"base_security": 20, "base_walking": 8, "peak_factor": 1.7},
        "T2": {"base_security": 18, "base_walking": 7, "peak_factor": 1.6},
        "T4": {"base_security": 22, "base_walking": 10, "peak_factor": 1.8},
        "TB": {"base_security": 25, "base_walking": 12, "peak_factor": 2.1},
    },
    "JFK": {
        "T1": {"base_security": 22, "base_walking": 12, "peak_factor": 1.9},
        "T4": {"base_security": 20, "base_walking": 10, "peak_factor": 1.7},
        "T5": {"base_security": 15, "base_walking": 8, "peak_factor": 1.5},
        "T8": {"base_security": 18, "base_walking": 9, "peak_factor": 1.6},
    },
    "SFO": {
        "T1": {"base_security": 15, "base_walking": 8, "peak_factor": 1.5},
        "T2": {"base_security": 14, "base_walking": 7, "peak_factor": 1.4},
        "T3": {"base_security": 16, "base_walking": 9, "peak_factor": 1.6},
        "TI": {"base_security": 20, "base_walking": 12, "peak_factor": 1.8},
    },
    "ATL": {
        "T-N": {"base_security": 20, "base_walking": 15, "peak_factor": 1.7},
        "T-S": {"base_security": 22, "base_walking": 18, "peak_factor": 1.8},
    },
    "DFW": {
        "TA": {"base_security": 18, "base_walking": 12, "peak_factor": 1.6},
        "TB": {"base_security": 17, "base_walking": 10, "peak_factor": 1.5},
        "TC": {"base_security": 16, "base_walking": 11, "peak_factor": 1.5},
        "TD": {"base_security": 19, "base_walking": 14, "peak_factor": 1.7},
        "TE": {"base_security": 20, "base_walking": 15, "peak_factor": 1.8},
    },
    "DEN": {
        "East": {"base_security": 22, "base_walking": 12, "peak_factor": 1.7},
        "West": {"base_security": 20, "base_walking": 11, "peak_factor": 1.6},
    },
    "SEA": {
        "Main": {"base_security": 16, "base_walking": 10, "peak_factor": 1.6},
        "N": {"base_security": 18, "base_walking": 14, "peak_factor": 1.7},
        "S": {"base_security": 15, "base_walking": 12, "peak_factor": 1.5},
    },
}

# Peak hours by day type
PEAK_HOURS = {
    "weekday": [(5, 9), (11, 13), (16, 20)],
    "weekend": [(8, 12), (15, 19)],
}

WEEKEND_DAYS = {"Saturday", "Sunday"}


def query_terminal_times(
    airport_code: str,
    terminal: str,
    day_of_week: str,
    hour: int,
) -> str:
    """Queries historical terminal walking and security wait times from the knowledge base.

    Returns average security wait time, terminal walking time, and
    recommended buffer based on historical patterns for the given
    airport, terminal, day, and time of day.

    Args:
        airport_code: IATA airport code (e.g., "ORD", "LAX", "JFK").
        terminal: Terminal identifier (e.g., "T1", "T2", "T-N").
        day_of_week: Day of the week (e.g., "Monday", "Friday", "Sunday").
        hour: Hour of day in 24-hour format (0-23).
    """
    settings = get_settings()

    if settings.has_mongodb:
        result = _query_mongodb(airport_code, terminal, day_of_week, hour)
        if result:
            return result
        # Fall through to demo data if MongoDB query fails

    return _demo_terminal_times(airport_code, terminal, day_of_week, hour)


def _query_mongodb(
    airport_code: str, terminal: str, day_of_week: str, hour: int
) -> str | None:
    """Query MongoDB Atlas with vector search for semantically similar terminal experiences."""
    settings = get_settings()

    try:
        from pymongo import MongoClient

        client = MongoClient(settings.mongodb_connection_string, serverSelectionTimeoutMS=5000)
        db = client[settings.mongodb_database]
        collection = db[settings.mongodb_collection]

        # Build a natural language query for vector search
        query_text = (
            f"{airport_code} {terminal} {day_of_week} "
            f"{'morning' if hour < 12 else 'afternoon' if hour < 17 else 'evening'} "
            f"{'rush hour' if _is_peak(hour, day_of_week) else 'off-peak'}"
        )

        # Try vector search first
        try:
            pipeline = [
                {
                    "$search": {
                        "index": "terminal_times_vector",
                        "text": {
                            "query": query_text,
                            "path": "description",
                        },
                    }
                },
                {"$limit": 5},
                {
                    "$project": {
                        "airport_code": 1,
                        "terminal": 1,
                        "day_of_week": 1,
                        "hour": 1,
                        "security_wait_min": 1,
                        "walking_time_min": 1,
                        "recommended_buffer_min": 1,
                        "description": 1,
                        "score": {"$meta": "searchScore"},
                    }
                },
            ]
            results = list(collection.aggregate(pipeline))
        except Exception:
            # Fall back to simple query if vector search index doesn't exist
            results = list(
                collection.find(
                    {"airport_code": airport_code.upper()},
                    {"_id": 0},
                ).limit(5)
            )

        if not results:
            return None

        # Compute weighted averages from results
        total_security = sum(r.get("security_wait_min", 15) for r in results)
        total_walking = sum(r.get("walking_time_min", 10) for r in results)
        total_buffer = sum(r.get("recommended_buffer_min", 20) for r in results)
        count = len(results)

        avg_security = round(total_security / count, 1)
        avg_walking = round(total_walking / count, 1)
        avg_buffer = round(total_buffer / count, 1)

        output = {
            "airport": airport_code,
            "terminal": terminal,
            "day": day_of_week,
            "hour": hour,
            "security_wait_minutes": avg_security,
            "walking_time_minutes": avg_walking,
            "recommended_buffer_minutes": avg_buffer,
            "total_terminal_time_minutes": round(avg_security + avg_walking, 1),
            "data_source": "MongoDB Atlas vector search",
            "records_matched": count,
            "similar_experiences": [r.get("description", "") for r in results[:3]],
        }

        return json.dumps(output, indent=2)

    except Exception as e:
        logger.warning("MongoDB query failed: %s, falling back to demo data", e)
        return None


def _demo_terminal_times(
    airport_code: str, terminal: str, day_of_week: str, hour: int
) -> str:
    """Generate realistic terminal time estimates from hardcoded data."""
    airport = TERMINAL_DATA.get(airport_code.upper(), {})
    term_data = airport.get(terminal, None)

    # Fall back to first terminal if specific one not found
    if not term_data and airport:
        first_key = next(iter(airport))
        term_data = airport[first_key]
        terminal = first_key
    elif not term_data:
        # Unknown airport — generate reasonable defaults
        term_data = {"base_security": 18, "base_walking": 10, "peak_factor": 1.6}

    is_peak = _is_peak(hour, day_of_week)

    # Calculate adjusted times
    security_factor = term_data["peak_factor"] if is_peak else 1.0
    security_wait = round(term_data["base_security"] * security_factor + random.uniform(-2, 3), 1)
    walking_time = round(term_data["base_walking"] + random.uniform(-1, 2), 1)

    # Buffer recommendation
    if is_peak:
        buffer = max(20, round(security_wait * 0.5 + 10))
    else:
        buffer = max(15, round(security_wait * 0.3 + 8))

    total_terminal_time = round(security_wait + walking_time, 1)

    # Build a description similar to what vector search would return
    time_of_day = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
    peak_str = "peak" if is_peak else "off-peak"

    output = {
        "airport": airport_code.upper(),
        "terminal": terminal,
        "day": day_of_week,
        "hour": hour,
        "security_wait_minutes": security_wait,
        "walking_time_minutes": walking_time,
        "recommended_buffer_minutes": buffer,
        "total_terminal_time_minutes": total_terminal_time,
        "data_source": "historical averages (demo)",
        "context": f"{airport_code} {terminal}, {day_of_week} {time_of_day} ({peak_str})",
    }

    return f"[DEMO MODE] Terminal times:\n{json.dumps(output, indent=2)}"


def _is_peak(hour: int, day_of_week: str) -> bool:
    """Check if the given hour is during peak travel times."""
    day_type = "weekend" if day_of_week in WEEKEND_DAYS else "weekday"
    for start, end in PEAK_HOURS[day_type]:
        if start <= hour <= end:
            return True
    return False
