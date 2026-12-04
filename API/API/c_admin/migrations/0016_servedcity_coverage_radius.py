# Optional coverage_radius_km on ServedCity for setup Places/OSM bias
# (Phase 3, 2026-12-04). Nullable AddField — AUTO_APPLY-safe.

from django.db import migrations, models


class Migration(migrations.Migration):

    AUTO_APPLY = True

    dependencies = [
        ('c_admin', '0015_servedcity'),
    ]

    operations = [
        migrations.AddField(
            model_name='servedcity',
            name='coverage_radius_km',
            field=models.FloatField(blank=True, null=True),
        ),
    ]
