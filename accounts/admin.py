from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Book, User


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "category", "isbn", "copies_total", "created_by")
    search_fields = ("title", "author", "category", "isbn")
    list_filter = ("category",)


@admin.register(User)
class LibraryUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "member_type", "is_active", "locked_until")
    list_filter = ("role", "member_type", "is_active")
    search_fields = ("username", "email", "first_name", "last_name", "id_number")
    fieldsets = UserAdmin.fieldsets + (
        ("Library", {"fields": ("role", "member_type", "id_number", "contact_no", "photo", "failed_attempts", "locked_until")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Library", {"fields": ("email", "role", "member_type", "id_number", "contact_no")}),
    )
