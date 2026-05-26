"""Haversine distance-based fallback when Google Maps API is unavailable.

Provides a mathematical distance calculation tool that the agent uses
when the primary Google Maps Routes API times out or returns errors.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone


def calculate_distance_fallback(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
) -> str:
    """Calculates estimated drive time using straight-line distance when the Maps API is unavailable.

    This is a fallback tool — use compute_route first. Only use this tool
    if compute_route fails or times out. The estimate assumes average urban
    driving speed and does NOT account for real-time traffic.

    Args:
        origin_lat: Origin latitude (e.g., 41.8781).
        origin_lng: Origin longitude (e.g., -87.6298).
        dest_lat: Destination latitude (e.g., 41.9742).
        dest_lng: Destination longitude (e.g., -87.9073).
    """
    # Haversine formula
    R = 6371.0  # Earth radius in km
    lat1_r, lat2_r = math.radians(origin_lat), math.radians(dest_lat)
    dlat = math.radians(dest_lat - origin_lat)
    dlon = math.radians(dest_lng - origin_lng)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1_r) * math.cos(lat2_r) * math.sin(dlon / 2) ** 2
    )
    distance_km = R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    distance_miles = distance_km * 0.621371

    # Road distance is typically 1.3-1.5x straight-line distance
    road_factor = 1.4
    road_miles = distance_miles * road_factor

    # Estimate driving time at different speed assumptions
    urban_mph = 30  # Conservative urban average
    suburban_mph = 45
    highway_mph = 55

    # Use distance to guess route type
    if road_miles < 10:
        avg_speed = urban_mph
        route_type = "urban"
    elif road_miles < 30:
        avg_speed = suburban_mph
        route_type = "suburban"
    else:
        avg_speed = highway_mph
        route_type = "highway"

    estimated_minutes = (road_miles / avg_speed) * 60

    # Add 10% safety margin
    estimated_minutes_safe = estimated_minutes * 1.10

    result = {
        "straight_line_miles": round(distance_miles, 1),
        "estimated_road_miles": round(road_miles, 1),
        "estimated_drive_minutes": round(estimated_minutes_safe, 1),
        "assumed_avg_speed_mph": avg_speed,
        "route_type_assumption": route_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "warning": (
            "⚠️ FALLBACK ESTIMATE — This calculation does NOT use real-time "
            "traffic data. Actual drive time may vary significantly. "
            "A 10% safety margin has been added."
        ),
    }

    return (
        f"⚠️ FALLBACK DISTANCE ESTIMATE (Maps API unavailable):\n"
        f"{json.dumps(result, indent=2)}"
    )
