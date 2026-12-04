from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import Book, User

DEMO = [
    {"username": "librarian", "email": "librarian@school.test", "first_name": "Lia", "last_name": "Librarian",
     "role": User.Role.LIBRARIAN, "is_staff": True, "is_superuser": True},
    {"username": "assistant", "email": "assistant@school.test", "first_name": "Ari", "last_name": "Assistant",
     "role": User.Role.ASSISTANT, "is_staff": False, "is_superuser": False},
    {"username": "maria", "email": "maria@school.test", "first_name": "Maria", "last_name": "Cruz",
     "role": User.Role.MEMBER, "member_type": User.MemberType.STUDENT, "id_number": "2026-0001",
     "contact_no": "09171234567", "is_staff": False, "is_superuser": False},
]


class Command(BaseCommand):
    help = "Create a demo Librarian and Library Assistant account (for development only)."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="ChangeMe#2026", help="Password for the demo accounts.")

    @transaction.atomic
    def handle(self, *args, **options):
        for data in DEMO:
            user, created = User.objects.get_or_create(username=data["username"], defaults=data)
            if created:
                user.set_password(options["password"])
                user.save()
            self.stdout.write(f"{'Created' if created else 'Exists '}: {user.username} ({user.get_role_display()})")
        self.stdout.write(self.style.WARNING("Change these passwords before any real use."))
        if not Book.objects.filter(isbn="9780156012195").exists():
            assistant = User.objects.get(username="assistant")
            Book.objects.create(
                title="The Little Prince",
                author="Antoine de Saint-Exupery",
                category="Fiction",
                isbn="9780156012195",
                published_year=1943,
                copies_total=2,
                created_by=assistant,
            )
            self.stdout.write("Created sample book: The Little Prince")
