from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Comment


class RecipeCommentsAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="budi", password="test-password")
        self.other = User.objects.create_user(username="sari", password="test-password")
        self.url = reverse("comments_api:recipe-comments", args=[52772])

    def test_url_path(self):
        self.assertEqual(self.url, "/api/comments/recipes/52772/")

    def test_guest_can_list_comments_of_recipe_only(self):
        Comment.objects.create(recipe_id=52772, user=self.user, content="Enak")
        Comment.objects.create(recipe_id=1, user=self.user, content="Lain")
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        comment = response.data["comments"][0]
        self.assertEqual(comment["content"], "Enak")
        self.assertEqual(comment["username"], "budi")
        self.assertFalse(comment["is_liked"])
        self.assertFalse(comment["is_owner"])

    def test_list_shows_likes_and_ownership_newest_first(self):
        old = Comment.objects.create(recipe_id=52772, user=self.other, content="Lama")
        Comment.objects.create(recipe_id=52772, user=self.user, content="Baru")
        old.likes.add(self.user, self.other)
        self.client.force_authenticate(user=self.user)
        comments = self.client.get(self.url).data["comments"]
        self.assertEqual([c["content"] for c in comments], ["Baru", "Lama"])
        self.assertTrue(comments[0]["is_owner"])
        self.assertEqual(comments[1]["like_count"], 2)
        self.assertTrue(comments[1]["is_liked"])
        self.assertFalse(comments[1]["is_owner"])

    def test_guest_cannot_post(self):
        response = self.client.post(self.url, {"content": "Halo"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(Comment.objects.exists())

    def test_user_can_post_comment(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.post(self.url, {"content": "  Mantap  "}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["content"], "Mantap")
        self.assertEqual(response.data["like_count"], 0)
        self.assertTrue(response.data["is_owner"])
        comment = Comment.objects.get()
        self.assertEqual((comment.recipe_id, comment.user), (52772, self.user))

    def test_blank_or_too_long_comment_is_rejected(self):
        self.client.force_authenticate(user=self.user)
        for content in ["   ", "x" * 1001]:
            response = self.client.post(self.url, {"content": content}, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Comment.objects.exists())

    def test_post_ignores_client_supplied_owner_and_recipe(self):
        self.client.force_authenticate(user=self.user)
        self.client.post(self.url, {"content": "Hai", "recipe_id": 1, "user": self.other.id}, format="json")
        comment = Comment.objects.get()
        self.assertEqual((comment.recipe_id, comment.user), (52772, self.user))
