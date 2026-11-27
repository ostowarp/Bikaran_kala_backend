from pathlib import Path

from apps.access.factories import make_user
from apps.catalog.brands import services
from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.models import Brand
from apps.catalog.tests.brands.test_brand_logo_model import MediaTestCase
from apps.catalog.tests.brands.test_brand_logo_output import make_brand
from apps.catalog.tests.brands.test_brand_request_logo_services import SVG, upload
from apps.core.models import AuditLog


class AdminLogoBase(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.actor = make_user()

    def brands_folder_exists(self):
        return Path(self.media_root, "brands").exists()


class CreateBrandLogoTests(AdminLogoBase):
    def make(self, **kwargs):
        return services.create_brand(
            actor=self.actor, name="Nike", slug="nike", **kwargs
        )

    def test_create_with_logo_saves_file_under_brand_folder(self):
        brand = self.make(logo=upload())
        brand.refresh_from_db()
        self.assertTrue(brand.logo.name.startswith("brands/logos/"))
        self.assertTrue(self.stored_path(brand.logo).is_file())

    def test_stored_name_is_random_and_keeps_extension(self):
        brand = self.make(logo=upload("logo.png"))
        brand.refresh_from_db()
        stem = Path(brand.logo.name).stem
        self.assertEqual(len(stem), 32)
        self.assertNotEqual(stem, "logo")
        self.assertTrue(brand.logo.name.endswith(".png"))

    def test_create_without_logo_has_no_logo(self):
        brand = self.make()
        brand.refresh_from_db()
        self.assertFalse(brand.logo)

    def test_svg_is_rejected_and_nothing_is_saved(self):
        with self.assertRaises(CatalogValidationError):
            self.make(logo=upload("a.svg", SVG, "image/svg+xml"))
        self.assertEqual(Brand.objects.count(), 0)
        self.assertFalse(self.brands_folder_exists())

    def test_fake_image_is_rejected_and_nothing_is_saved(self):
        with self.assertRaises(CatalogValidationError):
            self.make(logo=upload("a.png", b"not an image"))
        self.assertEqual(Brand.objects.count(), 0)
        self.assertFalse(self.brands_folder_exists())


class UpdateBrandLogoTests(AdminLogoBase):
    def setUp(self):
        super().setUp()
        self.brand = make_brand()
        self.old_name = self.brand.logo.name

    def update(self, brand=None, **changes):
        return services.update_brand(
            actor=self.actor, brand=brand or self.brand, **changes
        )

    def old_file(self):
        return Path(self.media_root, self.old_name)

    def test_logo_only_update_sets_new_file(self):
        self.update(logo=upload())
        self.brand.refresh_from_db()
        self.assertNotEqual(self.brand.logo.name, self.old_name)
        self.assertTrue(self.brand.logo.name.startswith("brands/logos/"))
        self.assertTrue(self.stored_path(self.brand.logo).is_file())

    def test_old_file_is_deleted_after_commit(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.update(logo=upload())
        self.assertFalse(self.old_file().exists())

    def test_old_file_is_kept_until_commit(self):
        self.update(logo=upload())
        self.assertTrue(self.old_file().is_file())

    def test_first_logo_for_brand_without_logo(self):
        other = make_brand("Adidas", "adidas", with_logo=False)
        with self.captureOnCommitCallbacks(execute=True):
            self.update(brand=other, logo=upload())
        other.refresh_from_db()
        self.assertTrue(other.logo)
        self.assertTrue(self.stored_path(other.logo).is_file())

    def test_invalid_logo_keeps_old_logo(self):
        with self.assertRaises(CatalogValidationError):
            self.update(logo=upload("a.png", b"not an image"))
        self.brand.refresh_from_db()
        self.assertEqual(self.brand.logo.name, self.old_name)
        self.assertTrue(self.old_file().is_file())

    def test_update_without_logo_keeps_logo_and_file(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.update(name="Nike2")
        self.brand.refresh_from_db()
        self.assertEqual(self.brand.name, "Nike2")
        self.assertEqual(self.brand.logo.name, self.old_name)
        self.assertTrue(self.old_file().is_file())

    def test_logo_and_name_change_together(self):
        self.update(name="Nike2", logo=upload())
        self.brand.refresh_from_db()
        self.assertEqual(self.brand.name, "Nike2")
        self.assertNotEqual(self.brand.logo.name, self.old_name)

    def test_logo_only_update_writes_audit_log(self):
        self.update(logo=upload())
        count = AuditLog.objects.filter(action="catalog.brand_updated").count()
        self.assertEqual(count, 1)