import django_filters

from .models import Event, Session, Track


class EventFilter(django_filters.FilterSet):
    start_after = django_filters.IsoDateTimeFilter(field_name="start_time", lookup_expr="gte")
    start_before = django_filters.IsoDateTimeFilter(field_name="start_time", lookup_expr="lte")
    city = django_filters.CharFilter(lookup_expr="iexact")
    venue = django_filters.CharFilter(field_name="venue_name", lookup_expr="icontains")

    class Meta:
        model = Event
        fields = ["status", "city", "venue", "organizer"]


class TrackFilter(django_filters.FilterSet):
    class Meta:
        model = Track
        fields = ["event"]


class SessionFilter(django_filters.FilterSet):
    speaker = django_filters.NumberFilter(field_name="speakers__id")
    start_after = django_filters.IsoDateTimeFilter(field_name="start_time", lookup_expr="gte")
    start_before = django_filters.IsoDateTimeFilter(field_name="start_time", lookup_expr="lte")

    class Meta:
        model = Session
        fields = ["event", "track", "speaker"]
