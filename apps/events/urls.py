from rest_framework.routers import DefaultRouter

from .views import EventViewSet, SpeakerViewSet, TrackViewSet

router = DefaultRouter()
router.register("events", EventViewSet, basename="event")
router.register("tracks", TrackViewSet, basename="track")
router.register("speakers", SpeakerViewSet, basename="speaker")

urlpatterns = router.urls
