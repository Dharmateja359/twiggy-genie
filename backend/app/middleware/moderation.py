
from __future__ import annotations

import json
import logging
import re
from typing import Any

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger("twiggy.moderation")

FRIENDLY_MESSAGE = (
    "Please keep this chat friendly and food-related. "
    "I can't respond to vulgar, explicit, abusive, or 18+ language. "
    "I'm here to help you find dishes, manage your cart, and track orders."
)

# Strong baseline blocklist. Word boundaries prevent false positives such as
# "ass" matching inside "class" or "glass".
BLOCKED_TERMS = {
    "fuck", "fucking", "fucked", "fucker", "motherfucker", "fack",
    "shit", "shitty", "bullshit", "bitch", "bastard", "asshole",
    "dick", "dickhead", "cock", "cocksucker", "pussy", "cunt",
    "whore", "slut", "rape", "raped", "rapist", "orgasm",
    "masturbate", "masturbation", "ejaculate", "horny",
    "porn", "pornography", "xxx", "nude", "nudes", "naked",
    "sex", "sexy", "sexual", "boob", "boobs", "breast", "breasts",
    "penis", "vagina", "vulva", "clitoris",
    "nigger", "nigga", "faggot", "fag", "retard",
    "chutiya", "chut", "madarchod", "behenchod", "bhenchod",
    "bhosda", "bhosdi", "gaand", "gand", "lund", "lawda", "lwda",
    "randi", "randwa", "kamina", "harami", "bakchod", "lodu",
    "saala", "sala", "kutta", "kutiya",
}


def _normalise(text: str) -> str:
    text = text.lower()

    # Common leetspeak / obfuscation.
    text = text.translate(
        str.maketrans(
            {
                "@": "a",
                "$": "s",
                "0": "o",
                "1": "i",
                "3": "e",
                "4": "a",
                "5": "s",
                "7": "t",
            }
        )
    )

    # Handle sh!t, f*ck, b*tch, etc.
    text = text.replace("!", "")
    text = re.sub(r"[*_#\.\-!]+", "", text)
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def is_sensitive(text: str) -> bool:
    normalised = _normalise(text)

    for term in BLOCKED_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", normalised):
            return True

    return False


class SensitiveContentMiddleware:
    """
    Blocks sensitive /api/chat messages before FastAPI, Gemini and MCP tools.
    Non-chat requests and safe chat messages pass through unchanged.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope.get("type") != "http"
            or scope.get("method") != "POST"
            or scope.get("path") != "/api/chat"
        ):
            await self.app(scope, receive, send)
            return

        body = bytearray()

        while True:
            message = await receive()

            if message["type"] == "http.request":
                body.extend(message.get("body", b""))

                if not message.get("more_body", False):
                    break
            elif message["type"] == "http.disconnect":
                return
            else:
                await self.app(scope, receive, send)
                return

        raw_body = bytes(body)

        try:
            payload: Any = json.loads(raw_body.decode("utf-8"))
        except Exception:
            # Invalid JSON is handled by FastAPI's normal validation.
            await self._replay(scope, receive, send, raw_body)
            return

        user_message = payload.get("message") if isinstance(payload, dict) else None

        if isinstance(user_message, str) and is_sensitive(user_message):
            log.info("Blocked sensitive chat message before agent/tools")

            response = JSONResponse(
                {
                    "conversation_id": (
                        payload.get("conversation_id")
                        if isinstance(payload, dict)
                        else None
                    ),
                    "reply": FRIENDLY_MESSAGE,
                    "outcome": "blocked",
                    "mode": "deterministic-fallback",
                    "model": None,
                    "usage": {
                        "prompt_tokens": 0,
                        "output_tokens": 0,
                        "calls": 0,
                    },
                    "cards": [],
                    "cart": None,
                    "preview": None,
                    "order": None,
                    "pending": None,
                    "trace": [],
                    "latency_ms": 0.0,
                    "moderation": "sensitive_content",
                }
            )

            await response(scope, receive, send)
            return

        await self._replay(scope, receive, send, raw_body)

    async def _replay(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        raw_body: bytes,
    ) -> None:
        sent = False

        async def replay_receive() -> Message:
            nonlocal sent

            if not sent:
                sent = True
                return {
                    "type": "http.request",
                    "body": raw_body,
                    "more_body": False,
                }

            return await receive()

        await self.app(scope, replay_receive, send)
