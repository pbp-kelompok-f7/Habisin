from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Comment
from .serializers import CommentCreateSerializer
from .templatetags.comment_extras import display_name, inisial, waktu_lalu


def serialize_comment(comment, user=None, is_liked=None):
    authenticated = bool(user and user.is_authenticated)
    if is_liked is None:
        if hasattr(comment, "is_liked"):
            liked = bool(comment.is_liked)
        elif authenticated:
            liked = comment.likes.filter(pk=user.pk).exists()
        else:
            liked = False
    else:
        liked = bool(is_liked)

    like_count = getattr(comment, "like_count", None)
    if like_count is None:
        like_count = comment.likes.count()

    author = comment.user
    return {
        "id": comment.id,
        "recipe_id": comment.recipe_id,
        "user": {
            "id": author.id,
            "username": author.username,
            "display_name": display_name(author),
            "initials": inisial(author),
        },
        "content": comment.content,
        "created_at": comment.created_at.isoformat(),
        "time_ago": waktu_lalu(comment.created_at),
        "like_count": like_count,
        "is_liked": liked,
        "can_delete": authenticated and comment.user_id == user.id,
    }


def _cors_headers():
    return {"Access-Control-Allow-Origin": "*"}


@method_decorator(never_cache, name="dispatch")
class RecipeCommentListCreateAPIView(APIView):
    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated()]

    def get(self, request, recipe_id):
        comments = list(
            Comment.objects.filter(recipe_id=recipe_id)
            .select_related("user")
            .annotate(like_count=Count("likes"))
            .order_by("-created_at", "-id")
        )
        liked_ids = set()
        if request.user.is_authenticated:
            liked_ids = set(
                request.user.liked_comments.filter(recipe_id=recipe_id).values_list("id", flat=True)
            )
        items = [
            serialize_comment(c, user=request.user, is_liked=c.id in liked_ids)
            for c in comments
        ]
        return Response(
            {
                "recipe_id": recipe_id,
                "total": len(items),
                "comments": items,
            },
            headers=_cors_headers(),
        )

    def post(self, request, recipe_id):
        serializer = CommentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        content = serializer.validated_data["content"]

        existing = (
            Comment.objects.filter(recipe_id=recipe_id, user=request.user, content=content)
            .select_related("user")
            .annotate(like_count=Count("likes"))
            .first()
        )
        if existing is not None:
            return Response(
                {
                    "created": False,
                    "comment": serialize_comment(existing, user=request.user),
                },
                status=200,
                headers=_cors_headers(),
            )

        comment = Comment.objects.create(
            recipe_id=recipe_id,
            user=request.user,
            content=content,
        )
        comment.like_count = 0
        return Response(
            {
                "created": True,
                "comment": serialize_comment(comment, user=request.user, is_liked=False),
            },
            status=201,
            headers=_cors_headers(),
        )


@method_decorator(never_cache, name="dispatch")
class CommentLikeAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, comment_id):
        comment = get_object_or_404(Comment.objects.select_related("user"), pk=comment_id)
        if comment.likes.filter(pk=request.user.pk).exists():
            comment.likes.remove(request.user)
            is_liked = False
        else:
            comment.likes.add(request.user)
            is_liked = True
        comment.like_count = comment.likes.count()
        return Response(
            {
                "id": comment.id,
                "recipe_id": comment.recipe_id,
                "is_liked": is_liked,
                "like_count": comment.like_count,
                "comment": serialize_comment(comment, user=request.user, is_liked=is_liked),
            },
            headers=_cors_headers(),
        )


@method_decorator(never_cache, name="dispatch")
class CommentDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, comment_id):
        comment = get_object_or_404(Comment, pk=comment_id, user=request.user)
        recipe_id = comment.recipe_id
        comment.delete()
        return Response(
            {"deleted": comment_id, "recipe_id": recipe_id},
            headers=_cors_headers(),
        )

    def post(self, request, comment_id):
        return self.delete(request, comment_id)
