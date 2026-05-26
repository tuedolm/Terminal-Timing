"""Pydantic models for Terminal Timing data structures."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# ── Enums ────────────────────────────────────────────────────────────────────

class SessionStatus(str, Enum):
    """Tracking session lifecycle states."""
    WAITING_UPLOAD = "waiting_upload"
    WAITING_CONFIRMATION = "waiting_confirmation"
    TRACKING = "tracking"
    SLEEPING = "sleeping"
    ALERTING = "alerting"
    COMPLETED = "completed"
    ABORTED = "aborted"


class TrafficLevel(str, Enum):
    """Traffic intensity levels."""
    LOW = "low"
    MODERATE = "moderate"
    HEAVY = "heavy"


# ── Boarding Pass ────────────────────────────────────────────────────────────

class BoardingPassData(BaseModel):
    """Extracted boarding pass information."""
    airline: str
    flight_number: str
    origin: str
    destination: str
    gate: Optional[str] = None
    terminal: Optional[str] = None
    departure_time: str
    baggage_count: int = 0


# ── Flight Status ────────────────────────────────────────────────────────────

class FlightStatus(BaseModel):
    """Real-time flight status data."""
    flight_number: str
    status: str  # "on_time", "delayed", "diverted", "cancelled", "landed"
    origin: str
    destination: str
    scheduled_departure: str
    estimated_departure: Optional[str] = None
    actual_departure: Optional[str] = None
    gate: Optional[str] = None
    terminal: Optional[str] = None
    is_diverted: bool = False
    delay_minutes: int = 0


# ── Route ────────────────────────────────────────────────────────────────────

class RouteEstimate(BaseModel):
    """Ground routing estimate from Maps API."""
    duration_seconds: int
    distance_meters: int
    traffic_level: TrafficLevel = TrafficLevel.MODERATE
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# ── Tracking Session ────────────────────────────────────────────────────────

class TrackingSession(BaseModel):
    """Full tracking session state."""
    session_id: str
    status: SessionStatus = SessionStatus.WAITING_UPLOAD
    flight_data: Optional[BoardingPassData] = None
    route_data: Optional[RouteEstimate] = None
    phone_number: Optional[str] = None
    alerts_sent: list[str] = Field(default_factory=list)
    buffer_minutes: int = 20
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    maps_api_calls: int = 0
    total_checks: int = 0


# ── Agent Events (WebSocket) ────────────────────────────────────────────────

class AgentEvent(BaseModel):
    """Event streamed to the Glass Box dashboard via WebSocket."""
    type: str  # thought, tool_call, tool_result, status_update, alert, error, confirm_request, sleep, session_start
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    data: Any = None


# ── API Request/Response ────────────────────────────────────────────────────

class UploadResponse(BaseModel):
    """Response from the boarding pass upload endpoint."""
    session_id: str
    extracted_data: Optional[BoardingPassData] = None
    message: str


class TrackRequest(BaseModel):
    """Request to start tracking a flight."""
    flight_number: str
    origin: str
    destination: str
    departure_time: str
    gate: Optional[str] = None
    terminal: Optional[str] = None
    baggage_count: int = 0
    phone_number: Optional[str] = None
    origin_lat: Optional[float] = None
    origin_lng: Optional[float] = None


class ConfirmRequest(BaseModel):
    """HITL confirmation from the dashboard."""
    confirmed: bool = True
    phone_number: Optional[str] = None
    corrections: Optional[dict[str, Any]] = None
