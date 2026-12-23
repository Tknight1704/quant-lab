"""Load Alpaca credentials from the environment only."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from quant_lab.errors import CredentialError
from quant_lab.redact import register_secret

KEY_ENV_NAMES: tuple[str, ...] = (
    "APCA_API_KEY_ID",
    "ALPACA_API_KEY_ID",
    "ALPACA_API_KEY",
)
SECRET_ENV_NAMES: tuple[str, ...] = (
    "APCA_API_SECRET_KEY",
    "ALPACA_API_SECRET_KEY",
    "ALPACA_SECRET_KEY",
)


@dataclass(frozen=True, slots=True)
class Credentials:
    key_id: str = field(repr=False)
    secret_key: str = field(repr=False)
    key_env_name: str
    secret_env_name: str

    def __repr__(self) -> str:
        return (
            "Credentials("
            f"key_env_name={self.key_env_name!r}, "
            f"secret_env_name={self.secret_env_name!r}, "
            "key_id='***', secret_key='***')"
        )


def load_local_dotenv(path: Path | None = None) -> bool:
    """Load a local .env into the process environment if the file exists.

    Values are not returned, printed, or logged. Existing environment
    variables win over the file.
    """
    env_path = path if path is not None else Path.cwd() / ".env"
    if not env_path.is_file():
        return False
    try:
        from dotenv import load_dotenv
    except ImportError as exc:  # pragma: no cover - declared dependency
        raise CredentialError(
            "python-dotenv is required to read a local .env file."
        ) from exc
    load_dotenv(dotenv_path=env_path, override=False)
    return True


def _first_env(names: tuple[str, ...]) -> tuple[str, str] | None:
    for name in names:
        value = os.environ.get(name)
        if value is not None and value.strip():
            return name, value.strip()
    return None


def load_credentials(*, dotenv_path: Path | None = None, load_dotenv_file: bool = True) -> Credentials:
    if load_dotenv_file:
        load_local_dotenv(dotenv_path)

    key = _first_env(KEY_ENV_NAMES)
    secret = _first_env(SECRET_ENV_NAMES)
    if key is None or secret is None:
        missing: list[str] = []
        if key is None:
            missing.append("API key (" + " or ".join(KEY_ENV_NAMES) + ")")
        if secret is None:
            missing.append("API secret (" + " or ".join(SECRET_ENV_NAMES) + ")")
        raise CredentialError(
            "Alpaca credentials must be provided through environment variables. Missing: "
            + "; ".join(missing)
            + ". Do not pass secrets on the command line."
        )

    register_secret(key[1])
    register_secret(secret[1])
    return Credentials(
        key_id=key[1],
        secret_key=secret[1],
        key_env_name=key[0],
        secret_env_name=secret[0],
    )
