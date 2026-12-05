from django.http import Http404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from discovery.serializers import RecipeDetailSerializer, RecipeSearchSerializer, RecipeSerializer
from discovery.views import _lookup_meal, _recipe_detail_data, _user_recipe_search


@api_view(["GET", "HEAD"])
def recipe_list(request):
    params = RecipeSearchSerializer(data=request.query_params)
    params.is_valid(raise_exception=True)
    search = params.validated_data

    data = _user_recipe_search(request.user, search["q"].strip(), search["ingredient"], search["page"])
    data["recipes"] = RecipeSerializer(data["recipes"], many=True).data
    return Response(data)


@api_view(["GET", "HEAD"])
@permission_classes([AllowAny])
def recipe_detail(request, recipe_id):
    meal = _lookup_meal(recipe_id)
    if not meal:
        raise Http404("Recipe not found.")
    return Response(RecipeDetailSerializer(_recipe_detail_data(meal, request.user)).data)
