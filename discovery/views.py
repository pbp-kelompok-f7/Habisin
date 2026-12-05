import json
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from django.core.paginator import Paginator
from django.http import Http404, JsonResponse
from django.shortcuts import render
from bookmarks.models import SavedRecipe
from saved_meals.models import SavedMeal
from comments.views import comment_section_context
from fridge.models import InventoryItem
from fridge.views import api_login_required

MEALDB_BASE = "https://www.themealdb.com/api/json/v1/1/"
RECIPES_PER_PAGE = 8
PREVIEW_RECIPES = 8
MAX_INGREDIENTS = 10


def _fetch_json(endpoint, **params):
    url = f"{MEALDB_BASE}{endpoint}?{urlencode(params)}"
    try:
        with urlopen(url, timeout=10) as response:
            return json.load(response)
    except (URLError, TimeoutError, ValueError):
        return {}


def _extract_ingredients(meal):
    ingredients = []
    for i in range(1, 21):
        ingredient = (meal.get(f"strIngredient{i}") or "").strip()
        if ingredient:
            ingredients.append(ingredient)
    return ingredients

def _extract_ingredient_measures(meal):
    items = []
    for i in range(1, 21):
        ingredient = (meal.get(f"strIngredient{i}") or "").strip()
        if ingredient:
            measure = (meal.get(f"strMeasure{i}") or "").strip()
            items.append({"name": _capitalize_words(ingredient), "measure": measure})
    return items

def _extract_instructions(meal):
    lines = (meal.get("strInstructions") or "").splitlines()
    return [line.strip() for line in lines if line.strip()]

def _capitalize_words(text):
    return " ".join(word[:1].upper() + word[1:] for word in text.split(" "))


def _lookup_meal(meal_id):
    meals = _fetch_json("lookup.php", i=meal_id).get("meals") or []
    return meals[0] if meals else None


def _missing_ingredients(ingredients, fridge_names):
    # Cocokkan per kata secara utuh(?): "Chicken" mencakup "Chicken Breast", tapi "Egg" tidak mencakup "Eggplant"
    patterns = [re.compile(rf"\b{re.escape(name)}\b", re.IGNORECASE) for name in fridge_names]
    return [i for i in ingredients if not any(p.search(i) for p in patterns)]


def _serialize_recipe(meal, details, fridge_names=None):
    ingredients = [_capitalize_words(i) for i in _extract_ingredients(details)] if details else []
    recipe = {
        "id": meal["idMeal"],
        "name": _capitalize_words(meal["strMeal"]),
        "image": meal["strMealThumb"],
        "ingredients": ingredients,
        "ingredient_count": len(ingredients),
    }
    if fridge_names is not None:
        recipe["missing"] = _missing_ingredients(ingredients, fridge_names)
    return recipe


def _preview_recipes():
    # search.php dengan kata kunci kosong mengembalikan data resep lengkap, jadi tidak perlu lookup lagi
    meals = (_fetch_json("search.php", s="").get("meals") or [])[:PREVIEW_RECIPES]
    return [_serialize_recipe(meal, meal) for meal in meals]


def _meals_with_ingredient(name):
    return _fetch_json("filter.php", i=name.replace(" ", "_")).get("meals") or []


def _paginate(items, page_number):
    paginator = Paginator(items, RECIPES_PER_PAGE)
    page_obj = paginator.get_page(page_number)
    page_range = [
        None if number == Paginator.ELLIPSIS else number
        for number in paginator.get_elided_page_range(page_obj.number, on_each_side=1, on_ends=1)
    ]
    return page_obj, {
        "page": page_obj.number,
        "num_pages": paginator.num_pages,
        "count": paginator.count,
        "has_previous": page_obj.has_previous(),
        "has_next": page_obj.has_next(),
        "page_range": page_range,
    }


def _search_recipes(query, ingredients, page_number, fridge_names):
    results = []
    full_meals = {}
    if query:
        by_ingredient = _meals_with_ingredient(query)
        by_name = _fetch_json("search.php", s=query).get("meals") or []

        full_meals = {meal["idMeal"]: meal for meal in by_name}
        seen = set()
        for meal in by_ingredient + by_name:
            if meal["idMeal"] not in seen:
                seen.add(meal["idMeal"])
                results.append(meal)

    if ingredients:
        # filter.php hanya menerima satu bahan, jadi irisan ID dari tiap bahan memberi resep yang memakai semuanya
        with ThreadPoolExecutor(max_workers=len(ingredients)) as executor:
            meals_per_ingredient = list(executor.map(_meals_with_ingredient, ingredients))
        allowed = set.intersection(*({meal["idMeal"] for meal in meals} for meals in meals_per_ingredient))

        # Kalau ada kata kunci, bahan berperan sebagai filter untuk hasil pencarian
        source = results if query else meals_per_ingredient[0]
        results = [meal for meal in source if meal["idMeal"] in allowed]

    page_obj, page_meta = _paginate(results, page_number)

    def get_details(meal):
        return full_meals.get(meal["idMeal"]) or _lookup_meal(meal["idMeal"])

    with ThreadPoolExecutor(max_workers=RECIPES_PER_PAGE) as executor:
        detailed_meals = list(executor.map(get_details, page_obj.object_list))

    recipes = [
        _serialize_recipe(meal, details, fridge_names)
        for meal, details in zip(page_obj.object_list, detailed_meals)
    ]

    return {
        "query": query,
        "ingredients": ingredients,
        **page_meta,
        "recipes": recipes,
    }


def _fridge_ingredients(user):
    names = {}
    for name in InventoryItem.objects.filter(user=user).values_list("name", flat=True):
        names.setdefault(name.strip().casefold(), name.strip())
    return sorted(names.values(), key=str.casefold)


def _fridge_comparison(ingredients, user):
    # MealDB kadang menulis bahan yang sama dua kali, jadi hilangkan duplikat agar hitungannya tidak menggelembung
    unique, seen = [], set()
    for ingredient in ingredients:
        if ingredient.casefold() not in seen:
            seen.add(ingredient.casefold())
            unique.append(ingredient)
    missing = _missing_ingredients(unique, _fridge_ingredients(user))
    available = [i for i in unique if i not in missing]
    return {
        "available": available,
        "missing": missing,
        "available_count": len(available),
        "total": len(unique),
        "complete": not missing,
        "percent": round(100 * len(available) / len(unique)) if unique else 0,
    }


def show_discovery(request):
    if not request.user.is_authenticated:
        return render(request, "discovery/limited.html", {"recipes": _preview_recipes()})
    return render(request, "discovery/index.html", {"fridge_ingredients": _fridge_ingredients(request.user)})


def _user_recipe_search(user, query, ingredients, page_number):
    data = _search_recipes(query, ingredients, page_number, _fridge_ingredients(user))

    # Satu query untuk menandai resep yang sudah disimpan di kategori mana pun
    saved_ids = set(
        SavedRecipe.objects.filter(category__user=user, recipe_id__in=[r["id"] for r in data["recipes"]])
        .values_list("recipe_id", flat=True)
    )
    for recipe in data["recipes"]:
        recipe["bookmarked"] = int(recipe["id"]) in saved_ids
    return data


@api_login_required
def recipes_api(request):
    query = request.GET.get("q", "").strip()
    ingredients = [i.strip() for i in request.GET.getlist("ingredient") if i.strip()][:MAX_INGREDIENTS]
    return JsonResponse(_user_recipe_search(request.user, query, ingredients, request.GET.get("page")))


def _recipe_detail_data(meal, user):
    recipe_id = meal["idMeal"]
    ingredients = [_capitalize_words(i) for i in _extract_ingredients(meal)]
    logged_in = user.is_authenticated
    return {
        "id": recipe_id,
        "name": _capitalize_words(meal["strMeal"]),
        "image": meal["strMealThumb"],
        "ingredients": ingredients,
        "ingredient_count": len(ingredients),
        "ingredient_measures": _extract_ingredient_measures(meal),
        "instructions": _extract_instructions(meal),
        "fridge": _fridge_comparison(ingredients, user) if logged_in else None,
        "bookmarked": logged_in and SavedRecipe.objects.filter(category__user=user, recipe_id=recipe_id).exists(),
        "in_saved_meals": logged_in and SavedMeal.objects.filter(
            user=user, status="SAVED", recipe_id=recipe_id
        ).exists(),
    }


def show_recipe_detail(request, recipe_id):
    meal = _lookup_meal(recipe_id)
    if not meal:
        raise Http404("Resep tidak ditemukan")

    recipe = _recipe_detail_data(meal, request.user)
    context = {"recipe_id": recipe_id, "fridge": recipe.pop("fridge"), "recipe": recipe}
    context.update(comment_section_context(request, recipe_id))
    return render(request, "discovery/recipe_detail.html", context)
