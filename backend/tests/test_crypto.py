"""Unit tests for AES-256-GCM field encryption, key rotation, blind indexes, and normalization."""

from __future__ import annotations

import base64
import importlib
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured

from apps.core.crypto import (
    CryptoError,
    blind_index,
    decrypt_value,
    encrypt_value,
    hash_ip,
    hash_otp_code,
    mask_email,
    mask_phone,
    needs_reencryption,
    normalize_email,
    normalize_phone_e164,
)


class _DictKeyProvider:
    def __init__(self, active_version: str, keys: dict[str, bytes], pepper: bytes) -> None:
        self._active = active_version
        self._keys = keys
        self._pepper = pepper

    def get_active_key(self) -> tuple[str, bytes]:
        return self._active, self._keys[self._active]

    def get_key(self, version: str) -> bytes:
        if version not in self._keys:
            raise CryptoError(f"Unknown key version: {version}")
        return self._keys[version]

    def get_blind_index_pepper(self) -> bytes:
        return self._pepper


def test_encrypt_decrypt_roundtrip_and_aad() -> None:
    token = encrypt_value("+237670112233", aad="users.phone")
    assert token.startswith("v1:")
    assert "+237670112233" not in token
    assert decrypt_value(token, aad="users.phone") == "+237670112233"

    with pytest.raises(CryptoError):
        decrypt_value(token, aad="users.email")


def test_decrypt_rejects_tampered_or_malformed_ciphertext() -> None:
    token = encrypt_value("secret-data", aad="test")
    tampered = token[:-2] + ("AA" if not token.endswith("AA") else "BB")
    with pytest.raises(CryptoError):
        decrypt_value(tampered, aad="test")

    for bad in ("", "nocolon", "v1:", ":payload", "v99:AAAA"):
        with pytest.raises(CryptoError):
            decrypt_value(bad)


def test_key_rotation_v1_to_v2() -> None:
    k1 = b"1" * 32
    k2 = b"2" * 32
    pepper = b"p" * 32

    p1 = _DictKeyProvider("v1", {"v1": k1}, pepper)
    p2 = _DictKeyProvider("v2", {"v1": k1, "v2": k2}, pepper)

    old_ct = encrypt_value("+237690000111", aad="users.phone", provider=p1)
    assert old_ct.startswith("v1:")
    assert needs_reencryption(old_ct, provider=p2) is True
    assert decrypt_value(old_ct, aad="users.phone", provider=p2) == "+237690000111"

    new_ct = encrypt_value("+237690000111", aad="users.phone", provider=p2)
    assert new_ct.startswith("v2:")
    assert needs_reencryption(new_ct, provider=p2) is False
    assert decrypt_value(new_ct, aad="users.phone", provider=p2) == "+237690000111"


def test_blind_index_determinism_and_purpose_separation() -> None:
    a = blind_index("+237670112233", purpose="phone")
    b = blind_index("+237670112233", purpose="phone")
    c = blind_index("+237670112233", purpose="email")
    assert a == b
    assert a != c
    assert len(a) == 64

    otp1 = hash_otp_code("123456", challenge_id="cid-1")
    otp2 = hash_otp_code("123456", challenge_id="cid-2")
    assert otp1 != otp2

    assert hash_ip("10.0.0.1") == hash_ip("10.0.0.1")
    assert len(hash_ip("10.0.0.1")) == 32
    assert hash_ip("") == ""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("670112233", "+237670112233"),
        ("670 11 22 33", "+237670112233"),
        ("237670112233", "+237670112233"),
        ("+237 690-44-55-66", "+237690445566"),
        ("+33612345678", "+33612345678"),
    ],
)
def test_normalize_phone_e164_valid(raw: str, expected: str) -> None:
    assert normalize_phone_e164(raw) == expected


@pytest.mark.parametrize("raw", ["", "12345", "512345678", "+0123456789", "abc"])
def test_normalize_phone_e164_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_phone_e164(raw)


def test_normalize_email_and_masking() -> None:
    assert normalize_email("  Doctor@Hospital.CM ") == "doctor@hospital.cm"
    with pytest.raises(ValueError):
        normalize_email("bad-email")
    assert mask_phone("+237670112233") == "+237******233"
    assert mask_email("doctor@hospital.cm") == "d***@hospital.cm"


def test_prod_settings_reject_placeholder_encryption_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    strong_secret = "s" * 64
    valid_key = base64.b64encode(b"k" * 32).decode("ascii")
    valid_pepper = base64.b64encode(b"p" * 32).decode("ascii")

    monkeypatch.setenv("DJANGO_SECRET_KEY", strong_secret)
    monkeypatch.setenv("FIELD_ENCRYPTION_KEY_VERSION", "v1")
    monkeypatch.setenv("FIELD_ENCRYPTION_KEY_V1", "replace-with-32-byte-base64-key")
    monkeypatch.setenv("BLIND_INDEX_PEPPER", valid_pepper)
    for mod in ("config.settings.prod", "config.settings.base"):
        sys.modules.pop(mod, None)
    with pytest.raises(ImproperlyConfigured):
        importlib.import_module("config.settings.prod")

    monkeypatch.setenv("FIELD_ENCRYPTION_KEY_V1", valid_key)
    monkeypatch.setenv("BLIND_INDEX_PEPPER", "replace-with-32-byte-base64-pepper")
    for mod in ("config.settings.prod", "config.settings.base"):
        sys.modules.pop(mod, None)
    with pytest.raises(ImproperlyConfigured):
        importlib.import_module("config.settings.prod")
