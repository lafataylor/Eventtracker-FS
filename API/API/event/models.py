from django.db import models
from c_admin.models import Account
import datetime


class Venue(models.Model):
    name = models.CharField(max_length=255, null=True)
    address = models.CharField(max_length=255, null=True)
    city = models.CharField(max_length=50, null=True)
    state = models.CharField(max_length=50, null=True)
    country = models.CharField(max_length=50, null=True)
    # Filled by on-demand map/detail geocode (LAF-171). First viewer pays
    # one Maps call; later feeds reuse these without re-calling Google.
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)


class Execution(models.Model):
    status = models.CharField(max_length=3, default="500")
    timestamp = models.DateTimeField(auto_now_add=True)


class Event(models.Model):
    exec = models.ForeignKey(Execution, on_delete=models.CASCADE, default=None, null=True)
    venue = models.ForeignKey(
        Venue, on_delete=models.CASCADE, default=None, null=True)
    poster = models.ForeignKey(
        Account, on_delete=models.CASCADE, default=None, null=True)
    name = models.CharField(max_length=255, null=True)
    artist = models.CharField(max_length=255, null=True)
    # LAF-152 (2026-12-04): JSON list of {name, handle} for artist Instagram
    # profiles only (not every @mention). Additive; null on older rows.
    artist_instagram = models.TextField(null=True, blank=True)
    opener = models.CharField(max_length=255, null=True)
    host = models.CharField(max_length=255, null=True)
    promoter = models.CharField(max_length=255, null=True)
    offering = models.CharField(max_length=255, null=True)
    timestamp = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    start_date = models.DateTimeField(null=True)
    start_time = models.CharField(max_length=255, null=True)
    # Later start of a two-showtime listing (owner 2026-12-20, event 105301
    # 6pm & 9pm). One clock stays in start_time so list/grid parsers keep
    # working. Null on older rows until a repair or re-scrape fills it.
    second_start_time = models.CharField(max_length=255, null=True, blank=True)
    end_date = models.DateTimeField(null=True)
    end_time = models.CharField(max_length=255, null=True)
    #price = models.FloatField(default=0.0, null=True)
    price = models.CharField(max_length=255, null=True)
    ticket_link = models.CharField(max_length=255, null=True)
    is_age_restricted = models.BooleanField(default=False, null=True)
    orig_link = models.CharField(max_length=255, null=True)
    orig_thumb = models.CharField(max_length=255, null=True)
    # 64-bit dhash of the flyer (16 hex chars). NULL = never hashed (backlog,
    # missing image, or decode failure). Compared by Hamming distance in the
    # wide net: same local day + <=6 bits -> review. 2026-12-13: <=1 bit
    # (98% of the 64 stored bits) auto-merges when the room and clock agree.
    # Same image on another day is a series, not a duplicate. Filled when
    # the flyer is saved or replaced (2026-12-13: ingest used to leave this
    # NULL, and matching never opened orig_thumb). compute_image_hashes
    # still fills rows that are already empty, including past rows with
    # --all. Measured on 74 of the owner's real pairs: about 3 in 100
    # candidates share artwork.
    image_dhash = models.CharField(max_length=16, null=True, blank=True)
    is_event = models.BooleanField(default=False, null=True)
    age_barrier = models.CharField(max_length=255, null=True)
    late = models.BooleanField(default=False, null=True)
    link_in_bio = models.BooleanField(default=False, null=True)
    rsvp_required = models.BooleanField(default=False, null=True)
    num_events = models.IntegerField(default=1, null=True)
    genres = models.CharField(max_length=255, null=True)
    is_duplicate = models.BooleanField(default=False, null=True)
    duplicate_link = models.CharField(max_length=255, null=True)
    forLocation = models.CharField(max_length=255, null=True, blank=True)

    # --- Ticket 2: stable source identity for carousel slides ---
    # source_key is what ingestion upserts on, so re-scraping a post updates
    # rows instead of inserting new ones. Two shapes (see event/ingest.py):
    #   "{shortcode}__{slide}__{ordinal}"  positional — single-event posts,
    #                                       recurring series, nameless rows
    #   "{shortcode}__e{hash}"             content-derived — each event of a
    #                                       multi-event post (name+date+time)
    # Nullable + unique: the 55,385 pre-existing rows have NULL here, and
    # SQLite permits many NULLs in a unique index. Never backfilled.
    source_key = models.CharField(max_length=300, unique=True, null=True, blank=True)
    # Parent Instagram post shortcode. Distinct from source_key: every slide of
    # one carousel shares a shortcode but has its own source_key.
    shortcode = models.CharField(max_length=100, null=True, blank=True, db_index=True)
    # Which carousel slide this event came from (NULL for single-image posts).
    source_slide_index = models.IntegerField(null=True, blank=True)

    # --- Ticket 1: duplicate resolution ---
    # When the owner keeps A over B, B gets suppressed=True and canonical=A.
    # Suppression is reversible by design — the existing dedupe over-flagged
    # badly, so nothing is destroyed on a duplicate verdict.
    canonical = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='variants')
    suppressed = models.BooleanField(default=False, db_index=True)

    class Meta:
        indexes = [
            # Every public feed filters on start_date (day, range, overnight floor).
            # Declared here rather than as db_index=True: on SQLite Django
            # applies a db_index change by rebuilding the whole table, while
            # AddIndex is a plain CREATE INDEX on the live production database.
            models.Index(fields=['start_date'], name='event_start_date_idx'),
        ]


class EventMatch(models.Model):
    """A candidate duplicate pair, surfaced for side-by-side owner review.

    Replaces the old `duplicate_link` string, which stored only a URL (and
    sometimes "database_event_{id}", not a URL at all) and so could never
    support comparing two events.

    Invariant: event_a_id < event_b_id, enforced by the detection code, so a
    pair is stored once rather than as both (A,B) and (B,A).
    """

    MATCH_TYPES = [
        ('exact_link', 'Identical source link'),
        ('fuzzy', 'Fuzzy text match'),
        ('phash', 'Perceptual image hash'),
    ]
    STATUS_CHOICES = [
        ('pending', 'Pending review'),
        ('confirmed', 'Confirmed duplicate'),
        ('rejected', 'Not a duplicate'),
    ]

    event_a = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='matches_as_a')
    event_b = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='matches_as_b')
    score = models.FloatField(help_text='0-100 fused similarity score')
    match_type = models.CharField(max_length=20, choices=MATCH_TYPES)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('event_a', 'event_b')
        indexes = [
            models.Index(fields=['status', '-score']),
        ]

    def __str__(self):
        return f"{self.event_a_id} ~ {self.event_b_id} ({self.match_type} {self.score:.0f})"

class Feedback(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    changes = models.TextField(null=False)

class FavoritesData(models.Model):
    user_email = models.EmailField(max_length=255)
    events = models.ManyToManyField(Event, related_name='favorites', blank=True)


class BlacklistedLink(models.Model):
    url = models.CharField(max_length=255, unique=True)
    reason = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(Account, on_delete=models.SET_NULL, null=True, blank=True)
    
    def __str__(self):
        return self.url



