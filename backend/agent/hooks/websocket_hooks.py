"""WebSocket hooks that stream agent events to the Glass Box dashboard.

Uses a factory pattern to create hooks bound to a specific session and
WebSocket manager instance, enabling real-time visibility into the
agent's reasoning, tool calls, and decisions.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from google.antigravity.hooks import hooks
from google.antigravity import types

logger = logging.getLogger(__name__)


def create_websocket_hooks(session_id: str, ws_manager: Any) -> list:
    """Create lifecycle hooks that broadcast agent events to WebSocket clients.

    Args:
        session_id: The tracking session ID to broadcast to.
        ws_manager: The ConnectionManager instance.

    Returns:
        List of hook functions to register with the agent.
    """

    def _broadcast_sync(event: dict) -> None:
        """Fire-and-forget broadcast from sync context."""
        event["timestamp"] = datetime.now(timezone.utc).isoformat()
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                asyncio.ensure_future(ws_manager.broadcast(session_id, event))
            else:
                loop.run_until_complete(ws_manager.broadcast(session_id, event))
        except RuntimeError:
            # No event loop — log instead
            logger.info("WS broadcast (no loop): %s", json.dumps(event))

    # ── Session Start ────────────────────────────────────────────────────

    @hooks.on_session_start
    async def ws_session_start():
        await ws_manager.broadcast(session_id, {
            "type": "session_start",
            "data": {"session_id": session_id, "message": "Agent session initialized"},
        })

    # ── Pre-Tool Call ────────────────────────────────────────────────────

    @hooks.pre_tool_call_decide
    async def ws_pre_tool_hook(data: types.ToolCall) -> types.HookResult:
        tool_name = getattr(data, "name", str(data))
        tool_args = {}
        if hasattr(data, "args"):
            try:
                tool_args = dict(data.args) if data.args else {}
            except (TypeError, ValueError):
                tool_args = {"raw": str(data.args)}

        await ws_manager.broadcast(session_id, {
            "type": "tool_call",
            "data": {
                "name": tool_name,
                "args": tool_args,
            },
        })
        logger.info("Tool call: %s(%s)", tool_name, tool_args)
        return types.HookResult(allow=True)

    # ── Post-Tool Call ───────────────────────────────────────────────────

    @hooks.post_tool_call
    async def ws_post_tool_hook(data):
        result_str = str(data) if data else "No result"
        # Truncate very long results for the dashboard
        display_result = result_str[:500] + "..." if len(result_str) > 500 else result_str

        await ws_manager.broadcast(session_id, {
            "type": "tool_result",
            "data": {
                "result": display_result,
            },
        })

    # ── Post-Turn ────────────────────────────────────────────────────────

    @hooks.post_turn
    async def ws_post_turn_hook(data: str):
        await ws_manager.broadcast(session_id, {
            "type": "thought",
            "data": str(data) if data else "",
        })

    return [ws_session_start, ws_pre_tool_hook, ws_post_tool_hook, ws_post_turn_hook]
