"""WebSocket connection manager for broadcasting agent events to dashboard clients."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages WebSocket connections grouped by tracking session."""

    def __init__(self) -> None:
        self._connections: dict[str, list[WebSocket]] = {}

    async def connect(self, session_id: str, websocket: WebSocket) -> None:
        """Accept a WebSocket and register it under a session."""
        await websocket.accept()
        if session_id not in self._connections:
            self._connections[session_id] = []
        self._connections[session_id].append(websocket)
        logger.info("Client connected to session %s (%d total)", session_id, len(self._connections[session_id]))

    def disconnect(self, session_id: str, websocket: WebSocket) -> None:
        """Remove a WebSocket from a session."""
        if session_id in self._connections:
            try:
                self._connections[session_id].remove(websocket)
            except ValueError:
                pass
            if not self._connections[session_id]:
                del self._connections[session_id]
            logger.info("Client disconnected from session %s", session_id)

    async def broadcast(self, session_id: str, event: dict[str, Any]) -> None:
        """Send an event to all clients watching a session."""
        if session_id not in self._connections:
            return

        # Auto-add timestamp if missing
        if "timestamp" not in event:
            event["timestamp"] = datetime.now(timezone.utc).isoformat()

        payload = json.dumps(event)
        dead: list[WebSocket] = []

        for ws in self._connections[session_id]:
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
                logger.warning("Failed to send to client in session %s, marking for removal", session_id)

        # Clean up dead connections
        for ws in dead:
            self.disconnect(session_id, ws)

    async def send_personal(self, websocket: WebSocket, event: dict[str, Any]) -> None:
        """Send an event to a specific client."""
        if "timestamp" not in event:
            event["timestamp"] = datetime.now(timezone.utc).isoformat()
        try:
            await websocket.send_text(json.dumps(event))
        except Exception:
            logger.warning("Failed to send personal message")

    def get_connection_count(self, session_id: str) -> int:
        """Get the number of active connections for a session."""
        return len(self._connections.get(session_id, []))

    def has_connections(self, session_id: str) -> bool:
        """Check if a session has any active connections."""
        return session_id in self._connections and len(self._connections[session_id]) > 0


# Module-level singleton
manager = ConnectionManager()
