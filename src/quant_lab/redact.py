"""Secret redaction helpers. Credential values must never be logged."""

from __future__ import annotations

from collections.abc import Iterable

_SECRET_VALUES: set[str] = set()
_PLACEHOLDER = "***REDACTED***"


def register_secret(value: str | None) -> None:
    if value:
        _SECRET_VALUES.add(value)


def registered_secrets() -> frozenset[str]:
    return frozenset(_SECRET_VALUES)


def clear_registered_secrets() -> None:
    _SECRET_VALUES.clear()


def redact_text(text: str, extra_secrets: Iterable[str] | None = None) -> str:
    redacted = text
    secrets = set(_SECRET_VALUES)
    if extra_secrets:
        secrets.update(s for s in extra_secrets if s)
    # Replace longer secrets first so partial overlaps cannot leak a suffix.
    for secret in sorted(secrets, key=len, reverse=True):
        if secret:
            redacted = redacted.replace(secret, _PLACEHOLDER)
    return redacted


def redact_mapping(payload: dict[str, object]) -> dict[str, object]:
    sensitive_keys = {
        "api_key",
        "api_secret",
        "secret",
        "secret_key",
        "key_id",
        "apca_api_key_id",
        "apca_api_secret_key",
        "alpaca_api_key",
        "alpaca_secret_key",
        "authorization",
    }
    cleaned: dict[str, object] = {}
    for key, value in payload.items():
        if key.lower() in sensitive_keys:
            cleaned[key] = _PLACEHOLDER
        elif isinstance(value, str):
            cleaned[key] = redact_text(value)
        elif isinstance(value, dict):
            cleaned[key] = redact_mapping(value)  # type: ignore[arg-type]
        else:
            cleaned[key] = value
    return cleaned
