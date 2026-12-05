from rest_framework.routers import DefaultRouter

from .views import EventViewSet, SessionViewSet, SpeakerViewSet, TrackViewSet

router = DefaultRouter()
router.register("events", EventViewSet, basename="event")
router.register("tracks", TrackViewSet, basename="track")
router.register("speakers", SpeakerViewSet, basename="speaker")
router.register("sessions", SessionViewSet, basename="session")

urlpatterns = router.urls
