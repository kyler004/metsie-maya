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
            help="Allow --with-demo-accounts or --synthetic-donors when DEBUG=False.",
        )
        parser.add_argument(
            "--synthetic-donors",
            type=int,
            default=0,
            help="Idempotently seed N synthetic Yaoundé donors across neighborhoods (chunked).",
        )

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        with_demo_accounts = bool(options["with_demo_accounts"])
        synthetic_donors = int(options["synthetic_donors"] or 0)
        force = bool(options["force"])

        if synthetic_donors < 0:
            raise CommandError("--synthetic-donors must be >= 0.")

        if (with_demo_accounts or synthetic_donors > 0) and not settings.DEBUG and not force:
            raise CommandError(
                "Refusing to create demo accounts or synthetic donors when "
                "DEBUG=False without --force."
            )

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

        if synthetic_donors > 0:
            self._seed_synthetic_donors(yaounde, synthetic_donors)

    def _seed_synthetic_donors(self, city: City, count: int) -> None:
        import random
        from datetime import UTC, datetime, timedelta

        from apps.core.crypto import encrypt_value
        from apps.core.db import iter_chunks
        from apps.donors.eligibility import compute_next_eligible_at, local_today
        from apps.donors.geo import snapped_point
        from apps.donors.models import BloodGroup, BloodGroupStatus, DonorProfile, SexForCooldown

        rng = random.Random(20261226)  # noqa: S311 — deterministic synthetic dev fixtures only
        neighborhoods = [
            (3.8685, 11.5110),  # Mfoundi / Central
            (3.8915, 11.5128),  # Bastos
            (3.8390, 11.4865),  # Biyem-Assi
            (3.8732, 11.5405),  # Essos
            (3.8445, 11.4712),  # Mendong
            (3.8992, 11.5472),  # Ngousso
        ]
        groups = [
            BloodGroup.O_POS,
            BloodGroup.A_POS,
            BloodGroup.B_POS,
            BloodGroup.O_NEG,
            BloodGroup.A_NEG,
            BloodGroup.B_NEG,
            BloodGroup.AB_POS,
            BloodGroup.AB_NEG,
            BloodGroup.UNKNOWN,
        ]
        weights = [38, 24, 20, 4, 3, 2, 4, 1, 4]
        today = local_today(city)
        now = datetime.now(tz=UTC)

        phones = [f"+237655{idx:06d}" for idx in range(1, count + 1)]
        created_count = 0
        for phone_batch in iter_chunks(phones):
            bidx_map = {p: blind_index(p, purpose="phone") for p in phone_batch}
            existing_bidx = set(
                User.objects.filter(phone_bidx__in=list(bidx_map.values())).values_list(
                    "phone_bidx", flat=True
                )
            )
            users_to_create: list[User] = []
            for p in phone_batch:
                bidx = bidx_map[p]
                if bidx in existing_bidx:
                    continue
                u = User(
                    role=UserRole.DONOR,
                    display_name=f"Synth Donor {p[-4:]}",
                    preferred_locale="fr" if rng.random() < 0.7 else "en",
                    phone_enc=encrypt_value(p, aad="users.phone"),
                    phone_bidx=bidx,
                    is_staff=False,
                    is_superuser=False,
                )
                u.set_unusable_password()
                users_to_create.append(u)

            if not users_to_create:
                continue

            created_users = User.objects.bulk_create(users_to_create)
            profiles: list[DonorProfile] = []
            for u in created_users:
                base_lat, base_lng = rng.choice(neighborhoods)
                home_pt = snapped_point(
                    base_lat + rng.gauss(0, 0.015),
                    base_lng + rng.gauss(0, 0.015),
                )
                work_pt = None
                if rng.random() < 0.4:
                    w_lat, w_lng = rng.choice(neighborhoods)
                    work_pt = snapped_point(
                        w_lat + rng.gauss(0, 0.01),
                        w_lng + rng.gauss(0, 0.01),
                    )
                bg = rng.choices(groups, weights=weights, k=1)[0]
                sex = rng.choice(
                    [SexForCooldown.MALE, SexForCooldown.FEMALE, SexForCooldown.UNSPECIFIED]
                )
                last_donation = (
                    today - timedelta(days=rng.randint(15, 220)) if rng.random() < 0.5 else None
                )
                next_elig = compute_next_eligible_at(
                    last_donation_at=last_donation,
                    eligible_after=None,
                    sex_for_cooldown=sex,
                    custom_cooldown_days=None,
                    city=city,
                )
                profiles.append(
                    DonorProfile(
                        user=u,
                        city=city,
                        blood_group=bg,
                        blood_group_status=BloodGroupStatus.SELF_DECLARED,
                        sex_for_cooldown=sex,
                        last_donation_at=last_donation,
                        next_eligible_at=next_elig,
                        is_available=rng.random() < 0.75,
                        location_home=home_pt,
                        location_work=work_pt,
                        location_updated_at=now,
                        push_opt_in=rng.random() < 0.6,
                        sms_opt_in=True,
                        consent_version="1.0",
                        consented_at=now,
                    )
                )
            DonorProfile.objects.bulk_create(profiles)
            created_count += len(profiles)

        self.stdout.write(
            self.style.SUCCESS(
                f"Synthetic Yaoundé donors ensured "
                f"(created {created_count} new, requested {count})."
            )
        )
