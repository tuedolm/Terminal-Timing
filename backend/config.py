"""Centralized configuration for Terminal Timing backend.

Loads API keys from environment / .env file.
Missing keys activate demo mode for the respective service.
"""

from __future__ import annotations

import os
from pathlib import Path
from functools import lru_cache

from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # --- Core ---
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    backend_port: int = Field(default=8000, alias="BACKEND_PORT")
    frontend_url: str = Field(default="http://localhost:4321", alias="FRONTEND_URL")
    demo_mode: bool = Field(default=False, alias="DEMO_MODE")

    # --- FlightAware AeroAPI ---
    flightaware_api_key: str = Field(default="", alias="FLIGHTAWARE_API_KEY")
    flightaware_base_url: str = "https://aeroapi.flightaware.com/aeroapi"

    # --- Google Maps ---
    google_maps_api_key: str = Field(default="", alias="GOOGLE_MAPS_API_KEY")
    google_maps_routes_url: str = "https://routes.googleapis.com/directions/v2:computeRoutes"

    # --- Twilio ---
    twilio_account_sid: str = Field(default="", alias="TWILIO_ACCOUNT_SID")
    twilio_auth_token: str = Field(default="", alias="TWILIO_AUTH_TOKEN")
    twilio_phone_number: str = Field(default="", alias="TWILIO_PHONE_NUMBER")

    # --- MongoDB Atlas ---
    mongodb_connection_string: str = Field(
        default="", alias="MONGODB_CONNECTION_STRING"
    )
    mongodb_database: str = "terminal_timing"
    mongodb_collection: str = "terminal_times"

    # --- Paths ---
    upload_dir: Path = Field(default=Path("uploads"))
    traces_dir: Path = Field(default=Path("traces"))

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    # --- Service availability checks ---

    @property
    def has_flightaware(self) -> bool:
        return bool(self.flightaware_api_key) and not self.demo_mode

    @property
    def has_google_maps(self) -> bool:
        return bool(self.google_maps_api_key) and not self.demo_mode

    @property
    def has_twilio(self) -> bool:
        return (
            bool(self.twilio_account_sid)
            and bool(self.twilio_auth_token)
            and not self.demo_mode
        )

    @property
    def has_mongodb(self) -> bool:
        return bool(self.mongodb_connection_string) and not self.demo_mode

    @property
    def has_gemini(self) -> bool:
        return bool(self.gemini_api_key)

    def ensure_dirs(self) -> None:
        """Create required directories if they don't exist."""
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.traces_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Cached singleton settings instance."""
    settings = Settings()
    settings.ensure_dirs()
    return settings
