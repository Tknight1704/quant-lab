# Data assumptions and limitations (Phase 1)

These notes describe how historical bars are ingested and interpreted. They are research constraints, not evidence of a trading edge. No result from this pipeline is alpha.

## Source and credentials

- Bars come from Alpaca's historical market data API (`data.alpaca.markets`) through a read-only client wrapper in this repository.
- The user's existing local `alpaca_client.py` is not part of this repository. This project implements its own wrapper.
- Credentials are loaded only from environment variables (`APCA_API_KEY_ID` / `APCA_API_SECRET_KEY`, or the documented aliases). Secrets are never written to config, logs, Parquet, or DuckDB.
- Phase 1 does not connect to order or account trading endpoints and does not submit orders.

## Adjustment

- Default configuration requests `adjustment: raw` (unadjusted prices and volumes).
- Split, dividend, and `all` adjustments are supported as explicit config choices.
- Adjusted series can rewrite historical prices after later corporate actions. Unadjusted series preserve printed prices but contain discontinuities at splits.
- Mixing adjustment modes across experiments is invalid unless the difference is the subject of the experiment.
- Alpaca documents that some bar prints may later be corrected or cancelled. This pipeline stores the vendor payload as returned at ingest time and does not apply a subsequent corrections feed.

## Survivorship

- The pipeline downloads the symbols listed in version-controlled config. It does not build a point-in-time investable universe.
- Delisted, renamed, or acquired names are absent unless they are requested explicitly and still available from the vendor.
- Using today's liquid tickers as a historical universe introduces survivorship bias. Later research phases must not treat this symbol list as a complete market.

## Point-in-time

- Default `asof` is null. Alpaca's current symbol mapping is used.
- Setting `data.asof` requests vendor symbol mapping as of that date. Even then, corporate-action and identifier history can be incomplete.
- Session membership uses the `XNYS` calendar from `exchange_calendars` as a present-day reconstruction of NYSE holidays and hours, including early closes. It is not a separately archived point-in-time calendar file.
- Ingest timestamps record vendor bar times. This phase does not reconstruct what a researcher could have known at each historical instant beyond the stored bars.

## Session, timezone, and feed

- Vendor timestamps are stored as timezone-aware UTC in `timestamp_utc`.
- `session_date` is the America/New_York calendar date of that timestamp.
- Daily, weekly, and monthly Alpaca bars are labeled at midnight America/New_York of the bar's start. Daily validation expects that convention.
- Intraday bars are labeled at the start of the interval. Regular-session checks use the official NYSE open and close, including early-close days.
- Default feed is `iex`, which matches common paper-account historical coverage. IEX is a single-venue subset of consolidated volume and can omit bars that SIP would print, especially for less liquid names and thinner minutes.
- `sip` is configurable and requires the corresponding market-data entitlement.
- Missing bars are reported. They are not filled, interpolated, or forward-filled in Phase 1.

## What validation does not prove

- Passing validation means the stored sample is internally consistent with the documented schema and calendar checks.
- It does not prove the vendor tape is complete, free of later corrections, or suitable for a specific research claim.
- It does not authorize live trading, paper order submission, or promotion of any model.
