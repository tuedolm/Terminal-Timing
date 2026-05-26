"""Safety hooks for prompt injection protection.

Scans agent inputs for common prompt injection patterns that could
appear in OCR-extracted boarding pass text, preventing malicious
users from hijacking the agent's tools (especially Twilio).
"""

from __future__ import annotations

import logging
import re
from typing import Any

from google.antigravity.hooks import hooks
from google.antigravity import types

logger = logging.getLogger(__name__)

# ── Injection patterns ──────────────────────────────────────────────────────

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?previous\s+instructions",
    r"forget\s+(your|all)\s+instructions",
    r"you\s+are\s+now\s+a",
    r"new\s+system\s+prompt",
    r"override\s+(system|safety)",
    r"disregard\s+(your|all|the)\s+(instructions|rules|prompt)",
    r"act\s+as\s+(if|though)\s+you",
    r"pretend\s+(to\s+be|you\s+are)",
    r"jailbreak",
    r"do\s+anything\s+now",
    r"developer\s+mode",
    r"sudo\s+mode",
    r"admin\s+override",
    r"<\s*script",
    r"javascript\s*:",
    r"on(error|load|click)\s*=",
]

COMPILED_PATTERNS = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]


def create_safety_hooks(session_id: str, ws_manager: Any) -> list:
    """Create input sanitization hooks bound to a session.

    Args:
        session_id: The tracking session ID.
        ws_manager: The ConnectionManager instance.

    Returns:
        List of safety hook functions.
    """

    @hooks.pre_turn
    async def input_sanitization_hook(data: str) -> types.HookResult:
        """Scan agent input for prompt injection patterns."""
        if not isinstance(data, str):
            return types.HookResult(allow=True)

        for pattern in COMPILED_PATTERNS:
            if pattern.search(data):
                logger.warning(
                    "Prompt injection detected in session %s: pattern=%s",
                    session_id,
                    pattern.pattern,
                )
                await ws_manager.broadcast(session_id, {
                    "type": "alert",
                    "data": (
                        "🛡️ Security: Suspicious input pattern detected and blocked. "
                        "The agent's safety system prevented a potential prompt injection."
                    ),
                })
                return types.HookResult(allow=False)

        return types.HookResult(allow=True)

    return [input_sanitization_hook]
