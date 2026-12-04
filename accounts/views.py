from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count, ExpressionWrapper, F, IntegerField, Q
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, TemplateView, UpdateView

from .decorators import role_required
from .forms import BookForm, LoanRequestForm, LoginForm, ProfileForm, RegistrationForm
from .models import Book, Loan, User

# Interim copy of the member_type seed data (SDD BR-11, BR-14). Phase 2 reads it from the member_type table.
LOAN_RULES = {
    "student": {"label": "Student", "max_loans": 3, "days": 7},
    "faculty": {"label": "Faculty", "max_loans": 5, "days": 14},
    "staff": {"label": "Campus staff", "max_loans": 3, "days": 7},
}


def home(request):
    if request.user.is_authenticated:
        return redirect(request.user.dashboard_url)
    return render(request, "home.html")


class RegisterView(CreateView):
    form_class = RegistrationForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("accounts:login")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect(request.user.dashboard_url)
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Account created. Log in to continue.")
        return response

    def form_invalid(self, form):
        messages.error(self.request, "We couldn't create your account. Fix the highlighted fields.")
        return super().form_invalid(form)


class LoginView(auth_views.LoginView):
    authentication_form = LoginForm
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        form.get_user().reset_failed_logins()
        messages.success(self.request, f"Welcome back, {form.get_user().display_name}.")
        return response

    def get_success_url(self):
        # Honour ?next= when it is safe, otherwise go to the role's own dashboard.
        url = self.get_redirect_url()
        return url or self.request.user.dashboard_url


class LogoutView(auth_views.LogoutView):
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        messages.success(request, "You have been logged out.")
        return response


@login_required
def dashboard_redirect(request):
    return redirect(request.user.dashboard_url)


@role_required(User.Role.LIBRARIAN)
def librarian_dashboard(request):
    context = {
        "staff_count": User.objects.exclude(role=User.Role.MEMBER).filter(is_active=True).count(),
        "member_count": User.objects.filter(role=User.Role.MEMBER).count(),
        "disabled_count": User.objects.filter(is_active=False).count(),
        "pending_loan_count": Loan.objects.filter(status=Loan.Status.REQUESTED).count(),
    }
    return render(request, "dashboards/librarian.html", context)


@role_required(User.Role.ASSISTANT)
def assistant_dashboard(request):
    return render(request, "dashboards/assistant.html")


@role_required(User.Role.MEMBER)
def member_dashboard(request):
    context = {
        "rules": LOAN_RULES.get(request.user.member_type),
        "active_loan_count": Loan.objects.filter(member=request.user, status=Loan.Status.ON_LOAN).count(),
        "pending_loan_count": Loan.objects.filter(member=request.user, status=Loan.Status.REQUESTED).count(),
    }
    return render(request, "dashboards/member.html", context)


@login_required
def book_list(request):
    query = request.GET.get("q", "").strip()
    books = Book.objects.annotate(
        on_loan_count=Count("loans", filter=Q(loans__status=Loan.Status.ON_LOAN))
    ).annotate(
        available_copies=ExpressionWrapper(
            F("copies_total") - F("on_loan_count"), output_field=IntegerField()
        )
    )
    if query:
        books = books.filter(
            Q(title__icontains=query) | Q(author__icontains=query) | Q(category__icontains=query) | Q(isbn__icontains=query)
        )
    return render(request, "catalog/book_list.html", {"books": books, "query": query})


@role_required(User.Role.LIBRARIAN, User.Role.ASSISTANT)
def book_create(request):
    form = BookForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        book = form.save(commit=False)
        book.created_by = request.user
        book.save()
        messages.success(request, "Book added to the catalog.")
        return redirect("accounts:book_list")
    return render(request, "catalog/book_form.html", {"form": form, "heading": "Add a book"})


@role_required(User.Role.LIBRARIAN, User.Role.ASSISTANT)
def book_update(request, pk):
    book = get_object_or_404(Book, pk=pk)
    form = BookForm(request.POST or None, instance=book)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Book details updated.")
        return redirect("accounts:book_list")
    return render(request, "catalog/book_form.html", {"form": form, "heading": "Edit book", "book": book})


@role_required(User.Role.LIBRARIAN, User.Role.ASSISTANT)
def book_delete(request, pk):
    book = get_object_or_404(Book, pk=pk)
    if request.method == "POST":
        if book.loans.exists():
            messages.error(request, "This book has loan history and cannot be removed. Set its copy count instead.")
            return redirect("accounts:book_list")
        book.delete()
        messages.success(request, "Book removed from the catalog.")
        return redirect("accounts:book_list")
    return render(request, "catalog/book_confirm_delete.html", {"book": book})


@role_required(User.Role.MEMBER)
def loan_request(request, book_pk):
    book = get_object_or_404(Book, pk=book_pk)
    form = LoanRequestForm(request.POST if request.method == "POST" else None)
    rules = LOAN_RULES.get(request.user.member_type)
    if request.method == "POST" and form.is_valid():
        if not rules:
            messages.error(request, "Choose your member type in your profile before requesting a book.")
            return redirect("accounts:book_list")
        try:
            with transaction.atomic():
                member = User.objects.select_for_update().get(pk=request.user.pk)
                locked_book = Book.objects.select_for_update().get(pk=book.pk)
                current_count = Loan.objects.filter(
                    member=member,
                    status__in=[Loan.Status.REQUESTED, Loan.Status.ON_LOAN],
                ).count()
                checked_out = Loan.objects.filter(book=locked_book, status=Loan.Status.ON_LOAN).count()
                if locked_book.copies_total - checked_out <= 0:
                    messages.error(request, "No copies are currently available to request.")
                elif current_count >= rules["max_loans"]:
                    messages.error(request, f"Your member limit is {rules['max_loans']} books at a time.")
                elif Loan.objects.filter(
                    member=member,
                    book=locked_book,
                    status__in=[Loan.Status.REQUESTED, Loan.Status.ON_LOAN],
                ).exists():
                    messages.error(request, "You already have an active request or loan for this book.")
                else:
                    Loan.objects.create(member=member, book=locked_book)
                    messages.success(request, "Book request submitted. A librarian must approve it before checkout.")
        except IntegrityError:
            messages.error(request, "You already have an active request or loan for this book.")
        return redirect("accounts:loan_list")
    available_copies = book.copies_total - Loan.objects.filter(book=book, status=Loan.Status.ON_LOAN).count()
    return render(
        request,
        "loans/loan_request.html",
        {"book": book, "form": form, "rules": rules, "available_copies": available_copies},
    )


@login_required
def loan_list(request):
    if request.user.is_librarian:
        loans = Loan.objects.select_related("book", "member", "issued_by", "returned_by")
        heading = "Borrowing and returns"
    elif request.user.is_member:
        loans = Loan.objects.filter(member=request.user).select_related("book", "issued_by", "returned_by")
        heading = "My loans"
    else:
        raise PermissionDenied
    return render(request, "loans/loan_list.html", {"loans": loans, "heading": heading})


@role_required(User.Role.MEMBER)
def loan_cancel(request, pk):
    loan = get_object_or_404(Loan, pk=pk, member=request.user, status=Loan.Status.REQUESTED)
    if request.method == "POST":
        loan.delete()
        messages.success(request, "Pending request canceled.")
        return redirect("accounts:loan_list")
    return render(request, "loans/loan_confirm_cancel.html", {"loan": loan})


@role_required(User.Role.LIBRARIAN)
def loan_issue(request, pk):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    with transaction.atomic():
        loan = get_object_or_404(Loan.objects.select_for_update(), pk=pk, status=Loan.Status.REQUESTED)
        member = User.objects.select_for_update().get(pk=loan.member_id)
        book = Book.objects.select_for_update().get(pk=loan.book_id)
        rules = LOAN_RULES.get(member.member_type)
        active_count = Loan.objects.filter(member=member, status=Loan.Status.ON_LOAN).count()
        available_copies = book.copies_total - Loan.objects.filter(book=book, status=Loan.Status.ON_LOAN).count()
        if not rules:
            messages.error(request, "This member needs a valid member type before checkout.")
        elif active_count >= rules["max_loans"]:
            messages.error(request, f"The member has reached the {rules['max_loans']}-book limit.")
        elif available_copies <= 0:
            messages.error(request, "No copies are currently available to issue.")
        else:
            loan.status = Loan.Status.ON_LOAN
            loan.issued_at = timezone.now()
            loan.due_date = timezone.localdate() + timedelta(days=rules["days"])
            loan.issued_by = request.user
            loan.save(update_fields=["status", "issued_at", "due_date", "issued_by"])
            messages.success(request, f"Checked out to {member.display_name}; due {loan.due_date:%b %d, %Y}.")
    return redirect("accounts:loan_list")


@role_required(User.Role.LIBRARIAN)
def loan_decline(request, pk):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    with transaction.atomic():
        loan = get_object_or_404(Loan.objects.select_for_update(), pk=pk, status=Loan.Status.REQUESTED)
        loan.status = Loan.Status.DECLINED
        loan.save(update_fields=["status"])
    messages.success(request, "Book request declined.")
    return redirect("accounts:loan_list")


@role_required(User.Role.LIBRARIAN)
def loan_return(request, pk):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    with transaction.atomic():
        loan = get_object_or_404(Loan.objects.select_for_update(), pk=pk, status=Loan.Status.ON_LOAN)
        loan.status = Loan.Status.RETURNED
        loan.returned_at = timezone.now()
        loan.returned_by = request.user
        loan.save(update_fields=["status", "returned_at", "returned_by"])
    messages.success(request, f"{loan.book.title} marked as returned.")
    return redirect("accounts:loan_list")


class ProfileView(LoginRequiredMixin, TemplateView):
    template_name = "accounts/profile.html"


class ProfileEditView(LoginRequiredMixin, UpdateView):
    form_class = ProfileForm
    template_name = "accounts/profile_edit.html"
    success_url = reverse_lazy("accounts:profile")

    def get_object(self, queryset=None):
        return self.request.user  # no pk in the URL, so nobody can edit another person's profile

    def form_valid(self, form):
        messages.success(self.request, "Profile updated.")
        return super().form_valid(form)

    def form_invalid(self, form):
        messages.error(self.request, "Your changes weren't saved. Fix the highlighted fields.")
        return super().form_invalid(form)


class PasswordChangeView(LoginRequiredMixin, auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:profile")

    def form_valid(self, form):
        messages.success(self.request, "Password changed.")
        return super().form_valid(form)
