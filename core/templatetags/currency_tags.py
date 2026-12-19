from decimal import Decimal, InvalidOperation

from django import template
from django.utils.formats import number_format

register = template.Library()

CURRENCY_SYMBOLS = {"PHP": "₱", "USD": "$", "EUR": "€"}


@register.filter
def currency_symbol(currency):
    """Return the display symbol for a supported account currency."""
    return CURRENCY_SYMBOLS.get(str(currency or "PHP").upper(), "₱")


@register.filter
def money(value, currency="PHP"):
    """Format an amount using the account's display currency; no conversion occurs."""
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return ""
    symbol = currency_symbol(currency)
    formatted = number_format(abs(amount), decimal_pos=2, use_l10n=True, force_grouping=True)
    sign = "-" if amount < 0 else ""
    return f"{sign}{symbol}{formatted}"


@register.filter
def money0(value, currency="PHP"):
    """Like ``money`` but drops the cents when the amount is a whole number (display only)."""
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return ""
    symbol = currency_symbol(currency)
    places = 0 if amount == amount.to_integral_value() else 2
    formatted = number_format(abs(amount), decimal_pos=places, use_l10n=True, force_grouping=True)
    sign = "-" if amount < 0 else ""
    return f"{sign}{symbol}{formatted}"
