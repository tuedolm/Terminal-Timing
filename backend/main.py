"""Terminal Timing — FastAPI Backend Application.

Serves the REST API, WebSocket endpoint, and manages agent tracking sessions.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from config import get_settings
from websocket.manager import manager as ws_manager
from agent.schemas import (
    BoardingPassData,
    TrackingSession,
    SessionStatus,
    UploadResponse,
    TrackRequest,
    ConfirmRequest,
)
from agent.orchestrator import run_tracking_session
from agent.tools.boarding_pass import extract_boarding_pass, DEMO_BOARDING_PASS

# ── Logging ─────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("terminal_timing")

# ── App Setup ───────────────────────────────────────────────────────────────

app = FastAPI(
    title="Terminal Timing",
    description="Autonomous airport departure orchestration agent",
    version="0.1.0",
)

settings = get_settings()

# CORS for Astro frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        settings.frontend_url,
        "http://localhost:4321",
        "http://localhost:3000",
        "http://127.0.0.1:4321",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── In-memory session store ─────────────────────────────────────────────────

sessions: dict[str, TrackingSession] = {}
session_tasks: dict[str, asyncio.Task] = {}


# ── REST Endpoints ──────────────────────────────────────────────────────────


@app.get("/")
async def root():
    """Health check."""
    return {
        "service": "Terminal Timing",
        "status": "operational",
        "version": "0.1.0",
        "demo_mode": settings.demo_mode or not settings.has_gemini,
        "services": {
            "gemini": settings.has_gemini,
            "flightaware": settings.has_flightaware,
            "google_maps": settings.has_google_maps,
            "twilio": settings.has_twilio,
            "mongodb": settings.has_mongodb,
        },
    }


@app.post("/api/upload", response_model=UploadResponse)
async def upload_boarding_pass(file: UploadFile = File(...)):
    """Upload a boarding pass image for data extraction."""
    session_id = str(uuid.uuid4())[:8]

    # Save uploaded file
    settings.ensure_dirs()
    file_path = settings.upload_dir / f"{session_id}_{file.filename}"

    try:
        content = await file.read()
        file_path.write_bytes(content)
        logger.info("Saved upload: %s (%d bytes)", file_path, len(content))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save file: {e}")

    # Extract boarding pass data
    # For demo mode or if Gemini is not available, use demo data
    if settings.has_gemini:
        try:
            from google.antigravity import Agent, LocalAgentConfig

            async with Agent(LocalAgentConfig(api_key=settings.gemini_api_key)) as agent:
                extracted = await extract_boarding_pass(str(file_path), agent)
        except Exception as e:
            logger.warning("Gemini extraction failed: %s, using demo data", e)
            extracted = DEMO_BOARDING_PASS
    else:
        extracted = DEMO_BOARDING_PASS

    # Create session
    flight_data = BoardingPassData(**extracted)
    session = TrackingSession(
        session_id=session_id,
        status=SessionStatus.WAITING_CONFIRMATION,
        flight_data=flight_data,
    )
    sessions[session_id] = session

    # Broadcast extracted data for HITL confirmation
    await ws_manager.broadcast(session_id, {
        "type": "confirm_request",
        "data": {
            "session_id": session_id,
            **flight_data.model_dump(),
            "buffer_minutes": 20 + (flight_data.baggage_count * 10),
        },
    })

    return UploadResponse(
        session_id=session_id,
        extracted_data=flight_data,
        message="Boarding pass extracted. Please confirm details to start tracking.",
    )


@app.post("/api/track")
async def start_tracking(request: TrackRequest):
    """Start tracking with manually entered flight data (or demo data)."""
    session_id = str(uuid.uuid4())[:8]

    flight_data = BoardingPassData(
        airline=request.flight_number[:2] + " Airlines",
        flight_number=request.flight_number,
        origin=request.origin,
        destination=request.destination,
        departure_time=request.departure_time,
        gate=request.gate,
        terminal=request.terminal,
        baggage_count=request.baggage_count,
    )

    session = TrackingSession(
        session_id=session_id,
        status=SessionStatus.TRACKING,
        flight_data=flight_data,
        phone_number=request.phone_number,
    )
    sessions[session_id] = session

    # Start agent tracking in background
    task = asyncio.create_task(
        _run_agent_session(session_id, flight_data.model_dump(), request.phone_number)
    )
    session_tasks[session_id] = task

    return {
        "session_id": session_id,
        "status": "tracking",
        "message": f"Tracking started for {request.flight_number}",
        "flight_data": flight_data.model_dump(),
    }


@app.post("/api/confirm/{session_id}")
async def confirm_tracking(session_id: str, request: ConfirmRequest):
    """HITL confirmation from the dashboard to start tracking."""
    session = sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if not request.confirmed:
        session.status = SessionStatus.ABORTED
        await ws_manager.broadcast(session_id, {
            "type": "status_update",
            "data": {"status": "aborted", "reason": "User declined"},
        })
        return {"status": "aborted"}

    # Apply corrections if any
    if request.corrections and session.flight_data:
        flight_dict = session.flight_data.model_dump()
        flight_dict.update(request.corrections)
        session.flight_data = BoardingPassData(**flight_dict)

    if request.phone_number:
        session.phone_number = request.phone_number

    session.status = SessionStatus.TRACKING

    # Start agent tracking
    flight_dict = session.flight_data.model_dump() if session.flight_data else DEMO_BOARDING_PASS
    task = asyncio.create_task(
        _run_agent_session(session_id, flight_dict, session.phone_number)
    )
    session_tasks[session_id] = task

    await ws_manager.broadcast(session_id, {
        "type": "status_update",
        "data": {"status": "tracking", "message": "Tracking confirmed and started"},
    })

    return {"status": "tracking", "session_id": session_id}


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str):
    """Get current tracking session state."""
    session = sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session.model_dump()


@app.post("/api/demo")
async def start_demo():
    """Start a demo tracking session with pre-filled data."""
    session_id = str(uuid.uuid4())[:8]

    flight_data = BoardingPassData(**DEMO_BOARDING_PASS)
    session = TrackingSession(
        session_id=session_id,
        status=SessionStatus.TRACKING,
        flight_data=flight_data,
        phone_number=None,
    )
    sessions[session_id] = session

    # Start agent
    task = asyncio.create_task(
        _run_agent_session(session_id, DEMO_BOARDING_PASS, None)
    )
    session_tasks[session_id] = task

    return {
        "session_id": session_id,
        "status": "tracking",
        "message": "Demo session started",
        "flight_data": flight_data.model_dump(),
    }


# ── WebSocket Endpoint ──────────────────────────────────────────────────────


@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    """WebSocket endpoint for real-time Glass Box event streaming."""
    await ws_manager.connect(session_id, websocket)

    # Send current session state if it exists
    session = sessions.get(session_id)
    if session:
        await ws_manager.send_personal(websocket, {
            "type": "status_update",
            "data": {
                "status": session.status.value,
                "flight": session.flight_data.model_dump() if session.flight_data else None,
            },
        })

    try:
        while True:
            # Keep connection alive, handle incoming messages
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
                # Handle client-side events (e.g., user location updates)
                if msg.get("type") == "location_update":
                    if session:
                        # Store user location for route computation
                        session_meta = sessions.get(session_id)
                        if session_meta:
                            # Could store lat/lng for route updates
                            pass
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        ws_manager.disconnect(session_id, websocket)
        logger.info("WebSocket disconnected for session %s", session_id)


# ── Background Agent Runner ────────────────────────────────────────────────


async def _run_agent_session(
    session_id: str,
    flight_data: dict,
    phone_number: str | None,
) -> None:
    """Run the agent tracking session as a background task."""
    logger.info("Starting agent session %s for flight %s", session_id, flight_data.get("flight_number"))

    try:
        await run_tracking_session(
            session_id=session_id,
            flight_data=flight_data,
            phone_number=phone_number,
            ws_manager=ws_manager,
            settings=settings,
        )
    except Exception as e:
        logger.error("Agent session %s error: %s", session_id, e)
        await ws_manager.broadcast(session_id, {
            "type": "error",
            "data": f"Agent session error: {str(e)}",
        })
    finally:
        # Update session status
        session = sessions.get(session_id)
        if session and session.status == SessionStatus.TRACKING:
            session.status = SessionStatus.COMPLETED


# ── Startup / Shutdown ──────────────────────────────────────────────────────


@app.on_event("startup")
async def startup():
    """Application startup tasks."""
    settings.ensure_dirs()
    logger.info("Terminal Timing backend starting on port %s", settings.backend_port)
    logger.info("Demo mode: %s", settings.demo_mode or not settings.has_gemini)
    logger.info("Services: FlightAware=%s, Maps=%s, Twilio=%s, MongoDB=%s, Gemini=%s",
                settings.has_flightaware, settings.has_google_maps,
                settings.has_twilio, settings.has_mongodb, settings.has_gemini)


@app.on_event("shutdown")
async def shutdown():
    """Cancel all running agent tasks on shutdown."""
    for task_id, task in session_tasks.items():
        if not task.done():
            task.cancel()
            logger.info("Cancelled agent task for session %s", task_id)
