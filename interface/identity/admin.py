from django.contrib import admin

from .models import OAuthToken, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    exclude = ["password", "totp_secret"]
    list_display = [
        "email",
        "first_name",
        "last_name",
        "role",
        "status",
        "is_active",
        "is_verified",
        "created_at",
    ]
    list_filter = ["role", "status", "is_active", "is_verified"]
    search_fields = ["email", "first_name", "last_name"]


@admin.register(OAuthToken)
class OAuthTokenAdmin(admin.ModelAdmin):
    exclude = [
        "encrypted_access_token",
        "encrypted_refresh_token",
        "dek_encrypted",
    ]
    list_display = ["user", "provider", "provider_user_id", "expires_at"]
    list_filter = ["provider"]
