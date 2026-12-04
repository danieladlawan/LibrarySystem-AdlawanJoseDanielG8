from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.generic import CreateView, TemplateView, UpdateView
from django.db.models import Q

from .decorators import role_required
from .forms import BookForm, LoginForm, ProfileForm, RegistrationForm
from .models import Book, User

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
    }
    return render(request, "dashboards/librarian.html", context)


@role_required(User.Role.ASSISTANT)
def assistant_dashboard(request):
    return render(request, "dashboards/assistant.html")


@role_required(User.Role.MEMBER)
def member_dashboard(request):
    return render(request, "dashboards/member.html", {"rules": LOAN_RULES.get(request.user.member_type)})


@login_required
def book_list(request):
    query = request.GET.get("q", "").strip()
    books = Book.objects.all()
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
        book.delete()
        messages.success(request, "Book removed from the catalog.")
        return redirect("accounts:book_list")
    return render(request, "catalog/book_confirm_delete.html", {"book": book})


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
