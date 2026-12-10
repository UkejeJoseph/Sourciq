"""Verify an access token with this deployment's Supabase Auth project."""

import os
from uuid import UUID

import requests
from google.auth import jwt


def password_auth_configured() -> bool:
    return bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_PUBLISHABLE_KEY"))


def verify_supabase_token(token: str) -> dict | None:
    """Recognize the issuer for routing, then authenticate with the configured service."""
    if not password_auth_configured():
        return None
    origin = os.environ["SUPABASE_URL"].rstrip("/")
    if len(token) > 8192:
        raise ValueError("Invalid authentication token")
    try:
        issuer = jwt.decode(token, verify=False).get("iss")
    except (ValueError, TypeError, AttributeError):
        return None
    if issuer != origin + "/auth/v1":
        return None
    try:
        response = requests.get(
            origin + "/auth/v1/user",
            headers={
                "apikey": os.environ["SUPABASE_PUBLISHABLE_KEY"],
                "Authorization": f"Bearer {token}",
            },
            timeout=6,
            allow_redirects=False,
        )
        if response.status_code != 200:
            raise ValueError("Invalid authentication token")
        user = response.json()
        email = user["email"]
        if not isinstance(email, str) or not email or not user.get("email_confirmed_at"):
            raise ValueError("Invalid authentication token")
        return {"sub": f"supabase:{UUID(user['id'])}", "email": email}
    except (requests.RequestException, TypeError, KeyError, AttributeError) as exc:
        raise ValueError("Invalid authentication token") from exc
