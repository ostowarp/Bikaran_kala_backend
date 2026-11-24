from django.test import TestCase

from apps.access.factories import make_user
from apps.catalog.factories import (
    client_for,
    make_attribute,
    make_category,
    make_option,
    make_staff,
)
from apps.catalog.models import CategoryAttribute
from apps.catalog.products import services as product_services
from apps.catalog.products import variant_services

PRODUCTS = "/api/v1/admin/catalog/products/"
VARIANTS = "/api/v1/admin/catalog/variants/"
VIEW = "platform.catalog.product.view"
UPDATE = "platform.catalog.product.update"


def _create_url(product_id):
    return f"{PRODUCTS}{product_id}/variants/"


def _detail(variant_id):
    return f"{VARIANTS}{variant_id}/"


def _options_url(variant_id):
    return f"{VARIANTS}{variant_id}/options/"


def _default_url(variant_id):
    return f"{VARIANTS}{variant_id}/set-default/"


def _category_with(*attributes):
    """دسته‌ای که این ویژگی‌ها را به‌عنوان تنوع دارد."""
    category = make_category()
    for attribute in attributes:
        CategoryAttribute.objects.create(
            category=category,
            attribute=attribute,
            role=CategoryAttribute.Role.VARIANT,
        )
    return category


def _make_draft(**kw):
    return product_services.create_product(
        actor=make_user(), store=None, name="Alpha", **kw
    )


def _extra(product, name="Red", options=None):
    return variant_services.create_variant(
        actor=make_user(),
        store=None,
        product=product,
        name=name,
        option_values=options,
    )


class VariantCreateApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([UPDATE]))

    def test_requires_update_permission(self):
        product = _make_draft()
        view_only = client_for(make_staff([VIEW]))
        response = view_only.post(
            _create_url(product.id), {"name": "Red"}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_creates_variant_with_name(self):
        product = _make_draft()
        response = self.api.post(
            _create_url(product.id), {"name": "Red"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Red")
        self.assertFalse(response.data["is_default"])
        self.assertTrue(response.data["is_active"])
        self.assertEqual(product.variants.count(), 2)

    def test_creates_variant_with_options(self):
        color = make_attribute(value_type="color")
        red = make_option(color, color_code="#ff0000")
        product = _make_draft(category=_category_with(color))
        response = self.api.post(
            _create_url(product.id),
            {"options": {str(color.id): red.id}},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        values = response.data["option_values"]
        self.assertEqual(len(values), 1)
        self.assertEqual(values[0]["attribute"], color.id)
        self.assertEqual(values[0]["attribute_name"], color.name)
        self.assertEqual(values[0]["option"], red.id)
        self.assertEqual(values[0]["option_label"], red.label)
        self.assertEqual(values[0]["color_code"], "#ff0000")

    def test_empty_body_returns_400(self):
        product = _make_draft()
        response = self.api.post(_create_url(product.id), {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_options_without_category_returns_400(self):
        attribute = make_attribute()
        option = make_option(attribute)
        product = _make_draft()
        response = self.api.post(
            _create_url(product.id),
            {"options": {str(attribute.id): option.id}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_attribute_not_in_category_returns_400(self):
        attribute = make_attribute()
        option = make_option(attribute)
        product = _make_draft(category=make_category())
        response = self.api.post(
            _create_url(product.id),
            {"options": {str(attribute.id): option.id}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_duplicate_combination_returns_400(self):
        color = make_attribute(value_type="color")
        red = make_option(color)
        product = _make_draft(category=_category_with(color))
        payload = {"options": {str(color.id): red.id}}
        first = self.api.post(_create_url(product.id), payload, format="json")
        second = self.api.post(_create_url(product.id), payload, format="json")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 400)

    def test_unknown_field_returns_400(self):
        product = _make_draft()
        response = self.api.post(
            _create_url(product.id), {"name": "Red", "foo": 1}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_missing_product_returns_404(self):
        response = self.api.post(
            _create_url(999999), {"name": "Red"}, format="json"
        )
        self.assertEqual(response.status_code, 404)

    def test_partial_combinations_are_allowed(self):
        color = make_attribute(value_type="color")
        storage = make_attribute()
        red = make_option(color)
        blue = make_option(color)
        gb128 = make_option(storage)
        product = _make_draft(category=_category_with(color, storage))
        url = _create_url(product.id)
        only_red = {str(color.id): red.id}
        red_128 = {str(color.id): red.id, str(storage.id): gb128.id}
        blue_128 = {str(color.id): blue.id, str(storage.id): gb128.id}
        for options in (only_red, red_128, blue_128):
            response = self.api.post(url, {"options": options}, format="json")
            self.assertEqual(response.status_code, 201)
        self.assertEqual(product.variants.count(), 4)


class VariantUpdateApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([UPDATE]))

    def test_requires_update_permission(self):
        variant = _extra(_make_draft())
        view_only = client_for(make_staff([VIEW]))
        response = view_only.patch(
            _detail(variant.id), {"name": "Blue"}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_updates_name(self):
        variant = _extra(_make_draft())
        response = self.api.patch(
            _detail(variant.id), {"name": "Blue"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "Blue")

    def test_deactivates_non_default_variant(self):
        variant = _extra(_make_draft())
        response = self.api.patch(
            _detail(variant.id), {"is_active": False}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_active"])

    def test_deactivating_default_variant_returns_400(self):
        product = _make_draft()
        default = product.variants.get(is_default=True)
        response = self.api.patch(
            _detail(default.id), {"is_active": False}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_unknown_field_returns_400(self):
        variant = _extra(_make_draft())
        response = self.api.patch(
            _detail(variant.id), {"is_default": True}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_missing_variant_returns_404(self):
        response = self.api.patch(
            _detail(999999), {"name": "Blue"}, format="json"
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"]["code"], "catalog_item_not_found"
        )


class VariantOptionsApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([UPDATE]))
        self.color = make_attribute(value_type="color")
        self.red = make_option(self.color)
        self.blue = make_option(self.color)
        self.product = _make_draft(category=_category_with(self.color))

    def test_requires_update_permission(self):
        variant = _extra(self.product, "V", {self.color: self.red})
        view_only = client_for(make_staff([VIEW]))
        response = view_only.put(
            _options_url(variant.id), {"options": {}}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_replaces_options(self):
        variant = _extra(self.product, "V", {self.color: self.red})
        response = self.api.put(
            _options_url(variant.id),
            {"options": {str(self.color.id): self.blue.id}},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        values = response.data["option_values"]
        self.assertEqual(len(values), 1)
        self.assertEqual(values[0]["option"], self.blue.id)

    def test_empty_options_clears_values(self):
        variant = _extra(self.product, "V", {self.color: self.red})
        response = self.api.put(
            _options_url(variant.id), {"options": {}}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["option_values"]), 0)

    def test_missing_options_key_returns_400(self):
        variant = _extra(self.product, "V")
        response = self.api.put(_options_url(variant.id), {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_duplicate_combination_returns_400(self):
        _extra(self.product, "A", {self.color: self.red})
        other = _extra(self.product, "B", {self.color: self.blue})
        response = self.api.put(
            _options_url(other.id),
            {"options": {str(self.color.id): self.red.id}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_option_of_other_attribute_returns_400(self):
        size = make_attribute()
        size_option = make_option(size)
        product = _make_draft(category=_category_with(self.color, size))
        variant = _extra(product, "V")
        response = self.api.put(
            _options_url(variant.id),
            {"options": {str(self.color.id): size_option.id}},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_missing_variant_returns_404(self):
        response = self.api.put(
            _options_url(999999), {"options": {}}, format="json"
        )
        self.assertEqual(response.status_code, 404)


class VariantSetDefaultApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([UPDATE]))

    def test_requires_update_permission(self):
        variant = _extra(_make_draft())
        view_only = client_for(make_staff([VIEW]))
        response = view_only.post(_default_url(variant.id))
        self.assertEqual(response.status_code, 403)

    def test_sets_default_and_returns_product_detail(self):
        product = _make_draft()
        extra = _extra(product)
        response = self.api.post(_default_url(extra.id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], product.id)
        defaults = [v["id"] for v in response.data["variants"] if v["is_default"]]
        self.assertEqual(defaults, [extra.id])

    def test_inactive_variant_returns_400(self):
        product = _make_draft()
        extra = _extra(product)
        variant_services.update_variant(
            actor=make_user(), store=None, variant=extra, is_active=False
        )
        response = self.api.post(_default_url(extra.id))
        self.assertEqual(response.status_code, 400)

    def test_already_default_returns_200(self):
        product = _make_draft()
        default = product.variants.get(is_default=True)
        response = self.api.post(_default_url(default.id))
        self.assertEqual(response.status_code, 200)

    def test_missing_variant_returns_404(self):
        response = self.api.post(_default_url(999999))
        self.assertEqual(response.status_code, 404)