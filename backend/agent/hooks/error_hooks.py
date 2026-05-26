"""Error recovery hooks for graceful API fallbacks.

Detects failures in external API calls (Google Maps, FlightAware) and
instructs the agent to use fallback tools, while broadcasting alerts
to the Glass Box dashboard.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from google.antigravity.hooks import hooks
from google.antigravity import types

logger = logging.getLogger(__name__)


def create_error_hooks(session_id: str, ws_manager: Any) -> list:
    """Create error recovery hooks bound to a session.

    Args:
        session_id: The tracking session ID.
        ws_manager: The ConnectionManager instance.

    Returns:
        List of error hook functions.
    """

    @hooks.on_tool_error
    async def error_recovery_hook(data: Exception) -> Optional[str]:
        error_msg = str(data)
        logger.warning("Tool error in session %s: %s", session_id, error_msg)

        # Google Maps API failure → suggest distance fallback
        if any(kw in error_msg.lower() for kw in ["maps api", "timeout", "route", "google"]):
            await ws_manager.broadcast(session_id, {
                "type": "alert",
                "data": (
                    "⚠️ Google Maps API unavailable. Switching to distance-based "
                    "fallback estimation. Real-time traffic data is temporarily unavailable."
                ),
            })
            return (
                "[TOOL ERROR RECOVERY] The Google Maps Routes API is currently unavailable. "
                "Please use the calculate_distance_fallback tool instead to estimate drive time. "
                "Inform the user that traffic data is temporarily unavailable and you are "
                "relying on distance-based estimates."
            )

        # FlightAware failure → use cached data
        if any(kw in error_msg.lower() for kw in ["flightaware", "aeroapi", "flight"]):
            await ws_manager.broadcast(session_id, {
                "type": "alert",
                "data": (
                    "⚠️ FlightAware API error. Using last known flight status. "
                    "Will retry on next check cycle."
                ),
            })
            return (
                "[TOOL ERROR RECOVERY] FlightAware API returned an error. "
                "The last known flight status is still valid. Continue monitoring "
                "and retry the flight status check on the next cycle."
            )

        # Twilio failure
        if any(kw in error_msg.lower() for kw in ["twilio", "sms", "voice", "call"]):
            await ws_manager.broadcast(session_id, {
                "type": "error",
                "data": f"❌ Notification delivery failed: {error_msg}",
            })
            return (
                "[TOOL ERROR RECOVERY] The notification could not be delivered. "
                "Alert the user through the dashboard that the SMS/call failed, "
                "and display the departure alert message in the dashboard directly."
            )

        # MongoDB failure → suggest demo data
        if any(kw in error_msg.lower() for kw in ["mongodb", "mongo", "database"]):
            await ws_manager.broadcast(session_id, {
                "type": "alert",
                "data": "⚠️ Database unavailable. Using historical average estimates.",
            })
            return (
                "[TOOL ERROR RECOVERY] MongoDB is unavailable. "
                "Use the query_terminal_times tool which will automatically "
                "fall back to historical average data."
            )

        # Generic error — broadcast and propagate
        await ws_manager.broadcast(session_id, {
            "type": "error",
            "data": f"Tool error: {error_msg[:200]}",
        })
        return None  # Let the error propagate

    return [error_recovery_hook]
