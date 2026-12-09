from django.urls import path

from comments import api_views

app_name = "comments_api"

urlpatterns = [
    path("recipes/<int:recipe_id>/", api_views.recipe_comments, name="recipe-comments"),
]
