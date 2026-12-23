from __future__ import annotations

from pathlib import Path

import pytest

from quant_lab.credentials import load_credentials
from quant_lab.errors import CredentialError
from quant_lab.redact import clear_registered_secrets, redact_text


@pytest.fixture(autouse=True)
def _clean_secrets() -> None:
    clear_registered_secrets()
    yield
    clear_registered_secrets()


def test_load_credentials_from_official_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APCA_API_KEY_ID", "key-123")
    monkeypatch.setenv("APCA_API_SECRET_KEY", "secret-xyz")
    creds = load_credentials(load_dotenv_file=False)
    assert creds.key_env_name == "APCA_API_KEY_ID"
    assert creds.secret_env_name == "APCA_API_SECRET_KEY"
    assert creds.key_id == "key-123"
    assert "secret-xyz" not in repr(creds)
    assert "key-123" not in repr(creds)


def test_missing_credentials_raise_without_secret_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (
        "APCA_API_KEY_ID",
        "APCA_API_SECRET_KEY",
        "ALPACA_API_KEY_ID",
        "ALPACA_API_SECRET_KEY",
        "ALPACA_API_KEY",
        "ALPACA_SECRET_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(CredentialError) as exc:
        load_credentials(load_dotenv_file=False)
    message = str(exc.value)
    assert "environment variables" in message
    assert "secret-xyz" not in message


def test_dotenv_loads_into_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APCA_API_KEY_ID=file-key\nAPCA_API_SECRET_KEY=file-secret\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("APCA_API_KEY_ID", raising=False)
    monkeypatch.delenv("APCA_API_SECRET_KEY", raising=False)
    creds = load_credentials(dotenv_path=env_file, load_dotenv_file=True)
    assert creds.key_id == "file-key"
    assert "file-secret" not in repr(creds)


def test_redact_text_removes_registered_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APCA_API_KEY_ID", "visible-key")
    monkeypatch.setenv("APCA_API_SECRET_KEY", "super-secret-value")
    load_credentials(load_dotenv_file=False)
    assert "super-secret-value" not in redact_text("token=super-secret-value")
    assert "***REDACTED***" in redact_text("token=super-secret-value")
