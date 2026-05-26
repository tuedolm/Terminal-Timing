"""Adaptive throttling for API call conservation.

Provides the schedule_next_check tool that calculates optimal intervals
between traffic checks to conserve Google Maps API quota while ensuring
timely departure alerts.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from google.antigravity import ToolContext


# ── Throttling thresholds ───────────────────────────────────────────────────

SLEEP_INTERVALS = [
    # (min_until_departure, sleep_minutes, label)
    (180, 45, "Flight 3+ hours away — long sleep"),
    (120, 30, "Flight 2-3 hours away — medium sleep"),
    (60, 15, "Flight 1-2 hours away — regular checks"),
    (30, 5, "Flight 30-60 min away — frequent checks"),
    (0, 2, "Flight <30 min — critical monitoring"),
]

TRAFFIC_MULTIPLIERS = {
    "low": 1.2,       # Can check less often
    "moderate": 1.0,  # Normal interval
    "heavy": 0.5,     # Check more often
}

# Google Maps free tier: 10,000 requests/month ≈ ~333/day ≈ ~14/hour
MAX_RECOMMENDED_DAILY_CALLS = 300


def schedule_next_check(
    minutes_until_departure: float,
    current_traffic_level: str,
    ctx: ToolContext,
) -> str:
    """Calculates the optimal time to next check traffic, conserving API calls.

    Uses a tiered interval system based on departure urgency and current
    traffic conditions. Heavy traffic triggers more frequent checks.
    Tracks total API usage to stay within quota limits.

    Args:
        minutes_until_departure: Minutes remaining until scheduled flight departure.
        current_traffic_level: Current traffic level from last route check ("low", "moderate", or "heavy").
    """
    # Track checks
    total_checks = ctx.get_state("total_checks", 0) + 1
    maps_calls = ctx.get_state("maps_api_calls", 0)
    ctx.set_state("total_checks", total_checks)

    # Determine base sleep interval
    base_sleep = 2  # Default to shortest
    label = "critical monitoring"
    for threshold, interval, desc in SLEEP_INTERVALS:
        if minutes_until_departure > threshold:
            base_sleep = interval
            label = desc
            break

    # Apply traffic multiplier
    multiplier = TRAFFIC_MULTIPLIERS.get(current_traffic_level.lower(), 1.0)
    adjusted_sleep = max(2, round(base_sleep * multiplier))

    # Check if we're approaching API limits
    api_warning = None
    if maps_calls > MAX_RECOMMENDED_DAILY_CALLS * 0.8:
        adjusted_sleep = max(adjusted_sleep, 15)  # Force minimum 15 min
        api_warning = (
            f"API usage high ({maps_calls} calls). "
            f"Increasing check interval to conserve quota."
        )

    # Determine if departure threshold is breached
    # Account for: drive time + terminal time + buffer
    last_route = ctx.get_state("last_route", {})
    drive_minutes = last_route.get("duration_minutes", 0)
    departure_threshold_breached = minutes_until_departure <= (drive_minutes + 45)

    result = {
        "recommended_sleep_minutes": adjusted_sleep,
        "reason": label,
        "traffic_level": current_traffic_level,
        "traffic_multiplier": multiplier,
        "minutes_until_departure": round(minutes_until_departure, 1),
        "total_checks_so_far": total_checks,
        "maps_api_calls_used": maps_calls,
        "departure_threshold_breached": departure_threshold_breached,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    if api_warning:
        result["api_warning"] = api_warning

    if departure_threshold_breached:
        result["action_required"] = (
            "⚠️ DEPARTURE THRESHOLD BREACHED — The user should leave soon! "
            "Send a 15-minute warning SMS now, followed by a 'Leave Now' voice call."
        )

    return json.dumps(result, indent=2)
