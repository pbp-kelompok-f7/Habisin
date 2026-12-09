from unittest.mock import patch

from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from bookmarks.models import default_category
from fridge.models import InventoryItem

MEAL = {
    "idMeal": "52772",
    "strMeal": "teriyaki chicken casserole",
    "strMealThumb": "https://www.themealdb.com/images/media/meals/wvpsxx1468256321.jpg",
    "strInstructions": "Preheat oven.\r\n\r\nBake it.",
    "strIngredient1": "soy sauce",
    "strMeasure1": "3/4 cup",
    "strIngredient2": "water",
    "strMeasure2": "1/2 cup",
    "strIngredient3": "",
}


def fake_mealdb(endpoint, **params):
    if endpoint == "filter.php" and params["i"] == "chicken":
        return {"meals": [{"idMeal": f"{n}", "strMeal": f"Meal {n}", "strMealThumb": f"https://img/{n}.jpg"} for n in range(1, 11)]}
    if endpoint == "lookup.php":
        return {"meals": [{**MEAL, "idMeal": params["i"]}]}
    return {}


class MobileDiscoveryAPITest(APITestCase):
    @patch("discovery.views._fetch_json", side_effect=fake_mealdb)
    def test_login_token_personalizes_search_and_detail_without_a_session(self, _):
        user = User.objects.create_user("budi", "budi@example.org", "test-password")
        InventoryItem.objects.create(user=user, name="Water", amount=1, unit="l", place="fridge")
        default_category(user).recipes.create(recipe_id=1, name="Meal 1", image="https://img/1.jpg")
        login = self.client.post("/api/auth/login/", {"email": user.email, "password": "test-password"}, format="json")
        self.assertEqual(login.status_code, status.HTTP_200_OK)
        mobile = APIClient()
        mobile.credentials(HTTP_AUTHORIZATION=f"Token {login.data['token']}")

        search = mobile.get(reverse("discovery_api:recipe-list"), {"q": "chicken"})
        self.assertEqual(search.status_code, status.HTTP_200_OK)
        recipe = next(item for item in search.data["recipes"] if item["id"] == "1")
        self.assertTrue(recipe["bookmarked"])
        self.assertEqual(recipe["missing"], ["Soy Sauce"])

        detail = mobile.get(reverse("discovery_api:recipe-detail", args=[recipe["id"]]))
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertTrue(detail.data["bookmarked"])
        self.assertEqual(detail.data["fridge"]["missing"], ["Soy Sauce"])


@patch("discovery.views._fetch_json", side_effect=fake_mealdb)
class RecipeListAPITest(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="budi", password="test-password")
        self.url = reverse("discovery_api:recipe-list")
        self.client.force_authenticate(user=self.user)

    def test_guest_is_rejected(self, _):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(self.url, {"q": "chicken"}).status_code, status.HTTP_403_FORBIDDEN)

    def test_list_shape_and_pagination(self, _):
        response = self.client.get(self.url, {"q": "chicken", "page": 2})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 10)
        self.assertEqual(response.data["page"], 2)
        self.assertTrue(response.data["has_previous"])
        recipe = response.data["recipes"][0]
        self.assertEqual(recipe["id"], "9")
        self.assertEqual(recipe["ingredients"], ["Soy Sauce", "Water"])
        self.assertFalse(recipe["bookmarked"])

    def test_bookmarked_and_missing_follow_the_user(self, _):
        InventoryItem.objects.create(user=self.user, name="Water", amount=1, unit="l", place="fridge")
        default_category(self.user).recipes.create(recipe_id=1, name="Meal 1", image="https://img/1.jpg")
        recipes = self.client.get(self.url, {"q": "chicken"}).data["recipes"]
        first = next(r for r in recipes if r["id"] == "1")
        self.assertTrue(first["bookmarked"])
        self.assertEqual(first["missing"], ["Soy Sauce"])

    def test_empty_search_returns_empty_page(self, _):
        response = self.client.get(self.url, {"q": "not-found"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["recipes"], [])
        self.assertEqual(response.data["count"], 0)

    def test_invalid_page_is_rejected(self, _):
        for page in ("abc", "0"):
            response = self.client.get(self.url, {"q": "chicken", "page": page})
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn("page", response.data)

    def test_wrong_method(self, _):
        self.assertEqual(self.client.post(self.url, {}, format="json").status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class RecipeDetailAPITest(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="budi", password="test-password")
        self.url = reverse("discovery_api:recipe-detail", args=[52772])

    @patch("discovery.api_views._lookup_meal", return_value=MEAL)
    def test_guest_can_read_detail(self, _):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Teriyaki Chicken Casserole")
        self.assertEqual(response.data["instructions"], ["Preheat oven.", "Bake it."])
        self.assertEqual(response.data["ingredient_measures"][0], {"name": "Soy Sauce", "measure": "3/4 cup"})
        self.assertIsNone(response.data["fridge"])
        self.assertFalse(response.data["bookmarked"])

    @patch("discovery.api_views._lookup_meal", return_value=MEAL)
    def test_logged_in_user_gets_fridge_and_bookmark(self, _):
        InventoryItem.objects.create(user=self.user, name="Soy Sauce", amount=1, unit="l", place="fridge")
        default_category(self.user).recipes.create(recipe_id=52772, name="Teriyaki", image="https://img/1.jpg")
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.url)
        self.assertTrue(response.data["bookmarked"])
        self.assertEqual(response.data["fridge"]["missing"], ["Water"])
        self.assertEqual(response.data["fridge"]["percent"], 50)

    @patch("discovery.api_views._lookup_meal", return_value=None)
    def test_missing_recipe(self, _):
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_404_NOT_FOUND)
