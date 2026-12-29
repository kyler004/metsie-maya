"""Bilingual (FR/EN) GSM-7 SMS templates and Web Push payloads with zero patient PII."""

from __future__ import annotations

import re
from typing import Any

SMS_MAX_CHARS = 160

# Standard GSM 03.38 7-bit basic character set (+ space/newline).
GSM7_BASIC_CHARS = frozenset(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)

_TRANSLITERATION_MAP = str.maketrans(
    {
        "â": "a",
        "ã": "a",
        "Â": "A",
        "Ã": "A",
        "ê": "e",
        "ë": "e",
        "Ê": "E",
        "Ë": "E",
        "È": "E",
        "î": "i",
        "ï": "i",
        "Î": "I",
        "Ï": "I",
        "Í": "I",
        "ô": "o",
        "õ": "o",
        "Ô": "O",
        "Õ": "O",
        "Ó": "O",
        "û": "u",
        "Û": "U",
        "Ú": "U",
        "Ù": "U",
        "ç": "c",
        "œ": "oe",
        "Œ": "OE",
        "ÿ": "y",
        "Ÿ": "Y",
        "À": "A",
        "’": "'",
        "‘": "'",
        "“": '"',
        "”": '"',
        "–": "-",
        "—": "-",
        "…": "...",
        "\u00a0": " ",
        "«": '"',
        "»": '"',
    }
)

_WHITESPACE_RE = re.compile(r"\s+")

_URGENCY_LABELS_FR = {
    "CRITICAL": "CRITIQUE",
    "URGENT": "URGENT",
    "PLANNED": "PLANIFIE",
}
_URGENCY_LABELS_EN = {
    "CRITICAL": "CRITICAL",
    "URGENT": "URGENT",
    "PLANNED": "PLANNED",
}


def is_gsm7(text: str) -> bool:
    """Return True if every character fits inside the GSM 03.38 7-bit basic alphabet."""
    return all(ch in GSM7_BASIC_CHARS for ch in text)


def sanitize_gsm7(text: str) -> str:
    """Normalize text to pure GSM-7 characters (preserving French é/è/à/ù/Ç) and collapse space."""
    translated = str(text or "").translate(_TRANSLITERATION_MAP)
    filtered = "".join(ch if ch in GSM7_BASIC_CHARS else " " for ch in translated)
    return _WHITESPACE_RE.sub(" ", filtered).strip()


def _truncate_gsm7(text: str, max_len: int) -> str:
    cleaned = sanitize_gsm7(text)
    if max_len <= 0:
        return ""
    if len(cleaned) <= max_len:
        return cleaned
    if max_len <= 3:
        return cleaned[:max_len]
    return cleaned[: max_len - 3].rstrip() + "..."


def _normalize_locale(locale: str) -> str:
    return "en" if str(locale).strip().lower().startswith("en") else "fr"


def render_urgent_alert_sms(
    *,
    locale: str,
    urgency: str,
    blood_group: str,
    hospital_name: str,
    city_name: str,
    distance_band: str,
    alert_url: str,
) -> str:
    """Render a bilingual GSM-7 urgent alert SMS strictly <= 160 chars with zero patient PII."""
    lang = _normalize_locale(locale)
    group = sanitize_gsm7(blood_group)
    city = _truncate_gsm7(city_name, 20)
    band = sanitize_gsm7(distance_band) or "<30km"
    link = sanitize_gsm7(alert_url)
    urg_key = str(urgency).upper()

    if lang == "en":
        urg_label = _URGENCY_LABELS_EN.get(urg_key, "URGENT")
        prefix = f"[Metsie-Maya] {urg_label} {group} at "
        suffix = f" ({city}, {band}). Can you donate? {link}"
    else:
        urg_label = _URGENCY_LABELS_FR.get(urg_key, "URGENT")
        prefix = f"[Metsie-Maya] {urg_label} {group} a "
        suffix = f" ({city}, {band}). Dispo? {link}"

    budget = SMS_MAX_CHARS - len(prefix) - len(suffix)
    if budget < 10:
        # Compact fallback dropping city name if URL is unusually long.
        if lang == "en":
            suffix = f" ({band}). Open: {link}"
        else:
            suffix = f" ({band}). Ouvrir: {link}"
        budget = max(4, SMS_MAX_CHARS - len(prefix) - len(suffix))

    hosp = _truncate_gsm7(hospital_name, budget)
    message = sanitize_gsm7(f"{prefix}{hosp}{suffix}")
    return message[:SMS_MAX_CHARS]


def render_cancellation_sms(
    *,
    locale: str,
    blood_group: str,
    hospital_name: str,
    closed_status: str,
) -> str:
    """Render a bilingual GSM-7 cancellation notice SMS strictly <= 160 chars."""
    lang = _normalize_locale(locale)
    group = sanitize_gsm7(blood_group)
    status_upper = str(closed_status).upper()

    if lang == "en":
        reason = "fulfilled" if status_upper == "FULFILLED" else "closed"
        prefix = f"[Metsie-Maya] Need for {group} at "
        suffix = f" is {reason}. Thank you, no need to travel."
    else:
        reason = "satisfaite" if status_upper == "FULFILLED" else "cloturee"
        prefix = f"[Metsie-Maya] Demande {group} a "
        suffix = f" {reason}. Merci, inutile de vous deplacer."

    budget = max(4, SMS_MAX_CHARS - len(prefix) - len(suffix))
    hosp = _truncate_gsm7(hospital_name, budget)
    return sanitize_gsm7(f"{prefix}{hosp}{suffix}")[:SMS_MAX_CHARS]


def render_urgent_alert_push_payload(
    *,
    locale: str,
    alert_id: str,
    request_id: str,
    urgency: str,
    blood_group: str,
    hospital_name: str,
    city_name: str,
    distance_band: str,
    click_url: str,
) -> dict[str, Any]:
    """Render a structured Web Push JSON payload for an urgent blood request."""
    lang = _normalize_locale(locale)
    urg_key = str(urgency).upper()
    band = distance_band or "< 30 km"
    if lang == "en":
        urg_label = _URGENCY_LABELS_EN.get(urg_key, "URGENT")
        title = f"{urg_label}: {blood_group} blood needed"
        body = f"{hospital_name} ({city_name}, {band}). Can you donate?"
    else:
        urg_label = _URGENCY_LABELS_FR.get(urg_key, "URGENT")
        title = f"{urg_label} : besoin de sang {blood_group}"
        body = f"{hospital_name} ({city_name}, {band}). Pouvez-vous donner ?"

    return {
        "title": title,
        "body": body,
        "tag": f"mm-alert-{request_id}",
        "data": {
            "type": "urgent_alert",
            "alert_id": str(alert_id),
            "request_id": str(request_id),
            "urgency": urg_key,
            "blood_group": blood_group,
            "url": click_url,
        },
    }


def render_cancellation_push_payload(
    *,
    locale: str,
    alert_id: str,
    request_id: str,
    blood_group: str,
    hospital_name: str,
    closed_status: str,
    click_url: str,
) -> dict[str, Any]:
    """Render a structured Web Push JSON payload cancelling a prior urgent alert."""
    lang = _normalize_locale(locale)
    status_upper = str(closed_status).upper()
    if lang == "en":
        reason = "fulfilled" if status_upper == "FULFILLED" else "closed"
        title = f"Update: {blood_group} request {reason}"
        body = f"{hospital_name} — Thank you, no need to travel."
    else:
        reason = "satisfaite" if status_upper == "FULFILLED" else "clôturée"
        title = f"Mise à jour : demande {blood_group} {reason}"
        body = f"{hospital_name} — Merci, inutile de vous déplacer."

    return {
        "title": title,
        "body": body,
        "tag": f"mm-alert-{request_id}",
        "data": {
            "type": "alert_cancelled",
            "alert_id": str(alert_id),
            "request_id": str(request_id),
            "closed_status": status_upper,
            "url": click_url,
        },
    }
