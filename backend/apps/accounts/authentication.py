"""Stateless Bearer JWT authentication for DRF with OpenAPI 3.1 extension."""

from __future__ import annotations

import uuid

from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from apps.accounts.models import User
from apps.accounts.tokens import decode_jwt


class JWTAuthentication(BaseAuthentication):
    """Authenticates `Authorization: Bearer <access-jwt>` with zero DB writes."""

    keyword = "Bearer"

    def authenticate(self, request):
        header = request.headers.get("Authorization", "")
        if not header:
            return None

        parts = header.split()
        if len(parts) != 2 or parts[0].lower() != self.keyword.lower():
            raise AuthenticationFailed(
                "Invalid Authorization header format.",
                code="invalid_auth_header",
            )

        claims = decode_jwt(parts[1], expected_type="access")
        sub = claims.get("sub")
        if not sub:
            raise AuthenticationFailed("Token subject missing.", code="invalid_token")

        try:
            user_id = uuid.UUID(str(sub))
        except ValueError as exc:
            raise AuthenticationFailed("Invalid token subject.", code="invalid_token") from exc

        user = (
            User.objects.select_related("hospital")
            .filter(id=user_id, is_active=True, deleted_at__isnull=True)
            .first()
        )
        if user is None:
            raise AuthenticationFailed("User account not available.", code="user_inactive")

        return (user, claims)

    def authenticate_header(self, request) -> str:
        return self.keyword


class JWTAuthenticationScheme(OpenApiAuthenticationExtension):
    """Registers Bearer JWT security scheme with drf-spectacular."""

    target_class = "apps.accounts.authentication.JWTAuthentication"
    name = "bearerAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
        }
