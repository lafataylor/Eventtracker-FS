# Per-city out_of_region_miles on ServedCity for FE display/sort
# (Phase 4, 2026-12-04). Nullable AddField — AUTO_APPLY-safe. Null → 20.

from django.db import migrations, models


class Migration(migrations.Migration):

    AUTO_APPLY = True

    dependencies = [
        ('c_admin', '0016_servedcity_coverage_radius'),
    ]

    operations = [
        migrations.AddField(
            model_name='servedcity',
            name='out_of_region_miles',
            field=models.FloatField(blank=True, null=True),
        ),
    ]
