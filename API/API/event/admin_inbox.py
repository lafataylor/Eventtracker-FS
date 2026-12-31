"""Admin Manage Events inbox helpers (LAF-124, 2026-12-01).

City summary + paginated list for the sticky city dropdown. Mirrors the FE
city matching rules in adminEventsCity.ts (assigned forLocation tokens, with
poster.forLocation fallback). Series collapse happens before count / page /
search / filter / sort so admin cards stay one-per-series.
"""
from datetime import datetime, timedelta
import re

from django.db.models import Q
from django.utils import timezone

from c_admin.city_registry import city_slug as _registry_slug, served_city_names

from .series import collapse_series


ADMIN_EVENTS_ALL_CITIES = 'all'

# Fallback when the registry is unavailable (migrations). Prefer
# admin_events_cities() at call time so New city… rows appear immediately.
ADMIN_EVENTS_CITIES = (
    'Los Angeles',
    'Mexico City',
    'Berlin',
    'Bali',
)

_PAGE_LIMIT_DEFAULT = 25
_PAGE_LIMIT_MAX = 100


def _city_slug(value):
    return _registry_slug(value) or re.sub(r'[-\s]+', '', (value or '').lower())


def admin_events_cities():
    """Canonical metros for Manage Events (registry, then builtin fallback)."""
    names = served_city_names()
    return names if names else ADMIN_EVENTS_CITIES


def _known_slugs():
    return {_city_slug(c): c for c in admin_events_cities()}


def normalize_admin_city(raw):
    """Return canonical city value ('all' or a known metro), or None if bad."""
    if raw is None:
        return None
    value = str(raw).strip()
    if not value:
        return None
    if _city_slug(value) == ADMIN_EVENTS_ALL_CITIES or value.lower() == 'all cities':
        return ADMIN_EVENTS_ALL_CITIES
    return _known_slugs().get(_city_slug(value))


def admin_event_city_tokens(event):
    raw = (getattr(event, 'forLocation', None)
           or getattr(getattr(event, 'poster', None), 'forLocation', None)
           or '')
    raw = (raw or '').strip()
    if not raw:
        return []
    tokens = []
    for part in raw.split(','):
        part = part.strip()
        if part and part.lower() != 'general':
            tokens.append(part)
    return tokens


def event_matches_admin_city(event, city):
    if not city or city == ADMIN_EVENTS_ALL_CITIES:
        return True
    want = _city_slug(city)
    return any(_city_slug(token) == want for token in admin_event_city_tokens(event))


def listed_admin_events_queryset(Event, now=None):
    """Upcoming / short-run inbox queryset (same rules as AdminEvent.get).

    2026-12-13 (LAF-266): keep a row while the public feed would still show
    it. Floor is ``feed_visibility_floor`` (yesterday until 5 AM Pacific,
    then today), not calendar midnight. Undated rows still fail both
    branches on purpose.

    2026-12-31: load the loosest city floor so a Tokyo row the Tokyo page
    still shows is not dropped while Los Angeles is already past 5 AM.
    A single-city filter tightens to that city's floor afterwards.
    """
    from .views import SHORT_RUN, loosest_feed_visibility_floor

    floor = loosest_feed_visibility_floor(now)
    listed = (Q(start_date__gte=floor)
              | Q(end_date__gte=floor,
                  start_date__gte=floor - SHORT_RUN))
    return (Event.objects
            .filter(listed, is_duplicate=False, suppressed=False)
            .exclude(is_event=False)
            .select_related('venue', 'poster')
            .order_by('start_date', 'id'))


def collapsed_admin_inbox(Event, now=None):
    """One card per series, after the same clock-end hide as the public feed.

    Parseable ``end_time`` rows leave one hour after that end; Late and
    date-only rows keep the overnight calendar floor (LAF-88 / LAF-266).
    """
    from .views import drop_past_clock_ends

    return collapse_series(
        drop_past_clock_ends(listed_admin_events_queryset(Event, now=now),
                             now=now))


def city_summary_rows(events):
    """All cities + served metros with collapsed-card counts."""
    cities = admin_events_cities()
    known = _known_slugs()
    counts = {c: 0 for c in cities}
    total = 0
    for event in events:
        total += 1
        matched = False
        for token in admin_event_city_tokens(event):
            metro = known.get(_city_slug(token))
            if metro:
                counts[metro] += 1
                matched = True
                # One card can count in multiple metros when tagged with both.
        # Untagged / other-city cards still sit under All cities only.
        _ = matched
    rows = [{
        'city': ADMIN_EVENTS_ALL_CITIES,
        'label': 'All cities',
        'count': total,
    }]
    for city in cities:
        rows.append({'city': city, 'label': city, 'count': counts[city]})
    return rows


def _norm(value):
    return (value or '').strip().lower()


def _squash(value):
    return re.sub(r'[^a-z0-9]', '', _norm(value))


def event_matches_admin_search(event, query):
    """Mirror FE SearchBar eventMatchesTerm for admin inbox search."""
    q = _norm(query)
    if not q:
        return True
    venue = getattr(event, 'venue', None)
    fields = [
        event.name,
        event.artist,
        event.opener,
        event.host,
        event.promoter,
        event.offering,
        event.genres,
        event.forLocation,
        getattr(getattr(event, 'poster', None), 'user', None),
        getattr(venue, 'name', None),
        getattr(venue, 'address', None),
        getattr(venue, 'city', None),
        getattr(venue, 'state', None),
        getattr(venue, 'country', None),
    ]
    if any(q in _norm(field) for field in fields):
        return True
    sq = _squash(query)
    if len(sq) < 3:
        return False
    squash_fields = [
        event.name,
        event.artist,
        event.opener,
        event.host,
        event.promoter,
        event.offering,
        event.genres,
        event.forLocation,
        getattr(getattr(event, 'poster', None), 'user', None),
    ]
    return any(sq in _squash(field) for field in squash_fields)


def _parse_price(price):
    if not price:
        return 0.0
    if price in ('NO COVER', 'Free'):
        return 0.0
    if price in ('SOLD OUT', 'NaN'):
        return float('inf')
    try:
        return float(re.sub(r'[^0-9.\-]+', '', price) or 0)
    except ValueError:
        return 0.0


def _convert_to_24hr(value):
    """Loose 12h → comparable time string; empty → None."""
    text = (value or '').strip()
    if not text:
        return None
    for fmt in ('%I:%M %p', '%I:%M%p', '%H:%M', '%H:%M:%S'):
        try:
            return datetime.strptime(text.upper().replace('.', ''), fmt).time()
        except ValueError:
            continue
    return None


def _sort_key(event, field):
    venue = getattr(event, 'venue', None)
    poster = getattr(event, 'poster', None)
    if field == 'name':
        return _norm(event.name)
    if field == 'artist':
        return _norm(event.artist)
    if field == 'host':
        return _norm(event.host)
    if field == 'promoter':
        return _norm(event.promoter)
    if field == 'ticket_link':
        return _norm(event.ticket_link)
    if field == 'late':
        return _norm(event.late)
    if field == 'link_in_bio':
        return _norm(str(event.link_in_bio))
    if field == 'rsvp_required':
        return _norm(str(event.rsvp_required))
    if field == 'num_events':
        return _norm(str(event.num_events))
    if field == 'city':
        return _norm(getattr(venue, 'city', None))
    if field == 'state':
        return _norm(getattr(venue, 'state', None))
    if field == 'country':
        return _norm(getattr(venue, 'country', None))
    if field == 'account':
        return _norm(getattr(poster, 'user', None))
    if field == 'with_opener':
        return _norm(event.opener)
    if field == 'age':
        return _norm(event.age_barrier)
    if field == 'offerings':
        return _norm(event.offering)
    if field == 'venue' or field == 'address':
        # FE "address" sort uses venue name historically in some paths;
        # prefer address text when sorting by address.
        if field == 'address':
            return _norm(getattr(venue, 'address', None) or getattr(venue, 'name', None))
        return _norm(getattr(venue, 'name', None))
    if field == 'price':
        return _parse_price(event.price)
    if field in ('timestamp', 'created_at', 'start_date', 'end_date'):
        value = getattr(event, field, None)
        if value is None:
            # Sort undated last for asc; Python can't compare None to datetime
            # reliably across versions — use a far sentinel via tuple flag.
            return (1, timezone.make_aware(datetime(1970, 1, 1)))
        return (0, value)
    if field in ('start_time', 'end_time'):
        t = _convert_to_24hr(getattr(event, field, None))
        if t is None:
            return (1, datetime(1970, 1, 1).time())
        return (0, t)
    return _norm(str(getattr(event, field, '') or ''))


def sort_admin_events(events, sort_value):
    """sort_value like 'start_date_asc' / 'name_desc' / '' (keep order)."""
    if not sort_value:
        return list(events)
    raw = str(sort_value).strip()
    if not raw or raw.lower() == 'none':
        return list(events)
    last = raw.rfind('_')
    if last <= 0:
        return list(events)
    field = raw[:last]
    order = raw[last + 1:]
    reverse = order == 'desc'
    keyed = [(_sort_key(e, field), getattr(e, 'id', 0), e) for e in events]
    keyed.sort(key=lambda row: (row[0], row[1]), reverse=reverse)
    return [row[2] for row in keyed]


def _nearest_1pm_pst(now=None):
    """Mirror FE Filter.getNearest1PM_PST for admin Run filter."""
    now = now or timezone.now()
    # FE builds a UTC datetime whose clock equals PST 1 PM (UTC 21:00 prior
    # day math). Approximate with America/Los_Angeles local 13:00.
    local = timezone.localtime(now)
    candidate = local.replace(hour=13, minute=0, second=0, microsecond=0)
    if candidate > local:
        candidate = candidate - timedelta(days=1)
    return candidate


def _parse_admin_day(raw):
    """Accept YYYY-MM-DD or FE Filter's MM/DD/YYYY."""
    text = str(raw or '').strip()
    if not text:
        return None
    for fmt, size in (('%Y-%m-%d', 10), ('%m/%d/%Y', 10)):
        try:
            return datetime.strptime(text[:size], fmt).date()
        except ValueError:
            continue
    return None


def apply_admin_filters(events, *, account=None, run=None,
                        date=None, date_from=None, date_to=None):
    rows = list(events)
    if account:
        prefix = account.strip().lower()
        rows = [
            e for e in rows
            if _norm(getattr(getattr(e, 'poster', None), 'user', None)).startswith(prefix)
        ]
    if run:
        run_value = run if isinstance(run, str) else getattr(run, 'value', run)
        # FE may pass the Option object serialized as "[object Object]"; prefer
        # an explicit lastRun / olderRuns string from the page helper.
        if hasattr(run_value, 'get'):
            run_value = run_value.get('value', run_value)
        run_value = _norm(str(run_value or '')).replace('-', '').replace('_', '')
        cutoff = _nearest_1pm_pst()
        if run_value == 'lastrun':
            rows = [e for e in rows if e.created_at and e.created_at >= cutoff]
        elif run_value == 'olderruns':
            rows = [e for e in rows if e.created_at and e.created_at < cutoff]
    if date_from or date_to or date:
        filtered = []
        for e in rows:
            ts = e.timestamp
            if not ts:
                continue
            local_day = timezone.localtime(ts).date()
            if date:
                want = _parse_admin_day(date)
                if want and local_day == want:
                    filtered.append(e)
                continue
            ok = True
            start = _parse_admin_day(date_from) if date_from else None
            end = _parse_admin_day(date_to) if date_to else None
            if date_from and start is None:
                ok = False
            if date_to and end is None:
                ok = False
            if start is not None:
                ok = ok and local_day >= start
            if end is not None:
                ok = ok and local_day <= end
            if ok:
                filtered.append(e)
        rows = filtered
    return rows


def _event_passes_city_floor(event, city, now=None):
    """True when this city's public floor would still list the row."""
    from .views import SHORT_RUN, feed_visibility_floor

    floor = feed_visibility_floor(now, city=city)
    start = getattr(event, 'start_date', None)
    end = getattr(event, 'end_date', None)
    if start is not None and start >= floor:
        return True
    if (
        end is not None
        and end >= floor
        and start is not None
        and start >= floor - SHORT_RUN
    ):
        return True
    return False


def filter_admin_events(events, city, *, q=None, account=None, run=None,
                        date=None, date_from=None, date_to=None):
    rows = [e for e in events if event_matches_admin_city(e, city)]
    if city and city != ADMIN_EVENTS_ALL_CITIES:
        rows = [e for e in rows if _event_passes_city_floor(e, city)]
    if q and str(q).strip():
        rows = [e for e in rows if event_matches_admin_search(e, str(q))]
    rows = apply_admin_filters(
        rows, account=account, run=run,
        date=date, date_from=date_from, date_to=date_to,
    )
    return rows


def parse_page_params(request):
    """Return (limit, offset) or (None, None) when caller wants legacy shape."""
    raw_limit = request.GET.get('limit')
    raw_offset = request.GET.get('offset')
    # Paginated mode when limit is present, or city/q/sort/filter params ask
    # for the new envelope. summary=cities is handled separately.
    wants_page = (
        raw_limit is not None
        or raw_offset is not None
        or request.GET.get('city') is not None
        or request.GET.get('q') is not None
        or request.GET.get('sort') is not None
        or request.GET.get('account') is not None
        or request.GET.get('run') is not None
        or request.GET.get('date') is not None
        or request.GET.get('date_from') is not None
        or request.GET.get('date_to') is not None
    )
    if not wants_page:
        return None, None
    try:
        limit = int(raw_limit) if raw_limit is not None else _PAGE_LIMIT_DEFAULT
    except (TypeError, ValueError):
        limit = _PAGE_LIMIT_DEFAULT
    try:
        offset = int(raw_offset) if raw_offset is not None else 0
    except (TypeError, ValueError):
        offset = 0
    limit = max(1, min(limit, _PAGE_LIMIT_MAX))
    offset = max(0, offset)
    return limit, offset


def page_admin_events(events, *, city, limit, offset, sort='', q=None,
                      account=None, run=None, date=None,
                      date_from=None, date_to=None):
    city_value = normalize_admin_city(city) or ADMIN_EVENTS_ALL_CITIES
    filtered = filter_admin_events(
        events, city_value, q=q, account=account, run=run,
        date=date, date_from=date_from, date_to=date_to,
    )
    # Default admin sort: soonest start first (FE defaultAdminEventsSort).
    sorted_rows = sort_admin_events(filtered, sort or 'start_date_asc')
    total = len(sorted_rows)
    page = sorted_rows[offset:offset + limit]
    return {
        'events': page,
        'total': total,
        'offset': offset,
        'limit': limit,
        'has_more': offset + limit < total,
        'city': city_value,
    }
