"""Google Maps Routes API integration for ground route computation.

Provides the compute_route tool that queries the Google Maps Routes API
with traffic-aware routing. Falls back to Haversine-based estimates
when the API key is not configured.
"""

from __future__ import annotations

import json
import math
import random
from datetime import datetime, timezone

import httpx

from google.antigravity import ToolContext

from config import get_settings

# ── Airport coordinates ─────────────────────────────────────────────────────

AIRPORT_COORDS = {
    "ORD": (41.9742, -87.9073),
    "LAX": (33.9425, -118.4081),
    "JFK": (40.6413, -73.7781),
    "SFO": (37.6213, -122.3790),
    "ATL": (33.6407, -84.4277),
    "DFW": (32.8998, -97.0403),
    "DEN": (39.8561, -104.6737),
    "SEA": (47.4502, -122.3088),
    "MIA": (25.7959, -80.2870),
    "BOS": (42.3656, -71.0096),
    "EWR": (40.6895, -74.1745),
    "LGA": (40.7769, -73.8740),
    "PHX": (33.4373, -112.0078),
    "IAH": (29.9902, -95.3368),
    "MSP": (44.8848, -93.2223),
}


def compute_route(
    origin_lat: float,
    origin_lng: float,
    destination_airport_code: str,
    ctx: ToolContext,
) -> str:
    """Computes driving route with live traffic data from Google Maps Routes API.

    Returns estimated drive time, distance, and current traffic conditions
    for the route from the user's location to the destination airport.

    Args:
        origin_lat: User's starting latitude (e.g., 41.8781 for downtown Chicago).
        origin_lng: User's starting longitude (e.g., -87.6298 for downtown Chicago).
        destination_airport_code: IATA airport code (e.g., "ORD", "LAX", "JFK").
    """
    settings = get_settings()

    # Track API usage
    call_count = ctx.get_state("maps_api_calls", 0) + 1
    ctx.set_state("maps_api_calls", call_count)

    if settings.has_google_maps:
        return _query_google_maps(origin_lat, origin_lng, destination_airport_code, ctx, settings)
    else:
        return _demo_route(origin_lat, origin_lng, destination_airport_code, ctx)


def _query_google_maps(
    origin_lat: float,
    origin_lng: float,
    airport_code: str,
    ctx: ToolContext,
    settings,
) -> str:
    """Query the real Google Maps Routes API."""
    dest_coords = AIRPORT_COORDS.get(airport_code.upper())
    if not dest_coords:
        return f"Unknown airport code: {airport_code}. Cannot compute route."

    dest_lat, dest_lng = dest_coords

    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": settings.google_maps_api_key,
        "X-Goog-FieldMask": "routes.duration,routes.distanceMeters,routes.travelAdvisory",
    }

    payload = {
        "origin": {
            "location": {"latLng": {"latitude": origin_lat, "longitude": origin_lng}}
        },
        "destination": {
            "location": {"latLng": {"latitude": dest_lat, "longitude": dest_lng}}
        },
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
    }

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(settings.google_maps_routes_url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        routes = data.get("routes", [])
        if not routes:
            return "No route found. The destination may be unreachable by car."

        route = routes[0]
        duration_str = route.get("duration", "0s")
        duration_seconds = int(duration_str.rstrip("s"))
        distance_meters = route.get("distanceMeters", 0)

        # Determine traffic level from duration vs straight-line estimate
        straight_line_km = _haversine_km(origin_lat, origin_lng, dest_lat, dest_lng)
        expected_seconds = (straight_line_km / 80) * 3600  # ~80 km/h baseline
        ratio = duration_seconds / max(expected_seconds, 1)

        if ratio > 1.5:
            traffic_level = "heavy"
        elif ratio > 1.2:
            traffic_level = "moderate"
        else:
            traffic_level = "low"

        result = {
            "duration_minutes": round(duration_seconds / 60, 1),
            "distance_miles": round(distance_meters / 1609.34, 1),
            "traffic_level": traffic_level,
            "airport": airport_code,
            "api_calls_used": ctx.get_state("maps_api_calls", 0),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        ctx.set_state("last_route", result)
        return json.dumps(result, indent=2)

    except httpx.TimeoutException:
        raise Exception(f"Google Maps API timed out computing route to {airport_code}. Consider using the calculate_distance_fallback tool.")
    except httpx.HTTPStatusError as e:
        raise Exception(f"Google Maps API error: HTTP {e.response.status_code}. Consider using the calculate_distance_fallback tool.")
    except Exception as e:
        raise Exception(f"Route computation failed: {str(e)}. Consider using the calculate_distance_fallback tool.")


def _demo_route(
    origin_lat: float,
    origin_lng: float,
    airport_code: str,
    ctx: ToolContext,
) -> str:
    """Generate a realistic demo route estimate."""
    dest_coords = AIRPORT_COORDS.get(airport_code.upper())
    if not dest_coords:
        return f"[DEMO] Unknown airport code: {airport_code}"

    dest_lat, dest_lng = dest_coords
    distance_km = _haversine_km(origin_lat, origin_lng, dest_lat, dest_lng)
    distance_miles = distance_km * 0.621371

    # Simulate traffic variation
    hour = datetime.now().hour
    if 7 <= hour <= 9 or 16 <= hour <= 19:
        traffic_factor = random.uniform(1.4, 2.0)
        traffic_level = "heavy"
    elif 10 <= hour <= 15:
        traffic_factor = random.uniform(1.1, 1.4)
        traffic_level = "moderate"
    else:
        traffic_factor = random.uniform(0.9, 1.1)
        traffic_level = "low"

    # Base speed: ~45 mph average
    base_minutes = (distance_miles / 45) * 60
    adjusted_minutes = base_minutes * traffic_factor

    # Add some randomness for realism
    adjusted_minutes += random.uniform(-3, 5)
    adjusted_minutes = max(10, adjusted_minutes)  # Minimum 10 min

    result = {
        "duration_minutes": round(adjusted_minutes, 1),
        "distance_miles": round(distance_miles, 1),
        "traffic_level": traffic_level,
        "airport": airport_code,
        "api_calls_used": ctx.get_state("maps_api_calls", 0),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "note": "DEMO MODE — estimate based on distance calculation with simulated traffic",
    }

    ctx.set_state("last_route", result)
    return f"[DEMO MODE] Route to {airport_code}:\n{json.dumps(result, indent=2)}"


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great-circle distance between two points in km."""
    R = 6371.0  # Earth radius in km
    lat1_r, lat2_r = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1_r) * math.cos(lat2_r) * math.sin(dlon / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
