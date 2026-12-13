"""1. Geography and common lookups: small global lists owned by State HQ (L1)."""

from django.db import models

from apps.core.models import MasterModel


class Country(MasterModel):
    isd_code = models.CharField("ISD code", max_length=6, blank=True)
    is_foreign = models.BooleanField(default=False, help_text="Guests from here need Form C.")

    class Meta(MasterModel.Meta):
        verbose_name_plural = "countries"


class State(MasterModel):
    """``code`` holds the LGD state code."""

    country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name="states")
    gst_state_code = models.CharField("GST state code", max_length=2)


class District(MasterModel):
    """``code`` holds the LGD district code."""

    state = models.ForeignKey(State, on_delete=models.PROTECT, related_name="districts")


class PinCode(MasterModel):
    """``code`` holds the 6-digit PIN; ``name`` the post office."""

    district = models.ForeignKey(District, on_delete=models.PROTECT, related_name="pin_codes")

    class Meta(MasterModel.Meta):
        verbose_name = "PIN code"


class IdProofType(MasterModel):
    mask_rule = models.CharField(max_length=60, blank=True, help_text="e.g. show last 4 digits only")
    is_for_foreigners = models.BooleanField(default=False)

    class Meta(MasterModel.Meta):
        verbose_name = "ID proof type"


class Nationality(MasterModel):
    class Meta(MasterModel.Meta):
        verbose_name_plural = "nationalities"


class PurposeOfVisit(MasterModel):
    class Meta(MasterModel.Meta):
        verbose_name = "purpose of visit"
        verbose_name_plural = "purposes of visit"


class Salutation(MasterModel):
    gender = models.CharField(max_length=10, blank=True, choices=[("M", "Male"), ("F", "Female"), ("O", "Other")])


class Language(MasterModel):
    pass
