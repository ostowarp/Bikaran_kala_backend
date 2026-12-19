"""Serializers of the Tipax admin API."""

from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer

from .settings_services import (
    PASSWORD_MAX_LENGTH,
    URL_MAX_LENGTH,
    USERNAME_MAX_LENGTH,
)


class TipaxSettingsSerializer(serializers.Serializer):
    """The settings as the API returns them. There is no password."""

    token_url = serializers.CharField(read_only=True)
    api_base_url = serializers.CharField(read_only=True)
    username = serializers.CharField(read_only=True)
    has_password = serializers.BooleanField(read_only=True)
    synced_base_url = serializers.CharField(read_only=True)
    synced_at = serializers.DateTimeField(read_only=True, allow_null=True)
    cache_is_current = serializers.BooleanField(read_only=True)


class TipaxSettingsUpdateSerializer(StrictSerializer):
    """Replace the settings. A missing password means keep it."""

    token_url = serializers.CharField(
        max_length=URL_MAX_LENGTH, allow_blank=True
    )
    api_base_url = serializers.CharField(
        max_length=URL_MAX_LENGTH, allow_blank=True
    )
    username = serializers.CharField(
        max_length=USERNAME_MAX_LENGTH, allow_blank=True
    )
    password = serializers.CharField(
        max_length=PASSWORD_MAX_LENGTH,
        allow_blank=True,
        required=False,
        trim_whitespace=False,
        write_only=True,
    )


class TipaxSyncCountsSerializer(serializers.Serializer):
    total = serializers.IntegerField(read_only=True)
    added = serializers.IntegerField(read_only=True)
    updated = serializers.IntegerField(read_only=True)
    deleted = serializers.IntegerField(read_only=True)


class TipaxSyncResultSerializer(serializers.Serializer):
    states = TipaxSyncCountsSerializer(read_only=True)
    cities = TipaxSyncCountsSerializer(read_only=True)


class TipaxSyncRequestSerializer(StrictSerializer):
    """The sync call takes no input. Any key is refused."""