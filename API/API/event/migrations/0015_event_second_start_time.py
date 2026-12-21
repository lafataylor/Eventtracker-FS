# Second start for two-showtime listings (owner 2026-12-20).
# Nullable CharField — AUTO_APPLY-safe on SQLite (no table rebuild).
# Existing rows stay null until a repair or re-scrape fills the later clock.

from django.db import migrations, models


class Migration(migrations.Migration):

    AUTO_APPLY = True

    dependencies = [
        ('event', '0014_venue_latitude_longitude'),
    ]

    operations = [
        migrations.AddField(
            model_name='event',
            name='second_start_time',
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
    ]
