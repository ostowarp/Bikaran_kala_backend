from apps.access.factories import make_store
from apps.parties.models import Party
from apps.parties.tests.base import make_party
from apps.parties.tests.test_customer_api import CustomerApiBase

# Persian text is written with \u escapes only.
VIP_TAG = (
    "\u0645\u0634\u062a\u0631\u06cc "
    "\u0648\u06cc\u0698\u0647"
)
VIP_TAG_ARABIC_YEH = (
    "\u0645\u0634\u062a\u0631\u064a "
    "\u0648\u064a\u0698\u0647"
)
VIP_TAG_DOUBLE_SPACE = (
    "\u0645\u0634\u062a\u0631\u06cc  "
    "\u0648\u06cc\u0698\u0647"
)


def ids(response):
    return {row["id"] for row in response.data["results"]}


def make_many(store, count):
    Party.objects.bulk_create(
        [
            Party(store=store, name=f"Name {i:03d}", kind="person")
            for i in range(count)
        ]
    )


class CustomerTagFilterTests(CustomerApiBase):
    def test_tag_returns_only_records_with_that_tag(self):
        wanted = make_party(
            self.store,
            "Wanted",
            tags=["wholesale", "vip"],
        )
        make_party(self.store, "Other tag", tags=["retail"])
        make_party(self.store, "No tags")
        make_party(
            self.store,
            "Supplier",
            is_customer=False,
            is_supplier=True,
            tags=["wholesale"],
        )
        _, other_store = make_store()
        make_party(other_store, "Foreign", tags=["wholesale"])
        for tag in ("wholesale", "vip"):
            with self.subTest(tag=tag):
                response = self.client.get(self.url, {"tag": tag})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(ids(response), {wanted.pk})

    def test_tag_is_normalized_before_matching(self):
        wanted = make_party(self.store, "Wanted", tags=[VIP_TAG])
        make_party(self.store, "Other", tags=["retail"])
        queries = (
            VIP_TAG,
            VIP_TAG_ARABIC_YEH,
            VIP_TAG_DOUBLE_SPACE,
            f"  {VIP_TAG}  ",
        )
        for query in queries:
            with self.subTest(query=query):
                response = self.client.get(self.url, {"tag": query})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(ids(response), {wanted.pk})

    def test_unknown_tag_gives_an_empty_list(self):
        make_party(self.store, "Alice", tags=["wholesale"])
        response = self.client.get(self.url, {"tag": "missing"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])


class CustomerSearchTests(CustomerApiBase):
    def test_persian_and_arabic_digits_match_the_phone(self):
        target = make_party(self.store, "Target", phone="02112345678")
        make_party(self.store, "Other", phone="09121234567")
        queries = (
            "\u06f0\u06f2\u06f1\u06f1\u06f2\u06f3\u06f4",
            "\u0660\u0662\u0661\u0661\u0662\u0663\u0664",
        )
        for query in queries:
            with self.subTest(query=query):
                response = self.client.get(self.url, {"search": query})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(ids(response), {target.pk})

    def test_search_finds_national_id_and_legal_national_id(self):
        person = make_party(
            self.store,
            "Person",
            national_id="0013542419",
        )
        company = make_party(
            self.store,
            "Company",
            kind="company",
            legal_national_id="10101234567",
        )
        cases = (("0013542", person), ("10101234", company))
        for query, expected in cases:
            with self.subTest(query=query):
                response = self.client.get(self.url, {"search": query})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(ids(response), {expected.pk})


class CustomerCombinedFilterTests(CustomerApiBase):
    def test_kind_and_is_active_are_both_applied(self):
        acme = make_party(self.store, "Acme", kind="company")
        pat = make_party(self.store, "Pat", is_active=False)
        ann = make_party(self.store, "Ann")
        cases = (
            ("company", "true", {acme.pk}),
            ("company", "false", set()),
            ("person", "false", {pat.pk}),
            ("person", "true", {ann.pk}),
        )
        for kind, is_active, expected in cases:
            with self.subTest(kind=kind, is_active=is_active):
                response = self.client.get(
                    self.url,
                    {"kind": kind, "is_active": is_active},
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(ids(response), expected)


class CustomerPaginationTests(CustomerApiBase):
    def test_page_size_above_the_limit_is_capped_at_100(self):
        make_many(self.store, 101)
        response = self.client.get(self.url, {"page_size": 1000})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 101)
        self.assertEqual(len(response.data["results"]), 100)
        self.assertIsNotNone(response.data["next"])

    def test_bad_page_size_falls_back_to_the_default_of_20(self):
        make_many(self.store, 21)
        for value in ("0", "-1", "abc"):
            with self.subTest(page_size=value):
                response = self.client.get(
                    self.url,
                    {"page_size": value},
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["count"], 21)
                self.assertEqual(len(response.data["results"]), 20)

    def test_second_page_has_the_remaining_record(self):
        for name in ("Alice", "Bob", "Carol"):
            make_party(self.store, name)
        response = self.client.get(
            self.url,
            {"page_size": 2, "page": 2},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(
            [row["name"] for row in response.data["results"]],
            ["Carol"],
        )

    def test_page_zero_gets_404(self):
        make_party(self.store, "Alice")
        response = self.client.get(self.url, {"page": 0})
        self.assertEqual(response.status_code, 404)