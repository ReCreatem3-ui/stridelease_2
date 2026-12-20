from decimal import Decimal, InvalidOperation

from django import template
from django.utils.formats import number_format

from core.currency import convert_amount

register = template.Library()

CURRENCY_SYMBOLS = {"PHP": "₱", "USD": "$", "EUR": "€"}


@register.filter
def currency_symbol(currency):
    """Return the display symbol for a supported account currency."""
    return CURRENCY_SYMBOLS.get(str(currency or "PHP").upper(), "₱")


def _display_amount(value, currency):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    target = str(currency or "PHP").upper()
    if target != "PHP":
        amount = convert_amount(amount, target)
    return amount


@register.filter
def money(value, currency="PHP"):
    """Convert a PHP-stored amount, then format it in the selected currency."""
    try:
        Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return ""
    amount = _display_amount(value, currency)
    if amount is None:
        return "—"
    symbol = currency_symbol(currency)
    formatted = number_format(abs(amount), decimal_pos=2, use_l10n=True, force_grouping=True)
    sign = "-" if amount < 0 else ""
    return f"{sign}{symbol}{formatted}"


@register.filter
def money0(value, currency="PHP"):
    """Like money but drops cents when the converted amount is a whole number."""
    try:
        Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return ""
    amount = _display_amount(value, currency)
    if amount is None:
        return "—"
    symbol = currency_symbol(currency)
    places = 0 if amount == amount.to_integral_value() else 2
    formatted = number_format(abs(amount), decimal_pos=places, use_l10n=True, force_grouping=True)
    sign = "-" if amount < 0 else ""
    return f"{sign}{symbol}{formatted}"


@register.simple_tag
def currency_rate_status(currency="PHP"):
    """Describe the rate timestamp used for the selected display currency."""
    from core.currency import exchange_rate

    target = str(currency or "PHP").upper()
    if target == "PHP":
        return "Base currency: no conversion required."
    _rate, metadata = exchange_rate(target)
    if not metadata:
        return "Exchange rates are temporarily unavailable; converted amounts show as —."
    if metadata.get("stale"):
        return "Using the last available exchange rate; provider refresh is unavailable."
    as_of = metadata.get("as_of") or "the provider's latest published rate"
    return f"Exchange rate timestamp: {as_of}."
