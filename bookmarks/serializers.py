from rest_framework import serializers

from bookmarks.models import Category, SavedRecipe
from bookmarks.views import MAX_CATEGORIES_PER_USER, MAX_QUERY_LENGTH


class CategorySerializer(serializers.ModelSerializer):
    recipe_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Category
        fields = ["id", "name", "is_default", "recipe_count"]
        read_only_fields = ["id", "is_default"]

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Category name cannot be empty.")
        duplicates = Category.objects.filter(user=self.context["request"].user, name__iexact=value)
        if self.instance is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError("A category with this name already exists.")
        return value

    def validate(self, attrs):
        if self.instance is None:
            count = Category.objects.filter(user=self.context["request"].user).count()
            if count >= MAX_CATEGORIES_PER_USER:
                raise serializers.ValidationError(
                    {"name": f"You can only create up to {MAX_CATEGORIES_PER_USER} categories."}
                )
        return attrs


class SavedRecipeSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source="recipe_id", read_only=True)
    ingredient_count = serializers.SerializerMethodField()

    class Meta:
        model = SavedRecipe
        fields = ["id", "name", "image", "ingredients", "ingredient_count"]
        read_only_fields = fields

    def get_ingredient_count(self, obj):
        return len(obj.ingredients)


class RecipeCategorySerializer(serializers.ModelSerializer):
    selected = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = ["id", "name", "is_default", "selected"]
        read_only_fields = fields

    def get_selected(self, obj):
        return obj.id in self.context.get("selected_ids", set())


class RecipeSaveSerializer(serializers.Serializer):
    category_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=True)


class CategoryRecipeSearchSerializer(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, default="")
    page = serializers.IntegerField(required=False, min_value=1, default=1)

    def validate_q(self, value):
        return value.strip()[:MAX_QUERY_LENGTH]
