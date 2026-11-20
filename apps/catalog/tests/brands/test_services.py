from django.test import TestCase

from apps.catalog.brands import services
from apps.catalog.exceptions import CatalogValidationError, CodeAlreadyExistsError
from apps.catalog.models import Brand, BrandRequest
from apps.core.models import AuditLog
from apps.access.factories import make_store, make_user


class BrandServiceTests(TestCase):
    def setUp(self):
        self.actor = make_user()

    def test_create_brand_writes_audit(self):
        brand = services.create_brand(actor=self.actor, name="پارس", slug="pars")
        self.assertEqual(brand.name, "پارس")
        self.assertTrue(brand.is_active)
        self.assertTrue(
            AuditLog.objects.filter(action="catalog.brand_created").exists()
        )

    def test_duplicate_name_is_rejected(self):
        services.create_brand(actor=self.actor, name="پارس", slug="pars")
        with self.assertRaises(CatalogValidationError):
            services.create_brand(actor=self.actor, name="پارس", slug="pars-2")

    def test_duplicate_slug_is_rejected(self):
        services.create_brand(actor=self.actor, name="پارس", slug="pars")
        with self.assertRaises(CodeAlreadyExistsError):
            services.create_brand(actor=self.actor, name="پارسیان", slug="pars")

    def test_update_brand_changes_name_and_logs(self):
        brand = services.create_brand(actor=self.actor, name="پارس", slug="pars")
        services.update_brand(actor=self.actor, brand=brand, name="پارس نو")
        brand.refresh_from_db()
        self.assertEqual(brand.name, "پارس نو")
        self.assertTrue(
            AuditLog.objects.filter(action="catalog.brand_updated").exists()
        )

    def test_update_brand_to_taken_name_is_rejected(self):
        services.create_brand(actor=self.actor, name="الف", slug="alef")
        brand = services.create_brand(actor=self.actor, name="ب", slug="be")
        with self.assertRaises(CatalogValidationError):
            services.update_brand(actor=self.actor, brand=brand, name="الف")


class BrandRequestServiceTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        self.owner, self.store = make_store()

    def _request(self, name="برند جدید"):
        return services.create_brand_request(
            actor=self.owner, store=self.store, proposed_name=name
        )

    def test_create_request_is_pending(self):
        req = self._request()
        self.assertEqual(req.status, BrandRequest.Status.PENDING)
        self.assertEqual(req.store_id, self.store.pk)
        self.assertEqual(req.requested_by_id, self.owner.pk)
        self.assertTrue(
            AuditLog.objects.filter(action="catalog.brand_request_created").exists()
        )

    def test_duplicate_pending_request_is_rejected(self):
        self._request("برند تکراری")
        with self.assertRaises(CatalogValidationError):
            self._request("برند تکراری")

    def test_request_for_existing_brand_is_rejected(self):
        services.create_brand(actor=self.actor, name="موجود", slug="mojood")
        with self.assertRaises(CatalogValidationError):
            self._request("موجود")

    def test_approve_creates_brand_and_links_it(self):
        req = self._request("برند تأیید")
        req = services.approve_brand_request(
            actor=self.actor, brand_request=req, slug="taeed"
        )
        self.assertEqual(req.status, BrandRequest.Status.APPROVED)
        self.assertEqual(req.reviewed_by_id, self.actor.pk)
        self.assertIsNotNone(req.reviewed_at)
        self.assertEqual(req.brand.name, "برند تأیید")
        self.assertEqual(req.brand.slug, "taeed")
        self.assertTrue(Brand.objects.filter(slug="taeed").exists())
        self.assertTrue(
            AuditLog.objects.filter(action="catalog.brand_request_approved").exists()
        )

    def test_approve_twice_is_rejected(self):
        req = self._request("دوبار")
        services.approve_brand_request(actor=self.actor, brand_request=req, slug="dobar")
        req.refresh_from_db()
        with self.assertRaises(CatalogValidationError):
            services.approve_brand_request(
                actor=self.actor, brand_request=req, slug="dobar-2"
            )

    def test_approve_with_taken_slug_is_rejected(self):
        services.create_brand(actor=self.actor, name="الف", slug="taken")
        req = self._request("ب")
        with self.assertRaises(CodeAlreadyExistsError):
            services.approve_brand_request(
                actor=self.actor, brand_request=req, slug="taken"
            )
        req.refresh_from_db()
        self.assertEqual(req.status, BrandRequest.Status.PENDING)

    def test_reject_sets_reason_and_creates_no_brand(self):
        req = self._request("رد شده")
        req = services.reject_brand_request(
            actor=self.actor, brand_request=req, reason="برند تکراری است"
        )
        self.assertEqual(req.status, BrandRequest.Status.REJECTED)
        self.assertEqual(req.rejection_reason, "برند تکراری است")
        self.assertIsNone(req.brand_id)
        self.assertFalse(Brand.objects.filter(name="رد شده").exists())
        self.assertTrue(
            AuditLog.objects.filter(action="catalog.brand_request_rejected").exists()
        )

    def test_reject_after_approve_is_rejected(self):
        req = self._request("ابتدا تأیید")
        services.approve_brand_request(actor=self.actor, brand_request=req, slug="ebtda")
        req.refresh_from_db()
        with self.assertRaises(CatalogValidationError):
            services.reject_brand_request(
                actor=self.actor, brand_request=req, reason="دیر"
            )
