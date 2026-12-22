"""Organizer-facing pages: create/edit events, tracks, sessions and speakers, and view attendees.

Rules mirror the API: only organizers (and staff) may write, and only the owning organizer (or
staff) may touch an event and everything that hangs off it.
"""

import time
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.events import ai
from apps.events.locking import lock_speakers, lock_tracks
from apps.events.models import Event, Session, Speaker, Track
from apps.events.services import find_speaker_conflicts
from apps.events.views import visible_events
from apps.registrations.models import Registration

from .forms import EventForm, SessionForm, SpeakerForm, TrackForm


def organizer_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.is_organizer:
            raise PermissionDenied("Only organizers can manage events.")
        return view(request, *args, **kwargs)

    return wrapper


def _owned_event(request, pk):
    """Event the user may manage: 404 if they cannot even see it, 403 if it is not theirs."""
    event = get_object_or_404(visible_events(request.user), pk=pk)
    if not (request.user.is_staff or event.organizer_id == request.user.id):
        raise PermissionDenied("You can only manage your own events.")
    return event


EVENT_SECTIONS = (
    ("Basics", "What the event is about.", ("title", "description")),
    ("Venue", "Where attendees go and how many can come.", ("venue_name", "venue_address", "city", "capacity",
                                              "latitude", "longitude")),
    ("Schedule", "Start and end are in UTC.", ("start_time", "end_time")),
    ("Publishing", "Control who sees the event and add a cover image.", ("status", "cover")),
)


def _form_page(
    request, form, *, title, submit_label, back_url, back_label,
    half_fields=(), subtitle="", ai_url=None, sections=None,
):
    """Render the shared organizer form. `sections` groups fields under headings; without it the form is flat."""
    grouped = [
        {"title": name, "hint": hint, "fields": [form[f] for f in field_names if f in form.fields]}
        for name, hint, field_names in (sections or ())
    ]
    return render(request, "web/manage/form.html", {
        "form": form, "title": title, "submit_label": submit_label, "subtitle": subtitle,
        "back_url": back_url, "back_label": back_label, "half_fields": set(half_fields), "ai_url": ai_url,
        "sections": grouped,
    })


def _detail_url(event):
    return reverse("web:event-detail", args=[event.pk])


# -- events -----------------------------------------------------------------------------


@organizer_required
def my_events(request):
    qs = Event.objects.all() if request.user.is_staff else Event.objects.filter(organizer=request.user)
    events = qs.annotate(
        registered_count=Count("registrations", filter=Q(registrations__status=Registration.Status.CONFIRMED)),
        session_count=Count("sessions", distinct=True),
    ).order_by("-start_time", "id")
    events = list(events)
    live = [e for e in events if e.status == Event.Status.PUBLISHED]
    stats = {
        "total": len(events),
        "published": len(live),
        "drafts": sum(1 for e in events if e.status == Event.Status.DRAFT),
        "registered": sum(e.registered_count for e in live),
        "seats": sum(e.capacity for e in live),
    }
    return render(request, "web/manage/my_events.html", {"events": events, "stats": stats})


@organizer_required
def event_create(request):
    form = EventForm(request.POST or None, request.FILES or None, initial={"status": Event.Status.DRAFT})
    if request.method == "POST" and form.is_valid():
        event = form.save(commit=False)
        event.organizer = request.user
        event.save()
        messages.success(request, f"'{event.title}' was created. Add tracks and sessions to build the schedule.")
        return redirect("web:event-detail", pk=event.pk)
    return _form_page(
        request, form, title="Create event", submit_label="Create event",
        back_url=reverse("web:manage-events"), back_label="My events",
        half_fields={"capacity", "city", "latitude", "longitude", "start_time", "end_time"}, sections=EVENT_SECTIONS,
        ai_url=reverse("web:event-ai-draft") if ai.is_enabled() else None,
    )


AI_PROMPT_MIN, AI_PROMPT_MAX = 10, 600


def _take_ai_slot(user):
    """Per-user hourly budget for AI drafts (each one costs money); True while the user is under it."""
    key = f"ai-draft:{user.pk}:{int(time.time() // 3600)}"
    cache.add(key, 0, timeout=3600)
    return cache.incr(key) <= settings.AI_DRAFTS_PER_HOUR


@organizer_required
@require_POST
def event_ai_draft(request):
    """Fill the create form from a short description. Returns JSON; nothing is saved here."""
    if not ai.is_enabled():
        return JsonResponse({"error": "AI drafting is not set up on this server."}, status=503)
    prompt = request.POST.get("prompt", "").strip()
    if len(prompt) < AI_PROMPT_MIN:
        return JsonResponse({"error": "Describe your event in a bit more detail (a short sentence)."}, status=400)
    if len(prompt) > AI_PROMPT_MAX:
        return JsonResponse({"error": f"Keep the description under {AI_PROMPT_MAX} characters."}, status=400)
    if not _take_ai_slot(request.user):
        return JsonResponse({"error": "You have reached the hourly limit for AI drafts. Try again later."}, status=429)
    try:
        fields = ai.draft_event(prompt)
    except ai.AIError as exc:
        return JsonResponse({"error": str(exc)}, status=502)
    return JsonResponse({"fields": fields})


@organizer_required
def event_edit(request, pk):
    event = _owned_event(request, pk)
    form = EventForm(request.POST or None, request.FILES or None, instance=event)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Event updated.")
        return redirect("web:event-detail", pk=event.pk)
    return _form_page(
        request, form, title=f"Edit {event.title}", submit_label="Save changes",
        back_url=_detail_url(event), back_label="Back to event",
        half_fields={"capacity", "city", "latitude", "longitude", "start_time", "end_time"}, sections=EVENT_SECTIONS,
    )


@organizer_required
@require_POST
def event_publish(request, pk):
    """One-click draft -> published, so an organizer does not need the full edit form for it."""
    event = _owned_event(request, pk)
    if event.status != Event.Status.DRAFT:
        messages.error(request, "Only draft events can be published.")
    elif event.end_time <= timezone.now():
        messages.error(request, "This event has already ended. Edit its dates before publishing it.")
    else:
        event.status = Event.Status.PUBLISHED
        event.save(update_fields=["status", "updated_at"])
        messages.success(request, f"'{event.title}' is now published and open for registration.")
    if request.POST.get("next") == "manage":
        return redirect("web:manage-events")
    return redirect("web:event-detail", pk=event.pk)


@organizer_required
@require_POST
def event_delete(request, pk):
    event = _owned_event(request, pk)
    title = event.title
    event.delete()
    messages.success(request, f"'{title}' and its tracks, sessions and registrations were deleted.")
    return redirect("web:manage-events")


@organizer_required
def event_attendees(request, pk):
    event = _owned_event(request, pk)
    regs = (
        Registration.objects.filter(event=event, status=Registration.Status.CONFIRMED)
        .select_related("user").order_by("registered_at")
    )
    return render(request, "web/manage/attendees.html", {"event": event, "registrations": regs})


# -- tracks -----------------------------------------------------------------------------


@organizer_required
def track_create(request, pk):
    event = _owned_event(request, pk)
    form = TrackForm(request.POST or None, event=event)
    if request.method == "POST" and form.is_valid():
        track = form.save()
        messages.success(request, f"Track '{track.name}' added.")
        return redirect("web:event-detail", pk=event.pk)
    return _form_page(
        request, form, title="Add track", submit_label="Add track", subtitle=event.title,
        back_url=_detail_url(event), back_label="Back to event", half_fields={"name", "room"},
    )


@organizer_required
def track_edit(request, pk):
    track = get_object_or_404(Track.objects.select_related("event"), pk=pk)
    event = _owned_event(request, track.event_id)
    form = TrackForm(request.POST or None, instance=track, event=event)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Track updated.")
        return redirect("web:event-detail", pk=event.pk)
    return _form_page(
        request, form, title=f"Edit track '{track.name}'", submit_label="Save changes", subtitle=event.title,
        back_url=_detail_url(event), back_label="Back to event", half_fields={"name", "room"},
    )


@organizer_required
@require_POST
def track_delete(request, pk):
    track = get_object_or_404(Track.objects.select_related("event"), pk=pk)
    event = _owned_event(request, track.event_id)
    track.delete()
    messages.success(request, f"Track '{track.name}' and its sessions were deleted.")
    return redirect("web:event-detail", pk=event.pk)


# -- sessions ---------------------------------------------------------------------------


def _save_session(request, form, event, success_message):
    """Save inside a transaction; turn a lost race on the DB constraint into a form error."""
    track = form.cleaned_data.get("track")
    try:
        with transaction.atomic():
            lock_tracks([track.pk if track else None])
            data = form.cleaned_data
            lock_speakers(data["speakers"])
            if find_speaker_conflicts(data["speakers"], data["start_time"], data["end_time"], form.instance.pk):
                form.add_error(None, "A speaker was just booked in this slot. Please choose another time.")
                return None
            form.save()
    except IntegrityError:
        form.add_error(None, "That time slot was just taken by another session. Please choose a different time.")
        return None
    messages.success(request, success_message)
    return redirect("web:event-detail", pk=event.pk)


@organizer_required
def session_create(request, pk):
    event = _owned_event(request, pk)
    initial = {"start_time": event.start_time, "end_time": event.start_time}
    track_id = request.GET.get("track")
    if track_id and track_id.isdigit():
        initial["track"] = track_id
    form = SessionForm(request.POST or None, event=event, initial=initial)
    if request.method == "POST" and form.is_valid():
        response = _save_session(request, form, event, "Session scheduled.")
        if response:
            return response
    return _form_page(
        request, form, title="Schedule session", submit_label="Schedule session", subtitle=event.title,
        back_url=_detail_url(event), back_label="Back to event", half_fields={"start_time", "end_time"},
    )


@organizer_required
def session_edit(request, pk):
    session = get_object_or_404(Session.objects.select_related("event"), pk=pk)
    event = _owned_event(request, session.event_id)
    form = SessionForm(request.POST or None, instance=session, event=event)
    if request.method == "POST" and form.is_valid():
        response = _save_session(request, form, event, "Session updated.")
        if response:
            return response
    return _form_page(
        request, form, title=f"Edit session '{session.title}'", submit_label="Save changes", subtitle=event.title,
        back_url=_detail_url(event), back_label="Back to event", half_fields={"start_time", "end_time"},
    )


@organizer_required
@require_POST
def session_delete(request, pk):
    session = get_object_or_404(Session.objects.select_related("event"), pk=pk)
    event = _owned_event(request, session.event_id)
    session.delete()
    messages.success(request, f"Session '{session.title}' was deleted.")
    return redirect("web:event-detail", pk=event.pk)


# -- speakers (a shared pool, usable in any event) -----------------------------------------


@organizer_required
def speaker_list(request):
    speakers = Speaker.objects.annotate(session_count=Count("sessions")).order_by("name")
    return render(request, "web/manage/speakers.html", {"speakers": speakers})


@organizer_required
def speaker_create(request):
    nxt = request.GET.get("next", "")
    safe_next = nxt if url_has_allowed_host_and_scheme(nxt, {request.get_host()}) else ""
    back_url = safe_next or reverse("web:speaker-list")
    form = SpeakerForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        speaker = form.save()
        messages.success(request, f"Speaker '{speaker.name}' added.")
        return redirect(back_url)
    return _form_page(
        request, form, title="Add speaker", submit_label="Add speaker",
        back_url=back_url, back_label="Back", half_fields={"name", "email"},
        subtitle="Speakers are shared across events. You can then assign them to sessions.",
    )


@organizer_required
def speaker_edit(request, pk):
    speaker = get_object_or_404(Speaker, pk=pk)
    form = SpeakerForm(request.POST or None, instance=speaker)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Speaker '{speaker.name}' updated.")
        return redirect("web:speaker-list")
    return _form_page(
        request, form, title=f"Edit {speaker.name}", submit_label="Save changes",
        back_url=reverse("web:speaker-list"), back_label="Speakers", half_fields={"name", "email"},
    )


@organizer_required
@require_POST
def speaker_delete(request, pk):
    """Same rule as the API: any organizer may remove a speaker; they are dropped from their sessions."""
    speaker = get_object_or_404(Speaker, pk=pk)
    speaker.delete()
    messages.success(request, f"Speaker '{speaker.name}' was deleted.")
    return redirect("web:speaker-list")
