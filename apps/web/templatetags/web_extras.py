from urllib.parse import urlencode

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


# Deterministic cover gradients: events have no uploaded image, so each one gets a stable
# colour pair derived from its id (no storage, no Pillow, nothing to maintain).
COVERS = [
    ("#4f46e5", "#7c3aed"), ("#0284c7", "#4f46e5"), ("#059669", "#0284c7"), ("#d97706", "#dc2626"),
    ("#db2777", "#7c3aed"), ("#0d9488", "#4f46e5"), ("#ea580c", "#be185d"), ("#475569", "#1e293b"),
]


@register.simple_tag
def cover_style(pk):
    """Inline CSS for an event's cover band; the same event always gets the same colours."""
    start, end = COVERS[int(pk) % len(COVERS)]
    return (
        "background-image: radial-gradient(circle at 18% 20%, rgba(255,255,255,.28), transparent 55%), "
        f"linear-gradient(135deg, {start}, {end})"
    )


NO_PLACE = {"tba", "tbd", "tbc", "online", "virtual", "remote"}


def _place_query(event):
    """Text to look the venue up with, or '' when there is no real place (TBA, Online, ...)."""
    if not event.venue_name or event.venue_name.strip().lower() in NO_PLACE:
        return ""
    return ", ".join(part for part in (event.venue_name, event.venue_address, event.city) if part)


def _map_target(event):
    """Exact coordinates when the organizer set them (one precise pin), else a text search."""
    if event.latitude is not None and event.longitude is not None:
        return f"{event.latitude},{event.longitude}"
    return _place_query(event)


@register.filter
def map_url(event):
    """Google Maps search link for the venue, or '' when there is no real place to look up."""
    query = _map_target(event)
    return "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": query}) if query else ""


@register.filter
def map_embed_url(event):
    """Keyless Google Maps embed URL for an iframe, or '' when there is no real place to show."""
    query = _map_target(event)
    return "https://maps.google.com/maps?" + urlencode({"q": query, "output": "embed"}) if query else ""
