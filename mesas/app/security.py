"""Cookie assinado e caminhos internos."""

from __future__ import annotations

import hmac
from hashlib import sha256


def seal(token: str, secret: str) -> str:
    sig = hmac.new(secret.encode(), token.encode(), sha256).hexdigest()
    return f"{token}.{sig}"


def unseal(value: str, secret: str) -> str | None:
    if "." not in value:
        return None
    token, sig = value.rsplit(".", 1)
    expected = hmac.new(secret.encode(), token.encode(), sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    return token


def safe_next(value: str | None) -> str:
    if not value or not value.startswith("/") or value.startswith("//"):
        return "/"
    if any(char in value for char in "\\\t\r\n "):
        return "/"
    if "://" in value:
        return "/"
    return value
