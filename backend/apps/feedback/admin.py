"""Reviews and survey links in Django admin: read-only. Replies are written on the dashboard."""

from django.contrib import admin

from apps.bookings.admin import ReadOnlyAdmin

from .models import FeedbackRequest, Review, ReviewPage


@admin.register(Review)
class ReviewAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("property", "date", "rating", "source", "guest_name", "replied_at", "is_removed")
    list_filter = ("source", "rating", "property__cluster")
    search_fields = ("guest_name", "comment", "property__name")
    date_hierarchy = "date"


@admin.register(FeedbackRequest)
class FeedbackRequestAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    exclude = ("token",)  # whoever has it can answer for the guest
    list_display = ("booking", "asked_at", "asked_by")


@admin.register(ReviewPage)
class ReviewPageAdmin(ReadOnlyAdmin):
    readonly_fields = ()
    list_display = ("property", "google_url")
