"""Shared helpers of the platform identity and print settings API tests."""
from django.test import TestCase
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.access.members.services import set_platform_role
from apps.access.models import Permission, Role
from apps.access.registry.types import PLATFORM

VIEW = "platform.settings.setting.view"
UPDATE = "platform.settings.setting.update"
OTHER = "platform.catalog.brand_request.review"


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


def make_staff(codes):
    """A platform employee whose role has exactly these permissions."""
    user = make_user()
    role = Role.objects.create(
        scope=PLATFORM, name=f"staff-{user.pk}", is_system=False
    )
    perms = list(Permission.objects.filter(code__in=codes))
    assert len(perms) == len(codes)
    role.permissions.set(perms)
    set_platform_role(user=user, role=role)
    return user


class PlatformApiBase(TestCase):
    """Users of every kind and short helpers. Set `url` in a subclass."""

    url = ""

    @classmethod
    def setUpTestData(cls):
        cls.viewer = make_staff([VIEW])
        cls.editor = make_staff([VIEW, UPDATE])
        cls.other_staff = make_staff([OTHER])
        cls.plain = make_user()
        _owner, store = make_store()
        cls.member, _membership = add_member(
            store, ["store.settings.update"]
        )

    def no_access_users(self):
        """Signed in, but without any platform settings permission."""
        return [self.plain, self.member, self.other_staff]

    def get(self, user=None):
        return client_for(user).get(self.url)

    def put(self, user, body):
        return client_for(user).put(self.url, body, format="json")