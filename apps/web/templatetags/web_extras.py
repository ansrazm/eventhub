from django import template
from django.utils import timezone

register = template.Library()


@register.filter
def pct(value, total):
    """Integer percentage of `value` in `total` (0-100), safe for total == 0."""
    try:
        return max(0, min(100, round(int(value) * 100 / int(total))))
    except (TypeError, ValueError, ZeroDivisionError):
        return 0


@register.simple_tag
def when_label(start, end):
    """Human label for how soon an event is: 'Today', 'Tomorrow', 'In 5 days', 'Happening now', 'Ended'."""
    now = timezone.now()
    if end <= now:
        return "Ended"
    if start <= now:
        return "Happening now"
    days = (start.date() - now.date()).days
    if days <= 0:
        return "Today"
    if days == 1:
        return "Tomorrow"
    return f"In {days} days"


@register.simple_tag
def seat_status(registered, capacity):
    """'full', 'low' (20% or fewer seats left) or 'ok'."""
    left = capacity - registered
    if left <= 0:
        return "full"
    if left * 5 <= capacity:
        return "low"
    return "ok"
