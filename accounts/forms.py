from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.timesince import timeuntil

from .models import Book, Loan

User = get_user_model()
MAX_PHOTO_BYTES = 2 * 1024 * 1024


class RegistrationForm(UserCreationForm):
    """Public sign-up. Always creates a Member; staff accounts are created by the Librarian."""

    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField(max_length=254)
    member_type = forms.ChoiceField(choices=User.MemberType.choices, label="I am a")

    class Meta:
        model = User
        fields = ("first_name", "last_name", "username", "email", "member_type", "id_number", "contact_no")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("id_number", "contact_no"):
            self.fields[name].required = False
        self.fields["password1"].help_text = "At least 8 characters. Avoid common or all-number passwords."
        self.fields["username"].help_text = "Letters, numbers and @/./+/-/_ only."

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists. Try logging in instead.")
        return email

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("This username is taken. Choose a different one.")
        return username

    def save(self, commit=True):
        user = super().save(commit=False)  # password is hashed by UserCreationForm
        user.role = User.Role.MEMBER
        if commit:
            user.save()
        return user


class LoginForm(AuthenticationForm):
    username = forms.CharField(label="Username or email", widget=forms.TextInput(attrs={"autofocus": True}))
    error_messages = {
        "invalid_login": "Incorrect username/email or password. Check both and try again.",
        "inactive": "This account is disabled. Ask the librarian to reactivate it.",
    }

    def clean(self):
        identifier = self.cleaned_data.get("username")
        user = None
        if identifier:
            from django.db.models import Q

            user = User.objects.filter(Q(username__iexact=identifier) | Q(email__iexact=identifier)).first()
        if user and user.is_locked:
            raise ValidationError(
                f"Too many failed attempts. This account is locked for another {timeuntil(user.locked_until, timezone.now())}.",
                code="locked",
            )
        try:
            return super().clean()
        except ValidationError:
            if user and user.is_active:
                user.register_failed_login()
            raise


class ProfileForm(forms.ModelForm):
    remove_photo = forms.BooleanField(required=False, label="Remove current photo")

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "contact_no", "id_number", "member_type", "photo")
        widgets = {"photo": forms.FileInput(attrs={"accept": "image/*"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        if not self.instance.is_member:
            del self.fields["member_type"]
        else:
            self.fields["member_type"].required = True
            self.fields["member_type"].choices = User.MemberType.choices
        self.fields["photo"].help_text = "JPG or PNG, up to 2 MB."
        if not self.instance.photo:
            del self.fields["remove_photo"]

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Another account already uses this email.")
        return email

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if photo and hasattr(photo, "size") and photo.size > MAX_PHOTO_BYTES:
            raise ValidationError("Photo is larger than 2 MB. Choose a smaller image.")
        return photo

    def clean(self):
        data = super().clean()
        if data.get("remove_photo") and "photo" not in self.files:
            data["photo"] = False  # tells Django to clear the file field
        return data

    def save(self, commit=True):
        old = self.initial.get("photo")
        user = super().save(commit=commit)
        new_name = user.photo.name if user.photo else None
        if commit and old and old.name != new_name:
            old.storage.delete(old.name)  # remove the replaced file from disk
        return user


class BookForm(forms.ModelForm):
    class Meta:
        model = Book
        fields = ("title", "author", "category", "isbn", "published_year", "copies_total")
        widgets = {
            "published_year": forms.NumberInput(attrs={"min": 1000, "max": 2100}),
            "copies_total": forms.NumberInput(attrs={"min": 1}),
        }

    def clean_isbn(self):
        isbn = self.cleaned_data.get("isbn") or ""
        normalized = isbn.replace("-", "").replace(" ", "").upper()
        if not normalized:
            return None
        if len(normalized) == 10 and (normalized[:9].isdigit() and (normalized[9].isdigit() or normalized[9] == "X")):
            valid = sum((10 - index) * (10 if char == "X" else int(char)) for index, char in enumerate(normalized)) % 11 == 0
        elif len(normalized) == 13 and normalized.isdigit():
            valid = sum(int(char) * (1 if index % 2 == 0 else 3) for index, char in enumerate(normalized)) % 10 == 0
        else:
            valid = False
        if not valid:
            raise ValidationError("Enter a valid ISBN-10 or ISBN-13, or leave this field blank.")
        return normalized

    def clean_published_year(self):
        year = self.cleaned_data.get("published_year")
        if year is not None and not 1000 <= year <= 2100:
            raise ValidationError("Enter a year from 1000 through 2100.")
        return year

    def clean_copies_total(self):
        copies_total = self.cleaned_data["copies_total"]
        if self.instance.pk and copies_total < Loan.objects.filter(
            book=self.instance, status=Loan.Status.ON_LOAN
        ).count():
            raise ValidationError("Total copies cannot be lower than the number currently on loan.")
        return copies_total


class LoanRequestForm(forms.Form):
    accepts_rules = forms.BooleanField(
        label="I understand my member loan limit and must return issued books by their due date."
    )
