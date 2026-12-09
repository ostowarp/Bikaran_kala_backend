"""Customers and suppliers of a store, kept in one table."""

from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import Q

from . import rules


class Party(models.Model):
    """A person or a company that deals with one store.

    One row can be a customer, a supplier, or both. Cleaning and the
    business rules live in rules.py and services. The constraints below
    are the last line of defence in the database.
    """

    class Kind(models.TextChoices):
        PERSON = rules.KIND_PERSON, "شخص"
        COMPANY = rules.KIND_COMPANY, "شرکت"

    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.PROTECT,
        related_name="parties",
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)
    is_customer = models.BooleanField(default=True)
    is_supplier = models.BooleanField(default=False)

    name = models.CharField(max_length=rules.MAX_NAME_LENGTH)
    phone = models.CharField(max_length=rules.PHONE_LENGTH, blank=True)
    note = models.TextField(blank=True)
    address = models.TextField(blank=True)
    province = models.CharField(max_length=rules.MAX_PLACE_LENGTH, blank=True)
    city = models.CharField(max_length=rules.MAX_PLACE_LENGTH, blank=True)
    postal_code = models.CharField(max_length=10, blank=True)
    email = models.EmailField(max_length=rules.MAX_EMAIL_LENGTH, blank=True)
    website = models.URLField(max_length=rules.MAX_WEBSITE_LENGTH, blank=True)
    tags = ArrayField(
        models.CharField(max_length=rules.MAX_TAG_LENGTH),
        default=list,
        blank=True,
    )

    # Person only.
    national_id = models.CharField(
        max_length=rules.NATIONAL_ID_LENGTH, blank=True
    )
    birth_date = models.DateField(null=True, blank=True)

    # Company only.
    registration_number = models.CharField(
        max_length=rules.MAX_REGISTRATION_LENGTH, blank=True
    )
    legal_national_id = models.CharField(
        max_length=rules.LEGAL_NATIONAL_ID_LENGTH, blank=True
    )

    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]
        indexes = [
            models.Index(
                fields=["store", "name"], name="party_store_name_idx"
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["store", "national_id"],
                condition=~Q(national_id=""),
                name="party_store_national_id_uniq",
            ),
            models.UniqueConstraint(
                fields=["store", "legal_national_id"],
                condition=~Q(legal_national_id=""),
                name="party_store_legal_national_id_uniq",
            ),
            models.CheckConstraint(
                condition=Q(is_customer=True) | Q(is_supplier=True),
                name="party_at_least_one_role",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        kind=rules.KIND_PERSON,
                        registration_number="",
                        legal_national_id="",
                    )
                    | Q(
                        kind=rules.KIND_COMPANY,
                        national_id="",
                        birth_date__isnull=True,
                    )
                ),
                name="party_kind_fields_match",
            ),
        ]

    def __str__(self):
        return self.name