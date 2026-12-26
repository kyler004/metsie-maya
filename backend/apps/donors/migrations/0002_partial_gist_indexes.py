"""Replace unconditional PostGIS GiST indexes with true partial GiST indexes.

Django 5.2's PostGIS schema editor strips `condition=` when emitting `CREATE INDEX`
for `GistIndex` on `geography` PointFields, so we enforce the partial predicates
explicitly here while keeping `DonorProfile.Meta.indexes` aligned with migration state.
"""

from django.db import migrations

FORWARD_SQL = """
DROP INDEX IF EXISTS idx_donor_home_gist;
CREATE INDEX idx_donor_home_gist
  ON donor_profiles USING GIST (location_home)
  WHERE is_available = TRUE AND blood_group <> 'UNKNOWN' AND location_home IS NOT NULL;

DROP INDEX IF EXISTS idx_donor_work_gist;
CREATE INDEX idx_donor_work_gist
  ON donor_profiles USING GIST (location_work)
  WHERE is_available = TRUE AND blood_group <> 'UNKNOWN' AND location_work IS NOT NULL;
"""

REVERSE_SQL = """
DROP INDEX IF EXISTS idx_donor_home_gist;
CREATE INDEX idx_donor_home_gist
  ON donor_profiles USING GIST (location_home);

DROP INDEX IF EXISTS idx_donor_work_gist;
CREATE INDEX idx_donor_work_gist
  ON donor_profiles USING GIST (location_work);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("donors", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=FORWARD_SQL, reverse_sql=REVERSE_SQL),
    ]
