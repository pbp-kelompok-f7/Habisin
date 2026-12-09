from rest_framework import serializers

from discovery.views import MAX_INGREDIENTS


class RecipeSearchSerializer(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, default="", max_length=100)
    ingredient = serializers.ListField(child=serializers.CharField(allow_blank=True), required=False, default=list)
    page = serializers.IntegerField(required=False, min_value=1, default=1)

    def validate_ingredient(self, value):
        return [i.strip() for i in value if i.strip()][:MAX_INGREDIENTS]


class RecipeSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    image = serializers.URLField()
    ingredients = serializers.ListField(child=serializers.CharField())
    ingredient_count = serializers.IntegerField()
    missing = serializers.ListField(child=serializers.CharField(), required=False)
    bookmarked = serializers.BooleanField()


class IngredientMeasureSerializer(serializers.Serializer):
    name = serializers.CharField()
    measure = serializers.CharField(allow_blank=True)


class FridgeComparisonSerializer(serializers.Serializer):
    available = serializers.ListField(child=serializers.CharField())
    missing = serializers.ListField(child=serializers.CharField())
    available_count = serializers.IntegerField()
    total = serializers.IntegerField()
    complete = serializers.BooleanField()
    percent = serializers.IntegerField()


class RecipeDetailSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    image = serializers.URLField()
    ingredients = serializers.ListField(child=serializers.CharField())
    ingredient_count = serializers.IntegerField()
    ingredient_measures = IngredientMeasureSerializer(many=True)
    instructions = serializers.ListField(child=serializers.CharField())
    fridge = FridgeComparisonSerializer(allow_null=True)
    bookmarked = serializers.BooleanField()
    in_saved_meals = serializers.BooleanField()
