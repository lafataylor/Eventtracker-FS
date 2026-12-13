# Bio cache and last-post time for the nightly scrape (2026-12-13).
# Nullable columns: old code ignores them, AUTO_APPLY can add them.

from django.db import migrations, models


class Migration(migrations.Migration):

    AUTO_APPLY = True

    dependencies = [
        ('c_admin', '0017_servedcity_out_of_region_miles'),
    ]

    operations = [
        migrations.AddField(
            model_name='account',
            name='profile_bio',
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='account',
            name='profile_external_url',
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='account',
            name='profile_cached_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='account',
            name='latest_post_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
