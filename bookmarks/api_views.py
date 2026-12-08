from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authentication import TokenAuthentication
from rest_framework.decorators import api_view, authentication_classes
from rest_framework.response import Response
from rest_framework.settings import api_settings

from bookmarks.models import Category, SavedRecipe, default_category
from bookmarks.serializers import (
    CategoryRecipeSearchSerializer,
    CategorySerializer,
    RecipeCategorySerializer,
    RecipeSaveSerializer,
    SavedRecipeSerializer,
)
from bookmarks.views import filter_saved_recipes, set_recipe_categories
from discovery.views import _paginate

BOOKMARK_AUTHENTICATION = (*api_settings.DEFAULT_AUTHENTICATION_CLASSES, TokenAuthentication)


def _user_category(request, pk):
    queryset = Category.objects.filter(user=request.user).annotate(recipe_count=Count("recipes"))
    return get_object_or_404(queryset, pk=pk)


@api_view(["GET", "HEAD", "POST"])
@authentication_classes(BOOKMARK_AUTHENTICATION)
def category_list(request):
    if request.method in ("GET", "HEAD"):
        default_category(request.user)
        categories = Category.objects.filter(user=request.user).annotate(recipe_count=Count("recipes"))
        return Response(CategorySerializer(categories, many=True).data)

    serializer = CategorySerializer(data=request.data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    serializer.save(user=request.user)
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(["GET", "HEAD", "PUT", "PATCH", "DELETE"])
@authentication_classes(BOOKMARK_AUTHENTICATION)
def category_detail(request, pk):
    category = _user_category(request, pk)
    if request.method in ("GET", "HEAD"):
        return Response(CategorySerializer(category).data)

    if category.is_default:
        return Response({"detail": "Default category cannot be changed or deleted."}, status=status.HTTP_400_BAD_REQUEST)

    if request.method == "DELETE":
        category.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    serializer = CategorySerializer(
        category, data=request.data, partial=request.method == "PATCH", context={"request": request},
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(["GET", "HEAD"])
@authentication_classes(BOOKMARK_AUTHENTICATION)
def category_recipes(request, pk):
    category = _user_category(request, pk)
    params = CategoryRecipeSearchSerializer(data=request.query_params)
    params.is_valid(raise_exception=True)
    query = params.validated_data["q"]

    page_obj, page_meta = _paginate(filter_saved_recipes(category, query), params.validated_data["page"])
    return Response({
        "query": query,
        **page_meta,
        "recipes": SavedRecipeSerializer(page_obj.object_list, many=True).data,
    })


@api_view(["DELETE"])
@authentication_classes(BOOKMARK_AUTHENTICATION)
def category_recipe_detail(request, pk, recipe_id):
    category = _user_category(request, pk)
    get_object_or_404(SavedRecipe, category=category, recipe_id=recipe_id).delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET", "HEAD", "PUT"])
@authentication_classes(BOOKMARK_AUTHENTICATION)
def recipe_categories(request, recipe_id):
    if request.method == "PUT":
        serializer = RecipeSaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        bookmarked = set_recipe_categories(request.user, recipe_id, serializer.validated_data["category_ids"])
        if bookmarked is None:
            return Response({"detail": "Recipe not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response({"bookmarked": bookmarked})

    default_category(request.user)
    selected_ids = set(
        SavedRecipe.objects.filter(category__user=request.user, recipe_id=recipe_id)
        .values_list("category_id", flat=True)
    )
    categories = Category.objects.filter(user=request.user)
    return Response(RecipeCategorySerializer(categories, many=True, context={"selected_ids": selected_ids}).data)
