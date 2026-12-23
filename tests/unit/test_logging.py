from __future__ import annotations

import logging

from quant_lab.credentials import load_credentials
from quant_lab.logging_setup import setup_logging
from quant_lab.redact import clear_registered_secrets


def test_logs_redact_secrets(monkeypatch, capsys) -> None:
    clear_registered_secrets()
    monkeypatch.setenv("APCA_API_KEY_ID", "public-looking-key")
    monkeypatch.setenv("APCA_API_SECRET_KEY", "do-not-log-this-secret")
    load_credentials(load_dotenv_file=False)
    setup_logging(level="INFO", json_logs=True)
    logging.getLogger("quant_lab.test").info("secret=%s", "do-not-log-this-secret")
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert "do-not-log-this-secret" not in combined
    assert "***REDACTED***" in combined
