import django_filters

from .models import Event, Track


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
