# On-demand geocode persists lat/lng on Venue so later viewers skip Maps
# (LAF-171, 2026-12-04). Nullable AddFields — AUTO_APPLY-safe on SQLite.

from django.db import migrations, models


class Migration(migrations.Migration):

    AUTO_APPLY = True

    dependencies = [
        ('event', '0013_event_artist_instagram'),
    ]

    operations = [
        migrations.AddField(
            model_name='venue',
            name='latitude',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='venue',
            name='longitude',
            field=models.FloatField(blank=True, null=True),
        ),
    ]
