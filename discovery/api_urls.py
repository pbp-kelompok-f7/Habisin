from django.urls import path

from discovery import api_views

app_name = "discovery_api"

urlpatterns = [
    path("recipes/", api_views.recipe_list, name="recipe-list"),
    path("recipes/<int:recipe_id>/", api_views.recipe_detail, name="recipe-detail"),
]
