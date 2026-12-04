from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.home, name="home"),
    path("register/", views.RegisterView.as_view(), name="register"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    path("dashboard/", views.dashboard_redirect, name="dashboard"),
    path("dashboard/librarian/", views.librarian_dashboard, name="dashboard_librarian"),
    path("dashboard/assistant/", views.assistant_dashboard, name="dashboard_assistant"),
    path("dashboard/member/", views.member_dashboard, name="dashboard_member"),
    path("catalog/books/", views.book_list, name="book_list"),
    path("catalog/books/add/", views.book_create, name="book_create"),
    path("catalog/books/<int:pk>/edit/", views.book_update, name="book_update"),
    path("catalog/books/<int:pk>/delete/", views.book_delete, name="book_delete"),
    path("catalog/books/<int:book_pk>/request/", views.loan_request, name="loan_request"),
    path("loans/", views.loan_list, name="loan_list"),
    path("loans/<int:pk>/cancel/", views.loan_cancel, name="loan_cancel"),
    path("loans/<int:pk>/issue/", views.loan_issue, name="loan_issue"),
    path("loans/<int:pk>/decline/", views.loan_decline, name="loan_decline"),
    path("loans/<int:pk>/return/", views.loan_return, name="loan_return"),
    path("profile/", views.ProfileView.as_view(), name="profile"),
    path("profile/edit/", views.ProfileEditView.as_view(), name="profile_edit"),
    path("profile/password/", views.PasswordChangeView.as_view(), name="password_change"),
]
