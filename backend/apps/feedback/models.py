"""
Guest feedback: what guests said about a stay, the replies, and the survey links sent after check-out.

A review comes from our own survey (the guest opens the link and answers) or is typed in by staff from
Google, a booking site or the comment book. Ratings are always 1 to 5 stars. What the guest wrote is
never edited here; staff only add a reply.
"""

from __future__ import annotations

import secrets

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import AuditModel, Level

STARS = [MinValueValidator(1), MaxValueValidator(5)]


def new_token() -> str:
    return secrets.token_urlsafe(16)


class FeedbackRequest(models.Model):
    """The survey link of one stay. Made when staff first ask the guest; the token is the only key to the page."""

    booking = models.OneToOneField("bookings.Booking", on_delete=models.CASCADE, related_name="feedback_request")
    token = models.CharField(max_length=40, unique=True, default=new_token, editable=False)
    asked_at = models.DateTimeField(auto_now_add=True)
    asked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    SCOPE_PATH = "booking__property__org_unit__path"
    MODULE = "FEEDBACK"

    class Meta:
        ordering = ["-asked_at"]

    def __str__(self):
        return f"Survey for {self.booking}"


class Review(AuditModel):
    class Source(models.TextChoices):
        SURVEY = "SURVEY", "Our survey"
        GOOGLE = "GOOGLE", "Google"
        MMT = "MMT", "MakeMyTrip"
        GOIBIBO = "GOIBIBO", "Goibibo"
        BOOKINGCOM = "BOOKINGCOM", "Booking.com"
        AGODA = "AGODA", "Agoda"
        EXPEDIA = "EXPEDIA", "Expedia"
        BOOK = "BOOK", "Comment book"

    AREAS = {"room": "Room", "cleanliness": "Cleanliness", "staff": "Staff", "food": "Food"}
    LOW = 2  # this many stars or fewer needs a reply
    HAPPY = 4  # this many or more is a happy guest

    property = models.ForeignKey("org.Property", on_delete=models.PROTECT, related_name="reviews")
    booking = models.OneToOneField("bookings.Booking", null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="review", help_text="The stay, for answers to our own survey.")
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.SURVEY, db_index=True)
    guest_name = models.CharField(max_length=150)
    date = models.DateField(db_index=True, help_text="The day the guest wrote it.")
    rating = models.PositiveSmallIntegerField(validators=STARS)
    room = models.PositiveSmallIntegerField(null=True, blank=True, validators=STARS)
    cleanliness = models.PositiveSmallIntegerField(null=True, blank=True, validators=STARS)
    staff = models.PositiveSmallIntegerField(null=True, blank=True, validators=STARS)
    food = models.PositiveSmallIntegerField(null=True, blank=True, validators=STARS)
    comment = models.TextField(blank=True)

    reply = models.TextField(blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)
    replied_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    delivered_at = models.DateTimeField(null=True, blank=True, help_text="When staff sent the reply to the guest or "
                                                                         "posted it on the site.")
    is_removed = models.BooleanField(default=False, help_text="Typed in by mistake. Kept on record, not counted.")
    removed_note = models.CharField(max_length=200, blank=True)

    EDIT_LEVEL = Level.PROPERTY  # the manager and above reply; the desk only reads and asks guests
    SCOPE_PATH = "property__org_unit__path"
    MODULE = "FEEDBACK"

    class Meta:
        ordering = ["-date", "-id"]
        indexes = [models.Index(fields=["property", "date"])]

    def __str__(self):
        return f"{self.rating} stars, {self.guest_name}, {self.property.short_name}"


class ReviewPage(AuditModel):
    """Where guests of one guest house can write a Google review."""

    property = models.OneToOneField("org.Property", on_delete=models.CASCADE, related_name="review_page")
    google_url = models.URLField("Google review link", max_length=300)

    EDIT_LEVEL = Level.PROPERTY
    SCOPE_PATH = "property__org_unit__path"
    MODULE = "FEEDBACK"

    class Meta:
        ordering = ["property__name"]

    def __str__(self):
        return f"Google reviews of {self.property.short_name}"
