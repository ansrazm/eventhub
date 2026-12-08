from django.contrib import admin

from .models import Registration


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    """Read-only on purpose: creating or re-activating a registration here would bypass the capacity
    and duplicate rules enforced by `registrations.services`. Registrations are made through the
    app/API; support staff can still view and delete them."""

    list_display = ("event", "user", "status", "registered_at")
    list_filter = ("status", "event")

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request):
        return False
