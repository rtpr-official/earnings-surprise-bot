"""
earnings_providers.py — Pluggable sources for today's earnings calendar + estimates.

The bot needs two things before it can detect surprises:
    1. Which tickers are "reporting today" (we watch their press releases)
    2. Optional analyst estimates per ticker (eps_estimate, revenue_estimate)

Pick a provider with EARNINGS_PROVIDER in your .env file:

    finnhub       — Default. Free tier at https://finnhub.io
    fmp           — Financial Modeling Prep. Free tier at https://site.financialmodelingprep.com
    alphavantage  — Alpha Vantage EARNINGS_CALENDAR (CSV). Free tier at https://www.alphavantage.co
                    Note: calendar often includes EPS estimate only; revenue may be missing.
    json_file     — You supply a JSON file (from your own script, spreadsheet export, etc.)

API keys (use the one that matches your provider):
    FINNHUB_API_KEY
    FMP_API_KEY
    ALPHAVANTAGE_API_KEY

For json_file:
    EARNINGS_JSON_PATH=/path/to/earnings_data.json

See README for the exact JSON schema.
"""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import datetime
from typing import Any, Dict, Set, Tuple

import pytz
import requests

# Same trading-day timezone as earnings.py
EASTERN_TZ = pytz.timezone("US/Eastern")


# ============================================================================
# Public API
# ============================================================================

def load_earnings_data() -> Tuple[Set[str], Dict[str, Dict[str, float]]]:
    """
    Load today's tickers and per-ticker estimates using the configured provider.

    Returns:
        (today_tickers, estimates) where:
            today_tickers — set of uppercase symbols reporting today
            estimates     — dict like {"AAPL": {"eps_estimate": 2.35, "revenue_estimate": ...}}
    """
    provider = os.environ.get("EARNINGS_PROVIDER", "finnhub").strip().lower()

    if provider == "finnhub":
        return _load_finnhub()
    if provider == "fmp":
        return _load_fmp()
    if provider in ("alphavantage", "alpha_vantage", "av"):
        return _load_alphavantage()
    if provider in ("json_file", "json", "file"):
        return _load_json_file()

    print(
        f"[Earnings] Unknown EARNINGS_PROVIDER={provider!r}. "
        f"Valid options: finnhub, fmp, alphavantage, json_file. "
        f"Falling back to finnhub."
    )
    return _load_finnhub()


# ============================================================================
# Helpers
# ============================================================================

def _today_str() -> str:
    """Calendar date in US/Eastern (YYYY-MM-DD)."""
    return datetime.now(EASTERN_TZ).strftime("%Y-%m-%d")


def _merge_estimate_row(
    estimates: Dict[str, Dict[str, float]],
    symbol: str,
    eps_estimate: Any,
    revenue_estimate: Any,
) -> None:
    """Upsert one row of estimates for symbol (uppercased)."""
    sym = symbol.strip().upper()
    if not sym:
        return
    est: Dict[str, float] = estimates.get(sym, {})
    if eps_estimate is not None:
        try:
            est["eps_estimate"] = float(eps_estimate)
        except (TypeError, ValueError):
            pass
    if revenue_estimate is not None:
        try:
            est["revenue_estimate"] = float(revenue_estimate)
        except (TypeError, ValueError):
            pass
    if est:
        estimates[sym] = est


# ============================================================================
# Provider: Finnhub
# ============================================================================

def _load_finnhub() -> Tuple[Set[str], Dict[str, Dict[str, float]]]:
    import finnhub

    today_tickers: Set[str] = set()
    estimates: Dict[str, Dict[str, float]] = {}

    key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not key:
        print(
            "[Earnings] FINNHUB_API_KEY is not set. "
            "Set it in .env or choose another EARNINGS_PROVIDER."
        )
        return today_tickers, estimates

    today_str = _today_str()
    print(f"[Earnings] Provider=finnhub — fetching calendar for {today_str}...")

    try:
        fh = finnhub.Client(api_key=key)
        data = fh.earnings_calendar(
            _from=today_str,
            to=today_str,
            symbol="",
            international=False,
        )
        for entry in data.get("earningsCalendar", []):
            symbol = entry.get("symbol", "")
            sym = symbol.strip().upper()
            if not sym:
                continue
            today_tickers.add(sym)
            _merge_estimate_row(
                estimates,
                symbol,
                entry.get("epsEstimate"),
                entry.get("revenueEstimate"),
            )
        print(f"[Earnings] Finnhub returned {len(today_tickers)} tickers")
    except Exception as e:
        print(f"[Earnings] Finnhub error: {e}")

    return today_tickers, estimates


# ============================================================================
# Provider: Financial Modeling Prep (FMP)
# ============================================================================
# Free tier: https://site.financialmodelingprep.com/developer/docs/pricing
# Endpoint: /stable/earning-calendar or legacy /api/v3/earning_calendar
# We use v3 for broad compatibility with older docs; same apikey query param.

FMP_CALENDAR_URL = (
    "https://financialmodelingprep.com/api/v3/earning_calendar"
)


def _load_fmp() -> Tuple[Set[str], Dict[str, Dict[str, float]]]:
    today_tickers: Set[str] = set()
    estimates: Dict[str, Dict[str, float]] = {}

    key = os.environ.get("FMP_API_KEY", "").strip()
    if not key:
        print(
            "[Earnings] FMP_API_KEY is not set. "
            "Get a free key at https://site.financialmodelingprep.com/developer/docs/"
        )
        return today_tickers, estimates

    today_str = _today_str()
    print(f"[Earnings] Provider=fmp — fetching calendar for {today_str}...")

    try:
        resp = requests.get(
            FMP_CALENDAR_URL,
            params={"from": today_str, "to": today_str, "apikey": key},
            timeout=45,
        )
        resp.raise_for_status()
        rows = resp.json()
        if not isinstance(rows, list):
            print(f"[Earnings] FMP unexpected response (expected list): {type(rows)}")
            return today_tickers, estimates

        for row in rows:
            # FMP uses "symbol"; date field is "date"
            if row.get("date") != today_str:
                continue
            symbol = row.get("symbol", "")
            sym = symbol.strip().upper()
            if not sym:
                continue
            today_tickers.add(sym)
            # epsEstimated / revenueEstimated are consensus-style fields on calendar
            _merge_estimate_row(
                estimates,
                symbol,
                row.get("epsEstimated"),
                row.get("revenueEstimated"),
            )
        print(f"[Earnings] FMP returned {len(today_tickers)} tickers for {today_str}")
    except Exception as e:
        print(f"[Earnings] FMP error: {e}")

    return today_tickers, estimates


# ============================================================================
# Provider: Alpha Vantage (EARNINGS_CALENDAR CSV)
# ============================================================================
# Returns a wide CSV; we filter rows where reportDate == today (US/Eastern).
# Columns typically include: symbol, name, reportDate, fiscalDateEnding, estimate, currency
# "estimate" is EPS consensus for that report. Revenue is not on this endpoint.

ALPHAVANTAGE_CALENDAR_URL = "https://www.alphavantage.co/query"


def _load_alphavantage() -> Tuple[Set[str], Dict[str, Dict[str, float]]]:
    today_tickers: Set[str] = set()
    estimates: Dict[str, Dict[str, float]] = {}

    key = os.environ.get("ALPHAVANTAGE_API_KEY", "").strip()
    if not key:
        print(
            "[Earnings] ALPHAVANTAGE_API_KEY is not set. "
            "Get a free key at https://www.alphavantage.co/support/#api-key"
        )
        return today_tickers, estimates

    today_str = _today_str()
    print(f"[Earnings] Provider=alphavantage — fetching calendar (filter {today_str})...")

    try:
        resp = requests.get(
            ALPHAVANTAGE_CALENDAR_URL,
            params={
                "function": "EARNINGS_CALENDAR",
                "horizon": "3month",
                "apikey": key,
            },
            timeout=60,
        )
        resp.raise_for_status()
        text = resp.text.strip()
        if text.startswith("{") or text.startswith("["):
            # Rate limit / note messages return JSON
            try:
                err = json.loads(text)
            except json.JSONDecodeError:
                err = text[:500]
            print(f"[Earnings] Alpha Vantage returned non-CSV: {err}")
            return today_tickers, estimates

        reader = csv.DictReader(io.StringIO(text))
        count_rows = 0
        for row in reader:
            count_rows += 1
            if row.get("reportDate") != today_str:
                continue
            symbol = row.get("symbol", "")
            sym = symbol.strip().upper()
            if not sym:
                continue
            today_tickers.add(sym)
            _merge_estimate_row(estimates, symbol, row.get("estimate"), None)
        print(
            f"[Earnings] Alpha Vantage: scanned {count_rows} rows, "
            f"{len(today_tickers)} match reportDate={today_str}"
        )
    except Exception as e:
        print(f"[Earnings] Alpha Vantage error: {e}")

    return today_tickers, estimates


# ============================================================================
# Provider: JSON file (bring your own data)
# ============================================================================
# Set EARNINGS_JSON_PATH to a file your other script writes.
#
# Supported shapes:
#
# (A) Object with tickers + estimates:
# {
#   "tickers": ["AAPL", "MSFT"],
#   "estimates": {
#     "AAPL": {"eps_estimate": 2.35, "revenue_estimate": 124500000000},
#     "MSFT": {"eps_estimate": 3.10}
#   }
# }
#
# (B) Array of rows (like an API export):
# [
#   {"symbol": "AAPL", "eps_estimate": 2.35, "revenue_estimate": 124500000000},
#   {"symbol": "MSFT", "epsEstimate": 3.10, "revenueEstimate": 65200000000}
# ]
#
# Alternate keys accepted for compatibility: epsEstimate, revenueEstimate (Finnhub-style).

def _load_json_file() -> Tuple[Set[str], Dict[str, Dict[str, float]]]:
    today_tickers: Set[str] = set()
    estimates: Dict[str, Dict[str, float]] = {}

    path = os.environ.get("EARNINGS_JSON_PATH", "").strip()
    if not path:
        print(
            "[Earnings] EARNINGS_JSON_PATH is not set. "
            "Point it to a JSON file with tickers and estimates (see README)."
        )
        return today_tickers, estimates

    print(f"[Earnings] Provider=json_file — reading {path}...")

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        print(f"[Earnings] JSON file not found: {path}")
        return today_tickers, estimates
    except json.JSONDecodeError as e:
        print(f"[Earnings] Invalid JSON in {path}: {e}")
        return today_tickers, estimates

    if isinstance(data, dict):
        # Shape A: tickers list + estimates map
        raw_tickers = data.get("tickers") or data.get("symbols") or []
        for t in raw_tickers:
            s = str(t).strip().upper()
            if s:
                today_tickers.add(s)

        raw_est = data.get("estimates") or data.get("data") or {}
        if isinstance(raw_est, dict):
            for sym, est in raw_est.items():
                if not isinstance(est, dict):
                    continue
                eps = (
                    est.get("eps_estimate")
                    if est.get("eps_estimate") is not None
                    else est.get("epsEstimate")
                )
                rev = (
                    est.get("revenue_estimate")
                    if est.get("revenue_estimate") is not None
                    else est.get("revenueEstimate")
                )
                _merge_estimate_row(estimates, str(sym), eps, rev)
                today_tickers.add(str(sym).strip().upper())

        # Also allow top-level "rows" array inside dict
        rows = data.get("rows") or data.get("earnings") or data.get("calendar")
        if isinstance(rows, list):
            _ingest_json_rows(rows, today_tickers, estimates)

    elif isinstance(data, list):
        _ingest_json_rows(data, today_tickers, estimates)

    else:
        print(f"[Earnings] JSON root must be object or array, got {type(data)}")

    print(
        f"[Earnings] JSON file: {len(today_tickers)} tickers, "
        f"{len(estimates)} with estimate fields"
    )
    return today_tickers, estimates


def _ingest_json_rows(
    rows: list,
    today_tickers: Set[str],
    estimates: Dict[str, Dict[str, float]],
) -> None:
    """Parse list of row dicts (symbol + optional estimates)."""
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = row.get("symbol") or row.get("ticker") or row.get("Symbol") or ""
        sym = str(symbol).strip().upper()
        if not sym:
            continue
        today_tickers.add(sym)
        eps = (
            row.get("eps_estimate")
            if row.get("eps_estimate") is not None
            else row.get("epsEstimate")
        )
        rev = (
            row.get("revenue_estimate")
            if row.get("revenue_estimate") is not None
            else row.get("revenueEstimate")
        )
        _merge_estimate_row(estimates, sym, eps, rev)
