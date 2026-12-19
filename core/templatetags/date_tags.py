from datetime import date, datetime

from django import template
from django.utils import timezone

register = template.Library()


@register.filter
def preference_date(value, date_format="MM/DD/YYYY"):
    """Format a date using the signed-in user's selected date preference."""
    if not value:
        return ""
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except ValueError:
            return value
    if isinstance(value, datetime):
        value = timezone.localtime(value)
    if not isinstance(value, date):
        return value
    patterns = {
        "MM/DD/YYYY": "%m/%d/%Y",
        "DD/MM/YYYY": "%d/%m/%Y",
        "YYYY-MM-DD": "%Y-%m-%d",
    }
    return value.strftime(patterns.get(date_format, "%m/%d/%Y"))


@register.simple_tag
def local_date():
    return timezone.localdate()
