"""Domain errors shared by REST, MCP and the agent (one error vocabulary)."""
from __future__ import annotations

from typing import Any


class CommerceError(Exception):
    """A business-rule refusal. Safe to show to the end user."""

    def __init__(self, code: str, message: str, status: int = 400, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}

    def as_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            d["details"] = self.details
        return d


class AuthError(CommerceError):
    def __init__(self, message: str = "Authentication required", code: str = "UNAUTHENTICATED"):
        super().__init__(code, message, 401)


class NotFound(CommerceError):
    def __init__(self, what: str = "Resource"):
        super().__init__("NOT_FOUND", f"{what} not found", 404)
