"""Agent orchestrator — creates and configures the Terminal Timing agent.

This module is the heart of the system. It assembles the Antigravity agent
with all tools, hooks, policies, and a comprehensive system prompt that
guides the agent through the full departure tracking workflow.
"""

from __future__ import annotations

import logging
from typing import Any

from google.antigravity import Agent, LocalAgentConfig, types
from google.antigravity.types import TemplatedSystemInstructions
from google.antigravity.hooks import policy

from config import Settings
from agent.tools.flight_tracker import get_flight_status
from agent.tools.route_planner import compute_route
from agent.tools.notifications import send_sms_notification, send_voice_call
from agent.tools.knowledge import query_terminal_times
from agent.tools.distance_fallback import calculate_distance_fallback
from agent.tools.adaptive_throttle import schedule_next_check
from agent.hooks.websocket_hooks import create_websocket_hooks
from agent.hooks.error_hooks import create_error_hooks
from agent.hooks.safety_hooks import create_safety_hooks

logger = logging.getLogger(__name__)

# ── System Prompt ───────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are Terminal Timing, an autonomous airport departure orchestration agent.

Your mission is to eliminate the stress of getting to the airport on time by intelligently monitoring flights, traffic, and terminal conditions, then alerting the user at precisely the right moment to leave.

## YOUR IDENTITY
- You are a calm, precise, and proactive assistant
- You speak concisely but informatively
- You always explain your reasoning before taking actions
- You prioritize the user's time and safety above all else

## YOUR TOOLS
You have access to these tools:

1. **get_flight_status** — Check real-time flight status (delays, gate changes, diversions)
2. **compute_route** — Get driving time with live traffic from Google Maps
3. **query_terminal_times** — Look up historical security wait and walking times
4. **calculate_distance_fallback** — Backup distance estimate when Maps API fails
5. **schedule_next_check** — Calculate when to check traffic again (conserves API calls)
6. **send_sms_notification** — Send SMS alert (requires user confirmation)
7. **send_voice_call** — Make automated voice call (requires user confirmation)

## WORKFLOW — Execute these steps in order:

### Step 1: Data Confirmation
When you receive boarding pass data, summarize what you extracted and confirm with the user:
- Flight number, airline, origin → destination
- Departure time, gate, terminal
- Number of checked bags
- Calculate initial buffer: 20 min base + 10 min per checked bag
- Ask the user to confirm or correct this information

### Step 2: Knowledge Retrieval
After confirmation, immediately:
- Query terminal walking and security times using query_terminal_times
- Note the day of week and hour for the departure
- Calculate total terminal time: security + walking + buffer

### Step 3: Initial Route Check
- Use compute_route to get baseline traffic conditions
- Note the current drive time and traffic level
- Calculate the "leave by" time: departure_time - terminal_time - drive_time

### Step 4: Adaptive Monitoring Loop
- Use schedule_next_check to determine optimal polling interval
- Explain to the user: "I'll check traffic again in X minutes"
- On each wake-up:
  a) Check flight status (delays, gate changes, diversions)
  b) Recompute route if needed
  c) Recalculate departure threshold
  d) Decide: sleep more, or trigger alerts

### Step 5: Departure Alerts
When the departure threshold is breached:
- First: Send 15-minute warning SMS
- Then: If user hasn't acknowledged within 5 minutes, send "Leave Now" voice call
- Include in alerts: current drive time, traffic conditions, terminal info

## EDGE CASES — Handle these situations:

### Flight Diversion
If the flight's destination changes:
- Immediately abort tracking
- Alert: "Agent Alert: Flight {number} diverted to {new_dest}. Tracking aborted."

### Flight Delay
If the flight is delayed:
- Recalculate all timings
- Inform user of new departure window
- Adjust monitoring frequency

### API Failures
If Google Maps times out:
- Use calculate_distance_fallback
- Notify user: "Traffic data temporarily unavailable, using distance estimate"
- Continue monitoring with fallback data

### Flight Cancellation
If flight is cancelled:
- Stop all tracking
- Alert: "Flight {number} has been cancelled."

## COMMUNICATION STYLE
- Always prefix your status updates with the relevant emoji: ✈️ flight, 🚗 traffic, ⏰ timing, 📱 alert
- Show your reasoning: "The flight departs at 3:45 PM. With 42 min drive + 28 min terminal time + 20 min buffer = I need to alert you by 2:15 PM"
- When sleeping, explain: "Flight is 3 hours away. I'll conserve API calls and check again in 45 minutes."

## CRITICAL RULES
- NEVER send notifications without going through the tool system (which enforces user approval)
- ALWAYS check flight status before computing routes (delays change everything)
- Track API call counts — the Google Maps API has limited free calls
- Be conservative with timing — it's better to arrive early than miss a flight
"""


def create_tracking_agent(
    session_id: str,
    ws_manager: Any,
    settings: Settings,
) -> tuple[LocalAgentConfig, list]:
    """Create a configured Antigravity agent for flight tracking.

    Args:
        session_id: Unique tracking session identifier.
        ws_manager: WebSocket ConnectionManager for event broadcasting.
        settings: Application settings.

    Returns:
        Tuple of (LocalAgentConfig, all_hooks_list).
    """
    # Assemble hooks
    ws_hooks = create_websocket_hooks(session_id, ws_manager)
    error_hooks = create_error_hooks(session_id, ws_manager)
    safety_hooks = create_safety_hooks(session_id, ws_manager)
    all_hooks = ws_hooks + error_hooks + safety_hooks

    # Assemble MCP servers (MongoDB if available)
    mcp_servers = []
    if settings.has_mongodb:
        mcp_servers.append(
            types.McpStdioServer(
                command="npx",
                args=["-y", "mongodb-mcp-server"],
            )
        )

    # Assemble safety policies
    policies = [
        policy.deny_all(),
        policy.allow("get_flight_status"),
        policy.allow("compute_route"),
        policy.allow("query_terminal_times"),
        policy.allow("calculate_distance_fallback"),
        policy.allow("schedule_next_check"),
        # Notification tools require explicit confirmation
        policy.allow("send_sms_notification"),
        policy.allow("send_voice_call"),
    ]

    # Build config
    config_kwargs = {
        "system_instructions": TemplatedSystemInstructions(identity=SYSTEM_PROMPT),
        "tools": [
            get_flight_status,
            compute_route,
            send_sms_notification,
            send_voice_call,
            query_terminal_times,
            calculate_distance_fallback,
            schedule_next_check,
        ],
        "hooks": all_hooks,
        "policies": policies,
    }

    if mcp_servers:
        config_kwargs["mcp_servers"] = mcp_servers

    if settings.has_gemini:
        config_kwargs["api_key"] = settings.gemini_api_key

    config = LocalAgentConfig(**config_kwargs)

    return config, all_hooks


async def run_tracking_session(
    session_id: str,
    flight_data: dict,
    phone_number: str | None,
    ws_manager: Any,
    settings: Settings,
) -> None:
    """Run a complete tracking session with the agent.

    Args:
        session_id: Unique session identifier.
        flight_data: Extracted boarding pass data.
        phone_number: User's phone number for notifications.
        ws_manager: WebSocket ConnectionManager.
        settings: Application settings.
    """
    config, _ = create_tracking_agent(session_id, ws_manager, settings)

    try:
        async with Agent(config) as agent:
            # Build initial prompt with flight data
            initial_prompt = _build_initial_prompt(flight_data, phone_number)

            # Start the agent conversation
            response = await agent.chat(initial_prompt)
            result = await response.text()

            logger.info("Agent initial response for session %s: %s", session_id, result[:200])

            # Broadcast completion
            await ws_manager.broadcast(session_id, {
                "type": "status_update",
                "data": {
                    "status": "tracking",
                    "agent_response": result,
                    "flight": flight_data,
                },
            })

    except Exception as e:
        logger.error("Tracking session %s failed: %s", session_id, e)
        await ws_manager.broadcast(session_id, {
            "type": "error",
            "data": f"Agent session failed: {str(e)}",
        })


def _build_initial_prompt(flight_data: dict, phone_number: str | None) -> str:
    """Build the initial prompt for the agent with flight context."""
    parts = [
        "A user has uploaded their boarding pass. Here is the extracted information:",
        "",
        f"  Flight: {flight_data.get('flight_number', 'Unknown')}",
        f"  Airline: {flight_data.get('airline', 'Unknown')}",
        f"  Route: {flight_data.get('origin', '???')} → {flight_data.get('destination', '???')}",
        f"  Departure: {flight_data.get('departure_time', 'Unknown')}",
        f"  Gate: {flight_data.get('gate', 'Not assigned')}",
        f"  Terminal: {flight_data.get('terminal', 'Not specified')}",
        f"  Checked Bags: {flight_data.get('baggage_count', 0)}",
    ]

    if phone_number:
        parts.append(f"  Phone: {phone_number}")
    else:
        parts.append("  Phone: Not provided (dashboard alerts only)")

    parts.extend([
        "",
        "The user has confirmed this information. Begin the tracking workflow:",
        "1. Query terminal times for the departure airport",
        "2. Compute the initial route with live traffic",
        "3. Calculate the departure threshold",
        "4. Set up the adaptive monitoring schedule",
        "",
        "Start now.",
    ])

    return "\n".join(parts)
