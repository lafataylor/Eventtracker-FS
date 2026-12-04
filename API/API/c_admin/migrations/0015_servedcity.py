# ServedCity registry for admin "New city…" (LAF-141). Empty new table —
# builtins stay in code. AUTO_APPLY-safe CreateModel.

from django.db import migrations, models


class Migration(migrations.Migration):

    AUTO_APPLY = True

    dependencies = [
        ('c_admin', '0014_seed_track_feed_stories'),
    ]

    operations = [
        migrations.CreateModel(
            name='ServedCity',
            fields=[
                ('id', models.BigAutoField(
                    auto_created=True, primary_key=True, serialize=False,
                    verbose_name='ID')),
                ('name', models.CharField(max_length=255, unique=True)),
                ('center_lat', models.FloatField(blank=True, null=True)),
                ('center_lng', models.FloatField(blank=True, null=True)),
                ('aliases_json', models.TextField(blank=True, null=True)),
                ('sort_order', models.IntegerField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'indexes': [
                    models.Index(
                        fields=['sort_order'],
                        name='c_admin_ser_sort_or_7e0a1b_idx'),
                ],
            },
        ),
    ]
