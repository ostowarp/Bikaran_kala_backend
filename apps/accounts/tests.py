from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase

from .identifiers import normalize_email, normalize_phone_number
from .models import User


class IdentifiersTests(SimpleTestCase):
    def test_various_phone_formats_become_standard(self) -> None:
        samples = [
            "09121234567",
            "۰۹۱۲۱۲۳۴۵۶۷",
            "+989121234567",
            "00989121234567",
            "989121234567",
            "9121234567",
            " 0912 123 4567 ",
        ]
        for raw in samples:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_phone_number(raw), "09121234567")

    def test_email_is_trimmed_and_lowercased(self) -> None:
        self.assertEqual(normalize_email("  Ali@Example.COM "), "ali@example.com")


class UserModelTests(TestCase):
    def test_create_user_with_phone_hashes_password(self) -> None:
        user = User.objects.create_user("+989121234567", password="S3cret-pass!")

        self.assertEqual(user.phone_number, "09121234567")
        self.assertIsNone(user.email)
        self.assertNotEqual(user.password, "S3cret-pass!")
        self.assertTrue(user.check_password("S3cret-pass!"))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_create_user_with_email_only(self) -> None:
        user = User.objects.create_user(email="Ali@Example.COM", password="x")

        self.assertIsNone(user.phone_number)
        self.assertEqual(user.email, "ali@example.com")

    def test_create_user_without_identifiers_raises(self) -> None:
        with self.assertRaises(ValueError):
            User.objects.create_user(password="x")

    def test_duplicate_phone_is_rejected(self) -> None:
        User.objects.create_user("09121234567", password="x")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user("09121234567", password="y")

    def test_users_without_email_do_not_conflict(self) -> None:
        User.objects.create_user("09121234567", email="", password="x")
        User.objects.create_user("09121234568", password="x")

        self.assertEqual(User.objects.filter(email__isnull=True).count(), 2)

    def test_users_without_phone_do_not_conflict(self) -> None:
        User.objects.create_user(email="a@example.com", password="x")
        User.objects.create_user(email="b@example.com", password="x")

        self.assertEqual(User.objects.filter(phone_number__isnull=True).count(), 2)

    def test_invalid_phone_fails_validation(self) -> None:
        user = User(phone_number="12345")
        with self.assertRaises(ValidationError):
            user.full_clean(exclude=["password"])

    def test_full_clean_requires_phone_or_email(self) -> None:
        user = User()
        with self.assertRaises(ValidationError):
            user.full_clean(exclude=["password"])

    def test_database_constraint_blocks_user_without_identifiers(self) -> None:
        # این تست از کد برنامه عبور می‌کند و مستقیم قید PostgreSQL را امتحان می‌کند
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create(password="x")

    def test_create_superuser_sets_flags(self) -> None:
        admin_user = User.objects.create_superuser("09121234567", password="x")

        self.assertTrue(admin_user.is_staff)
        self.assertTrue(admin_user.is_superuser)

    def test_create_superuser_without_phone_raises(self) -> None:
        with self.assertRaises(ValueError):
            User.objects.create_superuser(email="a@example.com", password="x")


class IdentifierBackendTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.user = User.objects.create_user(
            "09121234567", email="ali@example.com", password="S3cret-pass!"
        )

    def test_login_with_phone_in_any_format(self) -> None:
        for identifier in ["09121234567", "۰۹۱۲۱۲۳۴۵۶۷", "+989121234567"]:
            with self.subTest(identifier=identifier):
                user = authenticate(username=identifier, password="S3cret-pass!")
                self.assertEqual(user, self.user)

    def test_login_with_email_is_case_insensitive(self) -> None:
        user = authenticate(username="Ali@Example.com", password="S3cret-pass!")
        self.assertEqual(user, self.user)

    def test_wrong_password_fails(self) -> None:
        self.assertIsNone(authenticate(username="09121234567", password="wrong"))

    def test_unknown_identifier_fails(self) -> None:
        self.assertIsNone(authenticate(username="09129999999", password="x"))

    def test_inactive_user_cannot_login(self) -> None:
        self.user.is_active = False
        self.user.save()
        self.assertIsNone(
            authenticate(username="09121234567", password="S3cret-pass!")
        )