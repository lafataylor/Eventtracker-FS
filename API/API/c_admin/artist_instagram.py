"""Artist Instagram handles — extract, normalize, and serialize.

Only artists (not every @mention). Handles come from:
  1) structured extraction `artist_handles` aligned with `artists`
  2) caption/@mention cues that clearly match a listed artist name

Stored as JSON text on Event.artist_instagram:
  [{"name": "DJ Foo", "handle": "djfoo"}, ...]

Never invent handles. Empty / unmatched artists are omitted (2026-12-04 / LAF-152).
"""

from __future__ import annotations

import json
import re

_HANDLE_RE = re.compile(
    r'(?:(?:https?://)?(?:www\.)?instagram\.com/|@)'
    r'([A-Za-z0-9._]{1,30})',
    re.IGNORECASE,
)
_BARE_AT_RE = re.compile(r'@([A-Za-z0-9._]{1,30})')

# Captions often say "Name (@handle)" or "Name - @handle" next to the act.
_NAME_HANDLE_RE = re.compile(
    r'([A-Za-z0-9][A-Za-z0-9 .\'’_-]{0,60}?)\s*'
    r'(?:\(|[-–—:/|]\s*)@([A-Za-z0-9._]{1,30})\)?',
    re.UNICODE,
)


def normalize_handle(value):
    if value is None:
        return ''
    text = str(value).strip()
    if not text:
        return ''
    text = text.split('?')[0].rstrip('/')
    if 'instagram.com/' in text.lower():
        text = text.split('instagram.com/')[-1].split('/')[0]
    if text.startswith('@'):
        text = text[1:]
    text = re.sub(r'[^A-Za-z0-9._]', '', text)
    # Instagram rejects trailing periods.
    text = text.strip('.')
    if not text or text.lower() in {'p', 'reel', 'reels', 'stories', 'explore'}:
        return ''
    return text.lower()


def _norm_name(value):
    return re.sub(r'[^a-z0-9]+', '', (value or '').lower())


def _names_match(artist_name, mention_name):
    a = _norm_name(artist_name)
    b = _norm_name(mention_name)
    if not a or not b:
        return False
    if a == b:
        return True
    # "nuge" vs "nuge666", "dj foo" vs "foo"
    if len(a) >= 3 and (a in b or b in a):
        return True
    return False


def handles_from_caption_for_artists(artists, caption):
    """Map listed artists to handles found beside their names in the caption.

    Ignores bare @mentions that do not sit next to an artist name — those are
    often venues, promoters, ticket links, or friends.
    """
    artists = [a for a in (artists or []) if (a or '').strip()]
    caption = caption or ''
    if not artists or not caption:
        return {}

    found = {}
    for match in _NAME_HANDLE_RE.finditer(caption):
        name_bit, handle = match.group(1).strip(), normalize_handle(match.group(2))
        if not handle:
            continue
        for artist in artists:
            if artist in found:
                continue
            if _names_match(artist, name_bit) or _names_match(artist, handle):
                found[artist] = handle
                break

    # Artist name IS the handle (common for DJ accounts printed as @name).
    caption_handles = {normalize_handle(h) for h in _BARE_AT_RE.findall(caption)}
    caption_handles.discard('')
    for artist in artists:
        if artist in found:
            continue
        as_handle = normalize_handle(artist)
        if as_handle and as_handle in caption_handles:
            found[artist] = as_handle
            continue
        # Caption mentions @artistname when artist field is a display spelling.
        for handle in caption_handles:
            if _names_match(artist, handle):
                found[artist] = handle
                break
    return found


def build_artist_instagram_entries(artists, artist_handles=None, caption=None):
    """Merge model-aligned handles with caption cues. Artists only."""
    artists = [(a or '').strip() for a in (artists or []) if (a or '').strip()]
    handles = list(artist_handles or [])
    # Pad / trim so zip is safe when the model drifts.
    while len(handles) < len(artists):
        handles.append('')
    caption_map = handles_from_caption_for_artists(artists, caption)

    entries = []
    seen_handles = set()
    for idx, name in enumerate(artists):
        handle = normalize_handle(handles[idx] if idx < len(handles) else '')
        if not handle:
            handle = caption_map.get(name, '')
        if not handle:
            continue
        if handle in seen_handles:
            # Same handle twice is fine for display once per artist name.
            pass
        seen_handles.add(handle)
        entries.append({'name': name, 'handle': handle})
    return entries


def serialize_artist_instagram(entries):
    if not entries:
        return None
    return json.dumps(entries, ensure_ascii=False, separators=(',', ':'))


def parse_artist_instagram(raw):
    if raw is None or raw == '':
        return []
    if isinstance(raw, list):
        return [e for e in raw if isinstance(e, dict) and e.get('handle')]
    try:
        data = json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        if not isinstance(item, dict):
            continue
        handle = normalize_handle(item.get('handle'))
        name = (item.get('name') or '').strip()
        if handle:
            out.append({'name': name or handle, 'handle': handle})
    return out


def instagram_profile_url(handle):
    handle = normalize_handle(handle)
    if not handle:
        return None
    return f'https://www.instagram.com/{handle}/'
