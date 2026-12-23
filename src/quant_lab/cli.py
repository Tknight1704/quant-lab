"""Command-line interface for ingestion, validation, and historical simulation."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from quant_lab.backtest import result_to_dict, run_backtest
from quant_lab.config import load_config
from quant_lab.errors import QuantLabError, ValidationFailed
from quant_lab.logging_setup import setup_logging
from quant_lab.pipeline import ingest, run_pipeline, validate_stored
from quant_lab.validate import report_to_dict


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="quant-lab",
        description=(
            "Ingest historical Alpaca bars, store Parquet/DuckDB, validate, "
            "and run a long-only historical simulation. Educational research "
            "only. No order submission."
        ),
    )
    parser.add_argument(
        "--config",
        default="config/default.yaml",
        help="Path to version-controlled YAML config.",
    )
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--config",
        default=argparse.SUPPRESS,
        help="Path to version-controlled YAML config.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser(
        "ingest",
        parents=[shared],
        help="Fetch, normalize, and store historical bars.",
    )
    sub.add_parser(
        "validate",
        parents=[shared],
        help="Validate bars already stored in DuckDB.",
    )
    sub.add_parser("run", parents=[shared], help="Ingest, store, and validate.")
    sub.add_parser(
        "backtest",
        parents=[shared],
        help=(
            "Run a chronological long-only simulation from stored bars. "
            "Uses a mechanical fixture rule, not a researched strategy."
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = load_config(Path(args.config))
        setup_logging(level=config.log_level, json_logs=config.log_json)
        if args.command == "ingest":
            summary = ingest(config)
            print(json.dumps({"status": "ingested", **summary}, indent=2))
            return 0
        if args.command == "validate":
            report = validate_stored(config)
            print(json.dumps({"status": "validated", **report_to_dict(report)}, indent=2))
            return 0
        if args.command == "backtest":
            result = run_backtest(config)
            print(json.dumps(result_to_dict(result), indent=2))
            return 0
        summary, report = run_pipeline(config)
        print(
            json.dumps(
                {
                    "status": "completed",
                    "ingest": summary,
                    "validation": report_to_dict(report),
                },
                indent=2,
            )
        )
        return 0
    except ValidationFailed as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except QuantLabError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
