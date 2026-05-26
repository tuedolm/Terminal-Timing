"""Twilio integration for SMS and voice call notifications.

Provides send_sms_notification and send_voice_call tools that the agent
uses to alert users about departure timing. These tools require explicit
user confirmation via the safety policy (HITL gate).
"""

from __future__ import annotations

import json
import logging

from config import get_settings

logger = logging.getLogger(__name__)


def send_sms_notification(phone_number: str, message: str) -> str:
    """Sends an SMS text notification to the user via Twilio.

    This tool requires explicit user approval before execution.
    Use for 15-minute departure warnings and status updates.

    Args:
        phone_number: Recipient phone number in E.164 format (e.g., "+15551234567").
        message: The SMS message text to send (max 1600 characters).
    """
    settings = get_settings()

    if not settings.has_twilio:
        logger.info("[DEMO] SMS to %s: %s", phone_number, message)
        return (
            f'[DEMO MODE] SMS notification simulated.\n'
            f'To: {phone_number}\n'
            f'Message: "{message}"\n'
            f'Status: Would be delivered via Twilio in production.'
        )

    try:
        from twilio.rest import Client

        client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
        sms = client.messages.create(
            body=message,
            from_=settings.twilio_phone_number,
            to=phone_number,
        )

        logger.info("SMS sent to %s, SID: %s", phone_number, sms.sid)
        return json.dumps({
            "status": "sent",
            "to": phone_number,
            "message_sid": sms.sid,
            "message_preview": message[:100],
        })

    except Exception as e:
        logger.error("Failed to send SMS to %s: %s", phone_number, e)
        return f"Failed to send SMS to {phone_number}: {str(e)}"


def send_voice_call(phone_number: str, message: str) -> str:
    """Makes an automated voice call with a text-to-speech message via Twilio.

    This tool requires explicit user approval before execution.
    Use for the final "Leave Now" urgent departure alert.

    Args:
        phone_number: Recipient phone number in E.164 format (e.g., "+15551234567").
        message: The message to speak via text-to-speech during the call.
    """
    settings = get_settings()

    if not settings.has_twilio:
        logger.info("[DEMO] Voice call to %s: %s", phone_number, message)
        return (
            f'[DEMO MODE] Voice call simulated.\n'
            f'To: {phone_number}\n'
            f'TTS Message: "{message}"\n'
            f'Status: Would be placed via Twilio in production.'
        )

    try:
        from twilio.rest import Client

        client = Client(settings.twilio_account_sid, settings.twilio_auth_token)

        # Build TwiML for the voice call
        twiml = (
            f'<Response>'
            f'<Say voice="Polly.Joanna" language="en-US">{message}</Say>'
            f'<Pause length="1"/>'
            f'<Say voice="Polly.Joanna" language="en-US">{message}</Say>'
            f'</Response>'
        )

        call = client.calls.create(
            twiml=twiml,
            from_=settings.twilio_phone_number,
            to=phone_number,
        )

        logger.info("Voice call placed to %s, SID: %s", phone_number, call.sid)
        return json.dumps({
            "status": "initiated",
            "to": phone_number,
            "call_sid": call.sid,
            "message_preview": message[:100],
        })

    except Exception as e:
        logger.error("Failed to place call to %s: %s", phone_number, e)
        return f"Failed to place voice call to {phone_number}: {str(e)}"
