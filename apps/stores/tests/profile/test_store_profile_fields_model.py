from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from apps.access.factories import make_store
from apps.stores.models import BusinessCategory, Store


class StoreProfileFieldsModelTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.category = BusinessCategory.objects.create(
            name="نوع آزمایشی فروشگاه",
            slug="store-profile-test",
        )

    def test_new_fields_are_empty_by_default(self):
        self.store.refresh_from_db()

        self.assertFalse(self.store.logo)
        self.assertEqual(self.store.description, "")
        self.assertIsNone(self.store.business_category_id)

    def test_description_is_saved(self):
        self.store.description = "فروش پوشاک"
        self.store.save(update_fields=["description"])
        self.store.refresh_from_db()

        self.assertEqual(self.store.description, "فروش پوشاک")

    def test_description_max_length_is_1000(self):
        field = Store._meta.get_field("description")

        self.assertEqual(field.max_length, 1000)

    def test_business_category_can_be_assigned(self):
        self.store.business_category = self.category
        self.store.save(update_fields=["business_category"])
        self.store.refresh_from_db()

        self.assertEqual(self.store.business_category_id, self.category.id)

    def test_business_category_can_be_cleared(self):
        self.store.business_category = self.category
        self.store.save(update_fields=["business_category"])

        self.store.business_category = None
        self.store.save(update_fields=["business_category"])
        self.store.refresh_from_db()

        self.assertIsNone(self.store.business_category_id)

    def test_business_category_in_use_is_protected(self):
        self.store.business_category = self.category
        self.store.save(update_fields=["business_category"])

        with self.assertRaises(ProtectedError):
            with transaction.atomic():
                self.category.delete()

        self.assertTrue(
            BusinessCategory.objects.filter(pk=self.category.pk).exists()
        )

    def test_logo_upload_directory(self):
        field = Store._meta.get_field("logo")

        self.assertEqual(field.upload_to, "stores/logos/")

    def test_logo_file_name_is_saved(self):
        self.store.logo = "stores/logos/example.png"
        self.store.save(update_fields=["logo"])
        self.store.refresh_from_db()

        self.assertEqual(self.store.logo.name, "stores/logos/example.png")
