from django.contrib import admin

from .models import Event, Session, Speaker, Track


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "venue_name", "capacity", "start_time", "status")
    list_filter = ("status",)
    search_fields = ("title", "venue_name")


@admin.register(Track)
class TrackAdmin(admin.ModelAdmin):
    list_display = ("name", "event", "room")
    list_filter = ("event",)


@admin.register(Speaker)
class SpeakerAdmin(admin.ModelAdmin):
    list_display = ("name", "email", "company")
    search_fields = ("name", "email")


@admin.register(Session)
class SessionAdmin(admin.ModelAdmin):
    list_display = ("title", "event", "track", "start_time", "end_time")
    list_filter = ("event", "track")
    filter_horizontal = ("speakers",)
