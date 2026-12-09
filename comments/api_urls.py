from django.urls import path

from . import api_views

app_name = "comments_api"

urlpatterns = [
    path(
        "recipes/<int:recipe_id>/",
        api_views.RecipeCommentListCreateAPIView.as_view(),
        name="recipe_comments",
    ),
    path(
        "<int:comment_id>/like/",
        api_views.CommentLikeAPIView.as_view(),
        name="toggle_like",
    ),
    path(
        "<int:comment_id>/",
        api_views.CommentDetailAPIView.as_view(),
        name="delete_comment",
    ),
    path(
        "<int:comment_id>/delete/",
        api_views.CommentDetailAPIView.as_view(),
        name="delete_comment_post",
    ),
]
