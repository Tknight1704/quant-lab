"""Explicit error types for the laboratory pipeline and backtest engine."""

from __future__ import annotations


class QuantLabError(Exception):
    """Base error for laboratory failures."""


class ConfigError(QuantLabError):
    """Raised when version-controlled configuration is missing or invalid."""


class CredentialError(QuantLabError):
    """Raised when Alpaca credentials are absent or unusable.

    Messages must never include secret values.
    """


class IngestError(QuantLabError):
    """Raised when historical bar retrieval fails."""


class NormalizeError(QuantLabError):
    """Raised when raw bars cannot be mapped onto the stable schema."""


class StorageError(QuantLabError):
    """Raised when Parquet or DuckDB persistence fails."""


class ValidationFailed(QuantLabError):
    """Raised when validation finds errors and fail-on-error is enabled."""


class BacktestError(QuantLabError):
    """Raised when a historical simulation cannot be completed safely."""


class LookAheadError(BacktestError):
    """Raised when a decision would use data that is not yet available."""
