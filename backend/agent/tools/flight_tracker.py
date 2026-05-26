"""FlightAware AeroAPI integration for real-time flight tracking.

Provides the get_flight_status tool that queries FlightAware AeroAPI v4
for live flight status data. Falls back to realistic demo data when
the API key is not configured.
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone

import httpx

from google.antigravity import ToolContext

from config import get_settings

# ── Airport metadata for demo mode ──────────────────────────────────────────

AIRPORT_NAMES = {
    "ORD": "Chicago O'Hare",
    "LAX": "Los Angeles Intl",
    "JFK": "John F. Kennedy Intl",
    "SFO": "San Francisco Intl",
    "ATL": "Hartsfield-Jackson Atlanta",
    "DFW": "Dallas/Fort Worth Intl",
    "DEN": "Denver Intl",
    "SEA": "Seattle-Tacoma Intl",
    "MIA": "Miami Intl",
    "BOS": "Logan Intl",
    "EWR": "Newark Liberty Intl",
    "LGA": "LaGuardia",
    "PHX": "Phoenix Sky Harbor",
    "IAH": "George Bush Intercontinental",
    "MSP": "Minneapolis-Saint Paul Intl",
}

TERMINALS = {
    "ORD": ["T1", "T2", "T3", "T5"],
    "LAX": ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "TB"],
    "JFK": ["T1", "T2", "T4", "T5", "T7", "T8"],
    "SFO": ["T1", "T2", "T3", "TI"],
    "ATL": ["T-N", "T-S"],
}

GATES = ["A1", "A12", "B7", "B22", "C15", "C30", "D8", "D19", "E3", "E14"]


def get_flight_status(flight_number: str, ctx: ToolContext) -> str:
    """Gets real-time flight status from FlightAware AeroAPI.

    Returns current status, departure/arrival times, gate, terminal,
    and diversion information for the specified flight.

    Args:
        flight_number: IATA flight number (e.g., "DL123", "UA456", "AA789").
    """
    settings = get_settings()

    if settings.has_flightaware:
        return _query_flightaware(flight_number, ctx, settings)
    else:
        return _demo_flight_status(flight_number, ctx)


def _query_flightaware(flight_number: str, ctx: ToolContext, settings) -> str:
    """Query the real FlightAware AeroAPI."""
    url = f"{settings.flightaware_base_url}/flights/{flight_number}"
    headers = {"x-apikey": settings.flightaware_api_key}

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(url, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        flights = data.get("flights", [])
        if not flights:
            return f"No active flights found for {flight_number}."

        flight = flights[0]
        status_info = {
            "flight_number": flight_number,
            "status": flight.get("status", "unknown"),
            "origin": flight.get("origin", {}).get("code_iata", "???"),
            "destination": flight.get("destination", {}).get("code_iata", "???"),
            "scheduled_departure": flight.get("scheduled_out", "N/A"),
            "estimated_departure": flight.get("estimated_out"),
            "actual_departure": flight.get("actual_out"),
            "gate_origin": flight.get("gate_origin"),
            "gate_destination": flight.get("gate_destination"),
            "terminal_origin": flight.get("terminal_origin"),
            "terminal_destination": flight.get("terminal_destination"),
            "is_diverted": flight.get("diverted", False),
        }

        # Store in tool context for cross-turn tracking
        ctx.set_state("current_flight", status_info)
        ctx.set_state("last_flight_check", datetime.now(timezone.utc).isoformat())

        # Check for diversion
        prev_flight = ctx.get_state("current_flight_prev", None)
        if prev_flight and prev_flight.get("destination") != status_info["destination"]:
            status_info["diversion_detected"] = True
            status_info["original_destination"] = prev_flight["destination"]

        ctx.set_state("current_flight_prev", status_info)

        return json.dumps(status_info, indent=2)

    except httpx.TimeoutException:
        return f"FlightAware API timed out for {flight_number}. Try again shortly."
    except httpx.HTTPStatusError as e:
        return f"FlightAware API error for {flight_number}: HTTP {e.response.status_code}"
    except Exception as e:
        return f"Error querying FlightAware for {flight_number}: {str(e)}"


def _demo_flight_status(flight_number: str, ctx: ToolContext) -> str:
    """Generate realistic demo flight data."""
    # Parse airline and number
    airline_code = flight_number[:2].upper()
    airlines = {
        "DL": "Delta Air Lines", "UA": "United Airlines", "AA": "American Airlines",
        "WN": "Southwest Airlines", "B6": "JetBlue Airways", "AS": "Alaska Airlines",
        "NK": "Spirit Airlines", "F9": "Frontier Airlines",
    }
    airline = airlines.get(airline_code, "Demo Airlines")

    # Get or generate consistent demo data for this flight
    prev = ctx.get_state("demo_flight_data", None)
    if prev and prev.get("flight_number") == flight_number:
        # Return existing data with possible updates
        check_count = ctx.get_state("flight_check_count", 0) + 1
        ctx.set_state("flight_check_count", check_count)

        # Simulate status changes over time
        if check_count > 5:
            prev["status"] = "boarding"
        elif check_count > 3 and random.random() < 0.2:
            prev["status"] = "delayed"
            prev["delay_minutes"] = random.choice([15, 25, 40])
            prev["estimated_departure"] = "Updated based on delay"

        ctx.set_state("demo_flight_data", prev)
        ctx.set_state("current_flight", prev)
        return f"[DEMO MODE] Flight status for {flight_number}:\n{json.dumps(prev, indent=2)}"

    # Generate new demo data
    origins = ["JFK", "LAX", "ORD", "SFO", "ATL", "DFW"]
    destinations = ["ORD", "LAX", "JFK", "SFO", "MIA", "SEA", "BOS", "DEN"]
    origin = random.choice(origins)
    dest = random.choice([d for d in destinations if d != origin])

    # Departure 2-5 hours from now
    now = datetime.now(timezone.utc)
    dep_offset = random.randint(120, 300)
    dep_time = now + timedelta(minutes=dep_offset)

    # Status distribution: 80% on time, 15% delayed, 5% diverted
    roll = random.random()
    if roll < 0.05:
        status = "diverted"
        is_diverted = True
    elif roll < 0.20:
        status = "delayed"
        is_diverted = False
    else:
        status = "on_time"
        is_diverted = False

    gate = random.choice(GATES)
    terminal = random.choice(TERMINALS.get(origin, ["T1"]))

    status_info = {
        "flight_number": flight_number,
        "airline": airline,
        "status": status,
        "origin": origin,
        "destination": dest,
        "origin_name": AIRPORT_NAMES.get(origin, origin),
        "destination_name": AIRPORT_NAMES.get(dest, dest),
        "scheduled_departure": dep_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "estimated_departure": dep_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "gate": gate,
        "terminal": terminal,
        "is_diverted": is_diverted,
        "delay_minutes": random.randint(10, 45) if status == "delayed" else 0,
    }

    ctx.set_state("demo_flight_data", status_info)
    ctx.set_state("current_flight", status_info)
    ctx.set_state("flight_check_count", 1)

    return f"[DEMO MODE] Flight status for {flight_number}:\n{json.dumps(status_info, indent=2)}"
