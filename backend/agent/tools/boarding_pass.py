"""Boarding pass multimodal extraction using Gemini Vision.

This is a helper module (NOT a registered tool) used by main.py to
extract flight information from uploaded boarding pass images.
"""

from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

# Demo boarding pass data for when no image is provided or extraction fails
DEMO_BOARDING_PASS = {
    "airline": "Delta Air Lines",
    "flight_number": "DL1234",
    "origin": "JFK",
    "destination": "ORD",
    "gate": "B22",
    "terminal": "T4",
    "departure_time": "2025-12-15T15:45:00Z",
    "baggage_count": 1,
}


async def extract_boarding_pass(image_path: str, agent) -> dict[str, Any]:
    """Extract flight data from a boarding pass image using Gemini Vision.

    Args:
        image_path: Path to the uploaded boarding pass image.
        agent: An active Antigravity Agent instance for multimodal inference.

    Returns:
        Dictionary with extracted boarding pass data.
    """
    try:
        from google.antigravity.types import Image

        image = Image.from_file(image_path)
        response = await agent.chat([
            "You are extracting data from a boarding pass image. "
            "Extract and return ONLY a valid JSON object with these fields:\n"
            '{\n'
            '  "airline": "Full airline name",\n'
            '  "flight_number": "IATA code like DL123",\n'
            '  "origin": "3-letter IATA airport code",\n'
            '  "destination": "3-letter IATA airport code",\n'
            '  "gate": "Gate number or null",\n'
            '  "terminal": "Terminal number or null",\n'
            '  "departure_time": "ISO 8601 datetime string",\n'
            '  "baggage_count": 0\n'
            "}\n\n"
            "If you see checked bag information, set baggage_count accordingly. "
            "If a field is not visible, use null. Return ONLY the JSON, no other text.",
            image,
        ])

        text = await response.text()
        # Try to extract JSON from the response
        data = _parse_json_response(text)

        if data:
            logger.info("Successfully extracted boarding pass: %s", data.get("flight_number"))
            return data
        else:
            logger.warning("Could not parse boarding pass extraction, using demo data")
            return DEMO_BOARDING_PASS

    except Exception as e:
        logger.error("Boarding pass extraction failed: %s", e)
        return DEMO_BOARDING_PASS


def _parse_json_response(text: str) -> dict[str, Any] | None:
    """Attempt to parse JSON from an LLM response, handling markdown fences."""
    # Strip markdown code fences if present
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        # Remove first and last lines (fences)
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Try to find JSON object in the text
    start = text.find("{")
    end = text.rfind("}") + 1
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end])
        except json.JSONDecodeError:
            pass

    return None
