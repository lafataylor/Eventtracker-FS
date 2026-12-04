# Additive artist Instagram handles (LAF-152). Nullable TextField —
# AUTO_APPLY-safe on SQLite (no table rebuild).

from django.db import migrations, models


class Migration(migrations.Migration):

    AUTO_APPLY = True

    dependencies = [
        ('event', '0012_event_image_dhash'),
    ]

    operations = [
        migrations.AddField(
            model_name='event',
            name='artist_instagram',
            field=models.TextField(blank=True, null=True),
        ),
    ]
