from django.db.models import Count
from rest_framework import status
from rest_framework.authentication import TokenAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from rest_framework.response import Response
from rest_framework.settings import api_settings

from comments.models import Comment
from comments.serializers import CommentSerializer

COMMENT_AUTHENTICATION = (*api_settings.DEFAULT_AUTHENTICATION_CLASSES, TokenAuthentication)


def _liked_ids(user, recipe_id):
    if not user.is_authenticated:
        return set()
    return set(user.liked_comments.filter(recipe_id=recipe_id).values_list("id", flat=True))


@api_view(["GET", "HEAD", "POST"])
@authentication_classes(COMMENT_AUTHENTICATION)
@permission_classes([IsAuthenticatedOrReadOnly])
def recipe_comments(request, recipe_id):
    context = {"request": request}
    if request.method == "POST":
        serializer = CommentSerializer(data=request.data, context=context)
        serializer.is_valid(raise_exception=True)
        serializer.save(user=request.user, recipe_id=recipe_id)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    comments = (
        Comment.objects.filter(recipe_id=recipe_id)
        .select_related("user")
        .annotate(like_count=Count("likes"))
        .order_by("-created_at")
    )
    context["liked_ids"] = _liked_ids(request.user, recipe_id)
    return Response({
        "count": len(comments),
        "comments": CommentSerializer(comments, many=True, context=context).data,
    })
