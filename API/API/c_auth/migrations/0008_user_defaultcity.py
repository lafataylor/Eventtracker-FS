# Additive per-user default city (LAF-232, 2026-12-11). Nullable CharField —
# AUTO_APPLY-safe on SQLite (no table rebuild). Null keeps today's login
# landing (Mexico City).

from django.db import migrations, models


class Migration(migrations.Migration):

    AUTO_APPLY = True

    dependencies = [
        ('c_auth', '0007_rename_linked_accounts_user_linkedaccounts'),
    ]

    operations = [
        migrations.AddField(
            model_name='user',
            name='defaultCity',
            field=models.CharField(blank=True, max_length=80, null=True),
        ),
    ]
