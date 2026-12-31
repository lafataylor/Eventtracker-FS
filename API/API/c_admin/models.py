from django.db import models

DETAIL_FIELD_CHOICES = [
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
    # Ingest JSON and Event.offering use `offering`, not `offerings`.
    # AccountDetail must use that key or fallback always looks empty.
    ('offering', 'Offerings'),
]

# Stored `enforce` is Overwrite: existing rows keep replacing the AI value.
# `add` is new on 2026-12-13 for list fields only (genres, offering). The
# column is already CharField(max_length=10); SQLite does not constrain
# choices, so this needs no schema migration and deploy can go live.
DETAIL_MODE_CHOICES = [
    ('enforce', 'Overwrite'),
    ('fallback', 'Fallback'),
    ('add', 'Add'),
]
LIST_DETAIL_FIELDS = ('genres', 'offering')

class Account(models.Model):
    user = models.CharField(max_length=255, null=True)
    is_personal = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=255, null=True, default="Tracking")
    created_by = models.CharField(max_length=255, null=True)
    forLocation = models.CharField(max_length=255, null=True, blank=True)
    # Per-account scrape paths. null=True so the AddField migration is
    # AUTO_APPLY-safe on SQLite (no table rebuild). Defaults: feed on,
    # stories off. Both off = pause scraping without deleting the row.
    # 2026-11-20: replaced STORIES_SUBSET_ACCOUNTS hardcode.
    track_feed = models.BooleanField(null=True, default=True)
    track_stories = models.BooleanField(null=True, default=False)
    # Profile actor bio, refreshed at most every PROFILE_CACHE_DAYS (default
    # 7). Nullable so the column is an additive migration. 2026-12-13.
    profile_bio = models.TextField(null=True, blank=True)
    profile_external_url = models.TextField(null=True, blank=True)
    profile_cached_at = models.DateTimeField(null=True, blank=True)
    # Newest post timestamp the profile actor reported. Dormant tiering
    # (off unless DORMANT_TIERING is set) reads this. Not the scrape time.
    latest_post_at = models.DateTimeField(null=True, blank=True)

    def save(self, *args, **kwargs):
        # A stringified record in `user` was sent to Apify 14 times a night
        # (run 575, 37 rows). Reject a new non-handle. An existing bad row
        # can still be saved so the fix command can retire it; changing the
        # username to another non-handle cannot.
        allow_invalid = kwargs.pop('allow_invalid_username', False)
        user = self.user
        if not allow_invalid and isinstance(user, str) and user.strip():
            from .instagram_handle import is_instagram_handle
            if not is_instagram_handle(user):
                if self.pk:
                    previous = type(self).objects.filter(pk=self.pk).values_list(
                        'user', flat=True).first()
                    if previous == user:
                        return super().save(*args, **kwargs)
                from django.core.exceptions import ValidationError
                raise ValidationError({
                    'user': (
                        'Username must be an Instagram handle '
                        '(letters, numbers, periods, underscores, up to 30 characters).'
                    ),
                })
        return super().save(*args, **kwargs)

class Logs(models.Model):
    scraped_at = models.CharField(max_length=255, null=True)
    scraped_by = models.CharField(max_length=255, null=True)
    number_of_new_events = models.IntegerField(null=True)
    accounts_list = models.CharField(max_length=255, null=True)
    execution_id = models.IntegerField(null=True)
    status = models.CharField(max_length=255, null=True)
    message = models.TextField(null=True)
    #number_of_accounts = models.IntegerField(null=True)

class LastRun(models.Model):
    account = models.CharField(max_length=255, null=True)
    last_run = models.CharField(max_length=255, null=True)
    
class Keywords(models.Model):
    col_name = models.CharField(max_length=30, primary_key=True)
    value = models.TextField(null=False)

class UserFeedback(models.Model):
    email = models.EmailField(max_length=255, null=True)
    first_name = models.CharField(max_length=255, null=True)
    last_name = models.CharField(max_length=255, null=True)
    text = models.TextField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)  # Adding timestamp

class AccountDetail(models.Model):
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='details')
    field_name = models.CharField(max_length=50, choices=DETAIL_FIELD_CHOICES)
    value = models.TextField()
    mode = models.CharField(max_length=10, choices=DETAIL_MODE_CHOICES, default='fallback')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('account', 'field_name')

    def __str__(self):
        return f"{self.account.user} | {self.field_name} ({self.mode})"


class GeocodingCache(models.Model):
    address = models.TextField(unique=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    formatted_address = models.TextField(null=True, blank=True)
    place_id = models.CharField(max_length=255, null=True, blank=True)
    cached_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        indexes = [
            models.Index(fields=['address']),
            models.Index(fields=['cached_at']),
        ]


class ServedCity(models.Model):
    """Admin-created / overridden served metro (LAF-141, 2026-12-04).

    Builtins live in city_registry.py; this table holds new cities and
    optional pin/alias overrides. Empty table = the four live metros only.
    """
    name = models.CharField(max_length=255, unique=True)
    center_lat = models.FloatField(null=True, blank=True)
    center_lng = models.FloatField(null=True, blank=True)
    # JSON array of neighborhood / nickname strings. Null/empty → city name
    # alone (still enough for OTHER+city to keep events).
    aliases_json = models.TextField(null=True, blank=True)
    # Setup-only Places/OSM suggestion bias. Column stays km (0016) so
    # deploy never needs RenameField; admin API/UI speak miles and convert
    # at the registry boundary (LAF-149 redo, 2026-12-04). Null → ~25 mi
    # default (~40 km historical). Not used for keep/drop or out-of-region.
    coverage_radius_km = models.FloatField(null=True, blank=True)
    # Display/sort only: venue farther than this many miles from the downtown
    # pin sorts/cues as out-of-region. Null → 20 (Phase 4, 2026-12-04).
    # Never deletes listings.
    out_of_region_miles = models.FloatField(null=True, blank=True)
    # IANA zone for this metro's "today" and 5 AM cutoff (owner 2026-12-31).
    # Null/empty = no pin yet, or lookup failed. Never default to Pacific.
    timezone = models.CharField(max_length=64, null=True, blank=True)
    sort_order = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=['sort_order']),
        ]

    def __str__(self):
        return self.name
