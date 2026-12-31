"""Shared served-city registry (LAF-141, 2026-12-04).

One place for metro names, neighborhood aliases, and downtown map pins.
Builtins keep the four live cities working with zero DB rows; admin-created
cities (and optional overrides) live in ServedCity. Drop filter, admin
dropdowns, dedupe city gate, and map centers all read through list_served_cities.

Places API suggestions are intentionally stubbed — empty alias lists are fine;
the city name itself is always treated as an alias so OTHER+city keeps events.

Out-of-region miles (Phase 4) is display/sort only — never keep/drop.
"""
from __future__ import annotations

import json
import re
import unicodedata

# FE cityRegion.OUT_OF_REGION_MILES default; builtins and null DB → this.
DEFAULT_OUT_OF_REGION_MILES = 20.0

# Downtown pins match FE cityRegion.CITY_CENTERS (civic / tourist centers).
BUILTIN_CITY_CENTERS = {
    'Mexico City': (19.4326, -99.1332),
    'Los Angeles': (34.0522, -118.2437),
    'Berlin': (52.5163, 13.3777),
    'Bali': (-8.6705, 115.2126),
}

# Owner order under All cities (Manage Events / Manage Accounts).
BUILTIN_CITY_ORDER = (
    'Los Angeles',
    'Mexico City',
    'Berlin',
    'Bali',
)

# Safety-net aliases under the metro classifier (was SERVED_METRO_AREAS).
# A wrong entry here can only keep an event (fail open), never hide one.
BUILTIN_ALIASES = {
    'Mexico City': (
        'mexico city', 'cdmx', 'ciudad de mexico', 'df', 'roma', 'roma norte',
        'roma sur', 'condesa', 'hipodromo', 'polanco', 'juarez',
        'colonia juarez', 'cuauhtemoc', 'coyoacan', 'centro',
        'centro historico', 'narvarte', 'del valle', 'napoles', 'san rafael',
        'santa maria la ribera', 'doctores', 'escandon', 'tlalpan',
        'san angel', 'xochimilco', 'benito juarez', 'miguel hidalgo',
        'azcapotzalco', 'santa fe', 'lomas de chapultepec', 'anzures',
        'tabacalera', 'obrera', 'portales', 'san miguel chapultepec',
        'chapultepec', 'tacubaya', 'mixcoac', 'iztapalapa', 'coyoacán',
    ),
    'Berlin': (
        'berlin', 'kreuzberg', 'neukolln', 'neukoelln', 'friedrichshain',
        'mitte', 'prenzlauer berg', 'wedding', 'schoneberg', 'schoeneberg',
        'charlottenburg', 'moabit', 'lichtenberg', 'treptow', 'alt-treptow',
        'kopenick', 'koepenick', 'pankow', 'tempelhof', 'tiergarten',
        'gesundbrunnen', 'rummelsburg', 'oberschoneweide', 'marzahn',
        'spandau', 'steglitz', 'wilmersdorf', 'reinickendorf', 'xberg',
    ),
    'Los Angeles': (
        'los angeles', 'la', 'l.a.', 'hollywood', 'west hollywood',
        'east hollywood', 'north hollywood', 'dtla', 'downtown',
        'downtown la', 'downtown los angeles', 'silver lake', 'silverlake',
        'echo park', 'venice', 'venice beach', 'santa monica', 'highland park',
        'koreatown', 'k-town', 'ktown', 'chinatown', 'arts district',
        'boyle heights', 'culver city', 'mid-city', 'mid city', 'los feliz',
        'frogtown', 'glassell park', 'eagle rock', 'atwater village',
        'westlake', 'pico-union', 'inglewood', 'long beach', 'pasadena',
        'glendale', 'burbank', 'malibu', 'el sereno', 'lincoln heights',
        'cypress park', 'mount washington', 'leimert park', 'hollywood hills',
        'fairfax', 'melrose', 'beverly hills', 'west adams', 'compton',
        'san pedro', 'marina del rey', 'playa del rey', 'el segundo',
        'south la', 'south central', 'studio city', 'sherman oaks',
        'van nuys', 'topanga', 'altadena', 'monterey park', 'alhambra',
        'santa ana', 'anaheim', 'orange county', 'hawthorne', 'gardena',
        'torrance', 'whittier', 'pomona', 'ontario', 'riverside',
        # High-desert venues the LA accounts programme (owner scope, 2026-09).
        'pioneertown', 'joshua tree', 'yucca valley', 'twentynine palms',
        'san fernando valley', 'the valley', 'westwood', 'brentwood',
        'sawtelle', 'palms', 'mar vista', 'hermosa beach', 'manhattan beach',
        'redondo beach', 'huntington beach', 'costa mesa', 'irvine',
        'north hills', 'sun valley', 'sylmar', 'pacoima', 'reseda',
        'canoga park', 'woodland hills', 'encino', 'tarzana', 'chatsworth',
        'northridge', 'panorama city', 'arleta', 'tujunga', 'sunland',
        'la crescenta', 'montrose', 'south pasadena', 'san gabriel',
        'rosemead', 'el monte', 'baldwin park', 'covina', 'west covina',
        'azusa', 'glendora', 'claremont', 'montclair', 'upland',
        'rancho cucamonga', 'fontana', 'san bernardino', 'downey', 'norwalk',
        'bellflower', 'lakewood', 'cerritos', 'carson', 'wilmington',
        'harbor city', 'lomita', 'palos verdes', 'rolling hills',
    ),
    'Bali': (
        'bali', 'canggu', 'seminyak', 'uluwatu', 'ubud', 'kuta', 'legian',
        'denpasar', 'jimbaran', 'sanur', 'nusa dua', 'pererenan', 'berawa',
        'bingin', 'padang padang', 'kerobokan', 'umalas', 'tabanan', 'gianyar',
        'nusa penida', 'nusa lembongan', 'amed', 'lovina', 'sidemen', 'munduk',
        'kedungu', 'balangan', 'pecatu', 'ungasan', 'bukit', 'seseh', 'cemagi',
        'tibubeneng', 'batu bolong', 'echo beach', 'nyanyi', 'tanah lot',
        'sayan', 'tegallalang', 'keramas', 'candidasa', 'padangbai', 'kintamani',
        'bedugul', 'singaraja', 'benoa', 'tanjung benoa', 'petitenget',
        'batu belig', 'kayu aya', 'oberoi', 'mengwi', 'badung', 'klungkung',
    ),
}


def city_slug(value):
    """Lowercase, strip accents/punctuation, drop spaces — Bogotá ≈ bogota.

    2026-12-04 LAF-156: keep non-Latin letters so local-script names do not
    slug to empty. NFKC folds fullwidth; still no romaji↔kana converter.
    """
    text = unicodedata.normalize('NFKC', str(value or ''))
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold()
    return ''.join(ch for ch in text if ch.isalnum())


def normalize_city_name(raw):
    """Trim and collapse internal whitespace; empty → ''."""
    return re.sub(r'\s+', ' ', (raw or '').strip())


def parse_aliases(raw):
    """Split aliases from JSON list, newlines, or commas. Drops empties."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        parts = list(raw)
    else:
        text = str(raw).strip()
        if not text:
            return []
        if text.startswith('['):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    parts = parsed
                else:
                    parts = [text]
            except (TypeError, ValueError):
                parts = re.split(r'[\n,;]+', text)
        else:
            parts = re.split(r'[\n,;]+', text)
    out = []
    seen = set()
    for part in parts:
        alias = normalize_city_name(str(part))
        if not alias:
            continue
        key = alias.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(alias)
    return out


def aliases_to_json(aliases):
    return json.dumps(list(aliases), ensure_ascii=False)


def _ensure_name_alias(name, aliases):
    """City name itself is always an alias so OTHER+city keeps events."""
    aliases = list(aliases or [])
    key = name.casefold()
    if not any(a.casefold() == key for a in aliases):
        aliases.insert(0, name)
    return aliases


def _builtin_rows():
    rows = []
    for i, name in enumerate(BUILTIN_CITY_ORDER):
        lat, lng = BUILTIN_CITY_CENTERS[name]
        aliases = _ensure_name_alias(name, BUILTIN_ALIASES.get(name, ()))
        rows.append({
            'id': None,
            'name': name,
            'slug': city_slug(name),
            'center_lat': lat,
            'center_lng': lng,
            'coverage_radius_miles': None,  # API miles; DB column is km
            'out_of_region_miles': DEFAULT_OUT_OF_REGION_MILES,
            'aliases': aliases,
            'sort_order': i,
            'is_builtin': True,
            'source': 'builtin',
            # Pin lookup, not a hardcoded zone map. A moved builtin pin
            # (DB override) replaces this on merge.
            'timezone': _timezone_from_pin_or_empty(lat, lng),
        })
    return rows


def _miles_from_stored_km(km):
    """DB coverage_radius_km → API miles. Null stays null."""
    if km is None:
        return None
    from .gazetteer_suggest import km_to_miles
    return km_to_miles(km)


def _km_from_api_miles(miles):
    """API miles → DB coverage_radius_km. Null/blank stays null."""
    if miles is None or miles == '':
        return None
    from .gazetteer_suggest import miles_to_km
    return miles_to_km(miles)


def _timezone_from_pin_or_empty(lat, lng):
    from .timezone_lookup import timezone_from_pin
    return timezone_from_pin(lat, lng) or ''


def _persist_missing_timezone(obj, lat, lng):
    """Fill an empty DB timezone from the pin once. No pin → leave empty."""
    current = (getattr(obj, 'timezone', None) or '').strip()
    if current:
        return current
    looked = _timezone_from_pin_or_empty(lat, lng)
    if not looked:
        return ''
    obj.timezone = looked
    try:
        obj.save(update_fields=['timezone', 'updated_at'])
    except Exception:
        obj.save()
    return looked


def _row_from_db(obj):
    name = normalize_city_name(obj.name)
    aliases = parse_aliases(obj.aliases_json)
    aliases = _ensure_name_alias(name, aliases)
    return {
        'id': obj.id,
        'name': name,
        'slug': city_slug(name),
        'center_lat': obj.center_lat,
        'center_lng': obj.center_lng,
        # Storage is km (0016); API always exposes miles (LAF-149).
        'coverage_radius_miles': _miles_from_stored_km(obj.coverage_radius_km),
        'out_of_region_miles': resolve_out_of_region_miles(
            obj.out_of_region_miles
        ),
        'aliases': aliases,
        'sort_order': obj.sort_order,
        'is_builtin': city_slug(name) in {
            city_slug(n) for n in BUILTIN_CITY_ORDER
        },
        'source': 'db',
        'timezone': (getattr(obj, 'timezone', None) or '').strip(),
    }


def list_served_cities():
    """Merged builtin + DB cities. DB wins on matching slug (overrides)."""
    by_slug = {row['slug']: row for row in _builtin_rows()}
    try:
        from .models import ServedCity
        db_rows = list(ServedCity.objects.all().order_by('sort_order', 'id'))
    except Exception:
        # Migrations / early import: builtins only.
        db_rows = []

    next_order = len(BUILTIN_CITY_ORDER)
    for obj in db_rows:
        row = _row_from_db(obj)
        existing = by_slug.get(row['slug'])
        if existing and existing['source'] == 'builtin':
            # Override pin / aliases when the DB row sets them; keep order.
            if row['center_lat'] is not None and row['center_lng'] is not None:
                existing['center_lat'] = row['center_lat']
                existing['center_lng'] = row['center_lng']
            # Non-empty DB aliases replace builtins; empty keeps builtins.
            if obj.aliases_json and str(obj.aliases_json).strip() not in (
                '', '[]', 'null'
            ):
                existing['aliases'] = row['aliases']
            if row.get('coverage_radius_miles') is not None:
                existing['coverage_radius_miles'] = row[
                    'coverage_radius_miles'
                ]
            # Always surface a miles number (null DB → default 20).
            existing['out_of_region_miles'] = row['out_of_region_miles']
            existing['id'] = row['id']
            existing['source'] = 'db-override'
            pin_lat = existing.get('center_lat')
            pin_lng = existing.get('center_lng')
            stored_tz = (row.get('timezone') or '').strip()
            if stored_tz:
                existing['timezone'] = stored_tz
            else:
                existing['timezone'] = _persist_missing_timezone(
                    obj, pin_lat, pin_lng
                ) or _timezone_from_pin_or_empty(pin_lat, pin_lng)
            continue
        if row['sort_order'] is None:
            row['sort_order'] = next_order
            next_order += 1
        if not (row.get('timezone') or '').strip():
            row['timezone'] = _persist_missing_timezone(
                obj, row.get('center_lat'), row.get('center_lng')
            )
        by_slug[row['slug']] = row

    rows = list(by_slug.values())
    rows.sort(key=lambda r: (
        r['sort_order'] if r['sort_order'] is not None else 999,
        r['name'].lower(),
    ))
    return rows


def served_city_names():
    return tuple(row['name'] for row in list_served_cities())


def served_metro_areas():
    """name → aliases tuple for the outside-city drop filter."""
    return {
        row['name']: tuple(row['aliases'])
        for row in list_served_cities()
    }


def city_centers_by_slug():
    out = {}
    for row in list_served_cities():
        if row['center_lat'] is None or row['center_lng'] is None:
            continue
        out[row['slug']] = {
            'lat': float(row['center_lat']),
            'lng': float(row['center_lng']),
        }
    return out


def find_served_city(name_or_slug):
    key = city_slug(name_or_slug)
    if not key:
        return None
    for row in list_served_cities():
        if row['slug'] == key:
            return row
    return None


def serialize_city(row, places_suggestions=None):
    return {
        'id': row.get('id'),
        'name': row['name'],
        'slug': row['slug'],
        'center_lat': row.get('center_lat'),
        'center_lng': row.get('center_lng'),
        'coverage_radius_miles': row.get('coverage_radius_miles'),
        'out_of_region_miles': resolve_out_of_region_miles(
            row.get('out_of_region_miles')
        ),
        'aliases': list(row.get('aliases') or []),
        'sort_order': row.get('sort_order'),
        'is_builtin': bool(row.get('is_builtin')),
        'timezone': (row.get('timezone') or '').strip() or None,
        # List/create leave this empty; GET /admin/cities/suggest/ fills it
        # via Places + OSM so we do not bill / hit Overpass on every list.
        'places_suggestions': list(places_suggestions or []),
    }


def _coerce_coverage_radius_miles(value):
    """Optional float miles; blank/None → None. Rejects non-numeric."""
    if value is None or value == '':
        return None
    return float(value)


def coverage_radius_miles_from_request(data):
    """Prefer coverage_radius_miles; legacy coverage_radius_km → miles.

    Returns (value_or_None, field_was_present). Used by create/update so
    older clients sending km still work once (LAF-149).
    """
    if not isinstance(data, dict):
        return None, False
    if 'coverage_radius_miles' in data:
        return data.get('coverage_radius_miles'), True
    if 'coverage_radius_km' in data:
        from .gazetteer_suggest import km_to_miles
        raw = data.get('coverage_radius_km')
        if raw is None or raw == '':
            return None, True
        return km_to_miles(raw), True
    return None, False


def _coerce_out_of_region_miles(value):
    """Optional float miles; blank/None → None (caller may default). Rejects
    non-numeric and non-positive values."""
    if value is None or value == '':
        return None
    miles = float(value)
    if miles <= 0:
        raise ValueError('out_of_region_miles must be positive')
    return miles


def resolve_out_of_region_miles(value):
    """Public/registry number: null/blank → DEFAULT_OUT_OF_REGION_MILES."""
    try:
        coerced = _coerce_out_of_region_miles(value)
    except (TypeError, ValueError):
        return DEFAULT_OUT_OF_REGION_MILES
    if coerced is None:
        return DEFAULT_OUT_OF_REGION_MILES
    return coerced


def _coerce_timezone_or_lookup(timezone, lat, lng, *, previous=None,
                              pin_changed=False, timezone_provided=False):
    """Owner override wins. Else pin lookup. No pin → empty, never Pacific."""
    from .timezone_lookup import validate_timezone_name

    if timezone_provided and timezone not in (None, ''):
        return validate_timezone_name(timezone)
    if timezone_provided and timezone in (None, ''):
        # Blank override means "look up again from the pin".
        return _timezone_from_pin_or_empty(lat, lng)
    if previous and not pin_changed:
        return previous
    return _timezone_from_pin_or_empty(lat, lng)


def create_served_city(name, *, center_lat=None, center_lng=None, aliases=None,
                       sort_order=None, coverage_radius_miles=None,
                       out_of_region_miles=None, timezone=None,
                       timezone_provided=False):
    """Create or update a ServedCity row. Returns the merged registry row.

    coverage_radius_miles is the API unit; persisted as coverage_radius_km.
    """
    from .models import ServedCity

    name = normalize_city_name(name)
    if not name:
        raise ValueError('City name is required')
    if city_slug(name) in ('all', 'allcities', 'general'):
        raise ValueError('That name is reserved')

    existing = find_served_city(name)
    aliases = parse_aliases(aliases)
    aliases = _ensure_name_alias(name, aliases)

    if center_lat is not None:
        center_lat = float(center_lat)
    if center_lng is not None:
        center_lng = float(center_lng)
    try:
        coverage_radius_miles = _coerce_coverage_radius_miles(
            coverage_radius_miles
        )
        coverage_radius_km = _km_from_api_miles(coverage_radius_miles)
    except (TypeError, ValueError) as e:
        raise ValueError('coverage_radius_miles must be a number') from e
    # Blank on create → default 20. On update of an existing row, leave the
    # stored value alone unless the client sent an explicit number.
    miles_provided = not (
        out_of_region_miles is None or out_of_region_miles == ''
    )
    try:
        if miles_provided:
            out_of_region_miles = _coerce_out_of_region_miles(
                out_of_region_miles
            )
        else:
            out_of_region_miles = DEFAULT_OUT_OF_REGION_MILES
    except (TypeError, ValueError) as e:
        raise ValueError(
            'out_of_region_miles must be a positive number'
        ) from e

    obj = ServedCity.objects.filter(name__iexact=name).first()
    if obj is None and existing and existing.get('id'):
        obj = ServedCity.objects.filter(id=existing['id']).first()

    if obj is None:
        # Match by slug against any DB name variant.
        for candidate in ServedCity.objects.all():
            if city_slug(candidate.name) == city_slug(name):
                obj = candidate
                break

    pin_lat = center_lat
    pin_lng = center_lng
    if obj is not None:
        if pin_lat is None:
            pin_lat = obj.center_lat
        if pin_lng is None:
            pin_lng = obj.center_lng
    pin_changed = bool(
        obj is not None and (
            (center_lat is not None and center_lat != obj.center_lat)
            or (center_lng is not None and center_lng != obj.center_lng)
        )
    )
    tz_provided = timezone_provided or timezone is not None
    previous_tz = (getattr(obj, 'timezone', None) or '').strip() if obj else ''
    resolved_tz = _coerce_timezone_or_lookup(
        timezone,
        pin_lat,
        pin_lng,
        previous=previous_tz,
        pin_changed=pin_changed or obj is None,
        timezone_provided=tz_provided,
    )

    if obj is None:
        if sort_order is None:
            max_order = max(
                (r['sort_order'] or 0 for r in list_served_cities()),
                default=len(BUILTIN_CITY_ORDER) - 1,
            )
            sort_order = max_order + 1
        obj = ServedCity(
            name=name,
            center_lat=center_lat,
            center_lng=center_lng,
            aliases_json=aliases_to_json(aliases),
            coverage_radius_km=coverage_radius_km,
            out_of_region_miles=out_of_region_miles,
            timezone=resolved_tz or None,
            sort_order=sort_order,
        )
        obj.save()
    else:
        obj.name = name
        if center_lat is not None:
            obj.center_lat = center_lat
        if center_lng is not None:
            obj.center_lng = center_lng
        if aliases is not None:
            obj.aliases_json = aliases_to_json(aliases)
        if coverage_radius_km is not None:
            obj.coverage_radius_km = coverage_radius_km
        if miles_provided:
            obj.out_of_region_miles = out_of_region_miles
        if sort_order is not None:
            obj.sort_order = sort_order
        obj.timezone = resolved_tz or None
        obj.save()

    return find_served_city(name)


def update_served_city(city_id=None, name=None, *, previous_name=None,
                       center_lat=None, center_lng=None, aliases=None,
                       coverage_radius_miles=None, set_coverage_radius=False,
                       out_of_region_miles=None, set_out_of_region_miles=False,
                       timezone=None, timezone_provided=False):
    """Update a ServedCity. Prefer id; else previous_name (pre-rename), else name.

    2026-12-04 LAF-162: looking up only by the *new* name made rename
    Tokyo→Capital create a second city and leave Tokyo unchanged when the
    FE had no id. previous_name keeps the update on the row being edited.
    """
    from .models import Account, ServedCity

    obj = None
    if city_id is not None and city_id != '':
        try:
            obj = ServedCity.objects.filter(id=int(city_id)).first()
        except (TypeError, ValueError) as e:
            raise ValueError('id must be a number') from e
    # Prefer the name the editor opened with so a rename still finds the row
    # when id is missing (builtin override / stale FE list).
    lookup_name = normalize_city_name(previous_name) or normalize_city_name(name)
    if obj is None and lookup_name:
        obj = ServedCity.objects.filter(name__iexact=lookup_name).first()
        if obj is None:
            # Creating an override for a builtin via update path.
            return create_served_city(
                name or lookup_name,
                center_lat=center_lat,
                center_lng=center_lng,
                aliases=aliases,
                coverage_radius_miles=coverage_radius_miles,
                out_of_region_miles=out_of_region_miles,
                timezone=timezone,
                timezone_provided=timezone_provided or timezone is not None,
            )
    if obj is None:
        raise ValueError('City not found')

    old_name = obj.name
    new_name = normalize_city_name(name) if name else old_name
    if new_name and new_name.casefold() != old_name.casefold():
        clash = (
            ServedCity.objects.filter(name__iexact=new_name)
            .exclude(id=obj.id)
            .first()
        )
        if clash is not None:
            raise ValueError(f'A city named {new_name!r} already exists')
        obj.name = new_name
    elif name:
        obj.name = new_name
    pin_changed = False
    if center_lat is not None:
        new_lat = float(center_lat)
        pin_changed = pin_changed or new_lat != obj.center_lat
        obj.center_lat = new_lat
    if center_lng is not None:
        new_lng = float(center_lng)
        pin_changed = pin_changed or new_lng != obj.center_lng
        obj.center_lng = new_lng
    tz_provided = timezone_provided or timezone is not None
    previous_tz = (obj.timezone or '').strip()
    obj.timezone = _coerce_timezone_or_lookup(
        timezone,
        obj.center_lat,
        obj.center_lng,
        previous=previous_tz,
        pin_changed=pin_changed,
        timezone_provided=tz_provided,
    ) or None
    if aliases is not None:
        parsed = _ensure_name_alias(obj.name, parse_aliases(aliases))
        obj.aliases_json = aliases_to_json(parsed)
    if set_coverage_radius:
        try:
            coerced_miles = _coerce_coverage_radius_miles(
                coverage_radius_miles
            )
            obj.coverage_radius_km = _km_from_api_miles(coerced_miles)
        except (TypeError, ValueError) as e:
            raise ValueError('coverage_radius_miles must be a number') from e
    if set_out_of_region_miles:
        try:
            # Blank on edit → restore default 20 (clear custom threshold).
            if out_of_region_miles is None or out_of_region_miles == '':
                obj.out_of_region_miles = DEFAULT_OUT_OF_REGION_MILES
            else:
                obj.out_of_region_miles = _coerce_out_of_region_miles(
                    out_of_region_miles
                )
        except (TypeError, ValueError) as e:
            raise ValueError(
                'out_of_region_miles must be a positive number'
            ) from e
    obj.save()
    # Keep Manage Accounts buckets with the city when the metro is renamed.
    if obj.name.casefold() != old_name.casefold():
        Account.objects.filter(forLocation__iexact=old_name).update(
            forLocation=obj.name
        )
    return find_served_city(obj.name)
