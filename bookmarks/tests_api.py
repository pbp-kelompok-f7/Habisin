from unittest.mock import patch

from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from .models import Category, SavedRecipe, default_category
from .views import MAX_CATEGORIES_PER_USER

MEAL = {
    "idMeal": "52772",
    "strMeal": "teriyaki chicken casserole",
    "strMealThumb": "https://www.themealdb.com/images/media/meals/wvpsxx1468256321.jpg",
    "strIngredient1": "soy sauce",
    "strIngredient2": "water",
    "strIngredient3": "",
}


class BookmarksAPITestCase(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="budi", password="test-password")
        self.other = User.objects.create_user(username="sari", password="test-password")
        self.favourites = default_category(self.user)
        self.category = Category.objects.create(user=self.user, name="Sarapan")
        self.list_url = reverse("bookmarks_api:category-list")
        self.detail_url = reverse("bookmarks_api:category-detail", args=[self.category.id])
        self.client.force_authenticate(user=self.user)

    def save_recipe(self, category, recipe_id=1, name="Corba", ingredients=("Lentils",)):
        return SavedRecipe.objects.create(
            category=category, recipe_id=recipe_id, name=name,
            image="https://x.test/a.jpg", ingredients=list(ingredients),
        )


class PermissionTests(BookmarksAPITestCase):
    def test_guest_is_rejected_everywhere(self):
        self.client.force_authenticate(user=None)
        urls = [
            self.list_url,
            self.detail_url,
            reverse("bookmarks_api:category-recipes", args=[self.category.id]),
            reverse("bookmarks_api:recipe-categories", args=[52772]),
        ]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.post(self.list_url, {"name": "X"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Category.objects.filter(name="X").exists())

    def test_other_users_category_is_hidden_and_unchanged(self):
        foreign = Category.objects.create(user=self.other, name="Rahasia")
        self.save_recipe(foreign)
        url = reverse("bookmarks_api:category-detail", args=[foreign.id])
        self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.patch(url, {"name": "Hacked"}, format="json").status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.delete(url).status_code, status.HTTP_404_NOT_FOUND)
        remove_url = reverse("bookmarks_api:category-recipe-detail", args=[foreign.id, 1])
        self.assertEqual(self.client.delete(remove_url).status_code, status.HTTP_404_NOT_FOUND)
        foreign.refresh_from_db()
        self.assertEqual(foreign.name, "Rahasia")
        self.assertEqual(foreign.recipes.count(), 1)

    def test_wrong_method(self):
        self.assertEqual(self.client.delete(self.list_url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        remove_url = reverse("bookmarks_api:category-recipe-detail", args=[self.category.id, 1])
        self.assertEqual(self.client.get(remove_url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_session_write_without_csrf_is_rejected(self):
        client = APIClient(enforce_csrf_checks=True)
        self.assertTrue(client.login(username="budi", password="test-password"))
        response = client.post(self.list_url, {"name": "Makan Malam"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Category.objects.filter(name="Makan Malam").exists())

    def test_session_write_with_csrf_succeeds(self):
        client = APIClient(enforce_csrf_checks=True)
        client.login(username="budi", password="test-password")
        # Browsable API merender token CSRF asli sehingga cookie csrftoken terbentuk
        page = client.get(self.list_url, HTTP_ACCEPT="text/html")
        self.assertEqual(page.status_code, status.HTTP_200_OK)
        token = client.cookies["csrftoken"].value
        response = client.post(self.list_url, {"name": "Makan Malam"}, format="json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)


class CategoryAPITests(BookmarksAPITestCase):
    def test_list_contains_counts_and_default_first(self):
        self.save_recipe(self.category)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([c["name"] for c in response.data], ["Favourites", "Sarapan"])
        self.assertTrue(response.data[0]["is_default"])
        self.assertEqual(response.data[1]["recipe_count"], 1)

    def test_list_creates_default_category(self):
        self.client.force_authenticate(user=self.other)
        response = self.client.get(self.list_url)
        self.assertEqual([c["name"] for c in response.data], ["Favourites"])

    def test_create(self):
        response = self.client.post(self.list_url, {"name": "  Makan Malam "}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["name"], "Makan Malam")
        self.assertEqual(response.data["recipe_count"], 0)
        self.assertTrue(Category.objects.filter(user=self.user, name="Makan Malam").exists())

    def test_read_only_fields_are_ignored(self):
        response = self.client.post(self.list_url, {"name": "Baru", "is_default": True, "recipe_count": 9}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertFalse(response.data["is_default"])
        self.assertEqual(response.data["recipe_count"], 0)

    def test_validation(self):
        for name in ["", "   ", "sarapan", "x" * 51]:
            response = self.client.post(self.list_url, {"name": name}, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, name)
            self.assertIn("name", response.data)
        self.assertEqual(Category.objects.filter(user=self.user).count(), 2)

    def test_same_name_is_allowed_for_another_user(self):
        self.client.force_authenticate(user=self.other)
        response = self.client.post(self.list_url, {"name": "Sarapan"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_category_limit(self):
        Category.objects.bulk_create(
            Category(user=self.user, name=f"Kategori {i}") for i in range(MAX_CATEGORIES_PER_USER - 2)
        )
        response = self.client.post(self.list_url, {"name": "Satu lagi"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", response.data)

    def test_detail(self):
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Sarapan")

    def test_rename_with_patch_and_put(self):
        response = self.client.patch(self.detail_url, {"name": "Brunch"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Brunch")
        response = self.client.put(self.detail_url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response = self.client.put(self.detail_url, {"name": "Sarapan Pagi"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.category.refresh_from_db()
        self.assertEqual(self.category.name, "Sarapan Pagi")

    def test_rename_to_own_name_with_different_case(self):
        response = self.client.patch(self.detail_url, {"name": "SARAPAN"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_rename_to_existing_name_is_rejected(self):
        response = self.client.patch(self.detail_url, {"name": "favourites"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", response.data)

    def test_delete(self):
        self.save_recipe(self.category)
        response = self.client.delete(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(response.content, b"")
        self.assertFalse(Category.objects.filter(pk=self.category.id).exists())
        self.assertFalse(SavedRecipe.objects.exists())

    def test_default_category_is_protected(self):
        url = reverse("bookmarks_api:category-detail", args=[self.favourites.id])
        self.assertEqual(self.client.patch(url, {"name": "Lain"}, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.delete(url).status_code, status.HTTP_400_BAD_REQUEST)
        self.favourites.refresh_from_db()
        self.assertEqual(self.favourites.name, "Favourites")


class CategoryRecipeAPITests(BookmarksAPITestCase):
    def setUp(self):
        super().setUp()
        self.recipes_url = reverse("bookmarks_api:category-recipes", args=[self.category.id])

    def test_search_and_pagination(self):
        self.save_recipe(self.category, 1, "Corba", ["Lentils"])
        self.save_recipe(self.category, 2, "Sushi", ["Rice"])
        response = self.client.get(self.recipes_url, {"q": " rice "})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["query"], "rice")
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["recipes"][0], {
            "id": 2, "name": "Sushi", "image": "https://x.test/a.jpg",
            "ingredients": ["Rice"], "ingredient_count": 1,
        })
        response = self.client.get(self.recipes_url, {"q": "tidak-ada"})
        self.assertEqual(response.data["recipes"], [])

    def test_invalid_page_is_rejected(self):
        response = self.client.get(self.recipes_url, {"page": "abc"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_remove_recipe(self):
        self.save_recipe(self.category, 1)
        self.save_recipe(self.favourites, 1)
        url = reverse("bookmarks_api:category-recipe-detail", args=[self.category.id, 1])
        response = self.client.delete(url)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(self.category.recipes.exists())
        self.assertTrue(self.favourites.recipes.exists())
        self.assertEqual(self.client.delete(url).status_code, status.HTTP_404_NOT_FOUND)


@patch("bookmarks.views._lookup_meal", return_value=MEAL)
class RecipeCategoriesAPITests(BookmarksAPITestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse("bookmarks_api:recipe-categories", args=[52772])

    def test_get_marks_selected_categories(self, _):
        self.save_recipe(self.category, 52772)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [(c["name"], c["selected"]) for c in response.data],
            [("Favourites", False), ("Sarapan", True)],
        )

    def test_put_adds_with_snapshot(self, lookup):
        response = self.client.put(self.url, {"category_ids": [self.favourites.id, self.category.id]}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["bookmarked"])
        saved = SavedRecipe.objects.get(category=self.category, recipe_id=52772)
        self.assertEqual(saved.name, "Teriyaki Chicken Casserole")
        self.assertEqual(saved.ingredients, ["Soy Sauce", "Water"])
        lookup.assert_called_once()

    def test_put_removes_unchecked_categories(self, _):
        self.save_recipe(self.category, 52772)
        response = self.client.put(self.url, {"category_ids": []}, format="json")
        self.assertFalse(response.data["bookmarked"])
        self.assertFalse(SavedRecipe.objects.exists())

    def test_put_ignores_foreign_category_ids(self, _):
        foreign = Category.objects.create(user=self.other, name="Rahasia")
        response = self.client.put(self.url, {"category_ids": [foreign.id]}, format="json")
        self.assertFalse(response.data["bookmarked"])
        self.assertFalse(foreign.recipes.exists())

    def test_put_validation(self, _):
        for body in [{}, {"category_ids": "1"}, {"category_ids": ["abc"]}]:
            response = self.client.put(self.url, body, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, body)
            self.assertIn("category_ids", response.data)

    def test_unknown_recipe(self, lookup):
        lookup.return_value = None
        response = self.client.put(self.url, {"category_ids": [self.category.id]}, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(SavedRecipe.objects.exists())
