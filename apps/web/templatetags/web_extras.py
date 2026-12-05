from django import template

register = template.Library()


@register.filter
def pct(value, total):
    """Integer percentage of `value` in `total` (0-100), safe for total == 0."""
    try:
        return max(0, min(100, round(int(value) * 100 / int(total))))
    except (TypeError, ValueError, ZeroDivisionError):
        return 0

