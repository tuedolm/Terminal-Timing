# ✈ Terminal Timing — Autonomous Airport Departure Agent

> **Google Cloud Rapid Agent Hackathon Submission**
> An AI-powered orchestration system that eliminates the friction of airport transportation by reasoning through live aviation data and dynamic ground traffic.

## 🏗 Architecture

```
┌─────────────────────────────────────────────────────────┐
│  Astro 6 Frontend — "The Glass Box"                     │
│  Real-time dashboard showing agent thought process      │
│  WebSocket ↔ FastAPI backend                            │
└───────────────────┬─────────────────────────────────────┘
                    │
┌───────────────────▼─────────────────────────────────────┐
│  FastAPI Backend                                         │
│  REST API + WebSocket event streaming                   │
│  Agent session management                                │
└───────────────────┬─────────────────────────────────────┘
                    │
┌───────────────────▼─────────────────────────────────────┐
│  Google Antigravity SDK Agent                            │
│  Gemini 3.5 Flash + 7 custom tools                      │
│  Lifecycle hooks → Glass Box streaming                   │
│  Safety policies + prompt injection protection           │
└───────────────────┬─────────────────────────────────────┘
                    │
┌───────────────────▼─────────────────────────────────────┐
│  External Services                                       │
│  FlightAware AeroAPI · Google Maps Routes API            │
│  Twilio SMS/Voice · MongoDB Atlas (MCP)                  │
└─────────────────────────────────────────────────────────┘
```

## 🚀 Quick Start

### Prerequisites
- Python 3.11+
- Node.js 22+
- A Gemini API key ([Get one here](https://aistudio.google.com/app/api-keys))

### 1. Setup Environment
```bash
cp .env.example .env
# Edit .env and add your GEMINI_API_KEY (minimum required)
# Other API keys are optional — demo mode activates automatically
```

### 2. Start Backend
```bash
cd backend
pip install -e .
uvicorn main:app --reload --port 8000
```

### 3. Start Frontend
```bash
cd frontend
npm install
npm run dev
```

### 4. Open Dashboard
Navigate to **http://localhost:4321** and either:
- **Upload a boarding pass** image for Gemini Vision extraction
- **Click "Try Demo"** to start with pre-filled flight data

## 🛠 Agent Tools

| Tool | Purpose | API |
|------|---------|-----|
| `get_flight_status` | Real-time flight tracking | FlightAware AeroAPI v4 |
| `compute_route` | Traffic-aware driving routes | Google Maps Routes API |
| `query_terminal_times` | Historical security/walking times | MongoDB Atlas (vector search) |
| `send_sms_notification` | 15-min departure warning | Twilio SMS |
| `send_voice_call` | "Leave Now" urgent alert | Twilio Voice |
| `calculate_distance_fallback` | Haversine backup when Maps fails | Built-in math |
| `schedule_next_check` | Adaptive throttling to save API calls | Built-in logic |

## 🔒 Safety Features
- **Prompt injection protection** via pre-turn hook scanning OCR output
- **Policy-based tool gating** — Twilio tools require explicit user confirmation
- **Error recovery hooks** — automatic fallback to distance calculation when Maps API fails
- **API quota tracking** — adaptive sleep intervals conserve Google Maps free tier

## 📁 Project Structure
```
Terminal 2/
├── backend/
│   ├── main.py                  # FastAPI app
│   ├── config.py                # Environment config
│   ├── websocket/manager.py     # WebSocket broadcasting
│   └── agent/
│       ├── orchestrator.py      # Agent factory + system prompt
│       ├── schemas.py           # Pydantic models
│       ├── tools/               # 7 custom tools
│       └── hooks/               # WebSocket, error, safety hooks
├── frontend/
│   └── src/
│       ├── pages/index.astro    # Glass Box dashboard
│       ├── styles/global.css    # Design system
│       └── layouts/Layout.astro # Base layout
└── .env.example                 # API key template
```

## 🎨 The Glass Box
The frontend is a real-time "glass box" into the agent's mind. Every tool call, reasoning step, and decision is streamed via WebSocket and displayed in a terminal-style log with:
- 🤔 Agent reasoning thoughts
- 🔧 Tool calls with arguments
- ✅ Tool results
- ⚠️ Alerts and warnings
- 💤 Adaptive sleep countdowns
- 📋 HITL confirmation cards

Built with **Astro 6**, **glassmorphism dark mode**, and **vanilla JavaScript**.

## 📜 License
MIT — Built for the Google Cloud Rapid Agent Hackathon
