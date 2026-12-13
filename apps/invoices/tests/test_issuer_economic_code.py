"""The invoice keeps a frozen copy of the issuer economic code."""
from apps.access.factories import make_store
from apps.invoices.models import Invoice, PlatformProfile
from apps.invoices.services import PLATFORM_PROFILE_ID
from apps.invoices.tests.test_services_header import HeaderBase
from apps.invoices.tests.test_services_online import OnlineBase
from apps.sellers.models import SellerLegalInfo

NATIONAL_ID = "0084575948"


def set_seller_code(seller, code):
    SellerLegalInfo.objects.update_or_create(
        seller=seller,
        defaults={"national_id": NATIONAL_ID, "economic_code": code},
    )


def set_platform_code(code):
    PlatformProfile.objects.filter(pk=PLATFORM_PROFILE_ID).update(
        economic_code=code
    )


def saved_code(invoice):
    return Invoice.objects.get(pk=invoice.pk).issuer_economic_code


class StoreEconomicCodeTests(HeaderBase):
    def test_code_of_the_seller_is_frozen_on_the_invoice(self):
        set_seller_code(self.store.seller, "411111111111")
        invoice = self.issue_one()
        self.assertEqual(saved_code(invoice), "411111111111")

    def test_no_legal_info_gives_an_empty_code(self):
        self.assertFalse(
            SellerLegalInfo.objects.filter(seller=self.store.seller).exists()
        )
        invoice = self.issue_one()
        self.assertEqual(saved_code(invoice), "")

    def test_an_empty_code_stays_empty(self):
        set_seller_code(self.store.seller, "")
        invoice = self.issue_one()
        self.assertEqual(saved_code(invoice), "")

    def test_spaces_around_the_code_are_removed(self):
        set_seller_code(self.store.seller, "  4111  ")
        invoice = self.issue_one()
        self.assertEqual(saved_code(invoice), "4111")

    def test_code_of_another_seller_is_not_used(self):
        _, other_store = make_store()
        set_seller_code(other_store.seller, "OTHER-1")
        invoice = self.issue_one()
        self.assertEqual(saved_code(invoice), "")

    def test_old_invoice_keeps_its_code(self):
        set_seller_code(self.store.seller, "OLD-1")
        old = self.issue_one()
        set_seller_code(self.store.seller, "NEW-1")
        self.assertEqual(saved_code(old), "OLD-1")
        new = self.issue_one()
        self.assertEqual(saved_code(new), "NEW-1")


class OnlineEconomicCodeTests(OnlineBase):
    def test_code_of_the_platform_is_frozen_on_the_invoice(self):
        set_platform_code("PLAT-1")
        invoice = self.issue_online()
        self.assertEqual(saved_code(invoice), "PLAT-1")

    def test_code_of_the_seller_is_not_used_online(self):
        set_seller_code(self.store.seller, "SELLER-1")
        set_platform_code("PLAT-1")
        invoice = self.issue_online()
        self.assertEqual(saved_code(invoice), "PLAT-1")

    def test_platform_without_a_code_gives_an_empty_code(self):
        set_seller_code(self.store.seller, "SELLER-1")
        invoice = self.issue_online()
        self.assertEqual(saved_code(invoice), "")

    def test_old_invoice_keeps_the_platform_code(self):
        set_platform_code("PLAT-1")
        old = self.issue_online()
        set_platform_code("PLAT-2")
        self.assertEqual(saved_code(old), "PLAT-1")
        new = self.issue_online()
        self.assertEqual(saved_code(new), "PLAT-2")