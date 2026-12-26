"""Role-based access control permissions matching docs/ARCHITECTURE.md."""

from __future__ import annotations

from rest_framework.permissions import BasePermission

from apps.accounts.models import UserRole


class _HasRole(BasePermission):
    allowed_roles: frozenset[str] = frozenset()

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        return bool(
            user
            and getattr(user, "is_authenticated", False)
            and getattr(user, "is_active", False)
            and getattr(user, "deleted_at", None) is None
            and getattr(user, "role", None) in self.allowed_roles
        )


class IsDonor(_HasRole):
    allowed_roles = frozenset({UserRole.DONOR})


class IsHospitalStaff(_HasRole):
    allowed_roles = frozenset({UserRole.HOSPITAL_STAFF})


class IsPlatformAdmin(_HasRole):
    allowed_roles = frozenset({UserRole.PLATFORM_ADMIN})


class IsStaffOrAdmin(_HasRole):
    allowed_roles = frozenset({UserRole.HOSPITAL_STAFF, UserRole.PLATFORM_ADMIN})


class IsVerifiedHospitalStaff(IsHospitalStaff):
    """Requires HOSPITAL_STAFF linked to an actively VERIFIED hospital."""

    def has_permission(self, request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        from apps.cities.models import HospitalStatus

        hospital = getattr(request.user, "hospital", None)
        return hospital is not None and hospital.status == HospitalStatus.VERIFIED
