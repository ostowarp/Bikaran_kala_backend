from django.test import TestCase

from apps.access.factories import make_user
from apps.core.models import AuditLog

from apps.catalog.attributes import services
from apps.catalog.exceptions import (
    CatalogValidationError,
    CodeAlreadyExistsError,
    DuplicateOptionError,
    ImmutableFieldError,
)
from apps.catalog.models import Attribute


def _logs(action, target):
    return AuditLog.objects.filter(action=action, target_id=str(target.pk))


class UnitServiceTests(TestCase):
    def setUp(self):
        self.actor = make_user()

    def _unit(self, code="box"):
        return services.create_unit(actor=self.actor, code=code, name="جعبه")

    def test_create_unit_ok_and_logged(self):
        unit = self._unit()
        self.assertEqual(unit.code, "box")
        self.assertTrue(unit.is_active)
        self.assertEqual(_logs("catalog.unit_created", unit).count(), 1)

    def test_create_unit_invalid_code(self):
        with self.assertRaises(CatalogValidationError):
            services.create_unit(actor=self.actor, code="Bad Code", name="x")

    def test_create_unit_duplicate_code(self):
        self._unit("box")
        with self.assertRaises(CodeAlreadyExistsError):
            self._unit("box")

    def test_create_unit_empty_name(self):
        with self.assertRaises(CatalogValidationError):
            services.create_unit(actor=self.actor, code="box", name="   ")

    def test_update_unit_changes_and_logs(self):
        unit = self._unit()
        services.update_unit(actor=self.actor, unit=unit, name="کارتن")
        unit.refresh_from_db()
        self.assertEqual(unit.name, "کارتن")
        log = _logs("catalog.unit_updated", unit).get()
        self.assertEqual(log.metadata["changed"]["name"], ["جعبه", "کارتن"])

    def test_update_unit_code_is_immutable(self):
        unit = self._unit()
        with self.assertRaises(ImmutableFieldError):
            services.update_unit(actor=self.actor, unit=unit, code="other")

    def test_update_unit_without_real_change_has_no_log(self):
        unit = self._unit()
        services.update_unit(actor=self.actor, unit=unit, name=unit.name)
        self.assertEqual(_logs("catalog.unit_updated", unit).count(), 0)

    def test_update_unit_unknown_field_rejected(self):
        unit = self._unit()
        with self.assertRaises(CatalogValidationError):
            services.update_unit(actor=self.actor, unit=unit, color="red")


class AttributeServiceTests(TestCase):
    def setUp(self):
        self.actor = make_user()

    def _attr(self, code="memory", value_type="select", **extra):
        return services.create_attribute(
            actor=self.actor, code=code, name="ویژگی", value_type=value_type, **extra
        )

    def _unit(self, code="box"):
        return services.create_unit(actor=self.actor, code=code, name="جعبه")

    def test_create_attribute_ok_and_logged(self):
        attribute = self._attr()
        self.assertEqual(attribute.value_type, "select")
        self.assertEqual(_logs("catalog.attribute_created", attribute).count(), 1)

    def test_create_attribute_invalid_value_type(self):
        with self.assertRaises(CatalogValidationError):
            self._attr(value_type="weird")

    def test_unit_on_boolean_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self._attr(code="is_new", value_type="boolean", unit=self._unit())

    def test_unit_on_number_allowed(self):
        unit = self._unit()
        attribute = self._attr(code="weight", value_type="number", unit=unit)
        self.assertEqual(attribute.unit, unit)

    def test_inactive_unit_rejected(self):
        unit = self._unit()
        services.update_unit(actor=self.actor, unit=unit, is_active=False)
        with self.assertRaises(CatalogValidationError):
            self._attr(code="weight", value_type="number", unit=unit)

    def test_create_attribute_duplicate_code(self):
        self._attr("memory")
        with self.assertRaises(CodeAlreadyExistsError):
            self._attr("memory")

    def test_update_attribute_name_logs(self):
        attribute = self._attr()
        services.update_attribute(actor=self.actor, attribute=attribute, name="حافظه")
        attribute.refresh_from_db()
        self.assertEqual(attribute.name, "حافظه")
        self.assertEqual(_logs("catalog.attribute_updated", attribute).count(), 1)

    def test_update_attribute_value_type_is_immutable(self):
        attribute = self._attr()
        with self.assertRaises(ImmutableFieldError):
            services.update_attribute(
                actor=self.actor, attribute=attribute, value_type="text"
            )

    def test_update_attribute_unit_on_boolean_rejected(self):
        attribute = self._attr(code="is_new", value_type="boolean")
        with self.assertRaises(CatalogValidationError):
            services.update_attribute(
                actor=self.actor, attribute=attribute, unit=self._unit()
            )


class OptionServiceTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        self.select = services.create_attribute(
            actor=self.actor, code="memory", name="حافظه", value_type="select"
        )
        self.color = services.create_attribute(
            actor=self.actor, code="color", name="رنگ", value_type="color"
        )

    def _option(self, attribute=None, label="۱۲۸ گیگ", **extra):
        return services.create_option(
            actor=self.actor, attribute=attribute or self.select, label=label, **extra
        )

    def test_create_option_ok_and_auto_value(self):
        option = self._option()
        self.assertTrue(option.value.startswith("opt_"))
        self.assertEqual(_logs("catalog.option_created", option).count(), 1)

    def test_color_option_requires_color_code(self):
        with self.assertRaises(CatalogValidationError):
            self._option(self.color, label="قرمز")

    def test_color_code_is_uppercased(self):
        option = self._option(self.color, label="قرمز", color_code="#ff0000")
        self.assertEqual(option.color_code, "#FF0000")

    def test_color_code_on_non_color_attribute_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self._option(label="۲۵۶ گیگ", color_code="#FF0000")

    def test_boolean_attribute_has_no_options(self):
        boolean = services.create_attribute(
            actor=self.actor, code="is_new", name="نو", value_type="boolean"
        )
        with self.assertRaises(CatalogValidationError):
            self._option(boolean, label="بله")

    def test_duplicate_label_rejected(self):
        self._option(label="۱۲۸ گیگ")
        with self.assertRaises(DuplicateOptionError):
            self._option(label="۱۲۸ گیگ")

    def test_duplicate_value_rejected(self):
        self._option(label="الف", value="same")
        with self.assertRaises(DuplicateOptionError):
            self._option(label="ب", value="same")

    def test_invalid_value_format_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self._option(value="Bad Value!")

    def test_inactive_attribute_rejected(self):
        services.update_attribute(
            actor=self.actor, attribute=self.select, is_active=False
        )
        with self.assertRaises(CatalogValidationError):
            self._option()

    def test_same_label_in_different_attributes_allowed(self):
        other = services.create_attribute(
            actor=self.actor, code="storage", name="فضا", value_type="select"
        )
        self._option(self.select, label="۱۲۸")
        option = self._option(other, label="۱۲۸")
        self.assertEqual(option.attribute, other)

    def test_update_option_duplicate_label_rejected(self):
        self._option(label="الف")
        second = self._option(label="ب")
        with self.assertRaises(DuplicateOptionError):
            services.update_option(actor=self.actor, option=second, label="الف")

    def test_update_option_value_is_immutable(self):
        option = self._option()
        with self.assertRaises(ImmutableFieldError):
            services.update_option(actor=self.actor, option=option, value="other")

    def test_deactivate_option_logs(self):
        option = self._option()
        services.update_option(actor=self.actor, option=option, is_active=False)
        option.refresh_from_db()
        self.assertFalse(option.is_active)
        self.assertEqual(_logs("catalog.option_updated", option).count(), 1)