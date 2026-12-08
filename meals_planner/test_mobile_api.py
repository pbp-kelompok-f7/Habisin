from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from bookmarks.models import default_category
from fridge.models import InventoryItem
from saved_meals.models import SavedMeal

from .models import PlannedMeal


class MobilePlannerTests(TestCase):
    monday = "2026-11-16"
    meal_date = "2026-11-20"

    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_user("owner", "owner@example.org", "test-password")
        cls.neighbor = users.create_user("neighbor", "neighbor@example.org", "test-password")

    def authenticated(self, user):
        client = APIClient()
        result = client.post(
            "/api/auth/login/", {"email": user.email, "password": "test-password"}, format="json"
        )
        self.assertEqual(result.status_code, 200)
        client.credentials(HTTP_AUTHORIZATION=f"Token {result.json()['token']}")
        return client

    def slot_url(self, day=meal_date, slot="lunch"):
        return reverse("planner_api:menu", args=[day, slot])

    def week(self, client):
        return client.get(reverse("planner_api:week"), {"week": self.monday})

    def test_private_endpoints_require_authentication(self):
        guest = APIClient()
        self.assertEqual(guest.get(reverse("planner_api:saved_recipes")).status_code, 401)
        self.assertEqual(self.week(guest).status_code, 401)
        self.assertEqual(guest.put(self.slot_url(), {"recipe": "mealdb:52772"}, format="json").status_code, 401)
        self.assertEqual(guest.delete(self.slot_url()).status_code, 401)
        self.assertFalse(PlannedMeal.objects.exists())

    def test_weekly_shopping_list_excludes_only_this_accounts_stock(self):
        PlannedMeal.objects.create(
            user=self.owner, date=self.meal_date, slot="lunch", recipe_name="Chicken stew",
            source="mealdb", source_key="mealdb:10", minutes=0,
            ingredients=["Chicken Breast", "Eggplant", "Rice"], ingredients_known=True,
        )
        InventoryItem.objects.create(user=self.owner, name="chicken", amount=1)
        InventoryItem.objects.create(user=self.owner, name="Egg", amount=1)
        InventoryItem.objects.create(user=self.neighbor, name="Rice", amount=2)
        owner = self.authenticated(self.owner)
        week = self.week(owner).json()
        self.assertEqual(week["ingredients"], ["Chicken Breast", "Eggplant", "Rice"])
        self.assertEqual(week["shopping_ingredients"], ["Eggplant", "Rice"])
        self.assertEqual(self.week(self.authenticated(self.neighbor)).json()["shopping_ingredients"], [])
        InventoryItem.objects.create(user=self.owner, name="Rice", amount=1)
        self.assertEqual(self.week(owner).json()["shopping_ingredients"], ["Eggplant"])

    def test_token_can_read_only_its_own_saved_meals_and_bookmarks(self):
        image = "https://example.org/soup.jpg"
        meal = SavedMeal.objects.create(
            user=self.owner, recipe_id=52772, recipe_name="Soup", image_url=image,
            ingredients="Carrot, Onion", notes="Private notes",
        )
        owner_bookmarks = default_category(self.owner).recipes
        owner_bookmarks.create(recipe_id=52772, name="Duplicate bookmark", image=image)
        owner_bookmarks.create(recipe_id=52977, name="Corba", image=image, ingredients=["Lentils"])
        SavedMeal.objects.create(user=self.owner, recipe_id=53000, recipe_name="Finished", status="HISTORY")

        url = reverse("planner_api:saved_recipes")
        owner = self.authenticated(self.owner)
        response = owner.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertIn("private", response.headers["Cache-Control"])
        self.assertEqual(response.json(), {"recipes": [
            {"id": "mealdb:52772", "name": meal.recipe_name, "ingredients": ["Carrot", "Onion"], "image_url": image},
            {"id": "mealdb:52977", "name": "Corba", "ingredients": ["Lentils"], "image_url": image},
        ]})
        self.assertEqual(self.authenticated(self.neighbor).get(url).json(), {"recipes": []})

    def test_registered_catalogue_urls_share_the_public_response(self):
        # Seed the actual public cache without contacting the external recipe service.
        cache_key = "meals_planner:public_recipes:v1"
        recipe = {"id": "mealdb:52772", "name": "Soup", "ingredients": ["Carrot"], "image_url": ""}
        cache.set(cache_key, [recipe], 60)
        self.addCleanup(cache.delete, cache_key)
        for name in ("planner_api:recipes", "meals_planner:public_recipes"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {"recipes": [recipe]})

    @patch("bookmarks.views._lookup_meal")
    def test_bookmark_saved_on_mobile_is_available_to_its_owner_in_planner(self, lookup):
        lookup.return_value = {
            "strMeal": "teriyaki chicken", "strMealThumb": "https://example.org/chicken.jpg",
            "strIngredient1": "chicken",
        }
        owner = self.authenticated(self.owner)
        categories = owner.get(reverse("bookmarks_api:category-list"))
        self.assertEqual(categories.status_code, 200)
        category_id = next(category["id"] for category in categories.json() if category["is_default"])
        selections = reverse("bookmarks_api:recipe-categories", args=[52772])
        saved = owner.put(selections, {"category_ids": [category_id]}, format="json")
        self.assertEqual(saved.status_code, 200)
        self.assertTrue(saved.json()["bookmarked"])

        saved_recipes = reverse("planner_api:saved_recipes")
        owner = self.authenticated(self.owner)
        recipe, = owner.get(saved_recipes).json()["recipes"]
        self.assertEqual((recipe["id"], recipe["name"]), ("mealdb:52772", "Teriyaki Chicken"))
        self.assertTrue(owner.get(selections).json()[0]["selected"])
        with patch("meals_planner.services.mealdb_recipe", return_value=recipe):
            scheduled = owner.put(self.slot_url(), {"recipe": recipe["id"]}, format="json")
        self.assertEqual(scheduled.status_code, 200)
        self.assertEqual(self.week(owner).json()["recipes"][0]["name"], recipe["name"])

        neighbor = self.authenticated(self.neighbor)
        self.assertEqual(neighbor.get(saved_recipes).json()["recipes"], [])
        self.assertFalse(neighbor.get(selections).json()[0]["selected"])
        self.assertEqual(self.week(neighbor).json()["total"], 0)
        self.assertFalse(owner.put(selections, {"category_ids": []}, format="json").json()["bookmarked"])
        self.assertEqual(owner.get(saved_recipes).json()["recipes"], [])
        self.assertEqual(self.week(owner).json()["total"], 1)

    def test_default_week_and_invalid_dates(self):
        client = self.authenticated(self.owner)
        week_url = reverse("planner_api:week")
        state = client.get(week_url).json()
        self.assertEqual(state["week"], state["current_week"])
        self.assertEqual(state["total"], 0)
        for invalid in ("not-a-date", "2026-13-01", self.meal_date):
            with self.subTest(week=invalid):
                self.assertEqual(client.get(week_url, {"week": invalid}).status_code, 400)
        for day, slot in (("2026-02-30", "lunch"), ("2026-4-2", "lunch"), (self.meal_date, "dessert")):
            with self.subTest(day=day, slot=slot):
                response = client.put(self.slot_url(day, slot), {"recipe": "mealdb:52772"}, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(client.delete(self.slot_url(day, slot)).status_code, 400)
        self.assertFalse(PlannedMeal.objects.exists())

    @patch("meals_planner.services.mealdb_recipe", return_value=None)
    def test_bad_recipe_never_creates_or_clears_a_slot(self, lookup):
        existing = PlannedMeal.objects.create(
            user=self.owner, date=self.meal_date, slot="lunch", recipe_name="Existing soup",
            source="mealdb", source_key="mealdb:10", minutes=0,
        )
        client = self.authenticated(self.owner)
        for payload in ({}, {"recipe": ""}, {"recipe": None}, {"recipe": []}, {"recipe": "starter:fake"}, {"recipe": "mealdb:999"}):
            with self.subTest(payload=payload):
                self.assertEqual(client.put(self.slot_url(), payload, format="json").status_code, 400)
        lookup.assert_called_once_with("999")
        existing.refresh_from_db()
        self.assertEqual(existing.recipe_name, "Existing soup")

    @patch("meals_planner.services.mealdb_recipe")
    def test_login_token_scopes_week_and_slot_mutations_to_its_owner(self, lookup):
        lookup.side_effect = lambda rid: {
            "name": f"Menu {rid}", "image_url": "", "ingredients": [f"Ingredient {rid}"],
        }
        owner = self.authenticated(self.owner)
        neighbor = self.authenticated(self.neighbor)
        for recipe in ("mealdb:11", "mealdb:11", "mealdb:12"):
            result = owner.put(self.slot_url(), {"recipe": recipe, "user": self.neighbor.pk}, format="json")
            self.assertEqual(result.status_code, 200)
            state = result.json()
            self.assertEqual(state["week"], self.monday)
            self.assertEqual(state["counts"], [0, 0, 0, 0, 1, 0, 0])
            self.assertEqual(state["total"], 1)
            self.assertEqual(PlannedMeal.objects.count(), 1)
        original = self.week(owner).json()
        self.assertEqual(original["ingredients"], ["Ingredient 12"])
        self.assertEqual(self.week(neighbor).json()["total"], 0)
        self.assertEqual(neighbor.delete(self.slot_url()).json()["total"], 0)
        self.assertEqual(neighbor.put(self.slot_url(), {"recipe": "mealdb:99"}, format="json").status_code, 200)
        self.assertEqual(self.week(owner).json(), original)
        for _ in range(2):
            removed = owner.delete(self.slot_url())
            self.assertEqual(removed.status_code, 200)
            self.assertEqual(removed.json()["meals"], {})
            self.assertEqual(removed.json()["total"], 0)
        self.assertEqual(self.week(neighbor).json()["ingredients"], ["Ingredient 99"])
