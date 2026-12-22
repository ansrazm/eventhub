from decimal import Decimal

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from apps.events.models import Event, Session, Speaker, Track
from apps.events.services import find_speaker_conflicts, find_track_conflict
from apps.registrations.models import Registration

User = get_user_model()

INPUT_CLASS = (
    "block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 shadow-sm "
    "placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
)
CHECKBOX_CLASS = "h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
# A checkbox *list* puts its class on the wrapper div, so style the options through it instead.
CHECKBOX_LIST_CLASS = (
    "space-y-2 text-sm text-slate-700 [&_label]:flex [&_label]:items-center [&_label]:gap-2 "
    "[&_input]:h-4 [&_input]:w-4 [&_input]:rounded [&_input]:border-slate-300 [&_input]:text-indigo-600"
)


class TailwindMixin:
    """Gives every widget a consistent Tailwind look without extra template packages."""

    def _style_fields(self):
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxSelectMultiple):
                css = CHECKBOX_LIST_CLASS
            elif isinstance(widget, forms.CheckboxInput):
                css = CHECKBOX_CLASS
            else:
                css = INPUT_CLASS
            widget.attrs["class"] = f"{widget.attrs.get('class', '')} {css}".strip()


class LoginForm(TailwindMixin, AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()


class SignupForm(TailwindMixin, UserCreationForm):
    """Self-service signup. The role is never taken from the client: always 'attendee'."""

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email", "first_name", "last_name")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True
        self._style_fields()

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("A user with this email already exists.")
        return email


# --------------------------------------------------------------------------------------
# Organizer forms. Times are entered and shown in UTC (settings.TIME_ZONE), like the API.
# --------------------------------------------------------------------------------------

DATETIME_INPUT_FORMATS = ["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"]


def _utc_datetime_field(label):
    return forms.DateTimeField(
        label=label,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        input_formats=DATETIME_INPUT_FORMATS,
        help_text="UTC",
    )


def _describe(session):
    return f"'{session.title}' ({session.start_time:%Y-%m-%d %H:%M}-{session.end_time:%H:%M} UTC)"


class EventForm(TailwindMixin, forms.ModelForm):
    start_time = _utc_datetime_field("Start time")
    end_time = _utc_datetime_field("End time")
    # Floats, rounded in clean_*: map apps copy far more decimals than the six we store.
    latitude = forms.FloatField(required=False, min_value=-90, max_value=90)
    longitude = forms.FloatField(required=False, min_value=-180, max_value=180)

    class Meta:
        model = Event
        fields = (
            "title", "description", "venue_name", "venue_address", "city",
            "latitude", "longitude", "capacity", "start_time", "end_time", "status", "cover",
        )
        widgets = {"description": forms.Textarea(attrs={"rows": 5})}
        help_texts = {"status": "Drafts are visible only to you. Cancelled events close registration."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["capacity"].widget.attrs["min"] = 1
        self.fields["latitude"].help_text = "Optional. Puts the event on the map, e.g. 0.4759"
        self.fields["longitude"].help_text = "In Google Maps, right-click the venue to copy both."
        for name in ("latitude", "longitude"):
            self.fields[name].widget.attrs["step"] = "any"
        self.fields["cover"].label = "Cover photo"
        self.fields["cover"].help_text = "Optional. JPG, PNG or WebP, up to 5 MB. Best size: 1600 x 600 (8:3)."
        self.fields["cover"].widget.attrs["accept"] = "image/jpeg,image/png,image/webp"
        if not settings.COVER_UPLOADS:
            del self.fields["cover"]
        self._style_fields()

    def _coordinate(self, name):
        value = self.cleaned_data.get(name)
        return None if value is None else Decimal(f"{value:.6f}")

    def clean_latitude(self):
        return self._coordinate("latitude")

    def clean_longitude(self):
        return self._coordinate("longitude")

    def clean_capacity(self):
        capacity = self.cleaned_data["capacity"]
        if capacity < 1:
            raise forms.ValidationError("Capacity must be at least 1.")
        if self.instance.pk:
            confirmed = self.instance.registrations.filter(status=Registration.Status.CONFIRMED).count()
            if capacity < confirmed:
                raise forms.ValidationError(
                    f"Capacity cannot be lower than the {confirmed} confirmed registrations."
                )
        return capacity

    def clean(self):
        cleaned = super().clean()
        # A field that failed validation is absent from cleaned_data; its own error is enough.
        if "latitude" in cleaned and "longitude" in cleaned:
            latitude, longitude = cleaned["latitude"], cleaned["longitude"]
            if (latitude is None) != (longitude is None):
                missing = "latitude" if latitude is None else "longitude"
                self.add_error(missing, "Set both latitude and longitude, or neither.")
        start, end = cleaned.get("start_time"), cleaned.get("end_time")
        if start and end:
            if end <= start:
                self.add_error("end_time", "End time must be after start time.")
            elif self.instance.pk:
                outside = self.instance.sessions.exclude(start_time__gte=start, end_time__lte=end).count()
                if outside:
                    self.add_error(
                        "start_time",
                        f"{outside} scheduled session(s) would fall outside the new time window. "
                        "Move or delete them first.",
                    )
        return cleaned


class TrackForm(TailwindMixin, forms.ModelForm):
    class Meta:
        model = Track
        fields = ("name", "room", "description")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.event = event
        self.instance.event = event
        self._style_fields()

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        clash = Track.objects.filter(event=self.event, name__iexact=name).exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError("This event already has a track with that name.")
        return name


class SpeakerForm(TailwindMixin, forms.ModelForm):
    class Meta:
        model = Speaker
        fields = ("name", "email", "company", "bio")
        widgets = {"bio": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if Speaker.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A speaker with this email already exists.")
        return email


class SessionForm(TailwindMixin, forms.ModelForm):
    """Schedules a session. The same overlap rules as the API are checked here to give friendly
    messages; the database exclusion constraint remains the final guard against races."""

    start_time = _utc_datetime_field("Start time")
    end_time = _utc_datetime_field("End time")
    speakers = forms.ModelMultipleChoiceField(
        queryset=Speaker.objects.all(), required=False, widget=forms.CheckboxSelectMultiple
    )

    class Meta:
        model = Session
        fields = ("track", "title", "description", "start_time", "end_time", "speakers")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.event = event
        self.instance.event = event
        self.fields["track"].queryset = event.tracks.all()
        self.fields["track"].empty_label = "Select a track"
        self._style_fields()

    def _get_validation_exclusions(self):
        # Skip Django's generic exclusion-constraint check: clean() reports the clash in plain words.
        return super()._get_validation_exclusions() | {"start_time"}

    def clean(self):
        cleaned = super().clean()
        track, start, end = cleaned.get("track"), cleaned.get("start_time"), cleaned.get("end_time")
        if self.event.status == Event.Status.CANCELLED:
            raise forms.ValidationError("Cannot schedule sessions in a cancelled event.")
        if not (track and start and end):
            return cleaned
        if end <= start:
            self.add_error("end_time", "End time must be after start time.")
            return cleaned
        if start < self.event.start_time or end > self.event.end_time:
            window = f"{self.event.start_time:%Y-%m-%d %H:%M}-{self.event.end_time:%Y-%m-%d %H:%M} UTC"
            self.add_error("start_time", f"Session must fall within the event's time window ({window}).")
            return cleaned

        exclude_pk = self.instance.pk
        clash = find_track_conflict(track, start, end, exclude_pk)
        if clash:
            self.add_error("track", f"Overlaps with session {_describe(clash)} in track '{track.name}'.")
        for speaker, session in find_speaker_conflicts(cleaned.get("speakers") or [], start, end, exclude_pk).items():
            self.add_error("speakers", f"{speaker.name} is already booked in {_describe(session)}.")
        return cleaned
