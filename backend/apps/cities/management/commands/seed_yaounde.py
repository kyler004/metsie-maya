"""Idempotent seed command creating pilot Yaoundé & inactive Douala cities and facilities."""

from __future__ import annotations

import os

from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User, UserRole
from apps.cities.models import City, FacilityType, Hospital, HospitalStatus
from apps.core.crypto import blind_index, normalize_email

SYNTHETIC_CITIES = [
    {
        "slug": "yaounde",
        "name_fr": "Yaoundé",
        "name_en": "Yaoundé",
        "timezone": "Africa/Douala",
        "lon": 11.5167,
        "lat": 3.8667,
        "wave_radii_km": [5, 15, 30],
        "wave_interval_minutes": 12,
        "default_pledge_multiplier": 2,
        "cooldown_male_days": 90,
        "cooldown_female_days": 120,
        "cooldown_unspecified_days": 120,
        "daily_alert_cap": 2,
        "is_active": True,
    },
    {
        "slug": "douala",
        "name_fr": "Douala",
        "name_en": "Douala",
        "timezone": "Africa/Douala",
        "lon": 9.7085,
        "lat": 4.0511,
        "wave_radii_km": [5, 15, 30],
        "wave_interval_minutes": 12,
        "default_pledge_multiplier": 2,
        "cooldown_male_days": 90,
        "cooldown_female_days": 120,
        "cooldown_unspecified_days": 120,
        "daily_alert_cap": 2,
        "is_active": False,
    },
]

SYNTHETIC_YAOUNDE_HOSPITALS = [
    {
        "name": "Hôpital Central de Yaoundé (Pilote Synthétique)",
        "facility_type": FacilityType.HOSPITAL,
        "status": HospitalStatus.VERIFIED,
        "address_text": "Quartier Mfoundi, Yaoundé (données synthétiques)",
        "public_phone": "+237222234000",
        "license_reference": "SYNTH-YDE-001",
        "lon": 11.5110,
        "lat": 3.8685,
    },
    {
        "name": "Centre Hospitalier Universitaire de Yaoundé (Pilote Synthétique)",
        "facility_type": FacilityType.HOSPITAL,
        "status": HospitalStatus.VERIFIED,
        "address_text": "Quartier Melen, Yaoundé (données synthétiques)",
        "public_phone": "+237222231000",
        "license_reference": "SYNTH-YDE-002",
        "lon": 11.4998,
        "lat": 3.8615,
    },
    {
        "name": "Banque de Sang Biyem-Assi (Pilote Synthétique)",
        "facility_type": FacilityType.BLOOD_BANK,
        "status": HospitalStatus.VERIFIED,
        "address_text": "Quartier Biyem-Assi, Yaoundé (données synthétiques)",
        "public_phone": "+237222312000",
        "license_reference": "SYNTH-YDE-003",
        "lon": 11.4865,
        "lat": 3.8390,
    },
    {
        "name": "Hôpital Gynéco-Obstétrique Ngousso (Pilote Synthétique)",
        "facility_type": FacilityType.HOSPITAL,
        "status": HospitalStatus.VERIFIED,
        "address_text": "Quartier Ngousso, Yaoundé (données synthétiques)",
        "public_phone": "+237222212000",
        "license_reference": "SYNTH-YDE-004",
        "lon": 11.5472,
        "lat": 3.8992,
    },
    {
        "name": "Clinique Essos Santé (Pilote Synthétique)",
        "facility_type": FacilityType.CLINIC,
        "status": HospitalStatus.VERIFIED,
        "address_text": "Quartier Essos, Yaoundé (données synthétiques)",
        "public_phone": "+237222205000",
        "license_reference": "SYNTH-YDE-005",
        "lon": 11.5405,
        "lat": 3.8732,
    },
    {
        "name": "Centre Médical Mendong (Pilote Synthétique)",
        "facility_type": FacilityType.CLINIC,
        "status": HospitalStatus.PENDING,
        "address_text": "Quartier Mendong, Yaoundé (données synthétiques)",
        "public_phone": "+237222301000",
        "license_reference": "SYNTH-YDE-006",
        "lon": 11.4712,
        "lat": 3.8445,
    },
]


class Command(BaseCommand):
    help = "Idempotently seed synthetic pilot cities (Yaoundé active, Douala inactive) and clinics."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--with-demo-accounts",
            action="store_true",
            help="Create synthetic dev platform admin and hospital staff accounts.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Allow --with-demo-accounts when DEBUG=False (dev/staging only).",
        )

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        with_demo_accounts = bool(options["with_demo_accounts"])
        force = bool(options["force"])

        if with_demo_accounts and not settings.DEBUG and not force:
            raise CommandError("Refusing to create demo accounts when DEBUG=False without --force.")

        cities_by_slug: dict[str, City] = {}
        for item in SYNTHETIC_CITIES:
            city, _created = City.objects.update_or_create(
                slug=item["slug"],
                defaults={
                    "name_fr": item["name_fr"],
                    "name_en": item["name_en"],
                    "timezone": item["timezone"],
                    "center_point": Point(item["lon"], item["lat"], srid=4326),
                    "wave_radii_km": item["wave_radii_km"],
                    "wave_interval_minutes": item["wave_interval_minutes"],
                    "default_pledge_multiplier": item["default_pledge_multiplier"],
                    "cooldown_male_days": item["cooldown_male_days"],
                    "cooldown_female_days": item["cooldown_female_days"],
                    "cooldown_unspecified_days": item["cooldown_unspecified_days"],
                    "daily_alert_cap": item["daily_alert_cap"],
                    "is_active": item["is_active"],
                },
            )
            cities_by_slug[city.slug] = city

        yaounde = cities_by_slug["yaounde"]
        seeded_hospitals: list[Hospital] = []
        for h in SYNTHETIC_YAOUNDE_HOSPITALS:
            hospital, _created = Hospital.objects.update_or_create(
                city=yaounde,
                name=h["name"],
                defaults={
                    "facility_type": h["facility_type"],
                    "status": h["status"],
                    "address_text": h["address_text"],
                    "public_phone": h["public_phone"],
                    "license_reference": h["license_reference"],
                    "location": Point(h["lon"], h["lat"], srid=4326),
                },
            )
            seeded_hospitals.append(hospital)

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(cities_by_slug)} cities and "
                f"{len(seeded_hospitals)} Yaoundé facilities."
            )
        )

        if with_demo_accounts:
            admin_email = normalize_email("admin@metsie-maya.local")
            admin_bidx = blind_index(admin_email, purpose="email")
            demo_pw = os.environ.get("DEMO_ADMIN_PASSWORD", "DevOnly-Metsie-2026!")
            if not User.objects.filter(email_bidx=admin_bidx).exists():
                User.objects.create_staff_user(
                    email=admin_email,
                    password=demo_pw,
                    role=UserRole.PLATFORM_ADMIN,
                    display_name="Demo Platform Admin",
                )

            staff_email = normalize_email("staff.hcy@metsie-maya.local")
            staff_bidx = blind_index(staff_email, purpose="email")
            staff_pw = os.environ.get("DEMO_STAFF_PASSWORD", "DevOnly-Staff-2026!")
            if not User.objects.filter(email_bidx=staff_bidx).exists():
                User.objects.create_staff_user(
                    email=staff_email,
                    password=staff_pw,
                    role=UserRole.HOSPITAL_STAFF,
                    hospital_id=seeded_hospitals[0].id,
                    display_name="Demo HCY Coordinator",
                )

            self.stdout.write(
                self.style.WARNING(
                    "Demo accounts ensured (admin@metsie-maya.local, staff.hcy@metsie-maya.local)."
                )
            )
