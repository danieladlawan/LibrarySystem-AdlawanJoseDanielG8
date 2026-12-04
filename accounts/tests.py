import io
import shutil
import tempfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .models import Book, Loan, User

PW = "Str0ng!Pass#2026"
TMP_MEDIA = tempfile.mkdtemp()


def make_user(username, role=User.Role.MEMBER, **extra):
    return User.objects.create_user(
        username=username, email=f"{username}@school.test", password=PW, role=role,
        first_name=username.title(), last_name="Test", **extra,
    )


def reg_data(**over):
    data = {
        "first_name": "Maria", "last_name": "Cruz", "username": "maria", "email": "maria@school.test",
        "member_type": "student", "id_number": "2026-0001", "contact_no": "09171234567",
        "password1": PW, "password2": PW,
    }
    data.update(over)
    return data


class RegistrationTests(TestCase):
    def test_valid_registration_creates_hashed_member(self):
        r = self.client.post(reverse("accounts:register"), reg_data(), follow=True)
        self.assertRedirects(r, reverse("accounts:login"))
        self.assertContains(r, "Account created")
        u = User.objects.get(username="maria")
        self.assertEqual(u.role, User.Role.MEMBER)
        self.assertNotEqual(u.password, PW)
        self.assertTrue(u.password.startswith(("pbkdf2_", "argon2", "bcrypt")))
        self.assertTrue(u.check_password(PW))

    def test_cannot_pick_a_staff_role_at_signup(self):
        self.client.post(reverse("accounts:register"), reg_data(role="librarian"))
        self.assertEqual(User.objects.get(username="maria").role, User.Role.MEMBER)

    def test_required_fields(self):
        r = self.client.post(reverse("accounts:register"), {})
        for f in ("first_name", "last_name", "username", "email", "password1", "password2"):
            self.assertIn(f, r.context["form"].errors)
        self.assertContains(r, "couldn&#x27;t create your account")

    def test_invalid_email(self):
        r = self.client.post(reverse("accounts:register"), reg_data(email="not-an-email"))
        self.assertIn("email", r.context["form"].errors)

    def test_duplicate_username_and_email_case_insensitive(self):
        make_user("maria")
        r = self.client.post(reverse("accounts:register"), reg_data(username="MARIA", email="MARIA@school.test"))
        self.assertIn("username", r.context["form"].errors)
        self.assertIn("email", r.context["form"].errors)

    def test_password_mismatch(self):
        r = self.client.post(reverse("accounts:register"), reg_data(password2="Different!123"))
        self.assertIn("password2", r.context["form"].errors)

    def test_weak_password_rejected(self):
        r = self.client.post(reverse("accounts:register"), reg_data(password1="12345678", password2="12345678"))
        self.assertIn("password2", r.context["form"].errors)

    def test_blank_id_numbers_do_not_collide(self):
        for name in ("a1", "b2"):
            r = self.client.post(reverse("accounts:register"), reg_data(username=name, email=f"{name}@s.test", id_number=""))
            self.assertEqual(r.status_code, 302)
        self.assertEqual(User.objects.filter(id_number__isnull=True).count(), 2)


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.member = make_user("mem")
        self.librarian = make_user("lib", User.Role.LIBRARIAN)
        self.assistant = make_user("asst", User.Role.ASSISTANT)

    def login(self, ident, pw=PW):
        return self.client.post(reverse("accounts:login"), {"username": ident, "password": pw})

    def test_each_role_lands_on_own_dashboard(self):
        self.assertRedirects(self.login("lib"), reverse("accounts:dashboard_librarian"))
        self.client.logout()
        self.assertRedirects(self.login("asst"), reverse("accounts:dashboard_assistant"))
        self.client.logout()
        self.assertRedirects(self.login("mem"), reverse("accounts:dashboard_member"))

    def test_login_with_email(self):
        self.assertRedirects(self.login("mem@school.test"), reverse("accounts:dashboard_member"))

    def test_invalid_credentials_show_error(self):
        r = self.login("mem", "wrong")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Incorrect username/email or password")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_lockout_after_five_failures(self):
        for _ in range(5):
            self.login("mem", "wrong")
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_locked)
        r = self.login("mem", PW)  # correct password still refused while locked
        self.assertContains(r, "locked")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_lock_expires_and_success_resets_counter(self):
        self.member.locked_until = timezone.now() - timedelta(minutes=1)
        self.member.failed_attempts = 3
        self.member.save()
        self.assertRedirects(self.login("mem"), reverse("accounts:dashboard_member"))
        self.member.refresh_from_db()
        self.assertEqual((self.member.failed_attempts, self.member.locked_until), (0, None))

    def test_inactive_account_cannot_log_in(self):
        self.member.is_active = False
        self.member.save()
        r = self.login("mem")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_ends_session(self):
        self.login("mem")
        r = self.client.post(reverse("accounts:logout"), follow=True)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(r, "logged out")
        self.assertRedirects(self.client.get(reverse("accounts:dashboard")), f"{reverse('accounts:login')}?next={reverse('accounts:dashboard')}")

    def test_logout_requires_post(self):
        self.login("mem")
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)

    def test_external_next_is_ignored(self):
        r = self.client.post(reverse("accounts:login") + "?next=https://evil.example/", {"username": "mem", "password": PW})
        self.assertRedirects(r, reverse("accounts:dashboard_member"))


class AccessControlTests(TestCase):
    def setUp(self):
        self.users = {
            "librarian": make_user("lib", User.Role.LIBRARIAN),
            "assistant": make_user("asst", User.Role.ASSISTANT),
            "member": make_user("mem"),
        }

    def test_logged_out_redirected_to_login(self):
        for name in ("dashboard", "dashboard_librarian", "dashboard_assistant", "dashboard_member", "profile", "profile_edit", "password_change"):
            url = reverse(f"accounts:{name}")
            self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}", msg_prefix=name)

    def test_role_cannot_open_other_dashboards(self):
        for role, user in self.users.items():
            self.client.force_login(user)
            for other in self.users:
                r = self.client.get(reverse(f"accounts:dashboard_{other}"))
                self.assertEqual(r.status_code, 200 if other == role else 403, f"{role} -> {other}")

    def test_dashboard_router(self):
        for role, user in self.users.items():
            self.client.force_login(user)
            self.assertRedirects(self.client.get(reverse("accounts:dashboard")), reverse(f"accounts:dashboard_{role}"))

    def test_navigation_matches_role(self):
        self.client.force_login(self.users["librarian"])
        self.assertContains(self.client.get(reverse("accounts:dashboard_librarian")), "Borrowing &amp; returns")
        self.client.force_login(self.users["assistant"])
        r = self.client.get(reverse("accounts:dashboard_assistant"))
        self.assertContains(r, "Authors")
        self.assertNotContains(r, "Overdue list")

    def test_authenticated_user_skips_login_and_register(self):
        self.client.force_login(self.users["member"])
        for name in ("login", "register"):
            self.assertRedirects(self.client.get(reverse(f"accounts:{name}")), reverse("accounts:dashboard_member"))


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class ProfileTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.me = make_user("me", member_type="student")
        self.other = make_user("other")
        self.client.force_login(self.me)

    def image(self, name="p.png", size=(20, 20)):
        buf = io.BytesIO()
        Image.new("RGB", size, "green").save(buf, "PNG")
        return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")

    def post(self, **over):
        data = {"first_name": "Me", "last_name": "Updated", "email": "me@school.test", "contact_no": "0917", "id_number": "", "member_type": "faculty"}
        data.update(over)
        return self.client.post(reverse("accounts:profile_edit"), data, follow=True)

    def test_view_own_profile(self):
        self.assertContains(self.client.get(reverse("accounts:profile")), "me@school.test")

    def test_update_profile(self):
        r = self.post()
        self.assertContains(r, "Profile updated")
        self.me.refresh_from_db()
        self.assertEqual((self.me.last_name, self.me.contact_no, self.me.member_type), ("Updated", "0917", "faculty"))

    def test_only_edits_own_record(self):
        self.post(email="hijack@school.test", last_name="Hijack")
        self.other.refresh_from_db()
        self.assertEqual(self.other.last_name, "Test")
        self.assertEqual(self.other.email, "other@school.test")

    def test_username_and_role_cannot_be_changed(self):
        self.post(username="newname", role="librarian")
        self.me.refresh_from_db()
        self.assertEqual((self.me.username, self.me.role), ("me", User.Role.MEMBER))

    def test_email_must_be_unique(self):
        r = self.post(email="OTHER@school.test")
        self.assertIn("email", r.context["form"].errors)

    def test_photo_upload_replace_and_remove(self):
        self.post(photo=self.image("a.png"))
        self.me.refresh_from_db()
        first = self.me.photo.path
        self.assertTrue(self.me.photo.name.startswith(f"profile_photos/user_{self.me.pk}/"))
        self.post(photo=self.image("b.png"))
        self.me.refresh_from_db()
        import os
        self.assertFalse(os.path.exists(first))
        self.post(remove_photo="on")
        self.me.refresh_from_db()
        self.assertFalse(self.me.photo)

    def test_non_image_rejected(self):
        bad = SimpleUploadedFile("x.png", b"not an image", content_type="image/png")
        self.assertIn("photo", self.post(photo=bad).context["form"].errors)

    def test_staff_profile_hides_member_type(self):
        self.client.force_login(make_user("boss", User.Role.LIBRARIAN))
        self.assertNotContains(self.client.get(reverse("accounts:profile_edit")), 'name="member_type"')

    def test_password_change(self):
        r = self.client.post(reverse("accounts:password_change"), {"old_password": PW, "new_password1": "An0ther!Pass#77", "new_password2": "An0ther!Pass#77"}, follow=True)
        self.assertContains(r, "Password changed")
        self.me.refresh_from_db()
        self.assertTrue(self.me.check_password("An0ther!Pass#77"))


class CreateSuperuserTests(TestCase):
    def test_superuser_is_librarian(self):
        u = User.objects.create_superuser("root", "root@school.test", PW)
        self.assertEqual(u.role, User.Role.LIBRARIAN)


class CatalogTests(TestCase):
    def setUp(self):
        self.member = make_user("catalog_member")
        self.assistant = make_user("catalog_assistant", User.Role.ASSISTANT)
        self.librarian = make_user("catalog_librarian", User.Role.LIBRARIAN)

    def book_data(self, **overrides):
        data = {
            "title": "The Little Prince",
            "author": "Antoine de Saint-Exupery",
            "category": "Fiction",
            "isbn": "9780156012195",
            "published_year": "1943",
            "copies_total": "3",
        }
        data.update(overrides)
        return data

    def test_authenticated_member_can_search_catalog(self):
        Book.objects.create(**self.book_data(isbn="9780156012195", published_year=1943, copies_total=3, created_by=self.assistant))
        self.client.force_login(self.member)
        response = self.client.get(reverse("accounts:book_list"), {"q": "prince"})
        self.assertContains(response, "The Little Prince")
        self.assertNotContains(response, "No books match")

    def test_staff_can_create_update_and_delete_book(self):
        self.client.force_login(self.assistant)
        response = self.client.post(reverse("accounts:book_create"), self.book_data(), follow=True)
        self.assertContains(response, "Book added to the catalog")
        book = Book.objects.get(title="The Little Prince")
        self.assertEqual(book.created_by, self.assistant)
        response = self.client.post(reverse("accounts:book_update", args=[book.pk]), self.book_data(title="Updated title"), follow=True)
        self.assertContains(response, "Book details updated")
        book.refresh_from_db()
        self.assertEqual(book.title, "Updated title")
        response = self.client.post(reverse("accounts:book_delete", args=[book.pk]), follow=True)
        self.assertContains(response, "Book removed from the catalog")
        self.assertFalse(Book.objects.filter(pk=book.pk).exists())

    def test_members_cannot_manage_catalog(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse("accounts:book_create"), self.book_data())
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Book.objects.exists())

    def test_blank_isbn_is_saved(self):
        self.client.force_login(self.librarian)
        response = self.client.post(reverse("accounts:book_create"), self.book_data(isbn=""), follow=True)
        self.assertContains(response, "Book added to the catalog")
        self.assertIsNone(Book.objects.get(title="The Little Prince").isbn)

    def test_invalid_isbn_and_zero_stock_are_rejected(self):
        self.client.force_login(self.librarian)
        response = self.client.post(reverse("accounts:book_create"), self.book_data(isbn="123", copies_total="0"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("isbn", response.context["form"].errors)
        self.assertIn("copies_total", response.context["form"].errors)
        self.assertFalse(Book.objects.exists())

    def test_catalog_requires_login(self):
        response = self.client.get(reverse("accounts:book_list"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('accounts:book_list')}")


class LoanTests(TestCase):
    def setUp(self):
        self.member = make_user("loan_member", member_type="student")
        self.other_member = make_user("other_member", member_type="faculty")
        self.librarian = make_user("loan_librarian", User.Role.LIBRARIAN)
        self.assistant = make_user("loan_assistant", User.Role.ASSISTANT)
        self.book = self.create_book("Borrowing Basics")

    def create_book(self, title, copies=1):
        return Book.objects.create(
            title=title,
            author="A. Author",
            category="Reference",
            copies_total=copies,
            created_by=self.assistant,
        )

    def request_book(self, member=None, book=None):
        self.client.force_login(member or self.member)
        return self.client.post(
            reverse("accounts:loan_request", args=[(book or self.book).pk]),
            {"accepts_rules": "on"},
            follow=True,
        )

    def test_member_request_issue_and_return_end_to_end(self):
        response = self.request_book()
        self.assertContains(response, "Book request submitted")
        loan = Loan.objects.get(member=self.member, book=self.book)
        self.assertEqual(loan.status, Loan.Status.REQUESTED)

        response = self.client.get(reverse("accounts:loan_list"))
        self.assertContains(response, "Borrowing Basics")
        self.assertNotContains(response, "other_member")

        self.client.force_login(self.librarian)
        self.assertContains(self.client.get(reverse("accounts:loan_list")), "Loan_Member Test")
        self.client.post(reverse("accounts:loan_issue", args=[loan.pk]), follow=True)
        loan.refresh_from_db()
        self.assertEqual(loan.status, Loan.Status.ON_LOAN)
        self.assertEqual(loan.issued_by, self.librarian)
        self.assertEqual(loan.due_date, timezone.localdate() + timedelta(days=7))

        self.client.post(reverse("accounts:loan_return", args=[loan.pk]), follow=True)
        loan.refresh_from_db()
        self.assertEqual(loan.status, Loan.Status.RETURNED)
        self.assertEqual(loan.returned_by, self.librarian)
        self.assertIsNotNone(loan.returned_at)

    def test_member_can_cancel_own_pending_request_only(self):
        self.request_book()
        loan = Loan.objects.get(member=self.member, book=self.book)
        preview = self.client.get(reverse("accounts:loan_cancel", args=[loan.pk]))
        self.assertContains(preview, "Cancel your request")
        self.assertTrue(Loan.objects.filter(pk=loan.pk).exists())
        self.client.post(reverse("accounts:loan_cancel", args=[loan.pk]), follow=True)
        self.assertFalse(Loan.objects.filter(pk=loan.pk).exists())

        other_loan = Loan.objects.create(member=self.other_member, book=self.book)
        self.client.force_login(self.member)
        response = self.client.post(reverse("accounts:loan_cancel", args=[other_loan.pk]))
        self.assertEqual(response.status_code, 404)

    def test_only_librarian_can_process_loans(self):
        loan = Loan.objects.create(member=self.member, book=self.book)
        self.client.force_login(self.assistant)
        self.assertEqual(self.client.get(reverse("accounts:loan_list")).status_code, 403)
        self.assertEqual(self.client.post(reverse("accounts:loan_issue", args=[loan.pk])).status_code, 403)
        self.client.force_login(self.member)
        self.assertEqual(self.client.post(reverse("accounts:loan_return", args=[loan.pk])).status_code, 403)

    def test_student_cannot_exceed_three_active_or_pending_requests(self):
        for index in range(3):
            self.request_book(book=self.create_book(f"Limit book {index}"))
        response = self.request_book(book=self.create_book("One too many"))
        self.assertContains(response, "Your member limit is 3 books at a time")
        self.assertEqual(Loan.objects.filter(member=self.member).count(), 3)

    def test_librarian_cannot_issue_more_copies_than_inventory(self):
        second_member = self.other_member
        first = Loan.objects.create(member=self.member, book=self.book)
        second = Loan.objects.create(member=second_member, book=self.book)
        self.client.force_login(self.librarian)
        self.client.post(reverse("accounts:loan_issue", args=[first.pk]))
        response = self.client.post(reverse("accounts:loan_issue", args=[second.pk]), follow=True)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, Loan.Status.ON_LOAN)
        self.assertEqual(second.status, Loan.Status.REQUESTED)
        self.assertContains(response, "No copies are currently available to issue")

    def test_member_cannot_forge_request_for_unavailable_copy(self):
        Loan.objects.create(member=self.other_member, book=self.book, status=Loan.Status.ON_LOAN)
        self.client.force_login(self.member)
        response = self.client.post(
            reverse("accounts:loan_request", args=[self.book.pk]),
            {"accepts_rules": "on"},
            follow=True,
        )
        self.assertContains(response, "No copies are currently available to request")
        self.assertFalse(Loan.objects.filter(member=self.member, book=self.book).exists())

    def test_request_requires_confirmation_and_book_history_prevents_deletion(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse("accounts:loan_request", args=[self.book.pk]), {})
        self.assertEqual(response.status_code, 200)
        self.assertIn("accepts_rules", response.context["form"].errors)
        Loan.objects.create(member=self.member, book=self.book, status=Loan.Status.RETURNED)
        self.client.force_login(self.assistant)
        response = self.client.post(reverse("accounts:book_delete", args=[self.book.pk]), follow=True)
        self.assertContains(response, "has loan history and cannot be removed")
        self.assertTrue(Book.objects.filter(pk=self.book.pk).exists())

    def test_loan_pages_require_login(self):
        book_url = reverse("accounts:loan_request", args=[self.book.pk])
        list_url = reverse("accounts:loan_list")
        self.assertRedirects(self.client.get(book_url), f"{reverse('accounts:login')}?next={book_url}")
        self.assertRedirects(self.client.get(list_url), f"{reverse('accounts:login')}?next={list_url}")

    def test_unknown_book_and_loan_ids_return_404(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("accounts:loan_request", args=[999999])).status_code, 404)
        self.assertEqual(self.client.get(reverse("accounts:loan_cancel", args=[999999])).status_code, 404)
        self.client.force_login(self.librarian)
        self.assertEqual(self.client.post(reverse("accounts:loan_issue", args=[999999])).status_code, 404)

    def test_member_cannot_open_another_members_request(self):
        other_loan = Loan.objects.create(member=self.other_member, book=self.book)
        self.client.force_login(self.member)
        response = self.client.get(reverse("accounts:loan_cancel", args=[other_loan.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Loan.objects.filter(pk=other_loan.pk).exists())
        response = self.client.get(reverse("accounts:loan_list"))
        self.assertNotContains(response, "other_member")


class ErrorPageTests(TestCase):
    def test_unknown_url_uses_the_custom_404_page(self):
        response = self.client.get("/no-such-page/")
        self.assertContains(response, "Page not found", status_code=404)
        self.assertNotContains(response, "Traceback", status_code=404)

    def test_server_error_page_has_no_traceback(self):
        from django.template.loader import render_to_string

        html = render_to_string("500.html")
        self.assertIn("Something went wrong", html)
        self.assertNotIn("Traceback", html)
