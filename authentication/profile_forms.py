from django import forms
from django.contrib.auth import get_user_model

from .models import Profile

User = get_user_model()

MAX_PHOTO_BYTES = 2 * 1024 * 1024
PHOTO_EXTENSIONS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


class ProfileForm(forms.Form):
    name = forms.CharField(max_length=60, error_messages={
        "required": "Please enter your name.",
        "max_length": "Name must be 60 characters or fewer.",
    })
    email = forms.EmailField(required=False, error_messages={
        "invalid": "Please enter a valid email address.",
    })
    photo = forms.ImageField(
        required=False,
        widget=forms.FileInput,
        error_messages={"invalid_image": "Please upload a valid image (JPG, PNG, or WEBP)."},
    )
    remove_photo = forms.BooleanField(required=False)

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if not name:
            raise forms.ValidationError("Please enter your name.")
        return name

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if not email:
            return ""
        qs = User.objects.filter(email__iexact=email)
        if self.user is not None:
            qs = qs.exclude(pk=self.user.pk)
        if qs.exists():
            raise forms.ValidationError("This email is already registered.")
        return email

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if not photo:
            return None
        if photo.size > MAX_PHOTO_BYTES:
            raise forms.ValidationError("Photo must be 2 MB or smaller.")
        fmt = getattr(getattr(photo, "image", None), "format", None)
        if fmt not in PHOTO_EXTENSIONS:
            raise forms.ValidationError("Photo must be a JPG, PNG, or WEBP image.")
        photo.name = f"photo.{PHOTO_EXTENSIONS[fmt]}"
        return photo

    def save(self, user):
        data = self.cleaned_data
        user.first_name = data["name"]
        user.last_name = ""
        update_fields = ["first_name", "last_name"]
        if data.get("email"):
            user.email = data["email"]
            update_fields.append("email")
        user.save(update_fields=update_fields)

        photo, remove = data.get("photo"), data.get("remove_photo")
        if photo or remove:
            profile, _ = Profile.objects.get_or_create(user=user)
            if photo:
                profile.replace_photo(photo)
            else:
                profile.remove_photo()
        return user


class ForgotPasswordForm(forms.Form):
    email = forms.EmailField(error_messages={
        "required": "Please enter your email.",
        "invalid": "Please enter a valid email address.",
    })
    new_password = forms.CharField(min_length=8, error_messages={
        "required": "Please enter a new password.",
        "min_length": "Password must be at least 8 characters.",
    })
    confirm_password = forms.CharField(error_messages={
        "required": "Please confirm your new password.",
    })

    def clean(self):
        data = super().clean()
        email = (data.get("email") or "").strip().lower()
        new_pw = data.get("new_password")
        confirm_pw = data.get("confirm_password")

        if email:
            user = User.objects.filter(email__iexact=email).first()
            if user is None:
                self.add_error("email", "No account found with this email.")
            else:
                data["user"] = user

        if new_pw and confirm_pw and new_pw != confirm_pw:
            self.add_error("confirm_password", "Passwords do not match.")

        return data

    def save(self):
        user = self.cleaned_data["user"]
        user.set_password(self.cleaned_data["new_password"])
        user.save(update_fields=["password"])
        return user