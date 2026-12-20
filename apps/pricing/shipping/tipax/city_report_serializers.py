"""Serializers of the Tipax city report."""

from rest_framework import serializers

from .city_selectors import SOURCES, STATUSES


class TipaxCityReportQuerySerializer(serializers.Serializer):
    """Optional filters. Other query keys (page) are not checked here."""

    source = serializers.ChoiceField(choices=SOURCES, required=False)
    status = serializers.ChoiceField(choices=STATUSES, required=False)


class TipaxCityReportRowSerializer(serializers.Serializer):
    source = serializers.CharField(read_only=True)
    id = serializers.IntegerField(read_only=True)
    store_id = serializers.IntegerField(read_only=True, allow_null=True)
    province = serializers.CharField(read_only=True)
    city = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    tipax_city_id = serializers.IntegerField(
        read_only=True, allow_null=True
    )
    tipax_city_title = serializers.CharField(
        read_only=True, allow_null=True
    )