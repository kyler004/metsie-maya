"""Break-glass Django Admin registrations for User and read-only AuditLog."""

from django.contrib import admin

from apps.accounts.models import User
from apps.core.models import AuditLog


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "role",
        "hospital_id",
        "display_name",
        "mfa_enabled",
        "is_active",
        "created_at",
    )
    list_filter = ("role", "is_active", "mfa_enabled", "preferred_locale")
    search_fields = ("id", "display_name")
    readonly_fields = (
        "id",
        "phone_enc",
        "phone_bidx",
        "email_enc",
        "email_bidx",
        "totp_secret_enc",
        "last_login",
        "created_at",
        "updated_at",
    )
    exclude = ("password",)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "action",
        "actor_role",
        "actor_id",
        "hospital_id",
        "correlation_id",
        "created_at",
    )
    list_filter = ("action", "actor_role")
    readonly_fields = (
        "id",
        "actor_id",
        "actor_role",
        "hospital_id",
        "action",
        "target_type",
        "target_id",
        "metadata_json",
        "ip_hash",
        "correlation_id",
        "created_at",
    )

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False
