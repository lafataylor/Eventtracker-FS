# Rename ServedCity.coverage_radius_km → coverage_radius_miles and convert
# stored values (LAF-149, 2026-12-04). Admin UI / API use miles end-to-end;
# Places/OSM still bias in meters. Null rows stay null (blank → ~25 mi default
# at resolve time). AUTO_APPLY: RenameField + float rescale of optional column.

from django.db import migrations, models

# International statute mile (same as gazetteer_suggest / Places path).
_KM_PER_MILE = 1.609344


def convert_km_values_to_miles(apps, schema_editor):
    ServedCity = apps.get_model('c_admin', 'ServedCity')
    for row in ServedCity.objects.exclude(coverage_radius_miles__isnull=True):
        # After RenameField the column still holds the old kilometer numbers.
        km = float(row.coverage_radius_miles)
        row.coverage_radius_miles = km / _KM_PER_MILE
        row.save(update_fields=['coverage_radius_miles'])


def convert_miles_values_to_km(apps, schema_editor):
    ServedCity = apps.get_model('c_admin', 'ServedCity')
    for row in ServedCity.objects.exclude(coverage_radius_miles__isnull=True):
        miles = float(row.coverage_radius_miles)
        row.coverage_radius_miles = miles * _KM_PER_MILE
        row.save(update_fields=['coverage_radius_miles'])


class Migration(migrations.Migration):

    AUTO_APPLY = True

    dependencies = [
        ('c_admin', '0017_servedcity_out_of_region_miles'),
    ]

    operations = [
        migrations.RenameField(
            model_name='servedcity',
            old_name='coverage_radius_km',
            new_name='coverage_radius_miles',
        ),
        migrations.RunPython(
            convert_km_values_to_miles,
            convert_miles_values_to_km,
        ),
        migrations.AlterField(
            model_name='servedcity',
            name='coverage_radius_miles',
            field=models.FloatField(blank=True, null=True),
        ),
    ]
