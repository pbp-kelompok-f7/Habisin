from rest_framework import serializers

from comments.models import Comment


class CommentSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    like_count = serializers.IntegerField(read_only=True, default=0)
    is_liked = serializers.SerializerMethodField()
    is_owner = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = ["id", "recipe_id", "username", "content", "like_count", "is_liked", "is_owner", "created_at"]
        read_only_fields = ["id", "recipe_id", "created_at"]

    def validate_content(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Comment cannot be empty.")
        return value

    def get_is_liked(self, obj):
        return obj.id in self.context.get("liked_ids", set())

    def get_is_owner(self, obj):
        user = self.context["request"].user
        return user.is_authenticated and obj.user_id == user.id
