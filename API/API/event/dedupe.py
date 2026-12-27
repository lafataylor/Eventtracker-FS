"""Duplicate detection (Ticket 1).

Two kinds of duplicate exist in the data:

1. Exact re-scrapes — many rows sharing one Instagram ``shortcode`` because the
   old ingestion had no upsert. 8,864 such groups, 23,361 surplus rows. These
   are certainly the same post, so they are grouped, not fuzzily compared.

2. Cross-post duplicates — the same real event promoted by different posts
   (different shortcodes), e.g. a venue and a promoter both posting it. These
   need fuzzy matching across title / artist / venue with a ±1 day date gate
   (nightlife events cross midnight), which is what the contract asks for.

Design choices learned from the old, broken ``is_similar``:
- It returned True on ANY single field matching >= 40 (OR logic), so two
  unrelated events at the same venue were "duplicates". Here matching is a
  weighted score with a HARD date gate and a required title signal.
- Accent/'case fold first (the corpus is Spanish/German; "DISFRUTÓN" vs
  "disfruton" must match). rapidfuzz ``token_set_ratio`` handles word reorder.

Perceptual image hashing (pHash) was considered but deferred: the flyer image
URLs are Firebase signed URLs that largely expired in 2025, so hashing the
backlog is not feasible. Text matching fully satisfies the contract; pHash can
be added for freshly-ingested events later.
"""

import re

from django.utils import timezone
from rapidfuzz import fuzz

from .imagehash import hamming
from .ingest import normalize_text

def is_sentinel_date(value):
    """True for the GPT extractor's fallback dates (see the prompt's
    "default to Jan 1" rule). Any Jan 1 counts, not an enumerated year list —
    the old hardcoded {2025-01-01, 2026-01-01} set was already one year behind
    the data once, and 2025-01-01 alone holds 3,319 production rows."""
    return value is not None and value.month == 1 and value.day == 1

# Field weights for the fused score. Title dominates; venue/artist corroborate.
WEIGHTS = {'name': 0.55, 'artist': 0.20, 'venue': 0.25}

# A pair is a fuzzy candidate when the fused score clears this AND the titles
# themselves are similar (guards against venue/artist-only false positives).
FUZZY_THRESHOLD = 82.0
MIN_TITLE_SIM = 70.0
# Below this, two acts named on one titleless post are different acts, so
# their nights are different events. Measured on the 2026-09-01
# lokschuppenberlin programme: PHASE:ONE / SIGNALS / F90 / NEER score 0-31
# against each other, while one lineup re-scraped in another order
# ("manu-l, rafa gonzalez" vs "rafa gonzalez, manu-l") scores 95 and a
# subset lineup 100 - the bar sits in the empty middle. Kept apart from
# MIN_TITLE_SIM so each can move on its own evidence.
DISTINCT_ARTIST_SIM = 70.0

# For pairs with no title on at least one side (see score_pair): how alike two
# venue strings must be to count as one place, how alike their venue NAMES must
# be, and the score such a pair gets.
#
# The score deliberately sits BELOW the auto-merge bar (95) so anchored pairs
# are QUEUED for review rather than hidden unattended. Review of the first
# version (2026-09-01) measured it on production: of 453 pairs the anchor
# found, 183 (40%) were rows sharing one account, date and address with
# SEVERAL mutually different titled events — e.g. Zinco Jazz Club at
# Motolinía 20 ran six distinct concerts on 2025-02-01 and one untitled row
# anchored equally to all six. Which one it would have merged into was
# decided by id order. An untitled row is exactly the row we know least
# about, so it earns a human glance, not an automatic hide.
VENUE_ANCHOR_SIM = 80.0
VENUE_ANCHOR_NAME_SIM = 75.0
VENUE_ANCHOR_SCORE = 90.0
# Admin review groups only transitive-union edges at or above this score
# (or exact_link). Wide-net review flags (same_place_day / mid-flyer /
# same_title at 80–85) stay as their own pair so a busy same-day clique
# cannot glue into "N listings @85%" with a union of unrelated reason
# chips (owner 2026-11-29 36@91%; again 2026-12-02 Dec 5 CDMX 17@85%).
# Sits at the venue-anchor score: auto-merge is 95, fused mid-band
# lookalikes like 91 still cluster.
STRONG_GROUP_SCORE = VENUE_ANCHOR_SCORE


def is_strong_group_edge(match_type, score):
    """True when a pending pair may join a transitive review group.

    exact_link is always strong (same Instagram post / multi-repost).
    Otherwise the fused or wide-net score must clear STRONG_GROUP_SCORE.
    Weak edges stay their own review card (owner 2026-12-02).
    """
    if match_type == 'exact_link':
        return True
    return (score or 0) >= STRONG_GROUP_SCORE



def street_numbers(venue_text_value):
    """Plausible street numbers in a venue string: 'tonala 308 roma sur' -> {'308'}.

    Similarity ALONE cannot identify a venue, measured 2026-09-01:
      'tonala 308, roma sur, mexico' vs 'tonala 250, roma sur, mexico' -> 92.9
      'tonala 308 eoma sur'          vs 'tonala 308, roma sur, mexico' -> 80.9
    so two different buildings on one street score HIGHER than one building
    spelled two ways, and a pair of rows whose address degraded to just
    'berlin, germany' scores a perfect 100. The street number is the token
    that actually identifies the place.

    Not every digit run IS a street number, though, and each wrong one is a
    way for two unrelated venues to look identical: Berlin postcodes (10245,
    10439) sit in most German addresses, and a year in a venue's NAME
    ('Studio 2026', 'Bar 1984') collides with any address carrying the same
    digits. So 5+ digit runs and year-shaped tokens are dropped, and leading
    zeros normalised so '08' and '8' are one number.

    Callers compare by INTERSECTION, not equality: one side keeping a postcode
    ('Alt-Stralau 70, 10245 Berlin' vs 'Alt-Stralau 70, Berlin') must not
    block a true match. Venues whose address carries no number never anchor at
    all — that misses some duplicates, which is the safe direction: a false
    'distinct' costs a review, a false 'redundant' hides a real event.
    """
    out = set()
    for token in re.findall(r'\d+', venue_text_value or ''):
        if len(token) >= 5:                      # postcode / phone fragment
            continue
        if re.fullmatch(r'(19|20)\d\d', token):  # a year, not a house number
            continue
        out.add(token.lstrip('0') or '0')
    return out


def venue_text(venue):
    if not venue:
        return ''
    return ' '.join(p for p in (venue.name, venue.address, venue.city) if p)


# --- city gate (LAF-133, 2026-12-01) ---------------------------------------
# Owner: duplicates review must never pair events from different cities.
# City of record is Event.forLocation (with poster.forLocation fallback), the
# same assigned-metro field the admin city dropdown uses — not venue.city,
# which is free-text neighbourhood noise ("Roma", "Kreuzberg").
# 2026-12-04 LAF-141: metros come from city_registry so New city… counts.
DEDUP_CITIES = ('Los Angeles', 'Mexico City', 'Berlin', 'Bali')

# Short tags that show up on accounts / rows (migration 0008 variants).
# Keep this list short — do NOT fold neighbourhood aliases in.
_DEDUP_SHORT_TAGS = {
    'la': 'Los Angeles',
    'cdmx': 'Mexico City',
    'ciudaddemexico': 'Mexico City',
    'df': 'Mexico City',
}


def _city_token_key(value):
    return re.sub(r'[^a-z0-9]+', '', (value or '').lower())


def _dedup_city_key_map():
    try:
        from c_admin.city_registry import served_city_names
        cities = served_city_names() or DEDUP_CITIES
    except Exception:
        cities = DEDUP_CITIES
    mapping = {_city_token_key(c): c for c in cities}
    mapping.update(_DEDUP_SHORT_TAGS)
    return mapping


def forlocation_metros(raw):
    """Known metros named in a forLocation string (comma-separated ok).

    Returns a frozenset of canonical city names. Empty means unknown / blank
    / unrecognised — not "every city".
    """
    raw = (raw or '').strip()
    if not raw:
        return frozenset()
    key_map = _dedup_city_key_map()
    out = set()
    for part in raw.split(','):
        part = part.strip()
        if not part or part.lower() == 'general':
            continue
        metro = key_map.get(_city_token_key(part))
        if metro:
            out.add(metro)
    return frozenset(out)


def event_city_metros(event):
    """Assigned metros for one Event row (forLocation, else poster)."""
    raw = getattr(event, 'forLocation', None)
    metros = forlocation_metros(raw)
    if metros:
        return metros
    poster = getattr(event, 'poster', None)
    return forlocation_metros(getattr(poster, 'forLocation', None) if poster else None)


def cities_compatible(a, b):
    """True when a fuzzy / wide-net pair is allowed across city tags.

    Rules (owner 2026-12-01: same city, or unknown carefully):
      - both known and share a metro              -> ok
      - both known and no shared metro            -> never
      - both unknown/blank                        -> ok (legacy untagged rows;
        existing fixtures and true same-city misses with blank tags)
      - one known, one unknown                    -> only when same_place();
        blocks flyer-only glue of a tagged Berlin card to an untagged
        different room that reuses a template
    """
    ca = a.get('city_metros') or frozenset()
    cb = b.get('city_metros') or frozenset()
    if ca and cb:
        return bool(ca & cb)
    if not ca and not cb:
        return True
    return same_place(a, b)


def comparison_name(event):
    """Title string used for dedupe comparison.

    Prefer the extracted event name. When that is blank, fall back to
    promoter then host — the brand fields the public cards already show
    (FE: name → artist → promoter → poster). Measured 2026-12-07 on the
    owner's Antro Juan triple (98570 / 98582 / 98594): every row had
    ``name`` null, different Instagram posts and different flyers, but
    promoter/host carried "Antro Juan" / "ANTRO JUAN". Without this
    fallback the Dec-2 primary gate sees zero title signal and never
    queues an EventMatch. Do NOT fall back to ``poster.user``: that is an
    account handle (``antro_juan``), not an event title.
    """
    if event.name and str(event.name).strip():
        return normalize_text(event.name)
    for field in ('promoter', 'host'):
        val = getattr(event, field, None)
        if val and str(val).strip():
            return normalize_text(val)
    return ''


def event_signature(event):
    """Normalised comparison fields for one event (venue must be preloaded)."""
    d = event.start_date.date() if event.start_date else None
    return {
        'id': event.id,
        'name': comparison_name(event),
        'artist': normalize_text(event.artist),
        'venue': normalize_text(venue_text(event.venue)),
        'date': d,
        # The day a visitor would say it is on (project timezone). `date` is
        # the UTC date: a date-only row sits at local midnight and an evening
        # row of the SAME local day is already tomorrow in UTC.
        'local_date': (timezone.localtime(event.start_date).date()
                       if event.start_date else None),
        # Which Instagram account posted it. Only used by the nameless-pair
        # anchor in score_pair, where "the same account said it twice" is the
        # evidence a missing title cannot provide.
        'poster': event.poster_id,
        # Nullable on purpose everywhere: NULL means never classified, False
        # means a human or the model said not-an-event.
        'is_event': event.is_event,
        # Start time, used by the ambiguity check in detect_duplicates: two
        # rows at one venue on one night with DIFFERENT times are two events
        # (a 5pm match and a 10pm party), whatever else they share.
        'start_time': normalize_text(event.start_time),
        # The venue's NAME on its own, not fused into `venue` with the address
        # and city. One address can hold several venues — production has
        # 'Departamento' and 'PB' at Álvaro Obregón 154, and 'ESSEX CLUB' and
        # 'NightClub' at Londres 195 — and once the shared address is folded
        # into one string it drags the whole comparison over any threshold.
        'venue_name': normalize_text(event.venue.name if event.venue else ''),
        # Flyer fingerprint. Empty/None means never hashed; the wide net
        # ignores those rather than treating blank as a match.
        'image_dhash': (event.image_dhash or '').lower() or None,
        # Assigned metros from forLocation (poster fallback). Empty frozenset
        # = unknown. Hard-gates fuzzy / wide-net pairing — see cities_compatible.
        'city_metros': event_city_metros(event),
    }


def venue_anchor_applies(a, b):
    """True when an untitled pair may be treated as one event on venue evidence.

    A title is normally the only thing strong enough to assert "same event",
    but one account re-promoting one event across several posts is the
    commonest duplicate that gate misses — measured on production 2026-09-01,
    39 of the 129 redundant visible rows, including the owner's four-card
    bazaar screenshot (four posts, one Tonalá 308 bazaar, every row untitled).

    So anchor on an identity that needs no title: the SAME posting account,
    the SAME exact date, a house number shared by both addresses, agreeing
    venue names where both are given, and similar venue text. Deliberately
    stricter than the titled path, which tolerates ±1 day and matches across
    accounts — with no title there is nothing to fall back on if the anchor is
    wrong. Venue spellings drift for one place ("Tonalá 308 Eoma Sur" vs
    "Tonalá 308, Roma Sur, Mexico"), so compare, never equate; and see
    street_numbers() for why a bare digit run is not a house number.

    Lives on its own so score_pair and the detect_duplicates command share ONE
    definition of "anchored" — the command must decide ambiguity by asking
    this, never by comparing a float against VENUE_ANCHOR_SCORE.
    """
    if a['name'] and b['name']:
        return False                     # titled pairs use the fused score
    # When BOTH rows name their venue, that name has to agree. A shared street
    # number means one building, not one venue: 'Departamento' and 'PB' share
    # Álvaro Obregón 154 and are different rooms.
    name_a, name_b = a.get('venue_name'), b.get('venue_name')
    if (name_a and name_b
            and fuzz.token_set_ratio(name_a, name_b) < VENUE_ANCHOR_NAME_SIM):
        return False
    nums_a, nums_b = street_numbers(a['venue']), street_numbers(b['venue'])
    return bool(
        a['poster'] and a['poster'] == b['poster']
        and a['date'] and a['date'] == b['date']
        and nums_a and nums_b and (nums_a & nums_b)
        and fuzz.token_set_ratio(a['venue'], b['venue']) >= VENUE_ANCHOR_SIM)


def score_pair(a, b):
    """Fused 0-100 similarity, or 0 if the pair fails a hard gate.

    Gates:
      - different known cities (or known×unknown without same place) -> 0
      - both dates present and more than 1 day apart -> 0 (nightlife ±1 day)
      - titles present but dissimilar                -> 0 (no venue-only matches)
      - a title missing on either side               -> 0, UNLESS primary
        evidence holds: matching lineups at one place, or a usable same /
        similar flyer (optionally with the old venue-anchor shape). Account
        + place + date alone no longer scores (owner 2026-12-02).
      - both lineups present but clearly different   -> score cut hard so
        supporting venue/time cannot carry the pair over FUZZY_THRESHOLD.
    """
    if not cities_compatible(a, b):
        return 0.0
    if a['date'] and b['date'] and abs((a['date'] - b['date']).days) > 1:
        return 0.0

    if not (a['name'] and b['name']):
        flyer_ok = same_flyer(a, b) or similar_flyer(a, b)
        # Place corroboration: same_place, or the stricter untitled anchor
        # shape (same account + exact day + house number). Address spellings
        # often sit between WIDE_PLACE_ADDRESS_SIM (85) and VENUE_ANCHOR_SIM
        # (80), so requiring same_place alone missed true lineup twins.
        place_ok = same_place(a, b) or venue_anchor_applies(a, b)
        artists_ok = matching_artists(a, b) and place_ok
        if artists_ok or flyer_ok:
            return VENUE_ANCHOR_SCORE
        return 0.0
    # Title primary uses cores (venue words stripped). Gate on sort, not
    # set: raw token_set on "… at Pappy & Harriet's" twins cleared
    # MIN_TITLE_SIM on venue glue (owner false 82% Title+Place,
    # 2026-12-07), and leftover token_set treats subsets like "brunch" /
    # "bloody mary brunch" as 100.
    # Whole-title gate (owner 2026-12-13). token_sort of "sunday night" /
    # "pulse sunday night" is 80, over MIN_TITLE_SIM, but the shared words
    # are only part of the longer title. That is not title evidence unless
    # the cores are the same whole title (Happy Hour at two rooms still is).
    if not distinctive_titles(a, b):
        return 0.0
    title_sort = title_core_sort_ratio(a, b)
    title_sim = max(title_core_set_ratio(a, b), title_sort)

    weighted, total = 0.0, 0.0
    weighted += title_sim * WEIGHTS['name']
    total += WEIGHTS['name']
    for key in ('artist', 'venue'):
        if a[key] and b[key]:
            left = normalize_artist(a[key]) if key == 'artist' else a[key]
            right = normalize_artist(b[key]) if key == 'artist' else b[key]
            weighted += fuzz.token_set_ratio(left, right) * WEIGHTS[key]
            total += WEIGHTS[key]
    if not total:
        return 0.0
    score = weighted / total
    # Conflicting lineups cut hard (owner 2026-12-02). Missing artist on
    # either side stays neutral — only positive disagreement penalises.
    # Same normalize_artist as matching_artists (owner 2026-12-18).
    if a.get('artist') and b.get('artist') and not matching_artists(a, b):
        score *= 0.7
    return score


def same_post_is_redundant(a, b):
    """For two rows that share one Instagram post: is B a re-scrape of A?

    Different question from score_pair, which compares events across posts and
    needs a title to assert anything. Here the shared shortcode already says
    "same post", so the only thing that can make them DISTINCT events is
    positive evidence: two different titles, or two different dates (a roundup
    carousel, or a recurring series). Absent that evidence they are the same
    event scraped twice, which is what 23,355 of the production rows are.

    Deliberately asymmetric: a false "distinct" only sends a pair to review,
    while a false "redundant" hides a real event.
    """
    if a['name'] and b['name']:
        # Cross-post distinctive_titles stays strict: a leftover weekday
        # makes "thursday winter series visa" a partial of "winter series
        # visa" (DhCBAQ7nsUY, 2026-12-17). Same post, same night, that
        # leftover is the same listing.
        if not (distinctive_titles(a, b) or same_post_near_titles(a, b)):
            return False        # two different named events in one post
    elif (a['name'] or b['name']) and a['date'] and b['date'] \
            and a['date'] != b['date']:
        # Only one side has a name AND the dates differ: plausibly a roundup
        # where extraction named one slide and not the other (72% of rows are
        # nameless). Not enough certainty to auto-hide — queue for review.
        return False
    if not a['name'] and not b['name'] and a['artist'] and b['artist'] \
            and a['date'] and b['date'] and a['date'] != b['date'] \
            and not (a.get('is_event') is False and b.get('is_event') is False) \
            and fuzz.token_set_ratio(a['artist'], b['artist']) < DISTINCT_ARTIST_SIM:
        # No titles, but a different artist on a different date: a programme
        # post with one act per night (lokschuppenberlin, 2026-09-01: four
        # acts on four nights, queued as four "same post" pairs that sorted
        # to the top of the owner's page). Positive evidence of two events,
        # as two different titles would be. The one-day tolerance below is
        # for date drift between re-scrapes of ONE event; drift does not
        # change the artist. Two rows BOTH classified not-an-event are
        # exempt: neither is a listing, so there is no second event to
        # protect, and the decided behaviour (review 2026-08-31) is that such
        # pairs collapse rather than pile up.
        return False
    if a['date'] and b['date'] and abs((a['date'] - b['date']).days) > 1:
        return False            # same post, different dates -> distinct dates
    return True


# --- the wide net --------------------------------------------------------
# Owner, 2026-09-18: "flag anything with a similar image, similar title or
# similar location and date". Measured that evening on production: 43
# same-day pairs with near-identical titles were unflagged, all from ONE
# account posting one event twice; the extractor wrote the venue differently
# on the two posts, and the venue mismatch drags the fused score to ~78,
# under FUZZY_THRESHOLD. 178 more shared a place and a day with a missing
# title, the same start time, or a loosely similar title. 201 shared a place
# and a day but had different titles AND different times: mostly two shows
# at one venue, deliberately left alone.
#
# Title bars dropped 2026-09-22 (owner: "title match could be more loose").
# token_SORT stays, not token_set: a subset title ("Kvadrat" vs a four-act
# lineup that contains it) still must not count as the same title. 70 sits
# in the gap between "Sunset Rave at Foro" / "Sunset Rave Night" (72.2, a
# miss at 85) and "yoga" / "yoga meditation" (42.1). MIN_TITLE_SIM on the
# fused-score path stays 70: dropping it would collapse distinct roundup
# slides on one post ("GARDEN hosted by Remoto Rec" vs "GREEN hosted by
# Handmade DJ" token_set 59).
WIDE_TITLE_SIM = 70.0        # token_SORT_ratio: a subset title is not the same title
WIDE_PLACE_TITLE_SIM = 45.0  # at one place on one day, leftover titles this alike
WIDE_NEAR_TITLE_RATIO = 85.0 # leftover fuzz.ratio: OCR typos ("Alexis Ley" / "Alex Isley" = 90)
# Owner 2026-12-20: same_place treats venue names about 85% similar as
# one room. Punctuation is stripped first, so the Grove pair
# "new balance flagship, the grove" / "New Balance Flagship" scores 100
# instead of 78.4. Echoplex / Echo stays ~67 after article strip, still
# under 85. Venue remains supporting evidence only.
WIDE_PLACE_NAME_SIM = 85.0
WIDE_PLACE_ADDRESS_SIM = 85.0
# Brand-night title_cores still asks whether a title IS the venue name.
# That identity check stays at 90 so title thresholds do not move with
# the same_place name bar (owner 2026-12-20).
TITLE_VENUE_IDENTITY_SIM = 90.0
# Leading articles stripped before the place-name compare. Measured
# 2026-11-28 on the owner's REFLECTIONS / Airliner pair: raw
# "airliner bar" vs "the airliner" token_set is 80, under the old 90
# bar. Dropping a leading "the" makes that pair 100. "The Echoplex"
# vs "The Echo" also scores raw 80, and after article strip falls to
# ~67 — safely distinct even at the 85 bar. Spanish/German/French
# articles sit here because the corpus is multilingual.
_VENUE_NAME_ARTICLES = frozenset({
    'the', 'a', 'an', 'el', 'la', 'los', 'las', 'der', 'die', 'das',
    'le', 'les',
})
# Review-only wide pairs. Above FUZZY_THRESHOLD so they read as candidates,
# far below any auto-merge bar: "Happy Hour" at two venues on one night
# must reach a human, not vanish.
WIDE_NET_SCORE = 85.0
# Same room, same local day, and either the same clock time, a near-title
# OCR typo, or leftover titles that agree with no conflicting times. Sits
# just over the nightly auto-merge bar (95). Measured on the owner's
# 2026-09-22 screenshots: three Poppy Lounge workshop cards, four Tonalá
# 308 bazaar cards, Alexis Ley / Alex Isley at Blue Note.
WIDE_MERGE_SCORE = 96.0
# Same flyer, same local day. 6 bits is the JPEG/resize ceiling from
# test_imagehash (2026-09-19: recompress/resize 0-1 bits, different flyers
# 24-33). 2-6 bits still FLAG only: a shared template at two venues is a
# human decision, and the same image a week later is a series.
DHASH_MATCH_BITS = 6
# Owner 2026-12-13: auto-merge when the flyers are 98% similar or closer.
# Flyer similarity is already Hamming distance on the stored 64-bit dhash
# (matching reads image_dhash only). Map that onto a percent as agreeing
# bits / 64: 0 bits = 100%, 1 bit = 63/64 = 98.4375%, 2 bits = 62/64 =
# 96.875%. So 98% or closer is Hamming <= 1. Empty / unusable hashes stay
# neutral (_flyer_hamming is None) and never auto-merge. 2 bits and looser
# stay on the existing review path. Same room and aligned times still
# gate the merge: a shared template at two venues, or two shows whose
# clocks disagree, stays a human decision.
DHASH_AUTO_MERGE_BITS = 1
# Mid-band Hamming (MATCH < d ≤ MID). Synthetic obvious crops ~10–20 bits
# (2026-11-17). Kept as a label for measurements / comments; mid no longer
# shortcuts similar_flyer alone (owner 2026-12-02 / LAF-140).
DHASH_MID_BITS = 18
# Outer near-flyer ceiling (2026-11-17: Jazz Night ~34, WeGood ~28).
# Random 64-bit dhashes centre near 32, so mid AND near need title or
# lineup support — see similar_flyer(). Do not raise this bar alone.
DHASH_NEAR_BITS = 34
# Retired soft title floor for mid/near flyer (was 40). Owner examples
# 2026-12-02 (WeGood slogans ~44, Glasper vs Tee Gee, Kinison vs Stolen
# Nova, Bossa vs Reggae Love, …) still collided under that bar. Mid/near
# now requires distinctive_titles / matching_artists — same primary bar
# as the rest of scoring. Constant kept so older notes/tests can import.
NEAR_FLYER_TITLE_SIM = MIN_TITLE_SIM
# Mid/near flyer + primary title/lineup that is still under the fused
# merge path. Review only; never auto-merge on this score alone.
SIMILAR_FLYER_REVIEW_SCORE = 80.0
# same_place_day used to queue KOI-style untimed brand nights on place+day
# alone (80). Owner 2026-12-02: place/time are supporting only — that path
# is gone. Constant kept so older notes/tests naming the score still import.
SAME_PLACE_DAY_REVIEW_SCORE = 80.0
# Mixed partial title + somewhat similar flyer + shared lineup names.
# Review only, and under FUZZY_THRESHOLD so the same-room auto-merge
# path cannot hide the pair (owner 2026-12-13).
MIXED_EVIDENCE_REVIEW_SCORE = 80.0


def usable_dhash(value):
    """True when a stored dhash can be used for flyer similarity.

    Empty / wrong-length / non-hex are unusable. Solid blank or black
    flyers collapse to all-0 (or all-1) because every neighbour compare
    ties or always tips the same way — owner 2026-12-02: ignore those
    rather than treating two missing artworks as a match.
    """
    h = (value or '').lower()
    if len(h) != 16:
        return False
    try:
        n = bin(int(h, 16)).count('1')
    except ValueError:
        return False
    return 2 <= n <= 62


def _flyer_hamming(a, b):
    """Hamming distance between two signatures' dhashes, or None if unusable."""
    ha, hb = a.get('image_dhash') or '', b.get('image_dhash') or ''
    if not usable_dhash(ha) or not usable_dhash(hb):
        return None
    try:
        return hamming(ha, hb)
    except ValueError:
        return None


def same_flyer(a, b):
    """True when both signatures carry a usable dhash within 6 bits.

    Checked last in the wide net so same-room title merges still win when
    the artwork agrees too. Blank / solid hashes are not a match.
    """
    d = _flyer_hamming(a, b)
    return d is not None and d <= DHASH_MATCH_BITS


def near_identical_flyer(a, b):
    """True when usable stored dhashes are 98% similar or closer.

    See DHASH_AUTO_MERGE_BITS. Empty hashes return False.
    """
    d = _flyer_hamming(a, b)
    return d is not None and d <= DHASH_AUTO_MERGE_BITS


def flyer_auto_merge(a, b):
    """True when a near-identical flyer may hide one listing unattended.

    Owner 2026-12-13. The Lodge Room pair (103378 / 104491) has the same
    stored hash, the same room, and the same clock, while titles and
    stored lineups miss the older merge bars. Looser flyers stay on
    review. Other duplicate rules stay: different rooms, clashing times,
    a missing title, or an empty hash do not auto-merge from the flyer.
    """
    if not (a.get('name') and b.get('name')):
        return False
    if not a.get('local_date') or a.get('local_date') != b.get('local_date'):
        return False
    if not same_place(a, b) or not _times_aligned(a, b):
        return False
    return near_identical_flyer(a, b)


def similar_flyer(a, b):
    """Mid/near artwork that also has real title or lineup primary.

    Hamming in (MATCH_BITS, NEAR_BITS] is weak on its own — dark club
    layouts collide here (owner false 80% Flyer pairs 2026-12-02 /
    LAF-140: Glasper vs Tee Gee, Kinison vs Stolen Nova, Bossa vs Reggae
    Love, Reggae Love vs Two Step Tuesday, Mamma Ricotta vs Hot Cakes).
    Mid used to shortcut with no second signal; near used to accept
    same_place or a soft title floor (40). Place is supporting only;
    soft titles (~44 WeGood slogans) still false-fired. Require
    distinctive_titles or matching_artists. Exact same_flyer
    (≤ MATCH_BITS) stays a stand-alone primary on the same local day.
    """
    d = _flyer_hamming(a, b)
    if d is None or d <= DHASH_MATCH_BITS or d > DHASH_NEAR_BITS:
        return False
    return matching_artists(a, b) or distinctive_titles(a, b)


# Trailing bits Instagram handles add after a stage name. Only strip when
# the leftover stem is long enough to stay distinctive (see normalize_artist).
_ARTIST_HANDLE_SUFFIXES = ('music', 'official', 'band')


def normalize_artist(value):
    """Lineup string prepared for act-identity compare.

    Owner 2026-12-18 (Bingewatch @ Sound Nightclub, events 100039 / 104851 /
    104852 / 103407): two bugs hid one night as four public cards.

    1. Commas. Extracted lineups keep commas ("Bingewatch, Special Guests…").
       rapidfuzz ``token_set_ratio`` does not treat a comma as a token break
       unless the string is pre-processed, so a bare subset act scored ~35
       instead of 100 and failed DISTINCT_ARTIST_SIM (70).

    2. Handle suffixes. An untitled promo stored artist ``Bingewatchmusic``
       (the IG handle). That token is not the stage name on the flyer titles,
       so the atmosphere card never matched the titled twins.

    Standing rule: before lineup similarity, turn commas into spaces and
    strip a trailing music/official/band when the leftover stem is at least
    five characters. Venue / clock stay supporting only; this only repairs
    primary artist evidence. Short stems (``dj`` alone) are not invented.
    """
    text = (value or '').replace(',', ' ')
    text = re.sub(r'\s+', ' ', text).strip()
    if not text:
        return ''
    out = []
    for tok in text.split():
        stem = tok
        for suf in _ARTIST_HANDLE_SUFFIXES:
            if stem.endswith(suf):
                cand = stem[:-len(suf)]
                if len(cand) >= 5:
                    stem = cand
                break
        out.append(stem)
    return ' '.join(out)


def matching_artists(a, b):
    """True when both sides name a lineup and the bills agree.

    Primary evidence (owner 2026-12-02). Uses the same bar as
    DISTINCT_ARTIST_SIM so a reordered bill still matches and two
    different acts on one programme post still do not. Artist strings
    pass through normalize_artist first (owner 2026-12-18).
    """
    aa, bb = normalize_artist(a.get('artist')), normalize_artist(b.get('artist'))
    if not (aa and bb):
        return False
    return fuzz.token_set_ratio(aa, bb) >= DISTINCT_ARTIST_SIM


def _title_tokens(core):
    return set((core or '').split())


def _shared_title_tokens(a, b):
    ca, cb = title_cores(a, b)
    return _title_tokens(ca) & _title_tokens(cb)


def partial_title_overlap(a, b):
    """True when the titles share words, but those words are not the whole title.

    Owner 2026-12-13: "Sunday Night" vs "PULSE Sunday Night" shares
    "sunday night", which is the whole shorter title and only part of the
    longer one. token_sort of those cores is 80, so a sort bar alone still
    called them the same title. Equal token sets (reorder, or a venue
    suffix already stripped) are a whole-title match. No shared tokens
    (OCR "Alexis Ley" / "Alex Isley") is not this partial case.
    """
    ca, cb = title_cores(a, b)
    ta, tb = _title_tokens(ca), _title_tokens(cb)
    if not (ta and tb) or ta == tb:
        return False
    return bool(ta & tb)


# Multi-word holiday names. One shared core word is already weak, so
# Halloween and Thanksgiving need no entry. Compared on title cores after
# venue / filler strip, so "Cinco de Mayo" is "cinco mayo" and "Day of
# the Dead" is "day of dead". Apostrophes are ignored: "New Year's Eve"
# matches "new years eve". Longest phrase first so "new years eve" is
# not left as a leftover "eve" after "new years".
# Owner 2026-12-13: Boxing Day is a holiday name, not a title match.
# Measured on 101664 / 104284: titles shared only boxing + day, flyers
# 30 bits apart, and the pair queued at 80 as partial_title_review.
_HOLIDAY_PHRASES = tuple(sorted((
    ('boxing', 'day'),
    ('christmas', 'eve'),
    ('christmas', 'day'),
    ('new', 'year'),
    ('new', 'years'),
    ('new', 'years', 'eve'),
    ('new', 'years', 'day'),
    ('valentine', 'day'),
    ('valentines', 'day'),
    ('independence', 'day'),
    ('labor', 'day'),
    ('labour', 'day'),
    ('memorial', 'day'),
    ('mother', 'day'),
    ('mothers', 'day'),
    ('father', 'day'),
    ('fathers', 'day'),
    ('st', 'patricks', 'day'),
    ('saint', 'patricks', 'day'),
    ('good', 'friday'),
    ('easter', 'sunday'),
    ('easter', 'monday'),
    ('cinco', 'mayo'),
    ('dia', 'los', 'muertos'),
    ('dia', 'muertos'),
    ('day', 'of', 'dead'),
    ('presidents', 'day'),
    ('martin', 'luther', 'king', 'day'),
    ('bank', 'holiday'),
), key=len, reverse=True))


def _holiday_token(word):
    return ''.join(ch for ch in (word or '') if ch.isalnum())


def _core_holiday_tokens(core):
    return [_holiday_token(w) for w in (core or '').split() if _holiday_token(w)]


def _core_has_phrase(tokens, phrase):
    n = len(phrase)
    if n == 0 or len(tokens) < n:
        return False
    return any(tuple(tokens[i:i + n]) == phrase
               for i in range(len(tokens) - n + 1))


def _shared_non_holiday_title_tokens(a, b):
    """Shared core words after dropping a holiday name both titles use.

    A holiday phrase counts only when those words sit next to each other
    in both cores. Shared "boxing" and "day" that are not the name Boxing
    Day stay in the overlap.
    """
    ca, cb = title_cores(a, b)
    shared = _title_tokens(ca) & _title_tokens(cb)
    ta, tb = _core_holiday_tokens(ca), _core_holiday_tokens(cb)
    holiday = set()
    for phrase in _HOLIDAY_PHRASES:
        if _core_has_phrase(ta, phrase) and _core_has_phrase(tb, phrase):
            holiday.update(phrase)
    return {tok for tok in shared if _holiday_token(tok) not in holiday}


def real_partial_title(a, b):
    """Partial overlap that is more than weak shared title evidence.

    Owner 2026-12-13: a weak shared word such as Sundays or Brunch is not
    enough, even with a somewhat similar flyer. One shared token is weak.
    A holiday name such as Boxing Day is weak the same way, even though
    the name is two words. "Sunday Night" / "PULSE Sunday Night" shares
    two non-holiday words and is a real partial title. An act name plus
    a real event name still counts. A real partial title still needs
    another similarity to queue.
    """
    return (partial_title_overlap(a, b)
            and len(_shared_non_holiday_title_tokens(a, b)) >= 2)


def some_title_words_match(a, b):
    """True when title cores share at least one word.

    Weaker than distinctive_titles. Used only with flyer and lineup
    support for the mixed review path (owner 2026-12-13).
    """
    ca, cb = title_cores(a, b)
    return bool(_title_tokens(ca) & _title_tokens(cb))


def lineups_share_some_names(a, b):
    """True when both bills name at least one of the same tokens.

    Weaker than matching_artists (bar 70). "Diplo" vs "Diplo, Four Tet"
    shares a name and does not clear the matching-lineup bar. Uses the
    same act-identity normalize as matching_artists (owner 2026-12-18).
    """
    aa = set(normalize_artist(a.get('artist')).split())
    bb = set(normalize_artist(b.get('artist')).split())
    return bool(aa and bb and (aa & bb))


def flyers_somewhat_similar(a, b):
    """Usable dhashes within the existing near-flyer ceiling.

    Same MATCH / NEAR bit bars as same_flyer / similar_flyer. Does not
    loosen image matching; it only asks whether the artwork is in that
    band, without requiring title support first.
    """
    d = _flyer_hamming(a, b)
    return d is not None and d <= DHASH_NEAR_BITS


def mixed_review_evidence(a, b):
    """Partial title plus one other similarity. Review only.

    Owner 2026-12-13: do not require title words, a similar flyer, and a
    shared lineup all at once. A real partial title (more than one shared
    core word, and not only a holiday name such as Boxing Day) plus the
    same venue, a somewhat similar flyer, or a shared lineup name can go
    to review. One weak shared word, or a shared holiday name, is not
    enough. A partial title with no other similarity stays unflagged.
    This path never auto-merges.
    """
    if distinctive_titles(a, b):
        return False
    if not real_partial_title(a, b):
        return False
    return (same_place(a, b)
            or flyers_somewhat_similar(a, b)
            or lineups_share_some_names(a, b))


# Weekday words that extraction prepends from a caption ("on a Thursday")
# without naming a different event. Compared after title_cores so venue
# filler is already gone. Plural forms catch "Thursdays" series titles
# only when the REST of the title still agrees.
_SAME_POST_WEEKDAYS = frozenset({
    'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday',
    'sunday', 'mondays', 'tuesdays', 'wednesdays', 'thursdays', 'fridays',
    'saturdays', 'sundays',
    'lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo',
})


def same_post_near_titles(a, b):
    """True when two titles from one post differ only by a weekday word.

    Used only by same_post_is_redundant. Cross-post matching still goes
    through distinctive_titles, which treats a leftover token as a
    different title (owner 2026-12-13). Remaining cores must still be a
    real name: stripping the weekday off "Thursday" / "Friday" leaves
    nothing, and those stay distinct.
    """
    na, nb = a.get('name') or '', b.get('name') or ''
    if not (na and nb):
        return False
    ca, cb = title_cores(a, b)
    ta = [tok for tok in (ca or '').split() if tok not in _SAME_POST_WEEKDAYS]
    tb = [tok for tok in (cb or '').split() if tok not in _SAME_POST_WEEKDAYS]
    if len(ta) < 2 or len(tb) < 2:
        return False
    return set(ta) == set(tb)


def distinctive_titles(a, b):
    """True when both sides have titles alike enough to be primary evidence.

    Compares title cores (venue / filler words stripped) with token_sort
    so a shared "at <venue>" suffix or a leftover subset token ("brunch"
    inside "bloody mary brunch") is not primary on its own. A shared
    phrase that leaves extra words on either title is also not a whole
    title (owner 2026-12-13).
    """
    na, nb = a.get('name') or '', b.get('name') or ''
    if not (na and nb):
        return False
    if partial_title_overlap(a, b):
        return False
    return title_core_sort_ratio(a, b) >= WIDE_TITLE_SIM


def primary_signals(a, b):
    """Which primary evidence kinds hold for this pair.

    Owner 2026-12-02: distinctive titles, matching artist lineups, or a
    usable same_flyer. Mid/near similar_flyer only counts when title or
    lineup already supports it (see similar_flyer), so it never adds
    flyer-only primary by itself. Venue / time / account / genre never
    appear here.
    """
    out = set()
    if distinctive_titles(a, b):
        out.add('title')
    if matching_artists(a, b):
        out.add('artists')
    # same_flyer alone is primary; similar_flyer already gated on title
    # or lineup, so listing it here only adds the flyer chip kind when
    # that soft band actually fired with support.
    if same_flyer(a, b) or similar_flyer(a, b):
        out.add('flyer')
    return frozenset(out)


def venue_name_for_place(name):
    """Venue name prepared for the same_place compare.

    Owner 2026-12-20: ignore punctuation, then drop leading articles.
    Apostrophes are deleted so "Harriet's" stays one word; other marks
    become spaces so a comma or hyphen is a token break. Measured on
    Grove 104878 / 105504: the comma in "flagship, the grove" made
    token_set_ratio 78.4; after the strip the names score 100.
    """
    text = (name or '').replace("'", '').replace('\u2019', '')
    text = re.sub(r'[^\w\s]', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    words = text.split()
    while words and words[0] in _VENUE_NAME_ARTICLES:
        words = words[1:]
    return ' '.join(words)


def same_place(a, b):
    """Do two signatures name one venue? The name agrees, or the addresses
    share a house number and read alike."""
    na = venue_name_for_place(a.get('venue_name') or '')
    nb = venue_name_for_place(b.get('venue_name') or '')
    if (na and nb and len(na) > 3
            and fuzz.token_set_ratio(na, nb) >= WIDE_PLACE_NAME_SIM):
        return True
    return bool(a['venue'] and b['venue']
                and street_numbers(a['venue']) & street_numbers(b['venue'])
                and fuzz.token_set_ratio(a['venue'], b['venue']) >= WIDE_PLACE_ADDRESS_SIM)


def normalize_clock(value):
    """Clock string for duplicate comparison.

    Owner 2026-12-13: 7:00 PM and 07:00 PM are the same start time. The
    Little Lions Elf pair (102273 / 104503) stored those two spellings,
    the same flyer, and the same room; `_times_aligned` kept them apart
    because `normalize_text` does not drop a leading hour zero. A real
    hour difference stays unequal. Blank stays blank.
    """
    text = normalize_text(value)
    if not text:
        return ''
    return re.sub(r'^0+(\d)', r'\1', text)


def _times_aligned(a, b):
    """True when start times agree, or neither row has one.

    One side timed and the other blank is NOT aligned: a 5pm listing next
    to an untimed row at the same room is how a matinee and an evening
    show used to collapse (measured 2026-09-01, 14 of 115 merges).
    Leading hour zeros are ignored (owner 2026-12-13).
    """
    ta, tb = normalize_clock(a.get('start_time')), normalize_clock(b.get('start_time'))
    if ta and tb:
        return ta == tb
    return not ta and not tb


def wide_net_reason(a, b):
    """Why a pair the fused score missed should still be a candidate, or None.

    Same LOCAL day only. Primary evidence is required (owner 2026-12-02):
    distinctive titles, matching lineups, or similar/same flyer. Place and
    clock time only corroborate — they never qualify alone. Some reasons
    auto-merge (see wide_net_merge_score); same_title at two rooms only flags.
    """
    if not cities_compatible(a, b):
        return None
    if not a.get('local_date') or a.get('local_date') != b.get('local_date'):
        return None
    titled = bool(a['name'] and b['name'])
    # Whole-title match, not a shared phrase. A venue suffix must not
    # clear same_title (Ozomatli Live vs Open Mic Mondays), and a partial
    # overlap such as Sunday Night / PULSE Sunday Night must not either
    # (owner 2026-12-13).
    title_same = distinctive_titles(a, b) if titled else False
    place = same_place(a, b)
    if matching_artists(a, b) and (place or venue_anchor_applies(a, b)):
        return 'same_artists_same_place'
    if titled and title_same:
        # Same-looking title at one room, times not in conflict: one event
        # posted twice. Same title at TWO rooms stays 'same_title' (Happy
        # Hour) so a human sees it.
        if place and _times_aligned(a, b):
            return 'same_title_same_place'
        return 'same_title'
    if place and titled:
        # At one place the place's own name is not evidence: "Indietanzbar
        # at Bohnengold" and "Booze Night at Bohnengold" matched only on
        # "at Bohnengold" (rehearsal on production data, 2026-09-18). What
        # is left of the titles has to agree — that leftover IS primary.
        leftover_a, leftover_b = title_cores(a, b)
        if leftover_a and leftover_b:
            leftover_ratio = fuzz.ratio(leftover_a, leftover_b)
            leftover_sort = fuzz.token_sort_ratio(leftover_a, leftover_b)
            if leftover_ratio >= WIDE_NEAR_TITLE_RATIO and _times_aligned(a, b):
                return 'same_place_near_title'
            if leftover_sort >= WIDE_PLACE_TITLE_SIM:
                return 'same_place_similar_title'
    if same_flyer(a, b):
        return 'same_flyer'
    if similar_flyer(a, b):
        return 'similar_flyer'
    if mixed_review_evidence(a, b):
        return 'partial_title_review'
    # same_place_day / same_place_untitled / same_place_same_time without
    # title or lineup agreement removed 2026-12-02: multiple weak signals
    # alone never qualify.
    return None


def wide_net_merge_score(reason, a, b):
    """Score to yield for a wide-net pair, or None if it should not merge.

    same_place_similar_title only merges when times are not in conflict
    (Dekmantel 4pm vs 5pm at Potato Head must stay on the review page).
    Place+clock alone never merges (removed 2026-12-02). similar_flyer
    never clears the merge bar by score alone. Conflicting lineups also
    block auto-merge even when titles agree.
    """
    if a.get('artist') and b.get('artist') and not matching_artists(a, b):
        return None
    if reason in ('same_place_near_title', 'same_title_same_place'):
        return WIDE_MERGE_SCORE
    if reason == 'same_place_similar_title' and _times_aligned(a, b):
        return WIDE_MERGE_SCORE
    # same_artists_same_place: primary lineup + place, but often untitled —
    # queue for review (flag score), never silent hide.
    return None


def wide_net_flag_score(reason, a, b):
    """Review-queue score when wide_net_merge_score does not apply."""
    if reason == 'similar_flyer':
        if (a.get('name') and b.get('name')
                and title_core_sort_ratio(a, b) >= MIN_TITLE_SIM):
            return WIDE_NET_SCORE
        return SIMILAR_FLYER_REVIEW_SCORE
    if reason == 'same_artists_same_place':
        # Lineup primary + place support: under auto-merge when merge_score
        # is blocked (e.g. times conflict), still a strong review signal.
        return VENUE_ANCHOR_SCORE
    if reason in ('mixed_title_flyer_lineup', 'partial_title_review'):
        return MIXED_EVIDENCE_REVIEW_SCORE
    return WIDE_NET_SCORE


# Owner-facing why-this-pair chips (LAF-128 / 2026-12-01). EventMatch only
# stores match_type + score; the nightly pass drops the wide-net code once
# the fused bar clears. Re-derive at read time so /admin/duplicates can say
# why, not only "85% match".
#
# Internally there are 12 combo reason codes (9 wide_net + exact_link +
# fused + venue_anchor). The UI shows at most these 6 atomic chips; a combo
# expands to several. Colors picked for dark admin UI / mist-white text
# (owner 2026-12-01).
ATOMIC_CHIPS = {
    'title': {'label': 'Title', 'color': '#38BDF8'},          # sky
    'place': {'label': 'Place', 'color': '#F59E0B'},          # amber
    'time': {'label': 'Time/day', 'color': '#A78BFA'},        # violet
    'flyer': {'label': 'Flyer', 'color': '#FB7185'},          # rose
    'instagram': {'label': 'Instagram link', 'color': '#34D399'},  # emerald
    'poster': {'label': 'Same account', 'color': '#94A3B8'},  # slate
}

# Which atomic chips each internal reason code expands to.
# Artist-primary uses the Title chip (the bill is the distinctive name);
# no seventh chip color without an owner pick. Legacy weak-only codes
# (same_place_day / untitled / same_time / bare venue_anchor) stay mapped
# for any stale pending row until refresh_pending_duplicates clears them.
REASON_TO_CHIPS = {
    'exact_link': ('instagram',),
    'venue_anchor': ('poster', 'place', 'time'),
    'fused': ('title',),
    'same_title_same_place': ('title', 'place'),
    'same_title': ('title',),
    'same_artists_same_place': ('title', 'place'),
    'same_place_untitled': ('place', 'time'),
    'same_place_same_time': ('place', 'time'),
    'same_place_near_title': ('title', 'place'),
    'same_place_similar_title': ('title', 'place'),
    'same_flyer': ('flyer',),
    'similar_flyer': ('flyer',),
    'mixed_title_flyer_lineup': ('title', 'flyer'),
    'partial_title_review': ('title',),
    'same_place_day': ('place', 'time'),
    'phash': ('flyer',),
    'fuzzy': ('title',),
}


def pair_reason(match_type, a, b):
    """Stable internal reason code for one EventMatch (not shown alone).

    Prefer the most specific cause. exact_link / phash come from the stored
    match_type. Wide-net (incl. lineup-at-place) beats a bare fused score.
    Bare venue_anchor (account+place+date, no primary) is no longer emitted.
    """
    if match_type == 'exact_link':
        return 'exact_link'
    if match_type == 'phash':
        return 'phash'
    wide = wide_net_reason(a, b)
    if wide:
        return wide
    if score_pair(a, b) >= FUZZY_THRESHOLD:
        # Untitled primary path lands here when wide_net's local-day gate
        # does not (adjacent UTC dates) — still title/artists/flyer chips.
        if not (a.get('name') and b.get('name')):
            if matching_artists(a, b) and same_place(a, b):
                return 'same_artists_same_place'
            if same_flyer(a, b) or similar_flyer(a, b):
                return 'same_flyer' if same_flyer(a, b) else 'similar_flyer'
        return 'fused'
    return 'fuzzy'


def _chips_for_ids(ids):
    chips = []
    for chip_id in ids:
        meta = ATOMIC_CHIPS[chip_id]
        chips.append({
            'id': chip_id,
            'label': meta['label'],
            'color': meta['color'],
        })
    return chips


def _driver_chip_ids(a, b, *, include_flyer=False):
    """Atomic chip ids for signals that actually hold on this pair.

    Owner 2026-12-02: a lone Flyer chip must mean flyer was the sole
    qualifier (same_flyer / phash). When title, lineup, place, or clock
    also drove the match, show those chips too — do not hide them behind
    a static REASON_TO_CHIPS row.
    """
    ids = []
    if include_flyer:
        ids.append('flyer')
    if (distinctive_titles(a, b) or matching_artists(a, b)
            or some_title_words_match(a, b) or lineups_share_some_names(a, b)):
        ids.append('title')
    if same_place(a, b):
        ids.append('place')
    if (a.get('start_time') and b.get('start_time') and _times_aligned(a, b)):
        ids.append('time')
    return ids


def pair_reason_chips(match_type, a, b):
    """Atomic chip dicts (id/label/color) for one pair, combo → many chips.

    Flyer / fused reasons build chips from live drivers so the UI matches
    what scoring used. Other combo codes keep REASON_TO_CHIPS.
    """
    code = pair_reason(match_type, a, b)
    if code in ('same_flyer', 'similar_flyer', 'phash',
                'mixed_title_flyer_lineup'):
        ids = _driver_chip_ids(a, b, include_flyer=True) or ['flyer']
    elif code == 'partial_title_review':
        ids = _driver_chip_ids(
            a, b, include_flyer=flyers_somewhat_similar(a, b)) or ['title']
    elif code == 'fused':
        ids = _driver_chip_ids(a, b, include_flyer=bool(
            same_flyer(a, b) or similar_flyer(a, b)))
        if 'title' not in ids:
            ids = ['title'] + ids
    else:
        ids = list(REASON_TO_CHIPS.get(code) or REASON_TO_CHIPS['fuzzy'])
    return code, _chips_for_ids(ids)


def pair_reason_payload(match_type, a, b):
    """reason (internal) + chips (owner-facing) for match API rows."""
    code, chips = pair_reason_chips(match_type, a, b)
    return {'reason': code, 'chips': chips}


_TITLE_FILLER = {'at', 'en', 'im', 'in', 'the', 'el', 'la', 'de', 'del', 'x', 'w', 'with'}


def _without_venue_words(title, a, b):
    # .get: same_post_is_redundant fixtures sometimes omit venue_name.
    venue_words = set((a.get('venue_name') or '').split()) | set(
        (b.get('venue_name') or '').split())
    kept = [w for w in (title or '').split() if w not in venue_words and w not in _TITLE_FILLER]
    return ' '.join(kept)


def title_cores(a, b):
    """Distinctive title strings with shared venue / filler words removed.

    Returns (core_a, core_b). An empty core usually means that side's title
    was only the venue name (or filler) — not primary title evidence.

    Brand-night exception (Antro Juan 98570/98582/98594, 2026-12-07): when
    BOTH titles strip to empty AND the full titles still agree with each
    other AND with their venue names, the "title" IS the club brand. Keep
    the full titles as cores so same-night promo reposts still match.
    Does not reopen the Pappy suffix trap: Ozomatli vs Open Mic leave
    non-empty disagreeing cores after the strip.
    """
    na, nb = a.get('name') or '', b.get('name') or ''
    ca = _without_venue_words(na, a, b)
    cb = _without_venue_words(nb, a, b)
    if ca or cb or not (na and nb):
        return ca, cb
    if fuzz.token_set_ratio(na, nb) < MIN_TITLE_SIM:
        return ca, cb
    va, vb = a.get('venue_name') or '', b.get('venue_name') or ''
    if not (va and vb):
        return ca, cb
    if (fuzz.token_set_ratio(na, va) >= TITLE_VENUE_IDENTITY_SIM
            and fuzz.token_set_ratio(nb, vb) >= TITLE_VENUE_IDENTITY_SIM):
        return na, nb
    return ca, cb


def title_core_set_ratio(a, b):
    """token_set_ratio on title cores, or 0 when either core is empty.

    Measured 2026-12-07 on the owner's Pappy & Harriet's false pair:
    "Ozomatli Live at Pappy & Harriet's" vs "Open Mic Mondays at Pappy &
    Harriet's" raw token_set ~74 (clears MIN_TITLE_SIM) while cores
    "ozomatli live" / "open mic mondays" score ~28. Venue suffixes support
    place, they must not invent title primary (owner: precision over recall).
    """
    la, lb = title_cores(a, b)
    if not (la and lb):
        return 0.0
    return float(fuzz.token_set_ratio(la, lb))


def title_core_sort_ratio(a, b):
    """token_sort_ratio on title cores, or 0 when either core is empty."""
    la, lb = title_cores(a, b)
    if not (la and lb):
        return 0.0
    return float(fuzz.token_sort_ratio(la, lb))


def candidate_pair_score(a, b):
    """Score if today's fuzzy / wide-net rules would queue this pair, else None.

    Shared by find_fuzzy_pairs (nightly queue) and the one-shot
    refresh_pending_duplicates command (re-score / clear stale pending).
    None means the pair is not a candidate under current gates — city,
    fused threshold, or wide-net reason.
    """
    if not cities_compatible(a, b):
        return None
    s = score_pair(a, b)
    if s >= FUZZY_THRESHOLD:
        score = round(s, 1)
    else:
        reason = wide_net_reason(a, b)
        if not reason:
            return None
        score = (wide_net_merge_score(reason, a, b)
                 or wide_net_flag_score(reason, a, b))
    # 98% flyer (owner 2026-12-13) sits just over the nightly 95 bar.
    # The pair may already be queued under another reason (Lodge Room
    # leftover titles), so this bump is not tied to the same_flyer code.
    if flyer_auto_merge(a, b):
        return max(score, WIDE_MERGE_SCORE)
    return score


def find_fuzzy_pairs(signatures):
    """Yield (id_a, id_b, score) for cross-shortcode fuzzy duplicates.

    Blocks by real date so comparison is bounded: each event is only compared
    against events on the same or the next day. Sentinel-dated and undated
    events are skipped here (no reliable blocking key); exact-shortcode grouping
    already covers their re-scrapes.
    """
    by_date = {}
    for sig in signatures:
        if sig['date'] is None or is_sentinel_date(sig['date']):
            continue
        by_date.setdefault(sig['date'], []).append(sig)

    from datetime import timedelta
    seen_days = sorted(by_date)
    for day in seen_days:
        bucket = by_date[day]
        neighbours = bucket + by_date.get(day + timedelta(days=1), [])
        # Each bucket event pairs with later same-day events and every
        # next-day event; j starting at i+1 over the concatenated list gives
        # exactly that without double-counting. (Ids can never collide: an
        # event lives in exactly one date bucket.)
        for i in range(len(bucket)):
            for j in range(i + 1, len(neighbours)):
                a, b = bucket[i], neighbours[j]
                score = candidate_pair_score(a, b)
                if score is None:
                    continue
                lo, hi = sorted((a['id'], b['id']))
                yield lo, hi, score
