from django.urls import path

from bookmarks import api_views

app_name = "bookmarks_api"

urlpatterns = [
    path("categories/", api_views.category_list, name="category-list"),
    path("categories/<int:pk>/", api_views.category_detail, name="category-detail"),
    path("categories/<int:pk>/recipes/", api_views.category_recipes, name="category-recipes"),
    path(
        "categories/<int:pk>/recipes/<int:recipe_id>/",
        api_views.category_recipe_detail,
        name="category-recipe-detail",
    ),
    path("recipes/<int:recipe_id>/categories/", api_views.recipe_categories, name="recipe-categories"),
]
