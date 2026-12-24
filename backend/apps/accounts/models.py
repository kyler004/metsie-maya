"""Custom User, OtpChallenge, and RefreshToken models for Metsié-Maya."""

from __future__ import annotations

import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.db.models import Q

from apps.core.crypto import (
    blind_index,
    decrypt_value,
    encrypt_value,
    normalize_email,
    normalize_phone_e164,
)


class UserRole(models.TextChoices):
    DONOR = "DONOR", "Donor"
    HOSPITAL_STAFF = "HOSPITAL_STAFF", "Hospital Staff"
    PLATFORM_ADMIN = "PLATFORM_ADMIN", "Platform Admin"


class LocaleChoice(models.TextChoices):
    FR = "fr", "Français"
    EN = "en", "English"


class OtpPurpose(models.TextChoices):
    DONOR_LOGIN = "DONOR_LOGIN", "Donor Login"
    FAMILY_TICKET = "FAMILY_TICKET", "Family Ticket"


class UserManager(BaseUserManager["User"]):
    """Manager enforcing encrypted PII and HMAC blind indexes for all user accounts."""

    def create_donor(
        self,
        *,
        phone: str,
        display_name: str = "",
        preferred_locale: str = LocaleChoice.FR,
        **extra_fields,
    ) -> User:
        normalized = normalize_phone_e164(phone)
        user = self.model(
            role=UserRole.DONOR,
            display_name=display_name[:120],
            preferred_locale=preferred_locale,
            phone_enc=encrypt_value(normalized, aad="users.phone"),
            phone_bidx=blind_index(normalized, purpose="phone"),
            is_staff=False,
            is_superuser=False,
            **extra_fields,
        )
        user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_staff_user(
        self,
        *,
        email: str,
        password: str,
        role: str = UserRole.HOSPITAL_STAFF,
        hospital_id: uuid.UUID | None = None,
        display_name: str = "",
        preferred_locale: str = LocaleChoice.FR,
        **extra_fields,
    ) -> User:
        if role not in {UserRole.HOSPITAL_STAFF, UserRole.PLATFORM_ADMIN}:
            raise ValueError("Staff users must have role HOSPITAL_STAFF or PLATFORM_ADMIN.")
        if role == UserRole.HOSPITAL_STAFF and hospital_id is None:
            raise ValueError("HOSPITAL_STAFF accounts require hospital_id.")
        if not password:
            raise ValueError("Staff and admin accounts require a password.")

        normalized = normalize_email(email)
        user = self.model(
            role=role,
            hospital_id=hospital_id,
            display_name=display_name[:120],
            preferred_locale=preferred_locale,
            email_enc=encrypt_value(normalized, aad="users.email"),
            email_bidx=blind_index(normalized, purpose="email"),
            **extra_fields,
        )
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(
        self, email_bidx: str, password: str | None = None, **extra_fields
    ) -> User:
        """Accept plaintext email via createsuperuser CLI, encrypt it, and compute blind index."""
        if not password:
            raise ValueError("Superusers must have a password.")
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", UserRole.PLATFORM_ADMIN)

        if "@" in email_bidx:
            return self.create_staff_user(email=email_bidx, password=password, **extra_fields)

        user = self.model(email_bidx=email_bidx, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user


class User(AbstractBaseUser, PermissionsMixin):
    """Unified user table for donors, hospital staff, and platform admins.

    Note: `hospital_id` is stored as a UUID on `feat/core-security-auth`; the
    `feat/cities-hospitals` branch promotes it to a ForeignKey to `cities.Hospital`.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    role = models.CharField(
        max_length=24,
        choices=UserRole.choices,
        default=UserRole.DONOR,
    )
    hospital_id = models.UUIDField(null=True, blank=True)
    display_name = models.CharField(max_length=120, blank=True, default="")
    phone_enc = models.TextField(null=True, blank=True)
    phone_bidx = models.CharField(max_length=64, null=True, blank=True)
    email_enc = models.TextField(null=True, blank=True)
    email_bidx = models.CharField(max_length=64, unique=True, null=True, blank=True)
    preferred_locale = models.CharField(
        max_length=5,
        choices=LocaleChoice.choices,
        default=LocaleChoice.FR,
    )
    mfa_enabled = models.BooleanField(default=False)
    totp_secret_enc = models.TextField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email_bidx"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        db_table = "users"
        constraints = [
            models.UniqueConstraint(
                fields=["phone_bidx"],
                condition=Q(phone_bidx__isnull=False),
                name="uq_users_phone_bidx_not_null",
            ),
            models.CheckConstraint(
                condition=(
                    Q(role=UserRole.HOSPITAL_STAFF, hospital_id__isnull=False)
                    | ~Q(role=UserRole.HOSPITAL_STAFF)
                ),
                name="ck_users_hospital_staff_requires_hospital_id",
            ),
        ]
        indexes = [
            models.Index(fields=["hospital_id", "role"], name="idx_users_hospital_role"),
        ]

    def set_phone(self, raw_phone: str) -> None:
        normalized = normalize_phone_e164(raw_phone)
        self.phone_enc = encrypt_value(normalized, aad="users.phone")
        self.phone_bidx = blind_index(normalized, purpose="phone")

    def get_phone(self) -> str | None:
        if not self.phone_enc:
            return None
        return decrypt_value(self.phone_enc, aad="users.phone")

    def set_email(self, raw_email: str) -> None:
        normalized = normalize_email(raw_email)
        self.email_enc = encrypt_value(normalized, aad="users.email")
        self.email_bidx = blind_index(normalized, purpose="email")

    def get_email(self) -> str | None:
        if not self.email_enc:
            return None
        return decrypt_value(self.email_enc, aad="users.email")

    def set_totp_secret(self, secret: str) -> None:
        self.totp_secret_enc = encrypt_value(secret, aad=f"users.totp:{self.id}")

    def get_totp_secret(self) -> str | None:
        if not self.totp_secret_enc:
            return None
        return decrypt_value(self.totp_secret_enc, aad=f"users.totp:{self.id}")

    def __str__(self) -> str:
        return f"{self.role}:{self.id}"


class OtpChallenge(models.Model):
    """Short-lived HMAC-hashed OTP challenge for donor login and family ticket verification."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone_bidx = models.CharField(max_length=64)
    purpose = models.CharField(max_length=24, choices=OtpPurpose.choices)
    code_hash = models.CharField(max_length=64)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "otp_challenges"
        indexes = [
            models.Index(
                fields=["phone_bidx", "purpose", "-expires_at"],
                name="idx_otp_phone_purpose_exp",
            ),
            models.Index(fields=["expires_at"], name="idx_otp_expires_at"),
        ]

    def __str__(self) -> str:
        return f"OtpChallenge({self.purpose}, {self.id})"


class RefreshToken(models.Model):
    """Rotating refresh token supporting a multi-tab grace window and family revocation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="refresh_tokens")
    family_id = models.UUIDField(default=uuid.uuid4)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    rotated_at = models.DateTimeField(null=True, blank=True)
    replaced_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replaces",
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "refresh_tokens"
        indexes = [
            models.Index(fields=["family_id"], name="idx_refresh_family_id"),
            models.Index(fields=["expires_at"], name="idx_refresh_expires_at"),
        ]

    def __str__(self) -> str:
        return f"RefreshToken({self.user_id}, family={self.family_id})"
