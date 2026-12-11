import calendar
from datetime import UTC, date, datetime, time, timedelta
from urllib.parse import urlencode, urlsplit

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateformat import format as format_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from rest_framework.exceptions import NotFound

from apps.events.models import Event, Session, Track
from apps.events.views import visible_events
from apps.registrations import services
from apps.registrations.exceptions import RegistrationConflict
from apps.registrations.models import Registration

from .forms import SignupForm
from .ics import build_event_ics


def _events_with_counts(user):
    return visible_events(user).annotate(
        registered_count=Count("registrations", filter=Q(registrations__status=Registration.Status.CONFIRMED))
    )


QUICK_TABS = [("", "Upcoming"), ("today", "Today"), ("weekend", "This weekend"), ("all", "All, incl. past")]


def quick_window(when, now):
    """Bounds for the quick tabs as (starts_before, ends_after); a None bound means unbounded.

    "Today" is the current UTC day, "weekend" is the coming Saturday and Sunday (the running
    one if today is part of it). An event counts when it overlaps the window and has not ended.
    """
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if when == "today":
        return midnight + timedelta(days=1), now
    if when == "weekend":
        weekday = midnight.weekday()
        saturday = midnight + timedelta(days=(5 - weekday) if weekday <= 5 else -1)
        return saturday + timedelta(days=2), max(now, saturday)
    return None, now


def _tab_url(params, key):
    params = params.copy()
    for name in ("page", "when", "date", "month"):
        params.pop(name, None)
    if key:
        params["when"] = key
    encoded = params.urlencode()
    return f"?{encoded}" if encoded else "?"


def _clean_when(raw):
    return raw if raw in {key for key, _ in QUICK_TABS if key} else ""


def _parse_day(raw):
    """``?date=YYYY-MM-DD`` as a date; anything unusable means no day filter."""
    try:
        day = date.fromisoformat(raw)
    except (TypeError, ValueError):
        return None
    return day if 1900 <= day.year <= 2200 else None


def _midnight(day):
    return datetime.combine(day, time.min, tzinfo=UTC)


def _covered_days(start, end, first, last):
    """The UTC days between ``first`` and ``last`` that an event covers (ending at midnight adds none)."""
    day = max(start.date(), first)
    stop = min(max((end - timedelta(microseconds=1)).date(), start.date()), last)
    while day <= stop:
        yield day
        day += timedelta(days=1)


def _filter_events(qs, q, city, when, day=None):
    """The list page's search, city, quick-tab and day filters, shared with the search suggestions.

    A picked day replaces the quick tabs, so past days can be browsed too.
    """
    if q:
        # A subquery, not a join: joining sessions would duplicate events and inflate the seat counts.
        by_schedule = Session.objects.filter(Q(title__icontains=q) | Q(speakers__name__icontains=q))
        qs = qs.filter(
            Q(title__icontains=q) | Q(description__icontains=q) | Q(venue_name__icontains=q)
            | Q(venue_address__icontains=q) | Q(city__icontains=q) | Q(pk__in=by_schedule.values("event_id"))
        )
    if city:
        qs = qs.filter(city__iexact=city)
    if day:
        qs = qs.filter(start_time__lt=_midnight(day + timedelta(days=1))).filter(
            Q(end_time__gt=_midnight(day)) | Q(start_time__gte=_midnight(day))
        )
    elif when != "all":
        starts_before, ends_after = quick_window(when, timezone.now())
        qs = qs.filter(end_time__gte=ends_after)
        if starts_before:
            qs = qs.filter(start_time__lt=starts_before)
    return qs.order_by("start_time", "id")


def _list_url(params, **changes):
    """The list page URL with some query parameters replaced; a None value removes that parameter."""
    params = params.copy()
    params.pop("page", None)
    for key, value in changes.items():
        params.pop(key, None)
        if value:
            params[key] = value
    encoded = params.urlencode()
    return f"?{encoded}" if encoded else "?"


def _mini_calendar(request, q, city, selected):
    """Sidebar month grid: marks the days with matching events, each linking to that day's list."""
    today = timezone.now().date()
    raw_month = request.GET.get("month", "")
    first = _parse_month(raw_month, selected or today)
    next_first = (first + timedelta(days=31)).replace(day=1)
    prev_first = (first - timedelta(days=1)).replace(day=1)
    weeks = calendar.Calendar(firstweekday=6).monthdatescalendar(first.year, first.month)
    start, end = weeks[0][0], weeks[-1][-1]

    events = _filter_events(visible_events(request.user), q, city, "all").filter(
        start_time__lt=_midnight(end + timedelta(days=1)), end_time__gte=_midnight(start)
    )
    busy = set()
    for starts, ends in events.values_list("start_time", "end_time"):
        busy.update(_covered_days(starts, ends, start, end))

    params = request.GET
    return {
        "month": first,
        "weekdays": ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"],
        "prev_url": _list_url(params, month=prev_first.strftime("%Y-%m")),
        "next_url": _list_url(params, month=next_first.strftime("%Y-%m")),
        "weeks": [
            [
                {
                    "date": day,
                    "in_month": day.month == first.month,
                    "is_today": day == today,
                    "selected": day == selected,
                    "has_events": day in busy,
                    # clicking the selected day again clears it
                    "url": _list_url(params, date=None if day == selected else day.isoformat(), when=None,
                                     month=first.strftime("%Y-%m")),
                }
                for day in week
            ]
            for week in weeks
        ],
    }


MAP_MAX_EVENTS = 200


def _map_points(request, qs):
    """Pins for every event matching the filters (not just this page) that has coordinates."""
    back = urlencode({"back": request.get_full_path()})
    rows = qs.filter(latitude__isnull=False).values_list(
        "pk", "title", "venue_name", "start_time", "latitude", "longitude"
    )[:MAP_MAX_EVENTS]
    return [
        {
            "title": title,
            "meta": f"{format_date(start, 'D, d M Y')} · {venue}",
            "lat": float(latitude),
            "lng": float(longitude),
            "url": f"{reverse('web:event-detail', args=[pk])}?{back}",
        }
        for pk, title, venue, start, latitude, longitude in rows
    ]


def event_list(request):
    q = request.GET.get("q", "").strip()
    city = request.GET.get("city", "").strip()
    day = _parse_day(request.GET.get("date", ""))
    when = "" if day else _clean_when(request.GET.get("when", ""))
    show_past = when == "all"
    qs = _filter_events(_events_with_counts(request.user).select_related("organizer"), q, city, when, day)

    cities = (
        visible_events(request.user).exclude(city="").order_by("city").values_list("city", flat=True).distinct()
    )
    page = Paginator(qs, 9).get_page(request.GET.get("page"))
    my_ids = set()
    if request.user.is_authenticated:
        my_ids = set(
            Registration.objects.filter(
                user=request.user, status=Registration.Status.CONFIRMED,
                event_id__in=[e.pk for e in page.object_list],
            ).values_list("event_id", flat=True)
        )
    query = request.GET.copy()
    query.pop("page", None)
    tabs = [
        {"label": label, "url": _tab_url(request.GET, key), "active": not day and key == when}
        for key, label in QUICK_TABS
    ]
    return render(request, "web/event_list.html", {
        "page": page, "q": q, "city": city, "when": when, "show_past": show_past, "cities": cities,
        "querystring": query.urlencode(), "my_ids": my_ids, "has_filters": bool(q or city or when or day),
        "total": page.paginator.count, "tabs": tabs, "day": day,
        "mini": _mini_calendar(request, q, city, day),
        "clear_date_url": _list_url(request.GET, date=None),
        "map_points": _map_points(request, qs),
    })


SUGGEST_MIN_CHARS = 2
SUGGEST_MAX_CHARS = 100
SUGGEST_LIMIT = 5


def _snippet(value, q, width=30):
    """The part of ``value`` around the first hit of ``q``, or "" if it is not there."""
    value = " ".join(value.split())
    at = value.lower().find(q.lower())
    if at < 0:
        return ""
    start, end = max(at - width, 0), at + len(q) + width
    return ("…" if start else "") + value[start:end].strip() + ("…" if end < len(value) else "")


def _match_reason(event, q):
    """Why a suggestion matched, for hits that its title and place line do not already show."""
    if q.lower() in event.title.lower():
        return ""
    sessions = list(event.sessions.all())
    fields = [("Session", s.title) for s in sessions]
    fields += [("Speaker", p.name) for s in sessions for p in s.speakers.all()]
    fields += [("Venue", event.venue_name), ("Address", event.venue_address), ("About", event.description)]
    for label, value in fields:
        snippet = _snippet(value, q)
        if snippet:
            return f"{label}: {snippet}"
    return ""


@never_cache
@require_GET
def event_suggest(request):
    """Typeahead for the list page: the first few events the same filters would list, as JSON."""
    q = request.GET.get("q", "").strip()[:SUGGEST_MAX_CHARS]
    if len(q) < SUGGEST_MIN_CHARS:
        return JsonResponse({"q": q, "total": 0, "results": []})
    qs = _filter_events(
        _events_with_counts(request.user), q, request.GET.get("city", "").strip(),
        _clean_when(request.GET.get("when", "")), _parse_day(request.GET.get("date", "")),
    )
    results = [
        {
            "title": e.title,
            "date": format_date(e.start_time, "D, d M Y"),
            "place": e.city or e.venue_name,
            "url": reverse("web:event-detail", args=[e.pk]),
            "image": e.cover.url if e.cover else "",
            "match": _match_reason(e, q),
        }
        for e in qs.prefetch_related("sessions__speakers")[:SUGGEST_LIMIT]
    ]
    return JsonResponse({"q": q, "total": qs.count(), "results": results})


CAL_CHIPS_PER_DAY = 3


def _parse_month(raw, today):
    """First day of the month in ``?month=YYYY-MM``; anything unusable falls back to the current month."""
    try:
        year, month = (int(part) for part in raw.split("-"))
        return date(year, month, 1) if 1900 <= year <= 2200 else date(today.year, today.month, 1)
    except (ValueError, AttributeError):
        return date(today.year, today.month, 1)


def event_calendar_month(request):
    """Month grid (plus an agenda list for small screens) of the events the visitor may see, in UTC."""
    today = timezone.now().date()
    first = _parse_month(request.GET.get("month", ""), today)
    next_first = (first + timedelta(days=31)).replace(day=1)
    prev_first = (first - timedelta(days=1)).replace(day=1)
    weeks = calendar.Calendar(firstweekday=6).monthdatescalendar(first.year, first.month)
    grid_start, grid_end = weeks[0][0], weeks[-1][-1]
    window_start = datetime.combine(grid_start, time.min, tzinfo=UTC)
    window_end = datetime.combine(grid_end + timedelta(days=1), time.min, tzinfo=UTC)
    events = list(
        _events_with_counts(request.user).filter(start_time__lt=window_end, end_time__gt=window_start)
        .order_by("start_time", "id")
    )

    by_day = {}
    for e in events:
        for day in _covered_days(e.start_time, e.end_time, grid_start, grid_end):
            by_day.setdefault(day, []).append(e)

    grid = []
    for week in weeks:
        row = []
        for day in week:
            day_events = by_day.get(day, [])
            row.append({
                "date": day, "in_month": day.month == first.month, "is_today": day == today,
                "events": day_events[:CAL_CHIPS_PER_DAY], "more": max(0, len(day_events) - CAL_CHIPS_PER_DAY),
            })
        grid.append(row)

    in_month = [e for e in events if e.start_time.date() < next_first and e.end_time.date() >= first]
    return render(request, "web/event_calendar.html", {
        "month": first, "grid": grid, "agenda": in_month,
        "prev_month": prev_first.strftime("%Y-%m"), "next_month": next_first.strftime("%Y-%m"),
        "is_current": first == today.replace(day=1), "weekdays": ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
        "back": request.get_full_path(),
    })


def _back_link(request):
    """Where the detail page's back link goes: the page the visitor came from, passed along as ``?back=``.

    Only the pages that link to events are accepted (matched by path, so nothing external can sneak in);
    anything else falls back to the plain list. Returns (url, label, value to carry through the forms).
    """
    raw = (request.POST.get("back") or request.GET.get("back") or "")[:500]
    parts = urlsplit(raw)
    labels = {
        reverse("web:event-list"): "All events",
        reverse("web:calendar"): "Calendar",
        reverse("web:my-registrations"): "My registrations",
        reverse("web:manage-events"): "My events",
    }
    default = (reverse("web:event-list"), "All events", "")
    if parts.scheme or parts.netloc or parts.path not in labels:
        return default
    url = parts.path + (f"?{parts.query}" if parts.query else "")
    if parts.path == reverse("web:event-list"):
        return (url, "Back to results", url) if parts.query else default
    return url, labels[parts.path], url


def _detail_redirect(request, event):
    """Back to the event page, keeping the back link intact after registering or cancelling."""
    url = reverse("web:event-detail", args=[event.pk])
    _, _, back = _back_link(request)
    return redirect(f"{url}?{urlencode({'back': back})}" if back else url)


def event_detail(request, pk):
    event = get_object_or_404(_events_with_counts(request.user).select_related("organizer"), pk=pk)
    tracks = Track.objects.filter(event=event).prefetch_related(
        Prefetch("sessions", queryset=Session.objects.prefetch_related("speakers").order_by("start_time"))
    )
    my_registration = None
    if request.user.is_authenticated:
        my_registration = Registration.objects.filter(
            event=event, user=request.user, status=Registration.Status.CONFIRMED
        ).first()

    seats_left = max(event.capacity - event.registered_count, 0)
    is_open = event.status == Event.Status.PUBLISHED and event.end_time > timezone.now()
    can_manage = request.user.is_authenticated and (request.user.is_staff or event.organizer_id == request.user.id)
    back_url, back_label, back_param = _back_link(request)
    return render(request, "web/event_detail.html", {
        "event": event, "tracks": tracks, "my_registration": my_registration,
        "seats_left": seats_left, "is_open": is_open, "can_manage": can_manage,
        "back_url": back_url, "back_label": back_label, "back_param": back_param,
    })


def event_calendar(request, pk):
    """Download the event as an .ics file (opens in Google/Apple/Outlook calendars)."""
    event = get_object_or_404(visible_events(request.user), pk=pk)
    url = request.build_absolute_uri(reverse("web:event-detail", args=[event.pk]))
    response = HttpResponse(build_event_ics(event, url), content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="event-{event.pk}.ics"'
    return response


@login_required
@require_POST
def event_register(request, pk):
    event = get_object_or_404(visible_events(request.user), pk=pk)
    try:
        services.register_user(event.pk, request.user)
    except RegistrationConflict as exc:
        messages.error(request, str(exc.detail))
    else:
        messages.success(request, f"You're registered for {event.title}.")
    return _detail_redirect(request, event)


@login_required
@require_POST
def event_cancel(request, pk):
    event = get_object_or_404(visible_events(request.user), pk=pk)
    try:
        services.cancel_registration(event.pk, request.user)
    except NotFound as exc:
        messages.error(request, str(exc.detail))
    else:
        messages.success(request, f"Your registration for {event.title} was cancelled.")
    nxt = request.POST.get("next")
    if nxt == "my":
        return redirect("web:my-registrations")
    return _detail_redirect(request, event)


@login_required
def my_registrations(request):
    regs = Registration.objects.filter(user=request.user).select_related("event").order_by("-registered_at")
    now = timezone.now()
    upcoming = [r for r in regs if r.status == "confirmed" and r.event.end_time > now]
    history = [r for r in regs if r not in upcoming]
    return render(request, "web/my_registrations.html", {"upcoming": upcoming, "history": history})


def _safe_next(request):
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    return nxt if url_has_allowed_host_and_scheme(nxt, {request.get_host()}) else ""


def signup(request):
    nxt = _safe_next(request)
    if request.user.is_authenticated:
        return redirect(nxt or "web:event-list")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Welcome to EventHub! Your account is ready.")
        return redirect(nxt or "web:event-list")
    return render(request, "web/auth/signup.html", {"form": form, "next": nxt})
