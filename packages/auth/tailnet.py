"""Owner identity from the dedicated Tailscale Serve Unix-socket ingress."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time

from sqlalchemy.orm import Session

from packages.core.config import Settings
from packages.database.models import UserProfile

OWNER_MODE = "tailnet-owner"
IDENTITY_HEADER = "tailscale-user-login"
FUNNEL_HEADER = "tailscale-funnel-request"
ADMIN_HEADER = "x-mil-admin-grant"
ADMIN_SECONDS = 600
API_SOCKET = "/run/mil-api/api.sock"


def owner_profile(session: Session, settings: Settings) -> UserProfile | None:
    if settings.tailnet_owner_user_id is None:
        return None
    profile = session.get(UserProfile, settings.tailnet_owner_user_id)
    return profile if profile is not None and not profile.is_disabled else None


def workspace_role(session: Session, role: str) -> str:
    if session.info.get("tailnet_admin") is False and role in {"owner", "admin"}:
        return "member"
    return role


class AdminGrant:
    """One revocable, short-lived grant per API process. A restart revokes it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._digest = b""
        self._expires_at = 0.0

    def issue(self) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._digest = hashlib.sha256(token.encode()).digest()
            self._expires_at = time.monotonic() + ADMIN_SECONDS
        return token

    def active(self, token: str) -> bool:
        if len(token) != 43 or not token.isascii():
            return False
        digest = hashlib.sha256(token.encode()).digest()
        with self._lock:
            return time.monotonic() < self._expires_at and secrets.compare_digest(
                digest, self._digest
            )

    def revoke(self, token: str) -> None:
        digest = hashlib.sha256(token.encode()).digest()
        with self._lock:
            if secrets.compare_digest(digest, self._digest):
                self._digest = b""
                self._expires_at = 0.0
