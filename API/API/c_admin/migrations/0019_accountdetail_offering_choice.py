# Expand AccountDetail.field_name choices with Offerings (LAF-252,
# 2026-12-12). The stored column stays CharField(max_length=50); this
# only records the new allowed value. SQLite does not rebuild the table
# for a choices-only AlterField. Not AUTO_APPLY: AlterField is outside
# the autodeploy allowlist, and this file must not also rename the
# pre-existing ServedCity index that makemigrations currently wants.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('c_admin', '0018_account_profile_cache'),
    ]

    operations = [
        migrations.AlterField(
            model_name='accountdetail',
            name='field_name',
            field=models.CharField(
                choices=[
                    ('venue_name', 'Venue Name'),
                    ('venue_city', 'City'),
                    ('venue_state', 'State'),
                    ('venue_country', 'Country'),
                    ('venue_address', 'Address'),
                    ('name', 'Event Name'),
                    ('artist', 'Artist'),
                    ('price', 'Price'),
                    ('age_barrier', 'Age Barrier'),
                    ('ticket_link', 'Ticket Link'),
                    ('forLocation', 'For Location'),
                    ('genres', 'Genres'),
                    ('offering', 'Offerings'),
                ],
                max_length=50,
            ),
        ),
    ]
