from rest_framework import serializers


class CommentCreateSerializer(serializers.Serializer):
    content = serializers.CharField(
        max_length=1000,
        trim_whitespace=True,
        error_messages={
            "blank": "Comment cannot be empty.",
            "required": "Comment cannot be empty.",
            "max_length": "Comment cannot exceed 1000 characters.",
        },
    )

    def validate_content(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Comment cannot be empty.")
        return cleaned
