# Additive optional username (2026-12-11). Nullable CharField —
# AUTO_APPLY-safe on SQLite. Existing accounts stay empty; this does
# not rename anyone.

from django.db import migrations, models


class Migration(migrations.Migration):

    AUTO_APPLY = True

    dependencies = [
        ('c_auth', '0008_user_defaultcity'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='username',
            field=models.CharField(blank=True, max_length=80, null=True),
        ),
    ]
