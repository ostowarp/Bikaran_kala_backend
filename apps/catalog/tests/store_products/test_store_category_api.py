from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member
from apps.catalog.factories import client_for, items
from apps.catalog.models import StoreCategory, StoreProduct, StoreProductCategory

from .base import MISSING_ID
from .category_base import StoreCategoryTestBase


class CategoryApiBase(StoreCategoryTestBase):
    def setUp(self):
        super().setUp()
        self.client = client_for(self.owner)

    def list_url(self):
        return reverse("store-category-list", args=[self.store.pk])

    def detail_url(self, category):
        return reverse("store-category-detail", args=[self.store.pk, category.pk])

    def products_url(self, query=""):
        url = reverse("store-product-list", args=[self.store.pk])
        return f"{url}?{query}" if query else url

    def product_url(self, store_product):
        return reverse(
            "store-product-detail", args=[self.store.pk, store_product.pk]
        )

    def member_client(self, *codes):
        user, _ = add_member(self.store, list(codes))
        return client_for(user)

    def category_ids(self, store_product):
        return set(
            StoreProductCategory.objects.filter(
                store_product=store_product
            ).values_list("store_category_id", flat=True)
        )


class CategoryListApiTests(CategoryApiBase):
    def test_list_returns_only_own_store(self):
        mine = self.shelf("Mine")
        self.shelf("Theirs", store=self.other_store)
        response = self.client.get(self.list_url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in response.data], [mine.pk])

    def test_list_row_shape(self):
        self.shelf("Drinks")
        row = self.client.get(self.list_url()).data[0]
        self.assertEqual(
            set(row),
            {
                "id", "name", "parent_id", "depth", "sort_order", "is_active",
                "product_count", "created_at", "updated_at",
            },
        )

    def test_list_shows_parent_and_depth(self):
        first = self.shelf("A")
        second = self.shelf("B", parent=first)
        third = self.shelf("C", parent=second)
        rows = {row["id"]: row for row in self.client.get(self.list_url()).data}
        self.assertEqual(rows[first.pk]["depth"], 1)
        self.assertEqual(rows[second.pk]["depth"], 2)
        self.assertEqual(rows[third.pk]["depth"], 3)
        self.assertIsNone(rows[first.pk]["parent_id"])
        self.assertEqual(rows[third.pk]["parent_id"], second.pk)

    def test_list_product_count(self):
        category = self.shelf("A")
        self.attach(self.offer(self.red), category)
        self.attach(self.offer(self.blue), category)
        row = self.client.get(self.list_url()).data[0]
        self.assertEqual(row["product_count"], 2)

    def test_list_filters_by_active_state(self):
        self.shelf("On")
        self.shelf("Off", is_active=False)
        response = self.client.get(self.list_url() + "?is_active=false")
        self.assertEqual([row["name"] for row in response.data], ["Off"])

    def test_list_invalid_is_active_is_400(self):
        response = self.client.get(self.list_url() + "?is_active=maybe")
        self.assertEqual(response.status_code, 400)

    def test_list_requires_view_permission(self):
        client = self.member_client("customers.customer.view")
        self.assertEqual(client.get(self.list_url()).status_code, 403)

    def test_list_for_non_member_is_404(self):
        client = client_for(self.other_owner)
        self.assertEqual(client.get(self.list_url()).status_code, 404)

    def test_list_anonymous_is_rejected(self):
        response = APIClient().get(self.list_url())
        self.assertIn(response.status_code, (401, 403))


class CategoryCreateApiTests(CategoryApiBase):
    def post(self, client=None, **payload):
        return (client or self.client).post(
            self.list_url(), payload, format="json"
        )

    def test_create_root_is_201(self):
        response = self.post(name="Drinks")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Drinks")
        self.assertIsNone(response.data["parent_id"])
        self.assertEqual(response.data["depth"], 1)
        self.assertEqual(response.data["product_count"], 0)
        self.assertEqual(
            StoreCategory.objects.filter(store=self.store).count(), 1
        )

    def test_create_child(self):
        parent = self.shelf("Drinks")
        response = self.post(name="Juice", parent_id=parent.pk, sort_order=3)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["parent_id"], parent.pk)
        self.assertEqual(response.data["depth"], 2)
        self.assertEqual(response.data["sort_order"], 3)

    def test_create_duplicate_name_is_400(self):
        self.shelf("Drinks")
        self.assertEqual(self.post(name="Drinks").status_code, 400)

    def test_create_blank_name_is_400(self):
        self.assertEqual(self.post(name="   ").status_code, 400)

    def test_create_without_name_is_400(self):
        self.assertEqual(self.post(sort_order=1).status_code, 400)

    def test_create_parent_of_other_store_is_404(self):
        foreign = self.shelf("Drinks", store=self.other_store)
        response = self.post(name="Juice", parent_id=foreign.pk)
        self.assertEqual(response.status_code, 404)

    def test_create_fourth_level_is_400(self):
        first = self.shelf("A")
        second = self.shelf("B", parent=first)
        third = self.shelf("C", parent=second)
        response = self.post(name="D", parent_id=third.pk)
        self.assertEqual(response.status_code, 400)

    def test_create_unknown_field_is_400(self):
        response = self.post(name="X", store=self.other_store.pk)
        self.assertEqual(response.status_code, 400)

    def test_create_requires_update_permission(self):
        client = self.member_client("products.product.view")
        response = self.post(client=client, name="Drinks")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(StoreCategory.objects.count(), 0)

    def test_create_by_non_member_is_404(self):
        response = self.post(client=client_for(self.other_owner), name="Drinks")
        self.assertEqual(response.status_code, 404)


class CategoryDetailApiTests(CategoryApiBase):
    def patch(self, category, client=None, **payload):
        return (client or self.client).patch(
            self.detail_url(category), payload, format="json"
        )

    def test_detail_returns_category(self):
        category = self.shelf("Drinks")
        self.attach(self.offer(self.red), category)
        response = self.client.get(self.detail_url(category))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], category.pk)
        self.assertEqual(response.data["product_count"], 1)

    def test_detail_of_other_store_is_404(self):
        foreign = self.shelf("Drinks", store=self.other_store)
        response = self.client.get(self.detail_url(foreign))
        self.assertEqual(response.status_code, 404)

    def test_patch_renames(self):
        category = self.shelf("Drinks")
        response = self.patch(category, name="Beverages")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "Beverages")

    def test_patch_moves_under_parent(self):
        target = self.shelf("A")
        category = self.shelf("B")
        response = self.patch(category, parent_id=target.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["parent_id"], target.pk)
        self.assertEqual(response.data["depth"], 2)

    def test_patch_moves_to_root(self):
        parent = self.shelf("A")
        child = self.shelf("B", parent=parent)
        response = self.patch(child, parent_id=None)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["parent_id"])
        self.assertEqual(response.data["depth"], 1)

    def test_patch_into_own_child_is_400(self):
        top = self.shelf("Top")
        child = self.shelf("Child", parent=top)
        response = self.patch(top, parent_id=child.pk)
        self.assertEqual(response.status_code, 400)

    def test_patch_parent_of_other_store_is_404(self):
        category = self.shelf("Drinks")
        foreign = self.shelf("Other", store=self.other_store)
        response = self.patch(category, parent_id=foreign.pk)
        self.assertEqual(response.status_code, 404)

    def test_patch_deactivates(self):
        category = self.shelf("Drinks")
        response = self.patch(category, is_active=False)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_active"])

    def test_patch_of_other_store_is_404(self):
        foreign = self.shelf("Drinks", store=self.other_store)
        response = self.patch(foreign, name="Hacked")
        self.assertEqual(response.status_code, 404)
        foreign.refresh_from_db()
        self.assertEqual(foreign.name, "Drinks")

    def test_patch_unknown_field_is_400(self):
        category = self.shelf("Drinks")
        response = self.patch(category, color="red")
        self.assertEqual(response.status_code, 400)

    def test_patch_requires_update_permission(self):
        category = self.shelf("Drinks")
        client = self.member_client("products.product.view")
        response = self.patch(category, client=client, name="Hacked")
        self.assertEqual(response.status_code, 403)
        category.refresh_from_db()
        self.assertEqual(category.name, "Drinks")

    def test_patch_duplicate_name_is_400(self):
        self.shelf("Snacks")
        category = self.shelf("Drinks")
        response = self.patch(category, name="Snacks")
        self.assertEqual(response.status_code, 400)


class ProductCategoriesApiTests(CategoryApiBase):
    def post(self, client=None, **payload):
        return (client or self.client).post(
            self.products_url(), payload, format="json"
        )

    def patch(self, store_product, **payload):
        return self.client.patch(
            self.product_url(store_product), payload, format="json"
        )

    def count_own(self):
        return StoreProduct.objects.filter(store=self.store).count()

    def test_output_has_empty_list_without_categories(self):
        store_product = self.offer(self.red)
        response = self.client.get(self.product_url(store_product))
        self.assertEqual(response.data["store_categories"], [])

    def test_post_with_categories_is_201(self):
        first = self.shelf("A")
        second = self.shelf("B")
        response = self.post(
            variant_id=self.red.pk, store_category_ids=[first.pk, second.pk]
        )
        self.assertEqual(response.status_code, 201)
        names = {item["name"] for item in response.data["store_categories"]}
        self.assertEqual(names, {"A", "B"})

    def test_post_with_category_of_other_store_creates_nothing(self):
        foreign = self.shelf("A", store=self.other_store)
        response = self.post(
            variant_id=self.red.pk, store_category_ids=[foreign.pk]
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.count_own(), 0)

    def test_post_with_inactive_category_creates_nothing(self):
        inactive = self.shelf("Old", is_active=False)
        response = self.post(
            variant_id=self.red.pk, store_category_ids=[inactive.pk]
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count_own(), 0)

    def test_post_with_categories_needs_update_permission(self):
        category = self.shelf("A")
        client = self.member_client("products.product.create")
        response = self.post(
            client=client,
            variant_id=self.red.pk,
            store_category_ids=[category.pk],
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.count_own(), 0)

    def test_post_with_too_many_categories_creates_nothing(self):
        shelves = [self.shelf(f"C{number}") for number in range(11)]
        response = self.post(
            variant_id=self.red.pk,
            store_category_ids=[item.pk for item in shelves],
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count_own(), 0)

    def test_patch_sets_categories(self):
        store_product = self.offer(self.red)
        first = self.shelf("A")
        second = self.shelf("B")
        response = self.patch(
            store_product, store_category_ids=[first.pk, second.pk]
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.category_ids(store_product), {first.pk, second.pk})
        self.assertEqual(len(response.data["store_categories"]), 2)

    def test_patch_empty_list_clears_categories(self):
        store_product = self.offer(self.red)
        self.attach(store_product, self.shelf("A"))
        response = self.patch(store_product, store_category_ids=[])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["store_categories"], [])
        self.assertEqual(self.category_ids(store_product), set())

    def test_patch_without_key_keeps_categories(self):
        store_product = self.offer(self.red)
        category = self.shelf("A")
        self.attach(store_product, category)
        response = self.patch(store_product, sku="NEW-1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.category_ids(store_product), {category.pk})

    def test_patch_changes_sku_and_categories_together(self):
        store_product = self.offer(self.red)
        category = self.shelf("A")
        response = self.patch(
            store_product, sku="NEW-2", store_category_ids=[category.pk]
        )
        self.assertEqual(response.status_code, 200)
        store_product.refresh_from_db()
        self.assertEqual(store_product.sku, "NEW-2")
        self.assertEqual(self.category_ids(store_product), {category.pk})

    def test_patch_with_invalid_category_changes_nothing(self):
        store_product = self.offer(self.red)
        foreign = self.shelf("A", store=self.other_store)
        response = self.patch(
            store_product, sku="NEW-3", store_category_ids=[foreign.pk]
        )
        self.assertEqual(response.status_code, 404)
        store_product.refresh_from_db()
        self.assertEqual(store_product.sku, "")
        self.assertEqual(self.category_ids(store_product), set())

    def test_patch_with_non_list_is_400(self):
        store_product = self.offer(self.red)
        response = self.patch(store_product, store_category_ids=5)
        self.assertEqual(response.status_code, 400)

    def test_output_keeps_deactivated_category(self):
        store_product = self.offer(self.red)
        category = self.shelf("A")
        self.attach(store_product, category)
        StoreCategory.objects.filter(pk=category.pk).update(is_active=False)
        response = self.client.get(self.product_url(store_product))
        names = [item["name"] for item in response.data["store_categories"]]
        self.assertEqual(names, ["A"])


class ProductCategoryFilterApiTests(CategoryApiBase):
    def rows(self, category_id):
        response = self.client.get(
            self.products_url(f"store_category_id={category_id}")
        )
        self.assertEqual(response.status_code, 200)
        return items(response)

    def test_filter_returns_linked_products(self):
        category = self.shelf("A")
        linked = self.offer(self.red)
        self.offer(self.blue)
        self.attach(linked, category)
        ids = {row["id"] for row in self.rows(category.pk)}
        self.assertEqual(ids, {linked.pk})

    def test_filter_includes_subcategories(self):
        parent = self.shelf("Parent")
        child = self.shelf("Child", parent=parent)
        in_child = self.offer(self.red)
        in_parent = self.offer(self.blue)
        self.attach(in_child, child)
        self.attach(in_parent, parent)
        self.assertEqual(
            {row["id"] for row in self.rows(parent.pk)},
            {in_child.pk, in_parent.pk},
        )
        self.assertEqual(
            {row["id"] for row in self.rows(child.pk)}, {in_child.pk}
        )

    def test_filter_does_not_duplicate_product(self):
        parent = self.shelf("Parent")
        child = self.shelf("Child", parent=parent)
        store_product = self.offer(self.red)
        self.attach(store_product, parent)
        self.attach(store_product, child)
        self.assertEqual(len(self.rows(parent.pk)), 1)

    def test_filter_category_of_other_store_is_404(self):
        foreign = self.shelf("A", store=self.other_store)
        response = self.client.get(
            self.products_url(f"store_category_id={foreign.pk}")
        )
        self.assertEqual(response.status_code, 404)

    def test_filter_missing_category_is_404(self):
        response = self.client.get(
            self.products_url(f"store_category_id={MISSING_ID}")
        )
        self.assertEqual(response.status_code, 404)

    def test_filter_non_number_is_400(self):
        response = self.client.get(self.products_url("store_category_id=abc"))
        self.assertEqual(response.status_code, 400)

    def test_filter_empty_category_returns_nothing(self):
        category = self.shelf("Empty")
        self.offer(self.red)
        self.assertEqual(self.rows(category.pk), [])