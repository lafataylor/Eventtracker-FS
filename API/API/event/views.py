from rest_framework.decorators import api_view
from rest_framework.views import APIView

from .models import Event, Venue, Execution, Feedback, FavoritesData, BlacklistedLink, EventMatch
from .serializers import EventSerializer, FeedbackSerializer
from .series import collapse_series, series_key
from .verdicts import (carry_keep_to_other_dates, carry_rejection_to_other_dates,
                       keep_over)
from .visibility import (hide_pending_duplicate_extras,
                         partition_pending_match_groups,
                         pending_duplicate_loser_ids, reviewable_matches)
from .management.commands.detect_duplicates import completeness, suggested_keep
from .dedupe import event_signature, pair_reason_payload
from .fingerprint import fingerprint_flyer_change
from .ingest import (build_source_key, coerce_int, normalize_poster_name,
                     normalize_text, resolve_venue, upsert_event)
from .sqlite_concurrency import retry_if_locked
from django.db import transaction
from django.db.models import Case, DateTimeField, F, Q, When
from django.db.models.functions import Coalesce, Least
from django.utils import timezone

from c_admin.models import Account, AccountDetail
from .account_detail_modes import apply_detail_override

from event_tracker_api.validator import Validator
from c_auth.authentication import get_uid_from_token
from c_auth.models import User as AuthUser
from event_tracker_api.response import *

from dateutil.parser import parse
from rapidfuzz import fuzz
from datetime import datetime, time, timedelta

import json
import re

validator = Validator()

import logging
logger = logging.getLogger('django')
# Browser crashes go to their own small file (see LOGGING in settings): the
# main django.log is gigabytes of pipeline chatter, and this one has to be
# readable at a glance the morning after.
client_error_logger = logging.getLogger('client_errors')

# A render loop can fire the reporter hundreds of times a second, from many
# tabs. Cap per source per minute so one broken page cannot fill the disk -
# the disk has hit 100% on this box before.
CLIENT_ERROR_MAX_PER_MIN = 10
# ...and a cap across all sources, because the per-source key can never be
# fully trusted on a public endpoint.
#
# Be precise about what this buys: these counters are module-level, and
# gunicorn runs 3 workers, so the real ceiling is 3x these numbers - about 180
# reports a minute, not 60. What actually bounds the disk is the handler's
# rotation (5 MB x 3 files = 15 MB), NOT this cap. The cap's real job is to
# stop a flood cycling the log so fast that it erases the very crash reports
# it is generating.
CLIENT_ERROR_MAX_PER_MIN_TOTAL = 60
# Hard ceiling on distinct sources tracked in a minute, so the bookkeeping
# itself cannot be turned into a memory exhaustion vector.
CLIENT_ERROR_MAX_TRACKED = 2000
_client_error_hits = {}
_client_error_totals = {}


def _client_error_source(request):
    """Best available identity for the caller, preferring what nginx observed.

    nginx sets `X-Real-IP $remote_addr` and OVERWRITES whatever the client
    sent, so it is trustworthy. X-Forwarded-For is not: nginx appends with
    $proxy_add_x_forwarded_for, so everything left of the last entry is
    attacker-supplied and the leftmost value - the obvious one to read - is
    exactly the one a client can forge to walk around a per-source limit.
    Hence X-Real-IP, then the RIGHTMOST forwarded entry, then the peer.
    """
    real_ip = request.META.get('HTTP_X_REAL_IP', '').strip()
    if real_ip:
        return real_ip[:45]
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[-1].strip()[:45]
    return str(request.META.get('REMOTE_ADDR', '?'))[:45]


# ASCII control characters AND the ones people forget: NEL, the C1 range
# (which carries 8-bit CSI), and U+2028/2029, which JSON and JS-based log
# viewers treat as line breaks even though `less` does not.
_LOG_UNSAFE = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029]')


def _log_safe(value, limit):
    """Trim to `limit` and flatten anything that could forge a log line.

    Every field here is attacker-controlled and lands in a file a human reads
    to find out why the site broke. A line break in the payload would let that
    attacker write their own convincing 'CLIENT CRASH ...' entries.

    Non-strings are dropped rather than coerced: str() on a deeply nested
    list raises RecursionError, which is not a ValueError, so it escaped the
    parser's handling and turned a ~200 KB request into a 500 plus a full
    traceback in the main log - neatly sidestepping this file's size budget.

    Truncation happens BEFORE the substitution so a 1 MB body cannot buy a
    1 MB regex scan; a substitution can never lengthen the string.
    """
    if not isinstance(value, str):
        return ''
    return _LOG_UNSAFE.sub(' ', value[:limit])

# How long a multi-day run may keep listing after its first day. A festival
# is a few days; anything longer with an end date is an extraction mistake
# ("Lightning in a Bottle" stored as Aug 21 to Sep 18 sat under Today for a
# month, 2026-09-18) or an exhibition the owner wants on its opening day only.
SHORT_RUN = timedelta(days=3)

# City pages keep yesterday under Today until this Pacific hour
# (FE ``currentTimeHour < 5``). Public feeds use the same switch so a
# prior-night card is not dropped while the site still asks for it.
OVERNIGHT_CUTOFF_HOUR = 5


def local_day_bounds(first_day, last_day=None):
    """Half-open aware bounds [start, end) covering whole LOCAL calendar days.

    Both feeds below are asked about calendar days ("what is on the 12th?")
    but store an aware instant, so the day has to be turned into a range in
    the project timezone. Doing it here rather than with ``__date=`` or
    ``__range=`` fixes two things:

    * ``__range=(date, date)`` read the bare dates as MIDNIGHT, so the upper
      bound fell at the START of the end day: every event later that day was
      missing, and a single-day range returned nothing at all.
    * ``__date=`` compiles to a per-row Python function on SQLite
      (``django_datetime_cast_date``), which no index can serve. A plain
      range comparison uses ``event_start_date_idx``.

    ``last_day`` defaults to ``first_day`` (a single day). The end bound is
    the midnight AFTER ``last_day``, so that day is fully included.
    """
    if last_day is None:
        last_day = first_day
    start = timezone.make_aware(datetime.combine(first_day, time.min))
    end = timezone.make_aware(datetime.combine(last_day + timedelta(days=1), time.min))
    return start, end


def _served_city_rows():
    try:
        from c_admin.city_registry import list_served_cities
        return list_served_cities()
    except Exception:
        return []


def city_timezone_name(city):
    """IANA zone for a served city, or None when missing / unknown.

    Empty means the city has no pin yet. Callers keep the Pacific storage
    clock in that case rather than inventing a zone (owner 2026-12-31).
    """
    if not city:
        return None
    try:
        from c_admin.city_registry import city_slug
        want = city_slug(city)
    except Exception:
        want = ''
    if not want:
        return None
    for row in _served_city_rows():
        if row.get('slug') == want:
            name = (row.get('timezone') or '').strip()
            return name or None
    return None


def _clock_in_zone(now, zone_name):
    """Aware ``now`` as wall time in ``zone_name``, else the project zone."""
    if now is None:
        now = timezone.now()
    if zone_name:
        from zoneinfo import ZoneInfo
        try:
            return now.astimezone(ZoneInfo(zone_name))
        except Exception:
            pass
    return timezone.localtime(now)


def feed_visibility_floor(now=None, city=None, zone_name=None):
    """Aware lower bound for public feeds: yesterday until 5 AM, else today.

    Replaces the old rolling 25-hour ``EVENT_CUTOFF_TIME``. Most nightlife
    rows are a calendar date (local midnight) plus free-text ``start_time``,
    so a rolling hour window dropped yesterday around 1 AM while the FE
    still asked for it until 5 AM (owner, 2026-11). Floor to the start of
    yesterday before ``OVERNIGHT_CUTOFF_HOUR``, otherwise the start of
    today — timed and date-only prior-night events both survive until then.

    2026-12-31: when ``city`` is set, the 5 AM hour and "today" follow that
    city's IANA zone. Day bounds stay Pacific because flyer dates are stored
    as Pacific midnight. No city argument keeps the Pacific floor so search,
    favorites, and older clients do not change.

    Companion: events with a parseable clock ``end_time`` leave one hour after
    that end (``event_clock_hide_after`` / ``drop_past_clock_ends``). Late /
    date-only rows keep this calendar floor only (owner, 2026-11 / LAF-88).
    """
    if now is None:
        now = timezone.now()
    if zone_name is None and city:
        zone_name = city_timezone_name(city)
    local = _clock_in_zone(now, zone_name)
    today = local.date()
    if local.hour < OVERNIGHT_CUTOFF_HOUR:
        first_day = today - timedelta(days=1)
    else:
        first_day = today
    start, _ = local_day_bounds(first_day)
    return start


def loosest_feed_visibility_floor(now=None):
    """Earliest overnight floor among served cities, plus the Pacific floor.

    Admin "all cities" must not hide a row any city page would still show.
    """
    if now is None:
        now = timezone.now()
    floors = [feed_visibility_floor(now)]
    for row in _served_city_rows():
        zone = (row.get('timezone') or '').strip() or None
        floors.append(feed_visibility_floor(now, zone_name=zone))
    return min(floors)


_CLOCK_TIME_RE = re.compile(r'(\d+):(\d+)\s*(AM|PM)', re.IGNORECASE)


def parse_clock_time(value):
    """(hour, minute) for a free-text ``H:MM AM/PM``, else None.

    ``Late`` / blank / unparseable are not clocks — those keep the overnight
    calendar floor instead of an end-plus-one-hour hide.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text or re.match(r'^late$', text, re.IGNORECASE):
        return None
    match = _CLOCK_TIME_RE.search(text)
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2))
    period = match.group(3).upper()
    if period == 'AM' and hour == 12:
        hour = 0
    elif period == 'PM' and hour != 12:
        hour += 12
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def event_clock_hide_after(event):
    """Aware instant when a parseable clock end leaves public feeds, or None.

    Combines ``end_date`` (else ``start_date``) with parsed ``end_time``, then
    adds one hour. ``late=True``, ``Late`` / ``late`` strings, and missing
    clocks return None so ``feed_visibility_floor`` remains the only gate.
    """
    if getattr(event, 'late', None) is True:
        return None
    parsed = parse_clock_time(getattr(event, 'end_time', None))
    if parsed is None:
        return None
    base = getattr(event, 'end_date', None) or getattr(event, 'start_date', None)
    if base is None:
        return None
    hour, minute = parsed
    # Flyer date is stored as Pacific midnight; the printed clock is wall
    # time in the event's city (owner 2026-12-31). No city zone → Pacific.
    day = timezone.localtime(base).date()
    zone_name = city_timezone_name(
        getattr(event, 'forLocation', None)
        or getattr(getattr(event, 'poster', None), 'forLocation', None)
    )
    if zone_name:
        from zoneinfo import ZoneInfo
        try:
            end_local = datetime.combine(
                day, time(hour, minute), tzinfo=ZoneInfo(zone_name)
            )
            return end_local + timedelta(hours=1)
        except Exception:
            pass
    end_local = timezone.make_aware(datetime.combine(day, time(hour, minute)))
    return end_local + timedelta(hours=1)


def drop_past_clock_ends(events, now=None):
    """Drop rows whose parseable clock end was at least one hour ago.

    Late / date-only rows pass through unchanged; the calendar floor already
    decided them. Accepts a queryset or list; returns a list.
    """
    if now is None:
        now = timezone.now()
    kept = []
    for event in events:
        hide_after = event_clock_hide_after(event)
        if hide_after is not None and now >= hide_after:
            continue
        kept.append(event)
    return kept

# Events with no extracted start_date are still real events (2,534 of them in
# production). They are included in search when recently scraped rather than
# excluded outright, which is what made them permanently unfindable.
UNDATED_EVENT_WINDOW_DAYS = 45

# Search returned every match unpaginated. Bound it so one broad query cannot
# serialize tens of thousands of rows.
SEARCH_RESULT_LIMIT = 500
# How many rows a capped list may scan to fill its cap with DISTINCT cards
# (event.series collapses a recurring series to one): a series contributes up
# to twelve rows and copies were 65% of visible rows on 2026-09-14, so 4x
# leaves room while keeping the bound one broad query can never exceed.
SERIES_SCAN_FACTOR = 4

# The spelling-variant pass ("hip-hop" == "hiphop" == "hip hop") cannot be
# expressed in SQL icontains, so it scans a bounded, newest-first slice of the
# already visibility-filtered events in Python — same pattern and rationale as
# PRICE_SCAN_LIMIT.
SEARCH_SCAN_LIMIT = 5000

# Typo tolerance, the second half of ticket 3. It is a FALLBACK, not a
# widening: it runs only when a query has almost nothing to show, so a search
# that already works is returned untouched rather than padded with near
# misses. rapidfuzz is already a dependency (event/dedupe.py scores duplicate
# pairs with it) and is installed on the server, so this needs no new package
# and no search engine.
# Cost guard, not a quality one: below this the score threshold already
# rejects everything (a 3-character pattern has to be almost exact to score),
# so this only avoids paying for a rescan on queries too short to help.
FUZZY_MIN_QUERY_LEN = 4
# rapidfuzz partial_ratio, 0-100. Measured against this data on 2026-09-08:
# real typos land 80-92 ("tecno"/techno 80.0, "dettmen"/Dettmann 85.7,
# "zennerr"/Zenner 92.3) while unrelated queries top out at 46 ("helsinki"
# against every fixture row: 33-46). 80 sits in that gap and catches the
# single-deleted-letter case, which scores lowest because partial_ratio takes
# the SHORTER string as the pattern - so a query missing a letter is the
# hardest kind to match, and the most common kind to type.
FUZZY_MIN_SCORE = 80
FUZZY_FALLBACK_MAX = 5        # only help a query returning fewer than this

# Price lives in a free-text CharField, so range filtering has to parse each
# value in Python. Cap how many rows that scan touches per request.
PRICE_SCAN_LIMIT = 5000

def link_still_in_use(orig_link, exclude_ids):
    """Does a LISTING outside this delete still point at the post?

    Blacklisting a link stops the nightly scrape from ever refreshing the rows
    that use it, which is why the cluster review's "keep this one" must not
    blacklist the keeper's post through the losers' delete. But only a row
    someone can still see is worth protecting: a hidden row, or one that has
    already happened, is refreshed by nothing (the scraper re-processes a post
    only when its account's watermark is moved back, and then only to ADD
    rows). Counting those held the post open when a recurring series was
    deleted from the admin page - every future occurrence goes, the past ones
    stay for the purge - so the blacklist was skipped and a recovery re-scrape
    could have put the deleted dates straight back.
    """
    today_start, _ = local_day_bounds(timezone.localdate())
    return (Event.objects
            .filter(orig_link=orig_link)
            .filter(Q(start_date__gte=today_start) | Q(start_date__isnull=True))
            .exclude(suppressed=True)
            .exclude(is_duplicate=True)
            .exclude(id__in=exclude_ids)
            .exists())


@api_view(["GET"])
def event(request):
    event_id = request.GET.get("id")

    if validator.is_missing([event_id]):
        return MissingInformation()
    if not validator.is_valid([[event_id, str]]):
        return InvalidParameters()

    try:
        _event = Event.objects.filter(id=event_id).first()

        if not _event:
            return EventNotFound()

        event_serializer = EventSerializer(_event)

        response_data = event_serializer.data
        return Success(response_data)
    except:
        return ServerProcessingError()

def _favorites_user(request):
    """The signed-in account for a favorites call.

    2026-12-19: these endpoints used to key off an email the browser sent,
    and they sat on the public allow-list. Anyone who knew an address
    could read or change that person's hearts. The token names the user;
    a client-supplied email is ignored.
    """
    token = request.headers.get("Authorization")
    if not token:
        return None
    uid = get_uid_from_token(token=token)
    if not uid:
        return None
    try:
        return AuthUser.objects.get(id=uid)
    except (AuthUser.DoesNotExist, ValueError, TypeError):
        return None


@api_view(["POST"])
def add_to_favorites(request):
    user = _favorites_user(request)
    if not user:
        return InvalidToken()

    event_ids = request.data.get("event_ids")

    if validator.is_missing([event_ids]):
        return MissingInformation()
    if not validator.is_valid([[event_ids, list]]):
        return InvalidParameters()

    # Get or create Favorites_Data for the signed-in user. A body email,
    # if the browser still sends one, is ignored.
    favorites_data, created = FavoritesData.objects.get_or_create(user_email=user.email)

    # Add the events to the favorites list
    try:
        events = Event.objects.filter(id__in=event_ids)
        favorites_data.events.add(*events)
        favorites_data.save()

        return Success({"status": "success", "message": "Events added to favorites."})
    except Exception as e:
        logger.error(f"Error adding to favorites: {e}")
        return ServerProcessingError(message="Error adding to favorites: "+str(e))

@api_view(["POST"])
def remove_from_favorites(request):
    user = _favorites_user(request)
    if not user:
        return InvalidToken()

    event_ids = request.data.get("event_ids")

    if validator.is_missing([event_ids]):
        return MissingInformation()
    if not validator.is_valid([[event_ids, list]]):
        return InvalidParameters()

    # Get Favorites_Data for the signed-in user.
    try:
        favorites_data = FavoritesData.objects.filter(user_email=user.email).first()

        if not favorites_data:
            return Success({"status": "success", "message": "No favorites found for this user."})

        # Remove the events from the favorites list
        events = Event.objects.filter(id__in=event_ids)
        favorites_data.events.remove(*events)
        favorites_data.save()

        return Success({"status": "success", "message": "Events removed from favorites."})
    except Exception as e:
        logger.error(f"Error removing from favorites: {e}")
        return ServerProcessingError(message="Error removing from favorites: "+str(e))


@api_view(["GET"])
def get_favorites(request):
    user = _favorites_user(request)
    if not user:
        return InvalidToken()

    # Same calendar floor as the public feeds (yesterday until 5 AM Pacific).
    cutoff_time = feed_visibility_floor()

    try:
        favorites_data = FavoritesData.objects.filter(user_email=user.email).first()

        if not favorites_data:
            return Success({"status": "success", "favorites": []})

        # Drop favorites whose timestamp is before the overnight calendar floor.
        favorite_events = favorites_data.events.filter(timestamp__gte=cutoff_time)
        event_serializer = EventSerializer(favorite_events, many=True)

        response_data = event_serializer.data
        return Success({"status": "success", "favorites": response_data})
    except Exception as e:
        logger.error(f"Error retrieving favorites: {e}")
        return ServerProcessingError(message="Error retrieving favorites: "+str(e))


@api_view(["GET"])
def get_shared_favorites(request):
    """Read another person's favorites from a share link.

    2026-12-19: GET /event/favorites/ names the user from the login token
    and ignores a client email, so a share URL could not load the sharer's
    list. This path still requires a signed-in caller. The share email
    names whose list to read. Add and remove stay on the token.
    """
    user = _favorites_user(request)
    if not user:
        return InvalidToken()

    email = (request.GET.get("email") or "").strip()
    if not email:
        return MissingInformation()

    cutoff_time = feed_visibility_floor()

    try:
        favorites_data = FavoritesData.objects.filter(user_email=email).first()
        if not favorites_data:
            favorites_data = FavoritesData.objects.filter(
                user_email__iexact=email
            ).first()

        if not favorites_data:
            return Success({"status": "success", "favorites": []})

        favorite_events = favorites_data.events.filter(timestamp__gte=cutoff_time)
        event_serializer = EventSerializer(favorite_events, many=True)
        return Success({"status": "success", "favorites": event_serializer.data})
    except Exception as e:
        logger.error(f"Error retrieving shared favorites: {e}")
        return ServerProcessingError(message="Error retrieving shared favorites: "+str(e))


def _parse_price_bounds(condition, values):
    """(low, high) for a price filter, or None if the input is unusable."""
    try:
        if condition == "between" and len(values) >= 2:
            return float(values[0]), float(values[1])
        if condition == "equal" and values:
            exact = float(values[0])
            return exact, exact
    except (TypeError, ValueError):
        return None
    return None


def _price_within(price_text, low, high):
    """Is a free-text price inside [low, high]?

    Prices are strings the extractor produced: "$200", "MXN 150", "150 pesos",
    "Free", and tiered values like "$150, $200, $300". Matching only the FIRST
    number misses tiers (599 of 4,267 non-empty production prices contain more
    than one), so ANY number in range counts as a match.

    "Free"/"no cover" is treated as 0. A free-text price is inherently fuzzy;
    this errs toward including an event rather than hiding it, which is the
    behaviour the ticket asks for.
    """
    import re

    if price_text is None:
        return False
    text = str(price_text).strip()
    if not text:
        return False
    # Drop tokens that are numbers but not prices, so "Free before 11pm, $150
    # after" does not match on the "11" of "11pm" and "18+" is not read as $18:
    #   - clock times: 11pm, 10:30 PM
    #   - ages:        18+, 21 +
    cleaned = re.sub(r'\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b', ' ', text, flags=re.IGNORECASE)
    # \b anchors are required: without them "MXN 250 + service fee" matched the
    # "50 +" inside 250 and left "MXN 2". And only REAL age values (16-21)
    # count as age barriers — a generic \d{1,2}+ also deleted prices like
    # "$50+" and made those events unmatchable by every price filter.
    cleaned = re.sub(r'\b(1[6-9]|2[01])\s*\+', ' ', cleaned)
    # Check numeric tiers: a tiered price ("Free before 11pm, $150 after",
    # "$150, $200, $300") matches if ANY listed price is in range (599 of 4,267
    # production prices list more than one).
    for raw in re.findall(r'\d+(?:\.\d+)?', cleaned.replace(',', '')):
        try:
            if low <= float(raw) <= high:
                return True
        except ValueError:
            continue
    # No price number matched: a free/no-cover event is a 0-price match.
    if re.search(r'\b(free|gratis|no cover|sin costo|entrada libre)\b',
                 text, re.IGNORECASE):
        return low <= 0 <= high
    return False


def convert_date_format(date_str):
    if date_str is None:
        return None
    
    try:
        original_date = datetime.strptime(date_str, "%m-%d-%Y")
        
        #TODO: Remove this after 2025 begins
        if original_date.year == 2024 and original_date.month == 1 and original_date.day == 1:
            converted_date_str = "2025-01-01"
        else:
            converted_date_str = original_date.strftime("%Y-%m-%d")
        
        return converted_date_str
    except Exception as e:
        return None


class AdminEvent(APIView):

    def get(self, request, format=None):
        token = request.headers.get("Authorization")
        uid = get_uid_from_token(token=token)

        try:
            # An inbox of what is coming up, not a dump. Until 2026-09-18 this
            # filtered on `timestamp` (49 hours back), which is the event's
            # start date, so it served every future row plus two past days,
            # hid nothing (521 rows already hidden as duplicates, 25
            # not-an-event, 31 undated on that day), and ran one query per
            # venue and poster: 3,235 rows, 3.8 MB, 8.5 s. Owner: "events
            # should automatically stop showing as soon as they ended",
            # "if something doesn't have a start or end date it should not
            # make it through".
            #
            # Listed: still visible on the public feed. 2026-12-13 (LAF-266):
            # same overnight floor as the city pages (yesterday until 5 AM
            # Pacific, then today) and the same clock-end hide (parseable
            # end_time leaves one hour after; Late / date-only keep the
            # floor). SHORT_RUN still keeps a festival that started a few
            # days ago and has not ended. Undated rows fail both branches
            # on purpose.
            #
            # 2026-12-01 (LAF-124): Manage Events city dropdown needs a cheap
            # city-count summary first, then pages of 25 for the selected
            # city with server-side search/filter/sort. Legacy callers with
            # no page/summary params still get the full serialized list.
            from .admin_inbox import (
                city_summary_rows,
                collapsed_admin_inbox,
                page_admin_events,
                parse_page_params,
            )

            collapsed = collapsed_admin_inbox(Event)

            if request.GET.get('summary') == 'cities':
                return Success({'cities': city_summary_rows(collapsed)}, status=True)

            limit, offset = parse_page_params(request)
            if limit is not None:
                page = page_admin_events(
                    collapsed,
                    city=request.GET.get('city') or 'all',
                    limit=limit,
                    offset=offset,
                    sort=request.GET.get('sort') or '',
                    q=request.GET.get('q'),
                    account=request.GET.get('account'),
                    run=request.GET.get('run'),
                    date=request.GET.get('date'),
                    date_from=request.GET.get('date_from'),
                    date_to=request.GET.get('date_to'),
                )
                page['events'] = EventSerializer(page['events'], many=True).data
                return Success(page, status=True)

            # One row per recurring series, carrying every occurrence's id
            # (event.series): a night's scrape used to list its expansions
            # twelve rows in a row here.
            event_serializer = EventSerializer(collapsed, many=True)

            response_data = event_serializer.data
            return Success(response_data, status=True)
        except:
            return ServerProcessingError()

    def post(self, request, format=None):
        events = request.data.get("events")
        # token = request.headers.get("Authorization")
        # uid = get_uid_from_token(token=token)

        logger.debug("Event creation launch\n\n\n")

        def _create_events():
            saved_events = []
            # Per-batch ordinal counter, keyed by (shortcode, slide). Two events
            # extracted from the same carousel slide get distinct positional keys
            # so neither can overwrite the other — critical because 72% of events
            # have no name to distinguish them by.
            slide_ordinals = {}
            # A nightly batch is one account and one execution repeated across
            # hundreds of events; re-querying them per event added ~3 queries x
            # batch size on the write-locked SQLite. Memoize per request.
            _exec_cache, _poster_cache, _details_cache, _venue_cache = {}, {}, {}, {}
            for event in events:
                exec_id = event.get("exec_id")
                if exec_id:
                    if exec_id not in _exec_cache:
                        _exec_cache[exec_id] = Execution.objects.get(pk=exec_id)
                    exec_id = _exec_cache[exec_id]

                # Poster account — initialised to None so a poster-less event does
                # not NameError, and so later events don't silently inherit the
                # previous event's account (both were live bugs).
                poster = None
                # Reject serialized-Account blobs: creating an Account named
                # after one is what produced 37 rows whose username is a nested
                # dict, each run wrapping the previous one.
                poster_name = normalize_poster_name(event.get("poster"))
                if poster_name:
                    if poster_name in _poster_cache:
                        poster = _poster_cache[poster_name]
                    else:
                        try:
                            poster = Account.objects.filter(user=poster_name).first() or \
                                Account.objects.create(
                                    user=poster_name, is_personal=True, created_by="Admin")
                        except Exception as e:
                            logger.debug("Error while creating poster: " + str(e) + "\n\n\n")
                        _poster_cache[poster_name] = poster

                # Resolve account detail overrides (overwrite / fallback / add)
                # — non-fatal. Stored `enforce` still overwrites so existing
                # rows keep their meaning after Add shipped (2026-12-13).
                venue_overrides = {}
                event_overrides = {}
                try:
                    if poster and hasattr(poster, 'pk'):
                        raw_venue = event.get('venue') or {}
                        if poster.pk not in _details_cache:
                            _details_cache[poster.pk] = list(
                                AccountDetail.objects.filter(account=poster))
                        for detail in _details_cache[poster.pk]:
                            fn, val, mode = detail.field_name, detail.value, detail.mode
                            if fn.startswith('venue_'):
                                vkey = fn[6:]  # name/city/state/country/address
                                current = raw_venue.get(vkey) if isinstance(raw_venue, dict) else None
                                overridden = apply_detail_override(
                                    fn, mode, val, current)
                                if overridden is not None:
                                    venue_overrides[vkey] = overridden
                            else:
                                # AccountDetail field_names are snake_case but a
                                # few event JSON keys are camelCase; without this
                                # alias, fallback never sees the real value and so
                                # always overrides (behaving like enforce).
                                json_key = {'age_barrier': 'ageBarrier'}.get(fn, fn)
                                current = event.get(json_key)
                                overridden = apply_detail_override(
                                    fn, mode, val, current)
                                if overridden is not None:
                                    event_overrides[fn] = overridden
                except Exception as _detail_exc:
                    logger.warning(f"AccountDetail override skipped (non-fatal): {_detail_exc}")
                    venue_overrides, event_overrides = {}, {}

                # Fold venue overrides into the lookup values BEFORE resolving, so
                # an identical venue is reused only when it matches the final
                # values. Never mutate/save a shared venue row — doing so would
                # rewrite the venue for every other event that reuses it.
                venue_data = dict(event.get("venue") or {})
                venue_data.update(venue_overrides)
                # LAF-152 (2026-12-04): when flyer + AccountDetail left venue
                # empty, use the posting Instagram account only if it looks
                # like a venue. Never invent for DJ/promoter/personal pages.
                # Places Text Search is OPT-IN (VENUE_ACCOUNT_PLACES_LOOKUP=1
                # or test injects) — Google spend; handle/display still work.
                if not any(str(venue_data.get(k) or '').strip() for k in (
                        'name', 'address', 'city', 'state', 'country')):
                    try:
                        import os as _os
                        from c_admin.venue_fallback import (
                            apply_venue_account_fallback)
                        city_hint = (
                            event.get('forLocation')
                            or (poster.forLocation if poster else None)
                            or event_overrides.get('forLocation')
                        )
                        places_on = bool(
                            event.get('_places_session')
                            or event.get('_places_api_key')
                            or _os.getenv(
                                'VENUE_ACCOUNT_PLACES_LOOKUP', ''
                            ).strip() in ('1', 'true', 'True', 'yes'))
                        venue_data, _venue_src = apply_venue_account_fallback(
                            venue_data,
                            poster_handle=poster_name,
                            display_name=event.get('posterDisplayName'),
                            biography=event.get('posterBiography'),
                            business_category=event.get(
                                'posterBusinessCategory'),
                            city_hint=city_hint,
                            places_lookup=places_on,
                            api_key=event.get('_places_api_key'),
                            session=event.get('_places_session'),
                        )
                    except Exception as _venue_fb_exc:  # noqa: BLE001
                        logger.warning(
                            'Venue account fallback skipped (non-fatal): %s',
                            _venue_fb_exc)
                # Nightly batches repeat the same venue for most events; without
                # this cache each event full-scans the 73k-row unindexed Venue
                # table inside the request.
                _vkey = tuple(sorted((k, v) for k, v in venue_data.items() if v))
                if _vkey in _venue_cache:
                    venue = _venue_cache[_vkey]
                else:
                    venue = resolve_venue(Venue, venue_data)
                    _venue_cache[_vkey] = venue

                def _ev(key, raw_key=None):
                    """Return event_overrides value if present, else fall back to event dict."""
                    return event_overrides.get(key, event.get(raw_key or key))

                name = _ev("name")
                artist = _ev("artist")
                artist_instagram = event.get("artist_instagram")
                opener = event.get("opener")
                host = event.get("host")
                timestamp = convert_date_format(event.get("timestamp"))
                start_date = convert_date_format(event.get("startDate"))
                start_time = event.get("startTime")
                second_start_time = event.get("secondStartTime")
                end_date = convert_date_format(event.get("endDate"))
                end_time = event.get("endTime")
                promoter = event.get("promoter")
                # AccountDetail field_name is `offering`, matching the ingest
                # payload key (not the extractor's `offerings` list). Fallback
                # keeps a flyer value; enforce/Overwrite always writes the
                # account value; Add appends onto the flyer list.
                offering = _ev("offering")
                price = _ev("price")
                ticket_link = _ev("ticket_link")
                is_age_restricted = event.get("is_age_restricted")
                orig_link = event.get("orig_link")
                orig_thumb = event.get("orig_thumb")
                is_event = event.get("isEvent")
                age_barrier = _ev("age_barrier", "ageBarrier")
                late = event.get("late")
                link_in_bio = event.get("linkInBio")
                rsvp_required = event.get("rsvpRequired")
                num_events = event.get("numEvents")
                genres = _ev("genres")
                # Coerce at the source: is_duplicate is null=True, and every
                # read path filters is_duplicate=False, which never matches NULL
                # in SQL. Any caller that omits the key would otherwise save an
                # event that is invisible site-wide. Default to visible.
                is_duplicate = bool(event.get("is_duplicate") or False)
                forLocation = _ev("forLocation")


                # Post identity for idempotent ingestion (Tickets 1 & 2).
                # A payload may carry an explicit source_key (content-derived,
                # for the named events of a multi-event post — see
                # event/ingest.py); otherwise the positional key
                # {shortcode}__{slide}__{ordinal} is derived here, which is
                # collision-free even when the name is null. Callers with no
                # shortcode fall back to a plain create (previous behaviour).
                shortcode = event.get("shortcode")
                slide_index = event.get("sourceSlideIndex")
                source_key = event.get("source_key")
                supplied_ordinal = event.get("sourceOrdinal")
                if not source_key and shortcode and supplied_ordinal is not None:
                    # Extractor-assigned ordinal: authoritative, identical
                    # across ingestion paths regardless of payload filtering.
                    source_key = build_source_key(
                        shortcode, slide_index, supplied_ordinal)
                if not source_key and shortcode:
                    # Key the counter on the SAME coerced slide value the key
                    # builder uses, so a None-slide and a 0-slide event of one
                    # post don't each start at ordinal 0 and collide on
                    # "{shortcode}__0__0".
                    okey = (shortcode, coerce_int(slide_index))
                    ordinal = slide_ordinals.get(okey, 0)
                    slide_ordinals[okey] = ordinal + 1
                    source_key = build_source_key(shortcode, slide_index, ordinal)

                event_defaults = dict(
                    exec=exec_id,
                    venue=venue,
                    poster=poster,
                    name=name,
                    artist=artist,
                    artist_instagram=artist_instagram,
                    host=host,
                    promoter=promoter,
                    opener=opener,
                    offering=offering,
                    timestamp=timestamp,
                    start_date=start_date,
                    start_time=start_time,
                    second_start_time=second_start_time,
                    end_date=end_date,
                    end_time=end_time,
                    price=price,
                    ticket_link=ticket_link,
                    is_age_restricted=is_age_restricted,
                    orig_link=orig_link,
                    orig_thumb=orig_thumb,
                    is_event=is_event,
                    age_barrier=age_barrier,
                    late=late,
                    link_in_bio=link_in_bio,
                    rsvp_required=rsvp_required,
                    num_events=num_events,
                    genres=genres,
                    is_duplicate=is_duplicate,
                    forLocation=forLocation,
                )

                # Upsert instead of the previous blind create(), which let every
                # re-scrape insert another row (23,355 surplus rows in prod).
                event_obj, _action = upsert_event(
                    Event, source_key, shortcode, slide_index, event_defaults,
                    overwrite=bool(event.get("refresh")))
                saved_events.append(event_obj.id)

            logger.debug("Event created successfully.\n\n\n")

            return Success(data=saved_events, status=True)

        try:
            # Concurrent scrape workers + gunicorn share one SQLite file.
            # A locked write used to become ServerProcessingError and drop
            # the batch (2026-12-18). Retry the idempotent upsert. 2026-12-27.
            return retry_if_locked(_create_events)
        except Exception as e:
            logger.debug("Error creating event: "+str(e)+"\n\n\n\n")
            print("Error creating event: ",str(e))
            return ServerProcessingError()

    def put(self, request, format=None):
        event_id = request.data.get("id")
        event = request.data.get("event")

        if validator.is_missing([event_id, event]):
            logger.debug("Error updating event: missing info \n\n\n\n")
            return MissingInformation()
        if not validator.is_valid([[event, dict]]):
            logger.debug("Error updating event: invalid format \n\n\n\n")
            return InvalidParameters()

        try:
            updated_event = Event.objects.filter(id=event_id).first()
            if not updated_event:
                return EventNotFound()

            previous_thumb = updated_event.orig_thumb

            if "name" in event:
                updated_event.name = event.get("name")
            if "venue" in event:
                event_venue = event['venue']
                current_venue = Venue.objects.get(id=event_venue['id'])

                # Venues are now shared between events (resolve_venue reuses an
                # identical row instead of creating one per event), so editing
                # in place would silently rewrite the venue for every other
                # event pointing at it. Build the new values, then reuse or
                # create a matching row and repoint only THIS event at it.
                values = {
                    field: event_venue.get(field, getattr(current_venue, field))
                    for field in ('name', 'address', 'city', 'state', 'country')
                }
                shared = Event.objects.filter(venue=current_venue).exclude(
                    id=updated_event.id).exists()
                if shared:
                    updated_event.venue = resolve_venue(Venue, values)
                else:
                    for field, value in values.items():
                        setattr(current_venue, field, value)
                    current_venue.save()

            if "artist" in event:
                updated_event.artist = event.get("artist")
            if "artist_instagram" in event:
                updated_event.artist_instagram = event.get("artist_instagram")
            if "opener" in event:
                updated_event.opener = event.get("opener")
            if "host" in event:
                updated_event.host = event.get("host")
            if "promoter" in event:
                updated_event.promoter = event.get("promoter")
            if "offering" in event:
                updated_event.offering = event.get("offering")
            # if "timestamp" in event:
            #     updated_event.timestamp = event.get("timestamp")
            if "price" in event:
                updated_event.price = event.get("price")
            if "ticket_link" in event:
                updated_event.ticket_link = event.get("ticket_link")
            if "is_age_restricted" in event:
                updated_event.is_age_restricted = event.get(
                    "is_age_restricted")
            if "age_barrier" in event:
                updated_event.age_barrier = event.get("age_barrier")
            if "start_date" in event:
                updated_event.start_date = event.get("start_date")
            if "start_time" in event:
                updated_event.start_time = event.get("start_time")
            if "second_start_time" in event:
                updated_event.second_start_time = event.get("second_start_time")
            if "end_date" in event:
                updated_event.end_date = event.get("end_date")
            if "end_time" in event:
                updated_event.end_time = event.get("end_time")
            if "orig_link" in event:
                updated_event.orig_link = event.get("orig_link")
            if "orig_thumb" in event:
                updated_event.orig_thumb = event.get("orig_thumb")
            if "genres" in event:
                updated_event.genres = event.get("genres")
            if "account" in event:
                account_value = event.get("account")
                if account_value:
                    account_obj = Account.objects.filter(user=account_value).first()
                    if not account_obj:
                        account_obj = Account.objects.create(
                            user=account_value,
                            is_personal=True,
                            created_by="Admin"
                        )
                        account_obj.save()
                    updated_event.poster = account_obj
                else:
                    updated_event.poster.user = "unknown"

            updated_event.save()
            # Replacing the flyer must replace the fingerprint too. Matching
            # reads image_dhash only (2026-12-13).
            fingerprint_flyer_change(updated_event, previous_thumb)

            return Success()
        except:
            return ServerProcessingError()

    def delete(self, request, format=None):
        event_ids = request.data.get("events")

        if validator.is_missing([event_ids]):
            return MissingInformation()
        if not validator.is_valid([[event_ids, list]]):
            logger.debug("Error deleting events: invalid ids")
            return InvalidParameters()

        try:
            batch_ids = [coerce_int(i) for i in event_ids]
            batch_ids = [i for i in batch_ids if i is not None]
            for event_id in event_ids:
                event = Event.objects.filter(id=event_id).first()

                if not event:
                    continue

                # Blacklist the original link before deleting — but NOT when
                # another VISIBLE, still-upcoming event outside this delete
                # batch points at the same post (exact-link duplicates share
                # one orig_link; see link_still_in_use). Blacklisting it would
                # stop the nightly scrape from ever refreshing the SURVIVING
                # event, e.g. the cluster review's "keep this one" deletes the
                # losers through this endpoint.
                survivor_exists = (
                    event.orig_link
                    and link_still_in_use(event.orig_link, batch_ids))
                if event.orig_link and not survivor_exists:
                    # Check if already blacklisted to avoid duplicates
                    if not BlacklistedLink.objects.filter(url=event.orig_link).exists():
                        # Create blacklist entry
                        try:
                            admin = None
                            BlacklistedLink.objects.create(
                                url=event.orig_link,
                                reason="Manually deleted by admin",
                                created_by=admin
                            )
                            logger.debug(f"Blacklisted link: {event.orig_link}")
                        except Exception as bl_error:
                            logger.error(f"Error blacklisting link: {str(bl_error)}")
                
                # Now delete the event
                event.delete()

            return Success()
        except Exception as e:
            logger.debug("Error deleting events: "+str(e)+"\n\n\n\n")
            print("Error deleting events: ",str(e))
            return ServerProcessingError()

@api_view(["GET"])
def user_events(request):
    user = request.GET.get("user")

    if validator.is_missing([user]):
        return MissingInformation()
    if not validator.is_valid([[user, str]]):
        return InvalidParameters()

    try:
        user_account = Account.objects.filter(user=user).first()
        if not user_account:
            return UserNotFound()

        user_events = Event.objects.filter(poster=user_account, is_duplicate=False).all()

        events_serializer = EventSerializer(user_events, many=True)

        response_data = events_serializer.data
        return Success(response_data, status=True)

    except:
        return ServerProcessingError()


@api_view(["GET"])
def search_events(request):
    query = request.GET.get("query")

    if validator.is_missing([query]):
        return MissingInformation()

    try:
        # venue NAME was previously not searched, only address/city/state/country.
        # 6,738 venues have a name that does not appear in their address, so
        # searching for those venues by name returned nothing.
        venues = Venue.objects.filter(
            Q(name__icontains=query) | Q(address__icontains=query)
            | Q(city__icontains=query) | Q(state__icontains=query)
            | Q(country__icontains=query))

        # Calendar floor (yesterday until 5 AM); city pages may pass ?city=.
        current_time = timezone.now()
        cutoff = feed_visibility_floor(
            current_time, city=request.GET.get('city')
        )
        # Undated events are kept only if they were scraped recently, so the
        # backlog of old undated rows does not flood results.
        undated_cutoff = current_time - timedelta(days=UNDATED_EVENT_WINDOW_DAYS)

        matches_text = (
            Q(venue__in=venues) | Q(name__icontains=query)
            | Q(artist__icontains=query) | Q(offering__icontains=query)
            | Q(genres__icontains=query) | Q(opener__icontains=query)
            | Q(host__icontains=query) | Q(promoter__icontains=query)
            | Q(forLocation__icontains=query)
            # "you should be able to search the Instagram handle that the
            # event was posted by" (owner, 2026-08-30).
            | Q(poster__user__icontains=query))

        # start_date IS NULL previously excluded the event outright, hiding
        # 2,534 real events from search permanently. Include them when recent.
        in_window = (Q(start_date__gte=cutoff)
                     | (Q(start_date__isnull=True)
                        & Q(created_at__gte=undated_cutoff)))

        # Exclude only KNOWN non-events. is_event is null=True; filtering
        # is_event=True would also drop NULL rows (unknown classification),
        # which were previously searchable and have no admin control to flip.
        # Pending duplicate extras (owner 2026-09-22) drop here too: visitors
        # see one card per review group; favorites/share still load by id.
        visibility = (in_window & Q(is_duplicate=False) & Q(suppressed=False)
                      & ~Q(is_event=False))
        losers = pending_duplicate_loser_ids()
        if losers:
            visibility &= ~Q(id__in=losers)

        # Spelling variants: "hip-hop" / "hiphop" / "hip hop" must all match
        # each other (owner feedback 2026-08-30). SQL icontains cannot ignore
        # punctuation, so widen the candidates with a squashed (letters and
        # digits only) comparison over a bounded newest-first slice of the
        # already visibility-filtered events. Typo forms ("hip hopp") are NOT
        # handled here — that would need fuzzy matching.
        def squash(value):
            return re.sub(r'[^a-z0-9]', '', normalize_text(value) or '')

        extra_ids = []
        squashed_q = squash(query)
        # Length guard: one- or two-character squashes ("dj", "a") would match
        # half the table and defeat the point of the SQL filter.
        if len(squashed_q) >= 3:
            scan = (Event.objects.filter(visibility)
                    .select_related('poster')
                    .order_by('-timestamp')
                    .only('id', 'name', 'artist', 'genres', 'offering',
                          'opener', 'host', 'promoter', 'forLocation',
                          'poster__user')[:SEARCH_SCAN_LIMIT])
            for e in scan:
                # Fields are squashed one by one, not joined first, so a term
                # cannot match across a field boundary ("...rock" + "band...").
                # Same field list as the SQL arm minus venue (a join per row is
                # not worth it here); poster is included so "bar oriente"
                # finds the handle bar_oriente — same variant problem,
                # different punctuation. Mirrored in FE eventMatchesTerm.
                fields = (e.name, e.artist, e.genres, e.offering, e.opener,
                          e.host, e.promoter, e.forLocation,
                          e.poster.user if e.poster else None)
                if any(squashed_q in squash(f) for f in fields if f):
                    extra_ids.append(e.id)
                    # Only SEARCH_RESULT_LIMIT rows can be returned anyway,
                    # and an unbounded IN(...) overflows older SQLite's
                    # 999-variable limit and 500s the whole search.
                    if len(extra_ids) >= SEARCH_RESULT_LIMIT:
                        break

        matched = matches_text | Q(id__in=extra_ids)

        # Typo fallback. Only when the query has all but failed: scoring every
        # scanned row costs nothing on a healthy search because we never get
        # here, and a thin result set is exactly the case where the visitor
        # has misspelled a venue ("zennerr", "zebulom") and currently sees an
        # empty page. Exact and substring hits are found above and are always
        # included; these are added to them, never in place of them.
        if (len(squashed_q) >= FUZZY_MIN_QUERY_LEN
                and Event.objects.filter(matched & visibility).count()
                < FUZZY_FALLBACK_MAX):
            fuzzy_ids = []
            rescan = (Event.objects.filter(visibility)
                      .select_related('poster')
                      .order_by('-timestamp')
                      .only('id', 'name', 'artist', 'genres', 'offering',
                            'opener', 'host', 'promoter', 'forLocation',
                            'poster__user')[:SEARCH_SCAN_LIMIT])
            for e in rescan:
                fields = (e.name, e.artist, e.genres, e.offering, e.opener,
                          e.host, e.promoter, e.forLocation,
                          e.poster.user if e.poster else None)
                # partial_ratio, not ratio: the query is usually one word
                # against a whole title ("zennerr" vs "zennersunsetsession"),
                # so the best-matching window is what matters, not the length
                # difference. Fields are scored one by one for the same reason
                # they are squashed one by one above.
                for f in fields:
                    if not f:
                        continue
                    if fuzz.partial_ratio(squashed_q, squash(f)) >= FUZZY_MIN_SCORE:
                        fuzzy_ids.append(e.id)
                        break
                if len(fuzzy_ids) >= SEARCH_RESULT_LIMIT:
                    break
            if fuzzy_ids:
                matched = matched | Q(id__in=fuzzy_ids)

        # One card per recurring series (event.series), in every list. The
        # cap counts CARDS: applied to rows before the collapse, a couple of
        # series filled it with their copies and pushed distinct matches out
        # of the response, so the scan is a bounded multiple of the cap and
        # the cut comes last.
        user_events = collapse_series(
            drop_past_clock_ends(
                Event.objects
                     .filter(matched & visibility)
                     .select_related('venue', 'poster')
                     .order_by('-timestamp')[:SEARCH_RESULT_LIMIT * SERIES_SCAN_FACTOR],
                now=current_time,
            )
        )[:SEARCH_RESULT_LIMIT]

        events_serializer = EventSerializer(user_events, many=True)
        return Success(events_serializer.data, status=True)
    except Exception as e:
        # Was a bare `except: user_events = []`, which turned any query error
        # into a silent "no results" and made real failures undiagnosable.
        logger.error(f"Error searching events for {query!r}: {e}")
        return ServerProcessingError()


@api_view(["GET"])
def date_events(request):
    date = request.GET.get("date")

    if validator.is_missing([date]):
        return MissingInformation()
    try:
        if not validator.is_valid([[date, str]]):
            raise ValueError()
        date = parse(date).date()
    except ValueError:
        return InvalidParameters()

    try:
        # Calendar floor: yesterday until 5 AM in the requesting city, else
        # Pacific (see feed_visibility_floor). City pages pass ?city=.
        cutoff = feed_visibility_floor(city=request.GET.get('city'))

        # Same visibility rules as search_events. These two feeds are what
        # the city pages render, and they previously filtered is_duplicate
        # only - so rows the extractor had ALREADY classified as not-an-event
        # were served to the public ("Remodeling Closure", "9.12 event
        # placeholder"; 11 of them on 2026-09-02). Exclude only KNOWN
        # non-events: is_event is nullable and NULL means never classified.
        day_start, day_end = local_day_bounds(date)
        # One lower bound, not two: the day's start unless the overnight
        # calendar floor is later (asking for yesterday after 5 AM).
        lower = max(day_start, cutoff)

        # Same SHORT_RUN end_date branch as date_range_events. The city page
        # loads Today from this single-day feed first, then the year range
        # later; without the branch a festival that started yesterday was
        # missing from the first paint and popped in at the top of Today a
        # few seconds later once yearEvents arrived (owner, 2026-11-29).
        # DayAndRangeAgreeTests requires the two feeds to match.
        date_events = hide_pending_duplicate_extras(Event.objects.filter(
            Q(start_date__gte=lower, start_date__lt=day_end)
            | Q(end_date__gte=lower, end_date__lt=day_end,
                start_date__gte=day_start - SHORT_RUN),
            is_duplicate=False,
            suppressed=False,
        ).select_related('venue', 'poster').exclude(is_event=False))

        # One card per recurring series (event.series), in every list.
        # Clock ends leave one hour after end_time; Late/date-only keep the
        # calendar floor above (LAF-88).
        events_serializer = EventSerializer(
            collapse_series(drop_past_clock_ends(date_events)), many=True)

        response_data = events_serializer.data
        return Success(response_data, status=True)

    except Exception as e:
        logger.debug("Error getting events (simple): "+str(e)+"\n\n\n\n")
        print("Error getting events (simple): ",str(e))
        return ServerProcessingError()


@api_view(["GET"])
def date_range_events(request):
    start_date = request.GET.get("start")
    end_date = request.GET.get("end")

    if validator.is_missing([start_date, end_date]):
        return MissingInformation()
    try:
        if not validator.is_valid([[start_date, str], [end_date, str]]):
            raise ValueError()
        start_date = parse(start_date).date()
        end_date = parse(end_date).date()
    except ValueError:
        return InvalidParameters()

    try:
        # Calendar floor: yesterday until 5 AM in the requesting city, else
        # Pacific (see feed_visibility_floor). City pages pass ?city=.
        cutoff = feed_visibility_floor(city=request.GET.get('city'))

        # See date_events above: same rules, same reason.
        # Half-open bounds so the END DAY is included: the old
        # __range=(start, end) stopped at midnight ON the end day, which made
        # a single-day range return nothing and every range miss its last day.
        window_start, window_end = local_day_bounds(start_date, end_date)

        # The floor belongs INSIDE each branch. ANDing start_date__gte=cutoff
        # outside the group made the end_date branch unreachable: anything that
        # STARTED before the floor was excluded before its end_date could be
        # considered, so a festival, exhibition or residency vanished from
        # the range feed for its whole run except the first day.
        lower = max(window_start, cutoff)

        # The end_date branch is for a SHORT run (a festival) that started a
        # few days before the window: anything longer lists on its start day
        # only. Without the bound, "Lightning in a Bottle" stored as Aug 21
        # to Sep 18 sat under Today for a month (owner, 2026-09-18).
        date_events = hide_pending_duplicate_extras(Event.objects.filter(
            Q(start_date__gte=lower, start_date__lt=window_end)
            | Q(end_date__gte=lower, end_date__lt=window_end,
                start_date__gte=window_start - SHORT_RUN),
            is_duplicate=False,
            suppressed=False,
        ).select_related('venue', 'poster').exclude(is_event=False))

        # One card per recurring series (event.series), in every list.
        events_serializer = EventSerializer(
            collapse_series(drop_past_clock_ends(date_events)), many=True)

        response_data = events_serializer.data
        return Success(response_data, status=True)

    except Exception as e:
        logger.debug("Error getting events (range): "+str(e)+"\n\n\n\n")
        print("Error getting events (range): ",str(e))
        return ServerProcessingError()


@api_view(["POST"])
def filter_events(request):
    filters = request.data.get("filters")

    if validator.is_missing([filters]):
        return MissingInformation()
    try:
        if not validator.is_valid([[filters, list]]):
            raise Exception()
        for _object in filters:
            if type(_object) != dict:
                raise Exception()
    except:
        return InvalidParameters()

    POSSIBLE_FILTER_TYPES = ["date", "price", "artist", "location", "account"]

    try:
        # Calendar floor (yesterday until 5 AM); optional city uses that zone.
        cutoff = feed_visibility_floor(
            city=(request.data.get('city') if isinstance(request.data, dict) else None)
        )

        # Base scope: upcoming, visible events. The date floor belongs here,
        # not inside the date branch — otherwise a price/artist/location filter
        # searches the whole 53k-row history instead of upcoming events.
        queryset = hide_pending_duplicate_extras(
            Event.objects.filter(is_duplicate=False, suppressed=False))
        # An explicit date filter names the days it wants, past or not: the
        # admin asking for "Event Date is 08/21/2026" got nothing because
        # the floor excluded it (owner, 2026-09-18). Without one, the scope
        # stays upcoming so a price/artist filter does not scan history.
        if not any((f.get("type") == "date") for f in filters if isinstance(f, dict)):
            queryset = queryset.filter(start_date__gte=cutoff)

        # The UI attaches a conjugation ("and"/"or") to each filter. It was
        # ignored, so an "Or" combination silently returned the intersection.
        # AND-filters narrow the queryset; OR-filters accumulate into one Q.
        # The UI chains filters: each filter's conjugation joins it to the one
        # BEFORE it ("A and B or C"). Consecutive OR-linked filters form a
        # group; groups AND together. So "date AND (artistA OR artistB)" keeps
        # the date constraint — a flat union would silently discard it.
        clause_groups = []         # list of Q objects, ANDed at the end
        price_bounds = []          # evaluated last; needs Python-side parsing
        applied = 0

        for _filter in filters:
            _type = _filter.get("type")
            condition = _filter.get("condition")
            values = _filter.get("values") or []
            use_or = str(_filter.get("conjugation") or "and").lower() == "or"

            # An unrecognised type (the admin UI also offers "run", which has
            # no server handler) must not be silently dropped: combined with
            # other filters that produces plausible-looking, silently-wrong
            # results. Reject so the caller knows the constraint didn't apply.
            if _type not in POSSIBLE_FILTER_TYPES:
                return InvalidParameters()

            clause = None
            if _type == "date":
                if condition == "between" and len(values) >= 2:
                    try:
                        start = datetime.strptime(values[0], '%m/%d/%Y').date()
                        end = datetime.strptime(values[1], '%m/%d/%Y').date()
                    except (ValueError, TypeError):
                        return InvalidParameters()
                    # Half-open local-day bounds, exactly as the two feeds do
                    # (see local_day_bounds): the plain-date __range put the
                    # upper bound at midnight ON the end day, so the public
                    # filter lost everything on the last day the visitor
                    # picked, and the same day twice matched nothing at all.
                    lo, hi = local_day_bounds(start, end)
                    clause = Q(start_date__gte=lo, start_date__lt=hi)
                elif condition == "equal" and values:
                    try:
                        day = datetime.strptime(values[0], '%m/%d/%Y').date()
                    except (ValueError, TypeError):
                        return InvalidParameters()
                    lo, hi = local_day_bounds(day)
                    clause = Q(start_date__gte=lo, start_date__lt=hi)
                else:
                    # Malformed date filter: reject rather than quietly
                    # returning everything.
                    return InvalidParameters()

            elif _type == "price":
                if use_or:
                    # Price is matched in Python after the SQL pass and is
                    # always ANDed; honoring "Or" here is not implemented.
                    # Rejecting beats returning the intersection labelled
                    # success when the user asked for a union.
                    return InvalidParameters()
                bounds = _parse_price_bounds(condition, values)
                if bounds is None:
                    return InvalidParameters()
                # Price needs Python-side parsing of a free-text field, so it is
                # always ANDed (its conjugation is not honoured — noted here so a
                # reader does not assume OR-price works).
                price_bounds.append(bounds)
                applied += 1
                continue

            elif _type == "artist":
                if condition != "equal" or not values:
                    return InvalidParameters()
                clause = Q(artist__icontains=str(values[0]))

            elif _type == "location":
                if condition != "equal" or not values:
                    return InvalidParameters()
                location = str(values[0])
                clause = (Q(venue__address__icontains=location)
                          | Q(venue__name__icontains=location)
                          | Q(venue__city__icontains=location)
                          | Q(forLocation__icontains=location))

            elif _type == "account":
                if condition != "equal" or not values:
                    return InvalidParameters()
                clause = Q(poster__user__in=[str(v) for v in values])

            if clause is None:
                continue
            applied += 1
            if use_or and clause_groups:
                clause_groups[-1] = clause_groups[-1] | clause   # extend group
            else:
                clause_groups.append(clause)                     # new AND group

        if not applied:
            # Nothing recognised: return no results rather than a page of
            # arbitrary events labelled "success".
            return Success([], status=True)

        for group in clause_groups:
            queryset = queryset.filter(group)

        # Price is applied last and only to the already-narrowed set, because it
        # needs Python-side parsing of a free-text field. Cap the id list to the
        # result limit so the final IN clause stays small.
        for low, high in price_bounds:
            # order_by makes the scan window deterministic (newest first); an
            # unordered slice let SQLite pick an arbitrary 5,000 rows once the
            # candidate set outgrows the cap.
            ids = [e.id for e in queryset.only('id', 'price')
                   .order_by('-timestamp')[:PRICE_SCAN_LIMIT]
                   if _price_within(e.price, low, high)][:SEARCH_RESULT_LIMIT]
            queryset = queryset.filter(id__in=ids)

        # No .distinct(): every join here is a single-valued FK, so rows are
        # already unique — DISTINCT just forced SQLite to dedupe the full match
        # set before applying the limit.
        # One card per recurring series (event.series); the cap counts cards,
        # not rows - see search_events.
        events = collapse_series(
            drop_past_clock_ends(
                queryset.select_related('venue', 'poster')
                        .order_by('-timestamp')[:SEARCH_RESULT_LIMIT * SERIES_SCAN_FACTOR]
            )
        )[:SEARCH_RESULT_LIMIT]
        return Success(EventSerializer(events, many=True).data, status=True)
    except Exception as e:
        logger.error(f"An error occurred during event filtering: {e}")
        return ServerProcessingError()


@api_view(["POST"])
def add_event_feedback(request):
    event_id = request.data.get("event_id")
    changes = request.data.get("changes")

    event = Event.objects.filter(id=event_id).first()

    try:
        changes_list = json.loads(changes)

        feedbacks = []
        for change in changes_list:
            feedback = Feedback.objects.create(
                event=event,
                changes=json.dumps(change)
            )

            feedback.save()

            response_data = FeedbackSerializer(feedback).data

            feedbacks.append(response_data)

        return Success(data=feedbacks, status=True)
    except:
        return ServerProcessingError()

@api_view(["POST"])
def remove_duplicate_label(request):
    event_id = request.data.get("event_id")

    if validator.is_missing([event_id]):
        return MissingInformation()
    if not validator.is_valid([[event_id, str]]):
        return InvalidParameters()

    try:
        event = Event.objects.filter(id=event_id).first()
        if not event:
            return EventNotFound()
            
        # Clear EVERY hiding mechanism. The review flow sets suppressed +
        # canonical alongside is_duplicate, so clearing is_duplicate alone left
        # the event hidden from search/filter and made the UI's "you can
        # restore it later" untrue. is_event=False keeps a row out of the
        # feeds all by itself (since 2026-09-02), so "Restore to site" must
        # override that verdict too — a restore that leaves the row invisible
        # is not a restore.
        event.is_duplicate = False
        event.duplicate_link = None
        event.suppressed = False
        event.canonical = None
        if event.is_event is False:
            event.is_event = True
        event.save(update_fields=['is_duplicate', 'duplicate_link',
                                  'suppressed', 'canonical', 'is_event'])

        return Success({"status": "success", "message": "Duplicate label removed from event."})
    except Exception as e:
        logger.error(f"Error removing duplicate label: {e}")
        return ServerProcessingError(message="Error removing duplicate label: "+str(e))

@api_view(["POST"])
def add_duplicate_label(request):
    event_id = request.data.get("event_id")

    if validator.is_missing([event_id]):
        return MissingInformation()
    if not validator.is_valid([[event_id, str]]):
        return InvalidParameters()

    try:
        event = Event.objects.filter(id=event_id).first()
        if not event:
            return EventNotFound()
            
        # Set duplicate status to True
        event.is_duplicate = True
        event.save()
        
        return Success({"status": "success", "message": "Duplicate label added to event."})
    except Exception as e:
        logger.error(f"Error adding duplicate label: {e}")
        return ServerProcessingError(message="Error adding duplicate label: "+str(e))


@api_view(["GET"])
def get_duplicate_events(request):
    """Hidden events for the recovery view, selected by ?scope=.

    scope=flagged (default): rows hidden WITHOUT a surviving canonical — the
    old scraper's flags and manual marks. scope=merged: duplicate collapses
    (canonical set), each reporting what was kept instead. scope=non_event:
    rows the extractor classified is_event=False, hidden from the feeds by
    that classification ALONE — the only surface where a misclassification
    can be seen and reversed, because nothing else lists them. scope=all:
    flagged + merged. Whatever the scope, anything listed really is
    restorable: remove_duplicate_label clears every hiding flag.

    No start_date floor: a wrongly-hidden event is usually past-dated, and a
    24h window made most of them unreachable. Newest-flagged first, bounded.
    """
    try:
        limit = min(int(request.GET.get("limit", 200)), 500)
        offset = max(0, int(request.GET.get("offset", 0)))
    except (TypeError, ValueError):
        limit, offset = 200, 0
    try:
        # scope=flagged (default) lists rows hidden WITHOUT a surviving
        # counterpart — the old scraper's flags and manual marks, i.e. the ones
        # a human might actually want back. Including proper collapses by
        # default would bury those ~2k restorable rows under ~25k re-scrape
        # husks. scope=merged lists exactly those collapses (each with the row
        # it was hidden behind, below) so the owner can audit them on demand
        # instead of searching the main page for each twin; scope=all is both.
        scope = request.GET.get("scope", "flagged")
        base = (Event.objects
                .filter(Q(is_duplicate=True) | Q(suppressed=True))
                .select_related('venue', 'poster', 'canonical')
                .order_by('-created_at'))
        if scope == "merged":
            base = base.filter(canonical__isnull=False)
        elif scope == "non_event":
            # Hidden by classification ALONE. Rows that are also duplicates
            # or suppressed belong to the other scopes; without this surface
            # a wrong is_event=False verdict was invisible and irreversible
            # from the admin (review 2026-09-02: "no admin path to flip
            # is_event back").
            base = (Event.objects
                    .filter(is_event=False, is_duplicate=False,
                            suppressed=False)
                    .select_related('venue', 'poster', 'canonical')
                    .order_by('-created_at'))
        elif scope != "all":
            base = base.filter(canonical__isnull=True)
        total = base.count()
        duplicate_events = list(base[offset:offset + limit])
        event_serializer = EventSerializer(duplicate_events, many=True)
        # Why each row is hidden, and what it was hidden BEHIND. Without this
        # the owner had to go back to the main page and search for the twin to
        # judge a restore (his words, 2026-08-30). canonical is only set by a
        # duplicate collapse; the rest are the old scraper's auto-flags.
        rows = event_serializer.data
        for item, event in zip(rows, duplicate_events):
            keeper = event.canonical
            item["hidden_reason"] = (
                "classified_non_event" if scope == "non_event"
                else "duplicate" if keeper
                else "flagged_by_scraper")
            item["kept_instead"] = ({
                "id": keeper.id,
                "name": keeper.name,
                "start_date": keeper.start_date,
                "orig_link": keeper.orig_link,
            } if keeper else None)
        return Success({"status": "success", "total": total, "offset": offset,
                        "scope": scope, "duplicate_events": rows})
    except Exception as e:
        logger.error(f"Error retrieving duplicate events: {e}")
        return ServerProcessingError(message="Error retrieving duplicate events: "+str(e))


@api_view(["GET"])
def get_event_matches(request):
    """Ticket 1: candidate duplicate PAIRS for side-by-side review.

    Unlike get_duplicate_events (which returns a flat list of flagged events and
    a keeper summary), this returns both full events of each pair so
    the owner can actually compare them. Ordered most-confident first.
    """
    status = request.GET.get("status", "pending")
    try:
        limit = max(1, min(int(request.GET.get("limit", 50)), 200))
    except (TypeError, ValueError):
        limit = 50

    try:
        # Exclude pairs whose events are already suppressed. With chained pairs
        # (A,B) then (B,C), keeping B in the second pair would clear its
        # suppression and resurrect a duplicate the owner had already hidden.
        # One base queryset for both the page and the count, so the "N pairs to
        # review" header can never disagree with the list under it.
        # A pair whose events have BOTH already happened is not a decision
        # worth anyone's time: measured 2026-09-02, 1,532 of 1,676 pending
        # pairs were exactly that, which is why the queue read as junk
        # ("events that have already happened should not be included on the
        # duplicate page", owner). Undated rows never "pass" and are precisely
        # what needs a human, so they stay.
        # localdate(), not now().date(): the __date lookup casts the column
        # to the project timezone (America/Los_Angeles), so a UTC "today"
        # disagrees with it for the last 7-8 hours of every LA day. Tonight's
        # events would drop out of the queue from ~5pm onward - exactly when
        # the owner would sit down to clear duplicates before that night.
        today = timezone.localdate()
        visible = reviewable_matches(today)
        # Chronological, soonest first (owner: "events on the duplicate page
        # should be in chronological order"). Undated pairs sort last rather
        # than leading the list, which is where NULLs would otherwise land.
        matches = (visible.filter(status=status)
                   .select_related('event_a', 'event_a__venue', 'event_a__poster',
                                   'event_b', 'event_b__venue', 'event_b__poster')
                   # Rank on the date that KEPT the pair alive. Sorting by
                   # the earlier of the two put a pair whose other side is
                   # eight months past at the very top, so "chronological"
                   # opened on January - the opposite of what was asked for.
                   # A Case with no ELSE yields NULL, so a past side simply
                   # stops counting.
                   .annotate(
                       _a_upcoming=Case(
                           When(event_a__start_date__date__gte=today,
                                then=F('event_a__start_date')),
                           output_field=DateTimeField()),
                       _b_upcoming=Case(
                           When(event_b__start_date__date__gte=today,
                                then=F('event_b__start_date')),
                           output_field=DateTimeField()))
                   .annotate(_soonest=Least(
                       Coalesce('_a_upcoming', '_b_upcoming'),
                       Coalesce('_b_upcoming', '_a_upcoming')))
                   .order_by(F('_soonest').asc(nulls_last=True), 'id')[:limit])
        data = []
        for m in matches:
            row = {
                "match_id": m.id,
                "score": m.score,
                "match_type": m.match_type,
                "event_a": EventSerializer(m.event_a).data,
                "event_b": EventSerializer(m.event_b).data,
            }
            row.update(pair_reason_payload(
                m.match_type,
                event_signature(m.event_a),
                event_signature(m.event_b)))
            data.append(row)
        pending_total = visible.filter(status='pending').count()
        return Success({"matches": data, "pending_total": pending_total})
    except Exception as e:
        logger.error(f"Error retrieving event matches: {e}")
        return ServerProcessingError(message="Error retrieving event matches: " + str(e))


def delete_with_blacklist(events, reason):
    """Hard-delete events, blacklisting each post no surviving listing uses."""
    ids = [e.id for e in events]
    for ev in events:
        if not ev.orig_link or link_still_in_use(ev.orig_link, ids):
            continue
        if not BlacklistedLink.objects.filter(url=ev.orig_link).exists():
            BlacklistedLink.objects.create(url=ev.orig_link, reason=reason)
    for ev in events:
        ev.delete()


def _local_day(event):
    return timezone.localtime(event.start_date).date() if event.start_date else None


def _group_posts(g, events):
    """Instagram posts in a review group. Later weeks of the same posts are
    the same cluster (Toledo Rooftop Sat/Sun, Ololo's eight cards, owner
    screenshots 2026-11-14); one decision already carries, so the page
    should not list them again.

    Use instagram_post_id so a blank shortcode + reel/p URL still matches
    the shortcode-bearing twin of the same post (LAF-218).
    """
    from event.series import instagram_post_id
    posts = set()
    for i in g['ids']:
        posts.add(instagram_post_id(events[i]))
    return frozenset(posts)


def _pair_row_with_reason(m):
    """One pending pair for the groups API, with why-it-matched chips."""
    row = {
        "match_id": m.id,
        "event_a_id": m.event_a_id,
        "event_b_id": m.event_b_id,
        "score": m.score,
        "match_type": m.match_type,
    }
    row.update(pair_reason_payload(
        m.match_type,
        event_signature(m.event_a),
        event_signature(m.event_b)))
    return row


def _collapse_later_weeks(ordered, events):
    """Keep the soonest group of each set of posts; count skipped later weeks.

    A later cluster whose posts are the same set, or a subset (Saint-Jacques
    with two extra rows one week), is the series, not a new decision.
    Different posts with the same artwork stay separate — that is a new
    flyer, and Happy Hour at two venues must not vanish into one card.
    """
    shown = []
    later_dates = []
    collapsed = []
    for g in ordered:
        posts = _group_posts(g, events)
        twin = None
        for i, prev in enumerate(shown):
            if posts <= prev or prev <= posts:
                twin = i
                break
        if twin is not None:
            later_dates[twin] += 1
            continue
        shown.append(posts)
        later_dates.append(0)
        collapsed.append(g)
    return collapsed, later_dates


@api_view(["GET"])
def get_event_match_groups(request):
    """The review page as GROUPS.

    Strong pending edges (exact same Instagram post, or score at/above
    STRONG_GROUP_SCORE) connected through shared events form one card, plus
    identical flyer URL on that local day among those strong members.
    Weak review edges (same_place_day / mid-flyer / wide-net 80–85) stay
    their own pair so they cannot transitive-glue unrelated same-day events
    into one card with a union of reason chips (owner 2026-12-02 Dec 5
    CDMX 17@85%; earlier 2026-11-29 36@91%).

    Later weeks of the SAME posts are not listed: a verdict already carries
    (Toledo Rooftop / Ololo / Saint-Jacques, owner 2026-11-14). Different
    posts with the same artwork stay separate. Soonest first; `offset`/`limit`
    page through the groups.
    """
    try:
        limit = max(1, min(int(request.GET.get("limit", 20)), 100))
        offset = max(0, int(request.GET.get("offset", 0)))
    except (TypeError, ValueError):
        limit, offset = 20, 0
    try:
        today = timezone.localdate()
        matches = list(reviewable_matches(today).filter(status='pending')
                       .select_related('event_a', 'event_a__venue', 'event_a__poster',
                                       'event_b', 'event_b__venue', 'event_b__poster')
                       .order_by('id'))
        events, group_list = partition_pending_match_groups(matches)

        def soonest(g):
            days = [_local_day(events[i]) for i in g['ids']]
            upcoming = [d for d in days if d and d >= today]
            # Prefer soonest day; break ties by smallest match id for a
            # stable order key across otherwise equal groups.
            return (not upcoming, min(upcoming) if upcoming else today,
                    min(m.id for m in g['pairs']))

        ordered = sorted(group_list, key=soonest)
        ordered, later_dates = _collapse_later_weeks(ordered, events)
        page = ordered[offset:offset + limit]
        data = []
        for idx, g in enumerate(page):
            # Same pick as before (completeness, then oldest id). The
            # reason names the tier that decided it, so the review page
            # can stop labelling every suggestion "More text" (owner
            # 2027-01-02). Ranking itself is unchanged.
            winner, keep_why = suggested_keep(events[eid] for eid in g['ids'])
            suggested = winner.id
            # Match id, not event id: stable unique key per connected component.
            data.append({
                "key": min(m.id for m in g['pairs']),
                "strong": bool(g.get('strong')),
                "soonest": (soonest(g)[1].isoformat() if not soonest(g)[0] else None),
                "later_dates": later_dates[offset + idx],
                "suggested_keep_id": suggested,
                "suggested_keep_reason": keep_why,
                "events": [EventSerializer(events[i]).data
                           for i in sorted(g['ids'], key=lambda i: (events[i].start_date is None,
                                                                    events[i].start_date or timezone.now(), i))],
                "pairs": [_pair_row_with_reason(m) for m in g['pairs']],
            })
        return Success({"groups": data, "total_groups": len(ordered),
                        "pending_total": len(matches), "offset": offset, "limit": limit})
    except Exception as e:
        logger.error(f"Error grouping event matches: {e}")
        return ServerProcessingError(message="Error grouping event matches: " + str(e))


@api_view(["POST"])
def resolve_event_match_group(request):
    """One verdict for a whole group.

    match_ids: the group's pairs (only PENDING ones are acted on; a pair the
    owner already decided is never redone).
    action: keep (keep_id or keep_ids, members of the group) -> unselected
            members hide behind the most complete selected listing; pairs
            among selected listings are rejected (two of three can stay);
            keep_all -> every pair rejected, nothing hidden;
            delete_all -> every member deleted, posts blacklisted unless a
            surviving listing still uses them.
    Verdicts carry to the other dates of the same posts: a keep through
    carry_keep_to_other_dates, "keep all" through
    carry_rejection_to_other_dates (both in event/verdicts.py). Deletion
    does not carry.
    """
    match_ids = request.data.get("match_ids")
    action = request.data.get("action")
    keep_id = request.data.get("keep_id")
    keep_ids_raw = request.data.get("keep_ids")
    if validator.is_missing([match_ids, action]) or not isinstance(match_ids, list):
        return MissingInformation()
    if action not in ("keep", "keep_all", "delete_all"):
        return InvalidParameters()
    try:
        ids = [int(x) for x in match_ids]
        keep_id = int(keep_id) if keep_id is not None else None
        if keep_ids_raw is None:
            chosen_ids = [keep_id] if keep_id is not None else []
        else:
            if not isinstance(keep_ids_raw, list) or len(keep_ids_raw) == 0:
                return InvalidParameters()
            chosen_ids = [int(x) for x in keep_ids_raw]
    except (TypeError, ValueError):
        return InvalidParameters()
    try:
        with transaction.atomic():
            pending = list(EventMatch.objects.select_related('event_a', 'event_b')
                           .filter(id__in=ids, status='pending'))
            members = {}
            for m in pending:
                members[m.event_a_id] = m.event_a
                members[m.event_b_id] = m.event_b
            if action == "keep":
                if not chosen_ids or any(eid not in members for eid in chosen_ids):
                    return InvalidParameters()
                keep_set = set(chosen_ids)
                if keep_set == set(members):
                    action = "keep_all"
                else:
                    kept_rows = [members[eid] for eid in keep_set]
                    keep = max(kept_rows, key=lambda e: (completeness(e), -e.id))
                    losers = [ev for eid, ev in members.items() if eid not in keep_set]
                    for ev in losers:
                        keep_over(keep, ev)
                    for m in pending:
                        both_kept = (m.event_a_id in keep_set
                                     and m.event_b_id in keep_set)
                        m.status = 'rejected' if both_kept else 'confirmed'
                        m.reviewed_at = timezone.now()
                        m.save(update_fields=['status', 'reviewed_at'])
                        if both_kept:
                            carry_rejection_to_other_dates(m.event_a, m.event_b)
                    carry_keep_to_other_dates(keep, losers)
            if action == "keep_all":
                for m in pending:
                    m.status = 'rejected'
                    m.reviewed_at = timezone.now()
                    m.save(update_fields=['status', 'reviewed_at'])
                    carry_rejection_to_other_dates(m.event_a, m.event_b)
            elif action == "delete_all":
                delete_with_blacklist(list(members.values()), "Deleted from duplicates review")
        return Success({"status": "success", "resolved": action, "pairs": len(pending)})
    except Exception as e:
        logger.error(f"Error resolving event match group: {e}")
        return ServerProcessingError(message="Error resolving event match group: " + str(e))


@api_view(["POST"])
def resolve_event_match(request):
    """Ticket 1: the owner's verdict on a candidate pair.

    action:
      keep_a / keep_b  -> suppress the other event (recoverable: suppressed=True
                          + canonical set, never deleted) and confirm the match
      not_duplicate    -> reject the match, touch neither event
      delete_both      -> hard-delete BOTH events (blacklisting their source
                          posts unless a third event still uses the link);
                          the match row cascades away, so this one is NOT
                          re-resolvable
    """
    match_id = request.data.get("match_id")
    action = request.data.get("action")

    if validator.is_missing([match_id, action]):
        return MissingInformation()
    if action not in ("keep_a", "keep_b", "not_duplicate", "delete_both"):
        return InvalidParameters()
    try:
        match_id = int(match_id)
    except (TypeError, ValueError):
        return InvalidParameters()

    try:
        match = EventMatch.objects.select_related('event_a', 'event_b').filter(id=match_id).first()
        if not match:
            return EventNotFound()

        # All-or-nothing: keep/drop/match mutations must commit together, or a
        # mid-way failure would leave one event mutated and the pair still
        # pending. Re-resolving a pair is allowed (the owner may change their
        # mind) and is idempotent — EXCEPT delete_both, which removes the pair
        # itself; a retry gets EventNotFound.
        with transaction.atomic():
            if action == "delete_both":
                # The owner judged BOTH candidates junk ("there should be a
                # way to delete both", 2026-08-30). Blacklist first, same rule
                # as AdminEvent.delete, so the nightly scrape cannot re-ingest
                # either post; then hard-delete. EventMatch FKs are CASCADE,
                # so deleting the events removes the pair row too.
                pair_ids = [match.event_a_id, match.event_b_id]
                for ev in (match.event_a, match.event_b):
                    if not ev.orig_link:
                        continue
                    # A third event may share the link (exact-link clusters
                    # of 3+ candidates). Blacklisting would block the scrape
                    # from ever refreshing that survivor — skip it. Same
                    # definition of "survivor" as AdminEvent.delete.
                    if link_still_in_use(ev.orig_link, pair_ids):
                        continue
                    if not BlacklistedLink.objects.filter(
                            url=ev.orig_link).exists():
                        BlacklistedLink.objects.create(
                            url=ev.orig_link,
                            reason="Deleted from duplicates review")
                match.event_a.delete()
                match.event_b.delete()
                return Success({"deleted": True})
            if action == "not_duplicate":
                match.status = "rejected"
                carry_rejection_to_other_dates(match.event_a, match.event_b)
            else:
                keep = match.event_a if action == "keep_a" else match.event_b
                drop = match.event_b if action == "keep_a" else match.event_a
                # The owner chose to keep this event, so it must be visible;
                # keep_over also clears any stale is_duplicate flag left by
                # the old scraper and hides the other behind it (recoverable).
                keep_over(keep, drop)
                match.status = "confirmed"
                # The same two posts on their other dates get the same verdict.
                carry_keep_to_other_dates(keep, [drop])

            match.reviewed_at = timezone.now()
            match.save(update_fields=['status', 'reviewed_at'])
        return Success({"status": "success", "resolved": action})
    except Exception as e:
        logger.error(f"Error resolving event match: {e}")
        return ServerProcessingError(message="Error resolving event match: " + str(e))


@api_view(["GET"])
def list_locations(request):
    try:
        locations = set()
        has_general = False

        for account in Account.objects.all():
            if account.forLocation:
                locations.add(account.forLocation)
            else:
                has_general = True

        result = []
        if has_general:
            result.append("general")
        result.extend(sorted(locations))

        return Success(result)
    except Exception as e:
        logger.error(f"Error listing locations: {e}")
        return ServerProcessingError()


@api_view(["GET"])
def list_served_cities_public(request):
    """Public served metros + map centers (builtins and admin-added)."""
    try:
        from c_admin.city_registry import (
            list_served_cities,
            resolve_out_of_region_miles,
        )
        rows = []
        for row in list_served_cities():
            rows.append({
                'name': row['name'],
                'slug': row['slug'],
                'lat': row.get('center_lat'),
                'lng': row.get('center_lng'),
                # Display/sort threshold; null/missing → 20 (Phase 4).
                'out_of_region_miles': resolve_out_of_region_miles(
                    row.get('out_of_region_miles')
                ),
                'timezone': (row.get('timezone') or '').strip() or None,
            })
        return Success(rows)
    except Exception as e:
        logger.error(f"Error listing served cities: {e}")
        return ServerProcessingError()


@api_view(["POST"])
def report_client_error(request):
    """Record a browser-side crash reported by the FE ErrorBoundary.

    Deliberately unauthenticated: the page that needs to report is the page
    that just fell over, and asking it for a valid session is asking for the
    report we will not get. Everything here is untrusted input from the open
    internet, so it is length-capped, rate-capped per source, and only ever
    written to a log — never to the database, never rendered anywhere.
    """
    from django.utils import timezone as _tz

    source = _client_error_source(request)
    minute = int(_tz.now().timestamp() // 60)

    # Drop older buckets first so the bookkeeping cannot grow without bound.
    for stale in [k for k in _client_error_hits if k[1] < minute - 2]:
        _client_error_hits.pop(stale, None)
    for stale in [k for k in _client_error_totals if k < minute - 2]:
        _client_error_totals.pop(stale, None)

    # Validate BEFORE spending any budget. Counting rejected junk first let an
    # attacker fire empty bodies to exhaust the minute's allowance, so genuine
    # ErrorBoundary reports were dropped for the rest of that minute - and
    # because nothing was written, the log showed no sign it had happened.
    data = request.data if isinstance(request.data, dict) else {}
    message = _log_safe(data.get("message"), 500).strip()
    if not message:
        return InvalidParameters()

    total = _client_error_totals.get(minute, 0) + 1
    _client_error_totals[minute] = total
    if total > CLIENT_ERROR_MAX_PER_MIN_TOTAL:
        # One line per minute per worker, so a suppressed flood is visible in
        # the log rather than looking like silence.
        if total == CLIENT_ERROR_MAX_PER_MIN_TOTAL + 1:
            client_error_logger.warning(
                "CLIENT CRASH THROTTLED: over %d reports this minute; "
                "further reports dropped until the next minute",
                CLIENT_ERROR_MAX_PER_MIN_TOTAL)
        return Success({"recorded": False, "throttled": True})

    key = (source, minute)
    if key not in _client_error_hits and len(_client_error_hits) >= CLIENT_ERROR_MAX_TRACKED:
        return Success({"recorded": False, "throttled": True})
    seen = _client_error_hits.get(key, 0) + 1
    _client_error_hits[key] = seen
    if seen > CLIENT_ERROR_MAX_PER_MIN:
        return Success({"recorded": False, "throttled": True})

    path = _log_safe(data.get("path"), 200)
    stack = _log_safe(data.get("stack"), 2000)
    component = _log_safe(data.get("component"), 1000)
    client_error_logger.warning(
        "CLIENT CRASH path=%s source=%s message=%s | stack=%s | component=%s"
        % (path, source, message, stack, component))
    return Success({"recorded": True})
