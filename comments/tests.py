from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import Comment


class CommentsAPITests(TestCase):
    recipe_id = 52772

    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.alice = users.create_user(
            username="alice",
            email="alice@example.org",
            password="test-password",
            first_name="Alice",
            last_name="Putri",
        )
        cls.bob = users.create_user(
            username="bob",
            email="bob@example.org",
            password="test-password",
        )

    def authenticated(self, user):
        client = APIClient()
        res = client.post(
            "/api/auth/login/",
            {"email": user.email, "password": "test-password"},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        client.credentials(HTTP_AUTHORIZATION=f"Token {res.json()['token']}")
        return client

    def list_url(self, recipe_id=recipe_id):
        return f"/api/comments/recipes/{recipe_id}/"

    def like_url(self, comment_id):
        return f"/api/comments/{comment_id}/like/"

    def delete_url(self, comment_id):
        return f"/api/comments/{comment_id}/"

    def test_guest_can_list_comments_but_cannot_mutate(self):
        comment = Comment.objects.create(
            recipe_id=self.recipe_id,
            user=self.alice,
            content="Tambah sedikit jeruk nipis biar segar!",
        )
        comment.likes.add(self.bob)

        guest = APIClient()
        response = guest.get(self.list_url())
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["recipe_id"], self.recipe_id)
        self.assertEqual(data["total"], 1)
        item = data["comments"][0]
        self.assertEqual(item["id"], comment.id)
        self.assertEqual(item["user"]["display_name"], "Alice Putri")
        self.assertEqual(item["user"]["initials"], "AP")
        self.assertEqual(item["like_count"], 1)
        self.assertFalse(item["is_liked"])
        self.assertFalse(item["can_delete"])

        self.assertEqual(
            guest.post(self.list_url(), {"content": "Halo"}, format="json").status_code,
            401,
        )
        self.assertEqual(guest.post(self.like_url(comment.id)).status_code, 401)
        self.assertEqual(guest.delete(self.delete_url(comment.id)).status_code, 401)

    def test_authenticated_user_can_create_and_deduplicate_comments(self):
        client = self.authenticated(self.alice)
        created = client.post(
            self.list_url(),
            {"content": "  Enak banget pakai sisa ayam kemarin!  "},
            format="json",
        )
        self.assertEqual(created.status_code, 201)
        body = created.json()
        self.assertTrue(body["created"])
        self.assertEqual(body["comment"]["content"], "Enak banget pakai sisa ayam kemarin!")
        self.assertTrue(body["comment"]["can_delete"])
        self.assertEqual(Comment.objects.count(), 1)

        duplicate = client.post(
            self.list_url(),
            {"content": "Enak banget pakai sisa ayam kemarin!"},
            format="json",
        )
        self.assertEqual(duplicate.status_code, 200)
        self.assertFalse(duplicate.json()["created"])
        self.assertEqual(Comment.objects.count(), 1)

    def test_empty_or_too_long_comment_is_rejected(self):
        client = self.authenticated(self.alice)
        for bad in ("", "   ", "a" * 1001):
            with self.subTest(bad=bad[:10]):
                res = client.post(self.list_url(), {"content": bad}, format="json")
                self.assertEqual(res.status_code, 400)
        self.assertEqual(Comment.objects.count(), 0)

    def test_toggle_like_and_ownership_delete(self):
        comment = Comment.objects.create(
            recipe_id=self.recipe_id,
            user=self.alice,
            content="Tips: tumis bawang putih sampai harum dulu.",
        )
        bob_client = self.authenticated(self.bob)
        alice_client = self.authenticated(self.alice)

        liked = bob_client.post(self.like_url(comment.id))
        self.assertEqual(liked.status_code, 200)
        self.assertTrue(liked.json()["is_liked"])
        self.assertEqual(liked.json()["like_count"], 1)

        bob_list = bob_client.get(self.list_url()).json()["comments"][0]
        self.assertTrue(bob_list["is_liked"])
        self.assertFalse(bob_list["can_delete"])

        unliked = bob_client.post(self.like_url(comment.id))
        self.assertEqual(unliked.status_code, 200)
        self.assertFalse(unliked.json()["is_liked"])
        self.assertEqual(unliked.json()["like_count"], 0)

        # Bob cannot delete Alice's comment
        self.assertEqual(bob_client.delete(self.delete_url(comment.id)).status_code, 404)
        self.assertTrue(Comment.objects.filter(pk=comment.id).exists())

        # Alice can delete her own comment
        deleted = alice_client.delete(self.delete_url(comment.id))
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.json()["deleted"], comment.id)
        self.assertFalse(Comment.objects.filter(pk=comment.id).exists())
