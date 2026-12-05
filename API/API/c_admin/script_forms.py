"""Fill missing local-script alias forms for Suggest (LAF-157, 2026-12-04).

Best start toward "have all" scripts for flyer matching when OSM/Places
return English (Latin) labels but omit local-script tags:

1. Infer the metro's primary non-Latin language(s) from the pin (any city,
   not Japan-only).
2. Ask Places again with that languageCode so Google returns trusted local
   names (kanji, hangul, …) — not invented strings.
3. For Japanese only, also add hiragana/katakana from Latin stems via a
   vendored Hepburn converter (deterministic; no new pip package so deploy
   is not STOPPED on a requirements change).

Never invent kanji / hangul / hanzi from Latin. Machine translate is not
used here: place-name MT invents garbage too easily; gate it later if a
human wants that tradeoff. Setup-only — never import from post_ingest or
the scraper.
"""
from __future__ import annotations

import re


def _normalize_label(value):
    return re.sub(r'\s+', ' ', str(value or '').strip())


def _label_key(value):
    return _normalize_label(value).casefold()

# Coarse country boxes for pin → ISO country. Good enough for Suggest
# language choice; not a geocoder. Order: more specific / smaller first
# where boxes overlap (e.g. KR before CN).
_COUNTRY_BOXES = (
    # (code, lat_min, lat_max, lng_min, lng_max)
    # Smaller / overlapping regions first (KR before JP; TW/HK before CN).
    # Korea mainland ends ~Busan (129.08°E); keep west of Fukuoka (130.4°E).
    ('KR', 33.0, 38.7, 124.0, 129.3),
    ('KP', 37.5, 43.5, 124.0, 131.0),
    ('TW', 21.5, 25.5, 119.5, 122.5),
    ('HK', 22.1, 22.6, 113.8, 114.5),
    ('JP', 30.0, 46.0, 129.0, 146.0),  # main islands (east of Korea)
    ('JP', 24.0, 29.5, 122.5, 131.5),  # Okinawa / Ryukyu
    ('CN', 18.0, 54.0, 73.0, 135.0),
    ('TH', 5.5, 20.5, 97.0, 106.0),
    ('VN', 8.0, 23.5, 102.0, 110.0),
    ('KH', 10.0, 15.0, 102.0, 108.0),
    ('LA', 13.5, 22.5, 100.0, 108.0),
    ('MM', 9.5, 28.5, 92.0, 102.0),
    ('IN', 6.5, 36.0, 68.0, 98.0),
    ('BD', 20.5, 26.8, 88.0, 93.0),
    ('LK', 5.5, 10.0, 79.5, 82.0),
    ('NP', 26.0, 30.5, 80.0, 88.5),
    ('RU', 41.0, 82.0, 27.0, 180.0),
    ('UA', 44.0, 52.5, 22.0, 40.5),
    ('BY', 51.0, 56.5, 23.0, 33.0),
    ('GR', 34.5, 42.0, 19.0, 30.0),
    ('CY', 34.5, 35.8, 32.0, 35.0),
    ('IL', 29.4, 33.4, 34.2, 35.9),
    ('SA', 16.0, 32.5, 34.5, 56.0),
    ('AE', 22.5, 26.5, 51.0, 56.5),
    ('EG', 22.0, 32.0, 24.5, 37.0),
    ('IQ', 29.0, 37.5, 38.5, 49.0),
    ('IR', 25.0, 40.0, 44.0, 63.5),
    ('TR', 36.0, 42.5, 26.0, 45.0),  # Latin officially; still offer tr? no
    ('GE', 41.0, 43.8, 39.8, 46.8),
    ('AM', 38.8, 41.3, 43.4, 46.7),
    ('AZ', 38.3, 42.0, 44.7, 50.5),
    ('KZ', 40.5, 55.5, 46.5, 87.5),
    ('UZ', 37.0, 45.5, 55.9, 73.2),
    ('BG', 41.2, 44.3, 22.3, 28.7),
    ('MK', 40.8, 42.4, 20.4, 23.1),
    ('RS', 42.2, 46.2, 18.8, 23.0),
    ('DE', 47.2, 55.1, 5.8, 15.1),
    ('AT', 46.3, 49.1, 9.4, 17.3),
    ('CH', 45.8, 47.9, 5.9, 10.6),
    ('FR', 41.3, 51.2, -5.2, 9.7),
    ('ES', 35.9, 43.9, -9.4, 4.5),
    ('PT', 36.9, 42.2, -9.6, -6.1),
    ('IT', 36.6, 47.1, 6.6, 18.6),
    ('GB', 49.8, 61.0, -8.7, 2.0),
    ('IE', 51.4, 55.5, -10.5, -5.9),
    ('NL', 50.7, 53.6, 3.3, 7.3),
    ('BE', 49.4, 51.6, 2.5, 6.5),
    ('MX', 14.5, 32.8, -118.5, -86.5),
    ('US', 24.5, 49.5, -125.0, -66.5),
    ('CA', 41.5, 83.5, -141.0, -52.0),
    ('BR', -34.0, 5.5, -74.0, -34.5),
    ('AR', -55.1, -21.7, -73.6, -53.5),
    ('CL', -56.0, -17.5, -76.0, -66.0),
    ('CO', -4.3, 12.6, -79.1, -66.7),
    ('PE', -18.4, -0.0, -81.4, -68.6),
    ('ID', -11.2, 6.3, 95.0, 141.1),  # Bali / Indonesia — Latin
    ('MY', 0.8, 7.5, 99.5, 119.5),
    ('SG', 1.15, 1.48, 103.6, 104.1),
    ('PH', 4.5, 21.2, 116.9, 126.7),
    ('AU', -44.0, -10.0, 112.0, 154.0),
    ('NZ', -47.5, -34.0, 166.0, 179.0),
)

# Only languages whose everyday place spellings use a non-Latin script.
# Latin-script countries (DE/ES/ID/…) return [] — no converter invents value.
_SCRIPT_FILL_BY_COUNTRY = {
    'JP': ('ja',),
    'KR': ('ko',),
    'KP': ('ko',),
    'CN': ('zh',),
    'TW': ('zh',),
    'HK': ('zh',),
    'MO': ('zh',),
    'TH': ('th',),
    'KH': ('km',),
    'LA': ('lo',),
    'MM': ('my',),
    'IN': ('hi',),
    'BD': ('bn',),
    'LK': ('si',),
    'NP': ('ne',),
    'RU': ('ru',),
    'UA': ('uk',),
    'BY': ('be',),
    'BG': ('bg',),
    'MK': ('mk',),
    'RS': ('sr',),
    'GR': ('el',),
    'CY': ('el',),
    'IL': ('he',),
    'SA': ('ar',),
    'AE': ('ar',),
    'EG': ('ar',),
    'IQ': ('ar',),
    'IR': ('fa',),
    'GE': ('ka',),
    'AM': ('hy',),
    'KZ': ('kk',),
}

# City-name hints when pin is missing or on a border. Not a Japan-only list —
# any metro whose usual flyer script is non-Latin.
_CITY_NAME_LANG_HINTS = {
    'tokyo': 'ja',
    'osaka': 'ja',
    'kyoto': 'ja',
    'yokohama': 'ja',
    'nagoya': 'ja',
    'fukuoka': 'ja',
    'sapporo': 'ja',
    'kobe': 'ja',
    'seoul': 'ko',
    'busan': 'ko',
    'incheon': 'ko',
    'beijing': 'zh',
    'shanghai': 'zh',
    'shenzhen': 'zh',
    'guangzhou': 'zh',
    'taipei': 'zh',
    'hong kong': 'zh',
    'bangkok': 'th',
    'chiang mai': 'th',
    'moscow': 'ru',
    'saint petersburg': 'ru',
    'st petersburg': 'ru',
    'kyiv': 'uk',
    'kiev': 'uk',
    'athens': 'el',
    'thessaloniki': 'el',
    'tel aviv': 'he',
    'jerusalem': 'he',
    'dubai': 'ar',
    'abu dhabi': 'ar',
    'cairo': 'ar',
    'mumbai': 'hi',
    'delhi': 'hi',
    'new delhi': 'hi',
    'bengaluru': 'hi',
    'bangalore': 'hi',
}

_STEM_SUFFIX_RE = re.compile(
    r'(?:'
    r'\s+city|\s+ward|\s+borough|\s+district|\s+ku|'
    r'-ku|-shi|'
    r'区|市|郡|町|村'
    r')$',
    re.IGNORECASE,
)

# Pure romaji stem: letters only (after suffix strip). Hyphens/spaces rejected
# so "Shibuya City" is stemmed first; leftover multi-word junk is skipped.
_ROMAJI_STEM_RE = re.compile(r'^[a-z]+$')

# Hepburn digraphs / trigraphs longest-first. `n`+`y` → ん+や (place compounds
# like daikanyama), not にゃ — nya as a start-of-mora is rare in place romaji.
_ROMAJI_MORA = (
    ('kya', 'きゃ'), ('kyu', 'きゅ'), ('kyo', 'きょ'),
    ('gya', 'ぎゃ'), ('gyu', 'ぎゅ'), ('gyo', 'ぎょ'),
    ('sha', 'しゃ'), ('shu', 'しゅ'), ('sho', 'しょ'),
    ('ja', 'じゃ'), ('ju', 'じゅ'), ('jo', 'じょ'),
    ('cha', 'ちゃ'), ('chu', 'ちゅ'), ('cho', 'ちょ'),
    ('hya', 'ひゃ'), ('hyu', 'ひゅ'), ('hyo', 'ひょ'),
    ('bya', 'びゃ'), ('byu', 'びゅ'), ('byo', 'びょ'),
    ('pya', 'ぴゃ'), ('pyu', 'ぴゅ'), ('pyo', 'ぴょ'),
    ('mya', 'みゃ'), ('myu', 'みゅ'), ('myo', 'みょ'),
    ('rya', 'りゃ'), ('ryu', 'りゅ'), ('ryo', 'りょ'),
    ('shi', 'し'), ('chi', 'ち'), ('tsu', 'つ'),
    ('ka', 'か'), ('ki', 'き'), ('ku', 'く'), ('ke', 'け'), ('ko', 'こ'),
    ('ga', 'が'), ('gi', 'ぎ'), ('gu', 'ぐ'), ('ge', 'げ'), ('go', 'ご'),
    ('sa', 'さ'), ('su', 'す'), ('se', 'せ'), ('so', 'そ'),
    ('za', 'ざ'), ('ji', 'じ'), ('zu', 'ず'), ('ze', 'ぜ'), ('zo', 'ぞ'),
    ('ta', 'た'), ('te', 'て'), ('to', 'と'),
    ('da', 'だ'), ('di', 'ぢ'), ('du', 'づ'), ('de', 'で'), ('do', 'ど'),
    ('na', 'な'), ('ni', 'に'), ('nu', 'ぬ'), ('ne', 'ね'), ('no', 'の'),
    ('ha', 'は'), ('hi', 'ひ'), ('fu', 'ふ'), ('he', 'へ'), ('ho', 'ほ'),
    ('ba', 'ば'), ('bi', 'び'), ('bu', 'ぶ'), ('be', 'べ'), ('bo', 'ぼ'),
    ('pa', 'ぱ'), ('pi', 'ぴ'), ('pu', 'ぷ'), ('pe', 'ぺ'), ('po', 'ぽ'),
    ('ma', 'ま'), ('mi', 'み'), ('mu', 'む'), ('me', 'め'), ('mo', 'も'),
    ('ya', 'や'), ('yu', 'ゆ'), ('yo', 'よ'),
    ('ra', 'ら'), ('ri', 'り'), ('ru', 'る'), ('re', 'れ'), ('ro', 'ろ'),
    ('wa', 'わ'), ('wi', 'ゐ'), ('we', 'ゑ'), ('wo', 'を'),
    ('a', 'あ'), ('i', 'い'), ('u', 'う'), ('e', 'え'), ('o', 'お'),
)

_HIRA_TO_KATA = str.maketrans(
    {ord('ぁ') + i: ord('ァ') + i for i in range(0x60)}
)


def country_code_for_pin(lat, lng):
    """Return ISO country code for a lat/lng, or None when unknown."""
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return None
    for code, lat_min, lat_max, lng_min, lng_max in _COUNTRY_BOXES:
        if lat_min <= lat_f <= lat_max and lng_min <= lng_f <= lng_max:
            return code
    return None


def script_fill_language_codes(lat=None, lng=None, city_name=None):
    """BCP47-ish language codes that need non-Latin script fill for this metro.

    Empty for Latin-script countries (Berlin, CDMX, Bali, LA, …).
    """
    codes = []
    country = None
    if lat is not None and lng is not None:
        country = country_code_for_pin(lat, lng)
        if country and country in _SCRIPT_FILL_BY_COUNTRY:
            codes.extend(_SCRIPT_FILL_BY_COUNTRY[country])
    if not codes and city_name:
        hint = _CITY_NAME_LANG_HINTS.get(
            _normalize_label(city_name).casefold()
        )
        if hint:
            codes.append(hint)
    # Stable unique.
    out = []
    seen = set()
    for code in codes:
        if code in seen:
            continue
        seen.add(code)
        out.append(code)
    return out


def local_places_language_codes(lat=None, lng=None, city_name=None):
    """Languages worth a second Places languageCode pass (trusted local names)."""
    return list(script_fill_language_codes(lat, lng, city_name))


def _stem_romaji(label):
    text = _normalize_label(label)
    if not text:
        return ''
    prev = None
    while prev != text:
        prev = text
        text = _STEM_SUFFIX_RE.sub('', text).strip(' -')
    return text.casefold().replace(' ', '').replace('-', '')


def _hira_to_kata(hira):
    return hira.translate(_HIRA_TO_KATA)


def romaji_to_kana_forms(label):
    """Return (hiragana, katakana) for a Latin place stem, or None.

    Rejects non-romaji, digits, incomplete conversions, and English leftovers.
    Does not invent kanji.
    """
    stem = _stem_romaji(label)
    if not stem or not _ROMAJI_STEM_RE.fullmatch(stem):
        return None
    if len(stem) < 2:
        return None

    hira_parts = []
    i = 0
    n = len(stem)
    while i < n:
        # Sokuon: doubled consonant (kk, tt, pp, …) — not nn (that is ん).
        if (
            i + 1 < n
            and stem[i] == stem[i + 1]
            and stem[i] not in 'aeioun'
            and stem[i].isalpha()
        ):
            hira_parts.append('っ')
            i += 1
            continue
        # Syllabic n: before consonant, end, or before y (place compounds).
        if stem[i] == 'n':
            nxt = stem[i + 1] if i + 1 < n else ''
            if not nxt or nxt in 'bcdfghjklmnpqrstvwxyz' or nxt == 'y':
                # n'ya / n'yu / n'yo → んや (not にゃ) for place romaji.
                hira_parts.append('ん')
                i += 1
                continue
        matched = False
        for roman, kana in _ROMAJI_MORA:
            if stem.startswith(roman, i):
                hira_parts.append(kana)
                i += len(roman)
                matched = True
                break
        if not matched:
            return None
    hira = ''.join(hira_parts)
    if not hira or any(ch.isascii() and ch.isalpha() for ch in hira):
        return None
    return hira, _hira_to_kata(hira)


def _is_latin_label(label):
    text = _normalize_label(label)
    if not text:
        return False
    has_latin = False
    for ch in text:
        if ch.isascii() and ch.isalpha():
            has_latin = True
            continue
        if ch in " -.'":
            continue
        # Digits / other scripts → not a pure Latin alias for kana fill.
        return False
    return has_latin


def expand_missing_script_forms(labels, *, languages=None, city_name=None):
    """Append missing script forms for trusted Suggest labels.

    Today: Japanese kana from Latin stems when ``ja`` is in ``languages``.
    Kanji/hangul/etc. come from the Places languageCode pass, not here.
    Preserves input order; dedupes with the same casefold key as Suggest merge.
    """
    languages = list(languages or [])
    collected = []
    seen = set()

    def add(label):
        name = _normalize_label(label)
        if not name:
            return
        key = _label_key(name)
        if not key or key in seen:
            return
        seen.add(key)
        collected.append(name)

    for label in labels or []:
        add(label)

    if 'ja' not in languages:
        return collected

    extras = []
    for label in list(collected):
        if not _is_latin_label(label):
            continue
        forms = romaji_to_kana_forms(label)
        if not forms:
            continue
        hira, kata = forms
        extras.append(hira)
        extras.append(kata)
    for label in extras:
        add(label)
    return collected


def scripts_added_count(before, after):
    """How many labels the expansion step appended (for suggestion_sources)."""
    before_keys = {_label_key(x) for x in (before or []) if _normalize_label(x)}
    n = 0
    for label in after or []:
        key = _label_key(label)
        if key and key not in before_keys:
            n += 1
    return n
