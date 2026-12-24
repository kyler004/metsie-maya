"""Shared PostgreSQL rate-limit buckets and immutable append-only audit log models."""

from __future__ import annotations

from django.db import models


class RateLimitBucket(models.Model):
    """Atomic shared rate-limit counter bucket (Redis-swappable seam)."""

    id = models.BigAutoField(primary_key=True)
    bucket_key = models.CharField(max_length=160)
    window_start = models.DateTimeField()
    count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField()

    class Meta:
        db_table = "rate_limit_buckets"
        constraints = [
            models.UniqueConstraint(
                fields=["bucket_key", "window_start"],
                name="uq_rate_limit_bucket_window",
            ),
        ]
        indexes = [
            models.Index(fields=["expires_at"], name="idx_rate_limit_expires_at"),
        ]

    def __str__(self) -> str:
        return f"{self.bucket_key}@{self.window_start.isoformat()}={self.count}"


class AuditLog(models.Model):
    """Append-only immutable audit log for security, hospital, and admin actions.

    `actor_id` and `hospital_id` are plain UUID fields (no FK cascade / SET NULL) so
    erasing a user account never triggers an UPDATE on immutable audit rows.
    """

    id = models.BigAutoField(primary_key=True)
    actor_id = models.UUIDField(null=True, blank=True)
    actor_role = models.CharField(max_length=32, blank=True, default="")
    hospital_id = models.UUIDField(null=True, blank=True)
    action = models.CharField(max_length=64)
    target_type = models.CharField(max_length=64, blank=True, default="")
    target_id = models.CharField(max_length=64, blank=True, default="")
    metadata_json = models.JSONField(default=dict)
    ip_hash = models.CharField(max_length=64, blank=True, default="")
    correlation_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_logs"
        indexes = [
            models.Index(fields=["-created_at"], name="idx_audit_created_desc"),
            models.Index(
                fields=["hospital_id", "-created_at"],
                name="idx_audit_hospital_created",
            ),
            models.Index(fields=["action", "-created_at"], name="idx_audit_action_created"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionError("AuditLog records are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("AuditLog records cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.action} ({self.created_at.isoformat()})"
