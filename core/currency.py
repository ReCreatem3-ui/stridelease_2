"""Display-only currency conversion for StrideLease financial values.

All financial records are stored in the platform's base currency (PHP).
Exchange rates are fetched from the public open.er-api.com endpoint and cached.
"""
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from time import time
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.core.cache import cache

BASE_CURRENCY = "PHP"
SUPPORTED_CURRENCIES = {"PHP", "USD", "EUR"}
CACHE_KEY = "stridelease:fx:PHP"
FRESH_SECONDS = 6 * 60 * 60
MAX_STALE_SECONDS = 7 * 24 * 60 * 60
CACHE_SECONDS = MAX_STALE_SECONDS
REQUEST_TIMEOUT = 4


def get_exchange_rates(force_refresh=False):
    """Return cached PHP exchange rates, refreshing at most every six hours.

    If the provider is unavailable, a cached rate up to seven days old may be
    used. No guessed or hard-coded rates are ever returned.
    """
    cached = cache.get(CACHE_KEY)
    now = time()
    if cached and not force_refresh and now - cached.get("fetched_at", 0) < FRESH_SECONDS:
        return cached

    stale_usable = bool(cached and now - cached.get("fetched_at", 0) <= MAX_STALE_SECONDS)
    try:
        request = Request(
            "https://open.er-api.com/v6/latest/PHP",
            headers={"User-Agent": "StrideLease/1.0"},
        )
        with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            payload = json.loads(response.read().decode("utf-8"))
        rates = payload.get("rates", {})
        if payload.get("result") != "success" or not all(code in rates for code in ("USD", "EUR")):
            raise ValueError("Exchange-rate provider returned incomplete rates.")
        result = {
            "base": BASE_CURRENCY,
            "rates": {
                "PHP": "1",
                "USD": str(rates["USD"]),
                "EUR": str(rates["EUR"]),
            },
            "as_of": payload.get("time_last_update_utc", ""),
            "fetched_at": now,
            "stale": False,
        }
        cache.set(CACHE_KEY, result, CACHE_SECONDS)
        return result
    except (OSError, URLError, TimeoutError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        if stale_usable:
            cached = dict(cached)
            cached["stale"] = True
            return cached
        return None


def exchange_rate(target_currency):
    """Return (rate, metadata) for one supported target, or (None, None)."""
    target = str(target_currency or BASE_CURRENCY).upper()
    if target not in SUPPORTED_CURRENCIES:
        return None, None
    if target == BASE_CURRENCY:
        return Decimal("1"), {"as_of": "", "stale": False}
    data = get_exchange_rates()
    if not data:
        return None, None
    try:
        rate = Decimal(str(data["rates"][target]))
    except (KeyError, InvalidOperation, TypeError, ValueError):
        return None, None
    if not rate.is_finite() or rate <= 0:
        return None, None
    return rate, {"as_of": data.get("as_of", ""), "stale": bool(data.get("stale"))}


def convert_amount(value, target_currency):
    """Convert a PHP-stored amount to the selected display currency.

    Returns None when a valid exchange rate cannot be obtained, rather than
    presenting an unconverted amount with a misleading currency symbol.
    """
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    rate, _metadata = exchange_rate(target_currency)
    if rate is None:
        return None
    return (amount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
