# IANA timezone on ServedCity for city-local today / 5 AM (owner 2026-12-31).
# Nullable AddField — AUTO_APPLY-safe. Empty stays empty; never invent Pacific.

from django.db import migrations, models


class Migration(migrations.Migration):

    AUTO_APPLY = True

    dependencies = [
        ('c_admin', '0019_accountdetail_offering_choice'),
    ]

    operations = [
        migrations.AddField(
            model_name='servedcity',
            name='timezone',
            field=models.CharField(blank=True, max_length=64, null=True),
        ),
    ]
