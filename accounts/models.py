from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.core.validators import MinValueValidator


def profile_photo_path(instance, filename):
    return f"profile_photos/user_{instance.pk}/{filename}"


class AccountManager(UserManager):
    """`createsuperuser` makes a Librarian, since the Librarian is the system owner."""

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", "librarian")
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        LIBRARIAN = "librarian", "Librarian"
        ASSISTANT = "assistant", "Library assistant"
        MEMBER = "member", "Member"

    class MemberType(models.TextChoices):
        STUDENT = "student", "Student"
        FACULTY = "faculty", "Faculty"
        STAFF = "staff", "Campus staff"

    email = models.EmailField("email address", unique=True)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MEMBER)
    id_number = models.CharField("school ID number", max_length=20, unique=True, null=True, blank=True)
    member_type = models.CharField(max_length=10, choices=MemberType.choices, blank=True)
    contact_no = models.CharField("contact number", max_length=20, blank=True)
    photo = models.ImageField(upload_to=profile_photo_path, blank=True)

    # Login lockout (BR-03)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    objects = AccountManager()

    class Meta:
        ordering = ["username"]

    # --- role helpers -------------------------------------------------
    @property
    def is_librarian(self):
        return self.role == self.Role.LIBRARIAN

    @property
    def is_assistant(self):
        return self.role == self.Role.ASSISTANT

    @property
    def is_member(self):
        return self.role == self.Role.MEMBER

    @property
    def dashboard_url(self):
        return reverse(f"accounts:dashboard_{self.role}")

    @property
    def display_name(self):
        return self.get_full_name() or self.username

    # --- lockout helpers ----------------------------------------------
    @property
    def is_locked(self):
        return bool(self.locked_until and self.locked_until > timezone.now())

    def register_failed_login(self):
        self.failed_attempts += 1
        if self.failed_attempts >= settings.MAX_FAILED_LOGINS:
            self.locked_until = timezone.now() + timedelta(minutes=settings.LOCKOUT_MINUTES)
            self.failed_attempts = 0
        self.save(update_fields=["failed_attempts", "locked_until"])

    def reset_failed_logins(self):
        if self.failed_attempts or self.locked_until:
            self.failed_attempts = 0
            self.locked_until = None
            self.save(update_fields=["failed_attempts", "locked_until"])

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"


class Book(models.Model):
    title = models.CharField(max_length=200)
    author = models.CharField(max_length=160)
    category = models.CharField(max_length=80)
    isbn = models.CharField(max_length=17, unique=True, null=True, blank=True)
    published_year = models.PositiveSmallIntegerField(null=True, blank=True)
    copies_total = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="books_created")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title", "author"]

    def __str__(self):
        return f"{self.title} by {self.author}"
