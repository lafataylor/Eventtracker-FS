"""Structured-output event extraction (Ticket 2).

The old pipeline labelled one image at a time with a free-text prompt whose
`subEvents` field was requested but never parsed. Two failure modes followed:

  * a single event promoted across N carousel slides became N events;
  * a slide listing several events collapsed into one.

This module treats the POST as the unit. All of a post's slide images go to one
vision call that returns, via OpenAI Structured Outputs (strict JSON schema,
~100% array compliance), a `post_type` classification plus an `events` array
with a `source_slide_index` per event. The caller upserts that array on
`source_key`, so re-scrapes never duplicate (Ticket 1 foundation).

The extractor is dependency-injected with the OpenAI client so the whole
parse -> map -> payload flow can be tested offline with a mock, spending
nothing. Real API calls happen only when a caller passes a live client.
"""

import logging
import os
import re
import time
import unicodedata
from typing import List, Literal, Optional, Tuple

logger = logging.getLogger("django")

from pydantic import BaseModel, Field, create_model
from pydantic.fields import PydanticUndefined

# gpt-4.1-mini is what the old code used and it supports vision + structured
# outputs. Output cap is EXTRACTION_MAX_TOKENS (default 4000), read at call
# time. 16k was the previous cap: on run 575 three posts hit it, took
# 168–213s, and returned no events, then retried every night because LastRun
# never moved.
#
# 4000 is per chunk, not per post. SLIDE_BATCH_SIZE is 5 (PR #208). One
# ExtractedEvent is about 30 keys; a strict JSON event with short strings
# is roughly 200–400 tokens. Eight events in a 5-slide chunk is about
# 1600–3200 tokens, under 4000. A chunk that still hits the cap is a
# terminal failure (see ExtractionTerminalError): it is logged and not
# retried in-run. Slide verification uses its own 2000-token cap.
DEFAULT_MODEL = "gpt-4.1-mini"
MAX_OUTPUT_TOKENS = 4000


class ExtractionTerminalError(Exception):
    """Length limit or request timeout. Do not retry this post in-run.

    `kind` is 'length' or 'timeout'. The nightly caller blacklists the
    post link so the next night does not send it again.
    """

    def __init__(self, kind, message):
        self.kind = kind
        super(ExtractionTerminalError, self).__init__(message)


def _extraction_limits():
    from .scrape_speed import extraction_max_tokens, extraction_timeout_secs
    return extraction_max_tokens(), extraction_timeout_secs()


def _is_timeout_error(exc):
    name = type(exc).__name__.lower()
    if 'timeout' in name:
        return True
    text = str(exc).lower()
    return 'timed out' in text or 'timeout' in text


def _vision_parse(client, **kwargs):
    """One structured vision call with the output cap and request timeout.

    max_retries is cleared on a real OpenAI client so a timeout is not
    sent again inside this run. MagicMock clients have no with_options
    on the class; leaving them alone keeps the existing unit tests.
    """
    from .scrape_run_stats import add_count, phase_begin, phase_end

    max_tokens, timeout = _extraction_limits()
    # Slide verification passes its own smaller cap. Extraction does not,
    # so it gets EXTRACTION_MAX_TOKENS (default 4000).
    if 'max_tokens' not in kwargs:
        kwargs['max_tokens'] = max_tokens
    if timeout:
        kwargs['timeout'] = timeout
    bound = client
    if callable(getattr(type(client), 'with_options', None)):
        opts = {'max_retries': 0}
        if timeout:
            opts['timeout'] = timeout
        bound = client.with_options(**opts)
    add_count('openai_calls')
    phase_begin('extraction')
    try:
        return bound.beta.chat.completions.parse(**kwargs)
    except ExtractionTerminalError:
        raise
    except Exception as exc:
        if _is_timeout_error(exc):
            add_count('openai_timeouts')
            raise ExtractionTerminalError('timeout', str(exc))
        raise
    finally:
        phase_end('extraction')

# Live metro enum from ServedCity (LAF-147 / Phase 1, 2026-12-04). Hardcoding
# the four cities taught the model to call every new admin city "OTHER"; keep
# uses the registry names + OTHER + UNKNOWN.
#
# _ALIAS_EXAMPLES_PER_CITY only limits how many aliases appear as *examples in
# the vision prompt* (token budget). Matching / ServedCity / Suggest keep the
# full stored alias list — do not confuse this with Places/OSM suggest caps
# (those were removed 2026-12-04; lists of 100–200+ are fine).
METRO_OTHER = "OTHER"
METRO_UNKNOWN = "UNKNOWN"
_ALIAS_EXAMPLES_PER_CITY = 6
_METRO_SCHEMA_TTL_SEC = 60.0
_metro_schema_cache = {
    "fingerprint": None,
    "expires": 0.0,
    "names": (),
    "allowed": (),
    "prompt_block": "",
    "field_description": "",
    "ExtractedEvent": None,
    "PostExtraction": None,
}


class ExtractedEvent(BaseModel):
    """One event extracted from a post. All fields required (strict mode);
    absence is expressed as null / empty list, never a missing key."""
    is_event: bool = Field(description="True only if this describes a real, attendable event.")
    event_name: Optional[str]
    artists: List[str]
    # LAF-152 (2026-12-04): Instagram handles aligned 1:1 with artists.
    # Empty string when unknown. Artists only — never hosts/promoters/venues
    # or unrelated @mentions.
    artist_handles: List[str] = Field(
        description="Instagram handles WITHOUT @, same length and order as "
                    "artists. Use '' when the post does not clearly tie a "
                    "handle to that artist. Only artists — never host, "
                    "promoter, venue, ticket-link, or random caption "
                    "@mentions. Prefer caption 'Name (@handle)' / flyer "
                    "'Name @handle' evidence; do not invent handles.")
    openers: List[str]
    hosts: List[str]
    promoters: List[str]
    # LAF-77 (2026-11-29): offerings/genres double as the public tag chips.
    # Extrapolated style tags (≤3) land in genres; literal printed style/
    # scene/amenity phrases land in offerings. No new Event columns — the
    # FE already reads these two CharFields (mobile list prepends genres).
    offerings: List[str] = Field(
        description="Literal printed style/scene/amenity tags from the flyer "
                    "only (printed genre words, program phrases like "
                    "'Hydration Station', 'Wellness Lounge'). Not artist/"
                    "person names, dates, times, venue, address, or ticket/"
                    "cover language (those have their own fields). When this "
                    "event itself is free, include the tag Free. Drop any tag "
                    "that case-insensitively duplicates a genres "
                    "tag. Empty list if none.")
    genres: Optional[str] = Field(
        # LAF-154 (2026-12-04): middle path — flyer/caption grounding OR
        # known-lineup training knowledge of a real style. Keep #123 ban on
        # filler (house-leaning/underground/garage/lofi invent) and
        # venue/promoter/vibe-photo guesses.
        # LAF-186 (2026-12-05): literal word "rave" on flyer/caption → include
        # `rave` as a genre/tag; do not invent from vibe alone.
        description="Comma-separated style tags (at most 3). Emit when "
                    "(a) flyer/caption names a style/genre or states one for "
                    "the act/event, or (b) the lineup is reasonably known "
                    "and training knowledge supplies a concrete music style "
                    "for those acts (e.g. 'Afro House, amapiano' or 'jazz' "
                    "or 'natural wine, cold plunge'). If the literal word "
                    "rave appears anywhere on the flyer or in caption text "
                    "used for genres, include rave as a genre/tag — literal "
                    "text only; do not invent rave from vibe/atmosphere "
                    "alone. Prefer a concrete genre over null for music "
                    "nights with known acts. Prefer null when only a vibe "
                    "photo and unknown/ambiguous acts. Never invent "
                    "house-leaning / underground / garage / lofi as filler; "
                    "never guess from venue, promoter, or vibe alone. Never "
                    "artist/person names, event-title restates, tickets/free "
                    "entry, or generic nightlife/dj/party. Null if none.")
    start_date: Optional[str] = Field(description="MM-DD-YYYY, or null if not found.")
    end_date: Optional[str] = Field(description="MM-DD-YYYY, or null.")
    start_time: Optional[str] = Field(
        description="HH:MM AM/PM doors/first set, or null. When the flyer "
                    "shows two clocks with no to/until/- between them, this "
                    "is the first (earlier) start — never treat the second "
                    "clock as end_time.")
    # Owner 2026-12-20: two showtimes stay one listing. The later clock is
    # a second start, not an end, and must not be packed into start_time.
    second_start_time: Optional[str] = Field(
        default=None,
        description="HH:MM AM/PM later start when the flyer lists two "
                    "showtimes with no to/until/- between them (e.g. "
                    "'6pm & 9pm'). Null when there is only one start.")
    end_time: Optional[str] = Field(
        description="HH:MM AM/PM finish only when the flyer explicitly marks "
                    "an end with to/until/through/–/- between clocks (e.g. "
                    "'7 PM – 2 AM', 'until 11'). Null when two clocks are "
                    "just two starts/sets with no range language.")
    venue: Optional[str] = Field(description="Venue name only (no city/state/country).")
    address: Optional[str]
    city: Optional[str]
    state: Optional[str]
    country: Optional[str]
    overall_address: Optional[str] = Field(description="Full human-readable address.")
    price: Optional[str] = Field(
        description="Price incl. currency symbol, or null. When the flyer or "
                    "caption says this event itself costs nothing, use Free. "
                    "Do not set Free from freefall, a free mind, Free your "
                    "mind, a prize such as a free tattoo, or the account name.")
    currency: Optional[str] = Field(description="e.g. MXN, USD, EUR, or null.")
    age_barrier: Optional[str] = Field(description="e.g. 18+, 21+, or null.")
    ticket_link: Optional[str]
    late: bool
    link_in_bio: bool
    rsvp_required: bool
    source_slide_index: Optional[int] = Field(
        description="The integer k from the IMAGE_k label (also written "
                    "'Slide k of N (source_slide_index=k)') on the carousel "
                    "image whose flyer matches this event. Echo that k. "
                    "Never renumber after skipping a slide, never use 0 for "
                    "a roundup cover, and never use the final slide when it "
                    "is a promo or outro with no event info. Null only for a "
                    "true single-image post or when no flyer matches.")
    recurrence: Optional[str] = Field(
        description="For a repeating series, how often it repeats: 'weekly', "
                    "'biweekly', or 'monthly' (cadence mark only — the server "
                    "keeps ONE seed listing and does not mint clone nights). "
                    "'daily' only for explicit every-day / tous-les-jours "
                    "language (rare); the server keeps that as ONE spanning "
                    "listing. Null for a one-off or month-lineup flyer.")
    # 2026-12-01 (vibew.losangeles / event 87173): nth-weekday monthly cadence.
    # 2026-12-10: expand no longer clones later months; these fields still
    # mark cadence on the ExtractedEvent. Null for plain monthly and for
    # weekly/biweekly.
    recurrence_ordinal: Optional[Literal[
        "first", "second", "third", "fourth", "last"]] = Field(
        default=None,
        description="For monthly weekday cadences only: which week of the "
                    "month ('first'..'fourth' or 'last'). Null otherwise. "
                    "Example: flyer/caption 'Last Sundays' → last. Bio "
                    "cadence alone never fills this.")
    recurrence_weekday: Optional[Literal[
        "monday", "tuesday", "wednesday", "thursday",
        "friday", "saturday", "sunday"]] = Field(
        default=None,
        description="For monthly weekday cadences only: the weekday name. "
                    "Null otherwise. Example: flyer/caption 'Last Sundays' → "
                    "sunday. Bio cadence alone never fills this.")
    # Owner rule (2026-09-01): a tour announcement creates one event per stop,
    # and stops outside the served cities must be dropped rather than shown in
    # the posting account's feed. The CITY STRING cannot decide that — a
    # neighbourhood ("Roma Norte", "Neukoelln", "Seminyak", "Hollywood") is a
    # served city while a same-country stop ("Hamburg", "Monterrey") is not,
    # and country/state are equal in both cases. The model knows this geography,
    # so it classifies the metro and code only acts on an explicit OTHER.
    # metro is str here so offline tests / replays can use any live ServedCity
    # name; the OpenAI structured-output schema uses a live Literal enum from
    # get_live_extraction_schema() (served_city_names + OTHER + UNKNOWN).
    metro: str = Field(
        description="Which served metro area this event physically takes place "
                    "in (exact name from the site's live served-city list), or "
                    "OTHER or UNKNOWN. Neighbourhoods and nearby areas count as "
                    "their metro. Use OTHER only when the event is clearly in a "
                    "different metro (e.g. a tour stop outside every served "
                    "city). Use UNKNOWN when the location is not stated or you "
                    "are unsure.")
    recurrence_until: Optional[str] = Field(
        description="MM-DD-YYYY the series ends, if the post states one. Null "
                    "if open-ended.")
    # Owner 2026-12-28: the Free check must see the words printed on this
    # event's flyer even when name, price, and offerings drop them. This is
    # copied in the same extraction call — not a second vision request — and
    # is not saved on the event row.
    flyer_text: Optional[str] = Field(
        description="Visible words printed on THIS event's flyer, copied as "
                    "read. Include a printed Free. Do not copy the account "
                    "name, the bio, or a roundup cover that only says free "
                    "things to do. Null if the flyer has no readable words.")


class PostExtraction(BaseModel):
    """The whole post. post_type is the guardrail that stops an N-slide single
    event from becoming N events."""
    post_type: Literal["single", "roundup", "recurring"] = Field(
        description="'single' = one event (possibly shown across many slides); "
                    "'roundup' = several distinct events in one post; "
                    "'recurring' = one repeating series.")
    events: List[ExtractedEvent]


def allowed_metro_values(names=None):
    """Served city names plus OTHER and UNKNOWN — the AI metro enum."""
    if names is None:
        from .city_registry import served_city_names
        names = served_city_names()
    return tuple(names) + (METRO_OTHER, METRO_UNKNOWN)


def _alias_examples_for_prompt(name, aliases, *, limit=_ALIAS_EXAMPLES_PER_CITY):
    """Short sample of neighborhood aliases; skip the city name itself."""
    out = []
    seen = set()
    name_key = (name or "").casefold()
    for alias in aliases or ():
        text = str(alias or "").strip()
        if not text:
            continue
        key = text.casefold()
        if key == name_key or key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def _metro_registry_fingerprint(rows):
    """Names + capped aliases so prompt/schema refresh when the registry changes."""
    return tuple(
        (
            row["name"],
            tuple(_alias_examples_for_prompt(
                row["name"], row.get("aliases") or ())),
        )
        for row in rows
    )


def build_metro_prompt_block(rows=None):
    """Prompt paragraph: live metros + capped alias examples (not exhaustive)."""
    if rows is None:
        from .city_registry import list_served_cities
        rows = list_served_cities()
    names = tuple(row["name"] for row in rows)
    allowed = ", ".join(allowed_metro_values(names))
    example_bits = []
    for row in rows:
        samples = _alias_examples_for_prompt(
            row["name"], row.get("aliases") or ())
        if samples:
            example_bits.append(f"{row['name']} — {', '.join(samples)}")
    examples = ""
    if example_bits:
        examples = (
            " Examples (not exhaustive; neighbourhoods still belong to their "
            "metro even when not listed): " + "; ".join(example_bits) + "."
        )
    return (
        "Set metro per event from where it physically happens. Allowed metro "
        f"values (exact spelling): {allowed}. A tour or multi-city "
        "announcement has a DIFFERENT metro per stop. A neighbourhood belongs "
        "to its metro."
        f"{examples} Only use OTHER when the event is clearly in a metro that "
        "is not in the allowed served list (a different country, island or "
        "region); if the location is absent or ambiguous use UNKNOWN."
    )


def build_metro_field_description(rows=None):
    """Structured-output Field description with the same capped examples."""
    if rows is None:
        from .city_registry import list_served_cities
        rows = list_served_cities()
    names = tuple(row["name"] for row in rows)
    allowed = ", ".join(allowed_metro_values(names))
    example_bits = []
    for row in rows:
        samples = _alias_examples_for_prompt(
            row["name"], row.get("aliases") or ())
        if samples:
            example_bits.append(f"{'/'.join(samples)} = {row['name']}")
    examples = ""
    if example_bits:
        examples = " Neighbourhood examples: " + "; ".join(example_bits) + "."
    return (
        "Which served metro area this event physically takes place in. "
        f"Allowed values (exact spelling): {allowed}."
        f"{examples} Use OTHER only when the event is clearly in a different "
        "metro (e.g. a tour stop outside every served city). Use UNKNOWN when "
        "the location is not stated or you are unsure."
    )


def _clone_field(finfo):
    """Recreate a Field() for create_model from an existing FieldInfo."""
    kwargs = {}
    if finfo.description is not None:
        kwargs["description"] = finfo.description
    if finfo.default is not PydanticUndefined:
        return Field(default=finfo.default, **kwargs)
    if finfo.default_factory is not None:
        return Field(default_factory=finfo.default_factory, **kwargs)
    if kwargs:
        return Field(**kwargs)
    return ...


def _build_live_extraction_models(allowed: Tuple[str, ...], field_description: str):
    """Pydantic models whose metro Literal matches the live served list."""
    metro_literal = Literal.__getitem__(allowed)
    event_fields = {}
    for name, finfo in ExtractedEvent.model_fields.items():
        if name == "metro":
            event_fields[name] = (
                metro_literal, Field(description=field_description))
            continue
        event_fields[name] = (finfo.annotation, _clone_field(finfo))
    live_event = create_model("ExtractedEventLive", **event_fields)
    post_type_field = PostExtraction.model_fields["post_type"]
    live_post = create_model(
        "PostExtractionLive",
        post_type=(post_type_field.annotation, _clone_field(post_type_field)),
        events=(List[live_event], ...),
    )
    return live_event, live_post


def clear_metro_schema_cache():
    """Drop the short-lived metro schema cache (tests / after city edits)."""
    _metro_schema_cache["fingerprint"] = None
    _metro_schema_cache["expires"] = 0.0
    _metro_schema_cache["ExtractedEvent"] = None
    _metro_schema_cache["PostExtraction"] = None


def get_live_extraction_schema():
    """Cached live ExtractedEvent/PostExtraction + prompt metro block.

    Nightly scrapes hit many posts; rebuilding from ServedCity every call is
    wasteful. TTL is short so an admin New city… shows up within a minute
    without a process restart. Tests call clear_metro_schema_cache().
    """
    from .city_registry import list_served_cities

    rows = list_served_cities()
    fingerprint = _metro_registry_fingerprint(rows)
    now = time.monotonic()
    cached = _metro_schema_cache
    if (
        cached["fingerprint"] == fingerprint
        and now < cached["expires"]
        and cached["PostExtraction"] is not None
    ):
        return cached

    names = tuple(row["name"] for row in rows)
    allowed = allowed_metro_values(names)
    prompt_block = build_metro_prompt_block(rows)
    field_description = build_metro_field_description(rows)
    live_event, live_post = _build_live_extraction_models(
        allowed, field_description)

    cached["fingerprint"] = fingerprint
    cached["expires"] = now + _METRO_SCHEMA_TTL_SEC
    cached["names"] = names
    cached["allowed"] = allowed
    cached["prompt_block"] = prompt_block
    cached["field_description"] = field_description
    cached["ExtractedEvent"] = live_event
    cached["PostExtraction"] = live_post
    return cached


PROMPT = """\
You are extracting event information from an Instagram post for a nightlife/events \
listing site. You are given ALL images of the post (a post may be a single image or \
a multi-slide carousel), plus the caption and the account's Instagram bio.

The Instagram bio is SUPPORTING METADATA only (venue address, city, \
link-in-bio URL). Decide first whether THIS POST — the caption and/or the \
image/flyer — announces a real, attendable event. The bio can never invent \
an event, never supply the event title, and never compute a start_date.

Return a PostExtraction:

1) Classify post_type:
   - "single": ONE event. Common even with many slides (a flyer + lineup + venue \
photos are all the SAME event). Return exactly ONE event.
   - "roundup": SEVERAL DIFFERENT events in one post (e.g. a "this weekend" list, \
or one event per slide). Return one entry PER distinct event.
   - "recurring": one event that repeats on a stated schedule. Return ONE entry \
describing the series, with start_date set to the NEXT/FIRST occurrence and \
recurrence set to weekly/biweekly/monthly for cadence. The server keeps ONE \
listing for that seed night and does not mint weekly/monthly clone rows \
(promoters re-post each week; 2026-12-10). Do not enumerate future dates. \
Set recurrence_until only if the post states an end date.
   Recurring requires EXPLICIT cadence language in the flyer or caption \
(e.g. "every Thursday", "every Sunday", "weekly", "biweekly", "monthly", \
"Last Sundays", "first Friday of the month", "Thursdays", "cada jueves", \
"todos los viernes", "semanal"). Cadence that appears only in the bio does \
NOT make this post recurring. Present-tense open-hours vibes are NOT \
recurring: "doors are open", "we're open", "we're here", "come by", business \
hours, or a venue that is generally open do not count — use "single" (or \
is_event=false if it is not a dated event at all). Bio hours alone never make \
a post recurring.
   Venue vibe / atmosphere promos are NOT events and NOT recurring \
(2026-12-02, jupiter.cdmx): a room/band/crowd photo that sells the place's \
general feel — "this is how our Saturdays are", "days that call for live \
music", vibe / atmosphere language — with NO named show, NO flyer date for \
a specific night, and NO lineup to attend must be is_event=false. \
Day-of-week atmosphere phrases ("our Saturdays", "how our Fridays are", \
"así son nuestros sábados") are NOT recurrence cadence; do not set \
post_type "recurring" / weekly from them alone. A real weekly Saturday \
series still needs explicit every-weekday language PLUS a named act and/or \
a concrete flyer date for the next occurrence.
   "See you next week" / "next Wednesday" posts are NOT recurring \
(2026-12-09 walkgoodla / share 93047; owner 2026-12-10): a caption that \
only points to the next week or next weekday — "catch y'all next \
Wednesday", "see you next week", "see you next Friday", "la próxima \
semana" — is post_type "single" — ONE occurrence for that next date. \
"next Wednesday" / "next week" is NOT recurrence cadence, whether or not \
the post is also a cancel / rainout / Mother Nature / postponed notice. \
Do not set recurring/weekly from next-week makeup language alone, even \
when you know the promoter usually runs weekly. Keep recurring only when \
the SAME post still states explicit every/weekly language (e.g. "see you \
next Wednesday — every Wednesday at 6:30").
   One-shot dated nights are NOT recurring (2026-12-09, bouge.la / share \
89352): a flyer that prints one calendar night ("Friday Oct 9th") with a \
caption like "This Friday 10/9… we're back … another night" is post_type \
"single" — ONE listing for that date. "we're back", "another night", and \
"see you Friday" are NOT monthly or weekly cadence. Do not set \
recurring/monthly from a return/comeback vibe alone when the post names \
one concrete date and never says every/monthly. Keep recurring only when \
the SAME post still states explicit every/monthly language (e.g. "This \
Friday 10/9 kicks off — every month on the 9th").
   Brand / venue feature / editorial posts are NOT events (2026-12-01, \
velour.la / JIJI's Jazz Club share 82441): an "about this club/space/venue", \
artist profile, or "highlighting" feature with no specific night to attend \
must be is_event=false — even when the flyer shows a band and the caption \
mentions "monthly live jazz performances", "open jams", or similar as a \
general description of what the place does. Descriptive "monthly \
performances" language is NOT recurrence cadence; only a concrete schedule \
for a next occurrence counts.
   Venue month lineup / month flyer / Selects (2026-12-01, lodgeroom share \
87923 "LODGE ROOM SELECTS / OCTOBER '26"): a poster that lists many acts for \
a named month ("October Sounds", "acts throughout October", cartelera del \
mes, month Selects) WITHOUT per-night dates and WITHOUT every-weekday cadence \
is ONE listing — use post_type "single", is_event=true, one event. A bare \
month name / month header / month title alone is NOT recurrence cadence; do \
not set recurring/monthly/weekly/daily from "October" or "Octobre" on a \
venue calendar flyer. Prefer one listing over expanding.
   Daily / every day / "tous les jours" through a month is a rare French edge \
case: still prefer one listing (start_date = first day, end_date = last day \
of the stated window). Do not expand into daily events; if you must mark \
cadence use recurrence="daily" with recurrence_until, knowing the server \
keeps a single spanning card.
   Monthly weekday cadence (2026-12-01, vibew "Last Sundays"): when the \
flyer or caption of THIS post says an nth weekday of each month — "Last \
Sundays", "last Sunday of the month", "first Friday", "second Saturday" — \
set recurrence="monthly", recurrence_ordinal to first/second/third/fourth/last, \
and recurrence_weekday to the weekday name (sunday, monday, …). Set \
start_date to the next real occurrence of that pattern on or after the \
publish/anchor date (a true last Sunday, first Friday, etc.). Do NOT invent \
a mid-month date or a wrong weekday. Do NOT compute that date from the bio \
when the post itself does not announce the series. The server keeps that ONE \
seed listing and does not mint later-month clones from ordinal+weekday.
   Plain monthly (same date each month, no weekday rule) leaves \
recurrence_ordinal and recurrence_weekday null.
   Do NOT split a single event into multiple events just because it spans slides.

   Non-event posts — venue recaps / lookbacks (2026-12-01, sound_nightclub / \
share 101143; 2026-12-10, bluenotelosangeles / share 103791): a recap, \
lookback, "leftovers", throwback, aftermovie, photo dump, or "thanks for \
coming / what a night" post that only shows atmosphere from a past night — \
with no specific upcoming night to attend — must be is_event=false. An \
atmospheric club photo plus a backward-looking caption is not a listing, \
even when the venue and age restriction are obvious. Do not invent a \
start_date for these.
   Rich past-gratitude lookbacks (103791): captions that say "made history", \
"deep gratitude", "so much gratitude", "an honor to witness", or thank \
guests who "graced" the room with their presence are documenting nights \
that already happened. Naming the guests / lineup does NOT make it a \
listing when there is no upcoming night, clock, or ticket CTA — still \
is_event=false. Do not invent a start_date from the publish day.
   Photographer past-night recaps (2026-12-11, bluenotelosangeles / share \
104253): a live-band or crowd photo plus a past-tense caption ("Katalyst \
gave Blue Note LA a holiday party", "closed out his three-night residency") \
and a photo credit (📸, "Images & Words", "Photo by") is documenting a \
night that already happened. Naming the act does NOT make it a listing \
when there is no upcoming night, clock, or ticket CTA — still \
is_event=false. Do not invent a start_date from the scrape day. A promo \
photo of a night still to attend, with an upcoming date or ticket line, \
still lists.
   Rich past-show recap carousels (2026-12-17, sofarsoundsla / \
DhCBAQ7nsUY, run 580, events 105299 and 105300): a post OR an individual \
carousel slide that looks back at a show that already happened is not a \
listing, even when the slide names the artists, the title, and the venue \
of that past night. The Winter Series caption was "Forever on replay. \
Thanks to everyone to sent it on a Thursday to our Winter series with \
Visa. An absolute dream lineup… Captured by…". Past-tense / recap wording \
includes "forever on replay", "thanks to everyone", "sent it on a \
Thursday", "last Thursday", "thank you for coming", "what a night", \
"was magic", "captured by", "recap of", "throwback to", "lookback", and \
"photo dump from". A weekday word inside that past tense ("on a Thursday", \
"last Thursday") is the night that already happened — do NOT turn it into \
start_date on the publish day or the next same weekday, and do NOT set \
post_type "roundup" just because several slides recap one past night. \
Set is_event=false and start_date null on every recap slide.
   Mixed carousels: only the recap slides are is_event=false. A slide that \
is a real upcoming flyer (its own future date, time, or ticket line) is \
still an event. A mixed caption that recaps last night AND announces a \
specific upcoming show with a future date, time, and lineup still lists \
that upcoming show (is_event=true, with its clock or ticket link). A soft \
aside with no date, time, or lineup ("Our NYE show… hope to see you \
there") does not keep the recap slides, and it is not itself an event \
unless a slide actually prints that upcoming night.
   Do NOT treat a recurring series title as a recap. "Throwback Thursdays", \
"every Thursday", and "Thursdays" are cadence, not a lookback.
   Bio-bleed / meme posts are NOT events (2026-12-27, vibew.losangeles / \
event 101187, post DgaR07wmzK7): a meme, selfie, joke, or caption like \
"WAKE UP DIVA ITS GRATITUESDAY" / "wake up diva! it's #gratituesday" does \
not announce a night to attend. If the image and caption are not an event \
announcement, set is_event=false even when the account bio names a series, \
a venue, or a cadence ("Monthly Open Soul/HipHop/Jazz Jam Session", \
"Last Sundays @generalleesla"). Never copy the bio title into event_name, \
never fill venue from the bio, and never compute start_date from bio \
cadence ("last Sunday of December") for a non-event post. A bio pause \
note such as "See u in January" is further proof the series is not \
happening on this post. The bio may fill venue address, city, or the \
link-in-bio URL only when the post itself (caption or image/flyer) \
announces an actual event.

2) source_slide_index (critical for carousels — 2026-12-05 / LAF-187, \
la_freebies DgWEe8mI4Ez Santa Cruise 13→14 and Holiday Nights↔Concert 8↔9):
   Each image below is preceded by an explicit label \
"Slide k of N (source_slide_index=k)". Copy that labeled k into \
source_slide_index for the slide whose FLYER text matches the event \
(null only for a true single-image post).
   Caption @handles and caption lines must map to the labeled slide that \
depicts that act/event (e.g. caption "@gellermusic public sounds" → the \
slide whose flyer says public sounds / Geller — not the next flyer).
   Flyer-only events not named in the caption still use the labeled index \
of THEIR flyer (e.g. a "Santa Cruise" flyer on Slide 14 → \
source_slide_index=14 even when the caption never mentions Santa Cruise).
   NEVER renumber by counting only the events you extract. Skipping a \
slide (or omitting an event for it) must NOT shift later indices — \
Slide 14 stays 14.
   Do not swap adjacent slides. Read the title printed on the labeled \
image; the source_slide_index is that label's number, not "the next \
extracted event's place in order".
   If a roundup lists events in the caption with no matching flyer slide, \
pick the slide that best depicts each, else null.
   Roundup cover and outro (2026-12-12, likeafriendsaid DgycaOejo0N: 20 \
slides, the model drifted 1 to 3 slides from about slide 7; Txoko Brekky \
was saved as 19 while its flyer was 16, and slide 19 was a Substack \
outro). 2026-12-20 livingearth.la Dg--mVAEjxm and gcfwines DhBjhDYI46y: \
slide 0 was the actual flyer, and wiping it left public cards with no \
image. IMAGE_0 / Slide 0 is often a cover collage, but if THAT image \
prints this event's title and date, set source_slide_index to 0. Do not \
use slide 0 when it only names the account, the weekend, or a roundup \
header with no attendable listing. The last slide is often a promo, \
outro, Substack, menu, or link card with no event info. Never assign \
that last IMAGE_k unless the image itself prints this event's title and \
date.
   Echo the IMAGE_k label: source_slide_index is the number k in IMAGE_k \
on the flyer whose printed text matches the event. Do not count images \
yourself and do not renumber inside a chunk.
   When the message includes a CAROUSEL_CHUNK line, you are seeing only \
some slides of a longer post. Those IMAGE_k numbers are global (IMAGE_16 \
stays 16; it is not slide 1 of this chunk). Return only events depicted \
on the images in this message. Events that appear only in the caption and \
whose flyer is not in this chunk belong to another chunk — do not emit them.

Date rules (apply strictly):
- {date_context}
- NEVER default to October. If no date is found, return null for start_date. Do \
not invent or default to January 1 / 01-01 — a missing date stays null \
(is_event=false when there is no attendable night). Never use a forced \
fallback date to seed a recurring series.
- Spanish months: enero=Jan, febrero=Feb, marzo=Mar, abril=Apr, mayo=May, junio=Jun, \
julio=Jul, agosto=Aug, septiembre/setiembre=Sep, octubre=Oct, noviembre=Nov, \
diciembre=Dec. "9 de abril" = April 9.
- European events (Spain, France, Germany, Italy, Netherlands, Portugal, Belgium, \
Switzerland, Austria, Poland, UK, Ireland, Nordics, Greece, Czechia, Hungary, \
Romania): interpret ambiguous numeric dates as DD/MM/YYYY. "9/4/2026" = April 9.
- At 12 AM a new day starts; use start/end times to infer end_date when needed.

Time rules (apply strictly — dual-start flyers, 2026-11-30; both starts \
kept on one listing, 2026-12-20):
- start_time = doors / first set / earliest listed start. end_time = a FINISH \
only when the flyer or caption explicitly marks a range with to / until / \
through / – / - between clocks (e.g. "7 PM – 2 AM", "9 until late", \
"from 8 to 11"). "Late" alone as the end word still sets late=true and may \
leave end_time null or "Late".
- Two evening clocks with NO range language (e.g. "7 PM" and "9:30 PM", \
"7PM / 9:30PM", "6pm & 9pm", stacked times, two set times, two rounds of \
one show) are BOTH starts — NOT start + end. Put the first/earlier in \
start_time, the later in second_start_time, and leave end_time null. Keep \
ONE listing. Do not split two showtimes of the same show into two cards. \
Do NOT invent end_time=9:30 PM from a second start clock (BTTRFLY-style \
jazz flyers). Do NOT pack both clocks into start_time.
- Several DIFFERENT events in one post (a weekend list, one event per \
slide, different titles or rooms) stay a roundup. Two rounds of one named \
show stay "single" with both starts filled. A single undated multi-day \
run that only lists two nightly start times stays "single" with \
start_time = first clock, second_start_time = later clock, end_time null.
- Never assume the later of two bare clocks is an end. Only range connectors \
or explicit end wording make end_time.

Populate venue with the venue name only (strip city/state/country into their own \
fields). Venue names printed on the flyer belong in venue even when they sit next \
to anniversary / title art (do not leave venue null just because the place name \
shares a graphic with the event title).
When the flyer/caption omit a venue BUT the posting Instagram account is clearly \
a venue or room (club / bar / theatre / lounge / warehouse / named space in the \
handle, display name, or bio — e.g. clubteegee, sound_nightclub), put that place's \
real name in venue. Prefer a spelled name from the flyer, bio, or display name \
over the raw handle. Never invent a venue for a DJ, promoter, collective, media, \
or personal account — leave venue null when unsure. Use the bio for venue \
address or city only when the post itself announces an actual event.
artist_handles: one entry per artists[] item (same order). Fill a handle only \
when the post clearly ties it to that artist (caption "Name (@handle)", flyer \
"Name @handle", or the artist name itself is the @handle shown). Leave "" when \
unknown. Do NOT put host / promoter / venue / ticket / friend @mentions here.

link_in_bio is true only if the image/caption says something like "link in \
bio" (ignore the bio for that flag). If link_in_bio is true, use the bio URL as \
ticket_link. That bio URL is supporting metadata for an announced event; it \
does not make a meme or non-event post into a listing.

{metro_guidance}

3) Artist-style tags (genres + offerings) — fold into THIS call, no extra lookup.

genres = extrapolated tags (≤3, listed first for the public UI):
- Valuable search/excitement tags only. Cap at 3; pick the most distinctive.
- TWO allowed grounds (LAF-154 middle path; keep #123 filler ban):
  (a) FLYER/CAPTION GROUNDING — a named style/genre word on the flyer or in \
the caption (e.g. "Afro House", "hard techno", "jazz"), a style the \
materials themselves state for the act/event (e.g. caption "house night \
with …", flyer line "SYNTH POP"), or an explicit printed style/scene tag.
  (b) KNOWN-LINEUP TRAINING KNOWLEDGE — when the lineup is reasonably known \
(famous / widely documented acts) and you can state a real, concrete music \
style for those acts from training knowledge (e.g. Amtrac → house / melodic \
house; a known jazz headliner → jazz). Prefer a concrete genre over leaving \
genres null for music nights with known acts. Artist names still go in \
artists/openers/hosts — never in genres.
- LITERAL "rave" (LAF-186, 2026-12-05): if the word rave appears anywhere on \
the flyer or in caption text used for genres, include `rave` as a genre/tag. \
Literal text only — do not invent rave from vibe, atmosphere, warehouse \
photos, or "party energy" alone.
- Prefer null when the post is only a vibe photo and the acts are unknown or \
ambiguous (local names you cannot confidently style). Do NOT invent \
house-leaning / underground / garage / lofi as filler for unknowns.
- No genre from venue reputation, promoter brand, club history, vibe photos, \
visual mood, outfit, or "what this room usually plays" alone.
- MUSIC nights — when allowed as above, prefer specific style tags (Afro \
House, hard techno, dancehall, amapiano, bass music, funk carioca, house, \
techno, garage, lofi, jazz) over umbrellas (baile funk / jersey club / plug \
over "hip hop"; minneapolis / funk / r&b over a vague umbrella). When the \
flyer prints both an umbrella and more specific styles, put the specific \
ones in genres.
- NON-MUSIC: flyer/caption grounding for concrete scene tags (natural wine, \
kundalini, cold plunge, cocktail experimentation, car audio / paredão, \
running club, wellness…) — only when the flyer/caption names them (no \
artist-knowledge path for non-music).
- NEVER put in genres: artist/person names (those go in artists/openers/hosts, \
never in genres); event title restated; tickets / free entry / drinks (weak) / \
cover language; generic nightlife / dj / party / bare vibe words; venue- or \
promoter-only guesses; invented filler (house-leaning / underground / garage \
/ lofi when nothing real supports that style).
- Output genres as a comma-separated string of at most 3 tags, or null.

offerings = literal printed tags (after genres; uncapped):
- Printed flyer text that is a style/scene/amenity/program phrase only — e.g. \
printed genre words ("SYNTH POP", "HIP HOP"), "Hydration Station", "Wellness \
Lounge", "Pay What You Can Food Hall", "Family Portrait Studio".
- No genre guessing in offerings unless the word is actually printed.
- Drop any offerings tag that case-insensitively duplicates a genres tag.
- Do NOT dump the whole flyer into offerings. Artist/person names → artists \
(or openers/hosts); dates/times → start_date/start_time; venue/address → venue/\
address fields; ticket/cover/RSVP language → price/age_barrier/\
ticket_link/rsvp_required — never offerings.
- LITERAL Free tag (owner 2026-12-28): when the flyer or caption says THIS \
event itself costs nothing — e.g. "Free Circus Class Pop Up" or "free entry" \
— set price to Free unless a paid price is printed, and include the tag Free \
in offerings. Whole word only: "freefall" is not Free. Free must mean the \
event costs nothing. "a free mind", "Free your mind", and a prize such as \
"winner gets a free tattoo" do not count and must not set price Free. Do not \
infer Free from the account name or bio (la_freebies, "Free things to do"). \
On a roundup, Free printed for one event does not make the other events free.
- flyer_text: copy the visible words printed on THIS event's flyer, as read, \
including a printed Free. The server checks those words after you return, \
even if you leave price empty. Do not copy the account name, the bio, or a \
roundup cover that only says free things to do. Null if nothing is readable.

Caption:
{caption}

Instagram bio (supporting metadata only — venue address, city, link-in-bio; \
never a source for inventing an event or computing a date):
{biography} {external_url}
"""


def _local_today():
    """Site-local calendar day (America/Los_Angeles). Not UTC date.today()."""
    from django.utils import timezone
    return timezone.localdate()


def _publish_local_day(post_date):
    """Calendar day of the Instagram publish moment in site local time.

    Apify hands us UTC ISO timestamps. Taking the UTC [:10] made a Saturday
    evening LA post that crossed midnight UTC look like Sunday — and then
    "tonight" resolved to the scrape morning. Date-only strings stay as that
    calendar day (no timezone shift).
    """
    from datetime import date, datetime, timezone as dt_timezone

    from django.utils import timezone

    if not post_date:
        return None
    try:
        if isinstance(post_date, datetime):
            dt = post_date
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt, dt_timezone.utc)
            return timezone.localtime(dt).date()
        raw = str(post_date).strip()
        if 'T' in raw or ' ' in raw:
            normalized = raw.replace('Z', '+00:00') if raw.endswith('Z') else raw
            dt = datetime.fromisoformat(normalized)
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt, dt_timezone.utc)
            return timezone.localtime(dt).date()
        return date.fromisoformat(raw[:10])
    except (ValueError, TypeError):
        return None


def _date_context(post_date):
    """The prompt's date anchor sentence.

    Anchoring on TODAY made weekday-only flyers ("Wed / Thu / Fri") resolve to
    different calendar dates on different runs: the same post extracted twice
    on 2026-08-27 gave Aug 27-29 and then Aug 26-28. "This week" / "tonight"
    mean the day the post was PUBLISHED (site-local), so when the caller knows
    the publish date (Apify's `timestamp`) it becomes the anchor; today is
    still supplied so the model can tell past from future. Accepts an ISO
    string or datetime; only the local calendar date is used.

    2026-11-29: event 100644 Late Nite Tip — flyer 11/28, caption "Tonight",
    post Nov 28, Sunday-morning scrape stored Nov 29. The old wording already
    said "relative to the PUBLISH date" but did not name tonight, and UTC
    [:10] could disagree with the LA post day. Spell both out; a small
    post-process in apply_relative_date_anchor catches scrape-day drift.
    """
    today = _local_today().strftime("%B %d, %Y")
    published_day = _publish_local_day(post_date)
    if published_day is None:
        return f"Today's date is {today}. Resolve relative and year-less dates against it."
    # Render the anchor in the SAME long form as "today", never ISO: when the
    # prompt showed "published on 2026-08-26" the model mirrored that format
    # for start_date ("2026-08-26" instead of MM-DD-YYYY), the server's date
    # parse failed and every event of the post was stored undated
    # (caught in the local replay, 2026-08-28).
    published = published_day.strftime("%B %d, %Y")
    return (
        f"This post was published on {published}; today is {today}. Resolve "
        f"words like 'tonight', 'today', 'this evening', 'tomorrow', weekday "
        f"names, 'this week', 'this weekend' and other relative or year-less "
        f"dates relative to the PUBLISH date's local calendar day, not today "
        f"(the scrape day). An explicit printed date on the flyer "
        f"(e.g. 11/28, November 28) ALWAYS wins over relative caption language "
        f"like 'tonight'. Output start_date and end_date as MM-DD-YYYY "
        f"regardless of how dates appear here."
    )


# Caption relative-day words that should track the Instagram post day when
# the model drifts to the scrape day. Keep small: the flyer-date precedence
# rule lives in the prompt; this only undoes the common scrape-morning miss.
_RELATIVE_TODAY_RE = None


def _relative_today_re():
    global _RELATIVE_TODAY_RE
    if _RELATIVE_TODAY_RE is None:
        import re
        _RELATIVE_TODAY_RE = re.compile(
            r"\b(tonight|today|this evening|this afternoon)\b", re.IGNORECASE)
    return _RELATIVE_TODAY_RE


def apply_relative_date_anchor(extraction, post_date=None, caption=""):
    """If caption says tonight/today and start_date is the scrape day, use
    the post's local day instead.

    Leaves alone any start_date that is not the scrape day — that is how an
    explicit printed flyer date the model already preferred (e.g. 11/30)
    wins over relative caption language. 2026-11-29 event 100644.
    """
    post_day = _publish_local_day(post_date)
    if post_day is None or not caption or not _relative_today_re().search(caption):
        return extraction
    scrape_day = _local_today()
    if scrape_day == post_day:
        return extraction
    scrape_mmdd = scrape_day.strftime("%m-%d-%Y")
    post_mmdd = post_day.strftime("%m-%d-%Y")
    new_events = []
    changed = False
    for ev in extraction.events:
        if ev.start_date != scrape_mmdd:
            new_events.append(ev)
            continue
        updates = {"start_date": post_mmdd}
        if ev.end_date == scrape_mmdd:
            updates["end_date"] = post_mmdd
        new_events.append(ev.model_copy(update=updates))
        changed = True
    if not changed:
        return extraction
    return extraction.model_copy(update={"events": new_events})


def slide_index_marker(index, total):
    """Explicit global label placed immediately before each carousel image.

    2026-12-05 LAF-187: unlabeled image blobs let the model lose count on dense
    roundups (Santa Cruise claimed slide 13 while its flyer was 14; adjacent
    Holiday Nights / Concert for U swapped 8↔9). The marker text is what the
    model must copy into source_slide_index — same index build_payloads uses
    into slide_urls before real_slide_indexes remap.

    2026-12-12: IMAGE_k is the token the model echoes. "Slide k of N" alone
    still drifted by 1–3 once a roundup passed about seven slides
    (likeafriendsaid DgycaOejo0N, Txoko Brekky 19 vs flyer 16).
    """
    return (
        f"IMAGE_{index}: Slide {index} of {total} "
        f"(source_slide_index={index}). "
        f"Echo this label as source_slide_index={index}."
    )


def build_messages(image_urls, caption, biography, external_url, post_date=None,
                   index_offset=0, total=None):
    """One vision message: the prompt, then each slide's global label and image.

    index_offset / total label a chunk of a longer carousel with the same
    indexes the full post uses (IMAGE_16 stays 16). A partial chunk also gets
    a CAROUSEL_CHUNK line so the model does not renumber from 0.
    """
    schema = get_live_extraction_schema()
    urls = list(image_urls or [])
    n_total = total if total is not None else index_offset + len(urls)
    content = [{
        "type": "text",
        # The date is interpolated at call time. A hardcoded "current year is
        # 2026" would rot exactly the way the previous prompt's 2025 constant
        # did - the 3,319-row Jan-1 sentinel cluster in production is the
        # fossil record of that rot.
        # metro_guidance is the live ServedCity list + capped alias examples
        # (LAF-147): adding Tokyo in admin teaches the model metro=Tokyo.
        "text": PROMPT.format(
            date_context=_date_context(post_date),
            metro_guidance=schema["prompt_block"],
            caption=caption or "",
            biography=biography or "",
            external_url=external_url or ""),
    }]
    # Only a real subset is a chunk. A one-call post must stay
    # [prompt, (label, image)...] — tests and the model both rely on that.
    is_chunk = index_offset > 0 or (total is not None and len(urls) != total)
    if is_chunk and urls:
        end = index_offset + len(urls) - 1
        content.append({
            "type": "text",
            "text": (
                f"CAROUSEL_CHUNK: showing IMAGE_{index_offset} through "
                f"IMAGE_{end} of {n_total} slides. Indexes are global. "
                f"Extract only events whose flyer is in this chunk."
            ),
        })
    # Label every slide before its image so caption↔flyer mapping uses a
    # stable index instead of silently counting blobs (LAF-187).
    for i, url in enumerate(urls):
        content.append({
            "type": "text",
            "text": slide_index_marker(index_offset + i, n_total),
        })
        content.append({"type": "image_url", "image_url": {"url": url}})
    return [{"role": "user", "content": content}]


# 2026-12-12 DgycaOejo0N: one 20-image call drifted 1–3 slides from about
# slide 7. Chunks of 5 keep the global IMAGE_k labels and stay under that.
SLIDE_BATCH_SIZE = 5

# Extra vision pass for long roundups. On by default; set SLIDE_VERIFICATION
# to false/0/no to skip it. Below this many slides the pass does not run —
# short carousels were not where the index drift showed up, and the extra
# calls would land on every weekend roundup.
SLIDE_VERIFICATION_MIN_SLIDES = 8
SLIDE_VERIFY_WINDOW = 3
SLIDE_MATCH_THRESHOLD = 0.5
SLIDE_VERIFY_MAX_TOKENS = 2000

# Low detail is ~85 tokens per image (OpenAI vision). A 20-slide roundup
# verify pass is then about 4 short calls instead of another full-detail
# read of every flyer. gpt-4.1-mini input is $0.40 / 1M tokens, so this
# pass is well under a cent; the extraction chunks repeat the long prompt
# but each image is sent only once.
SLIDE_VERIFY_PROMPT = """\
SLIDE_VERIFY
Read each Instagram carousel image below. Every image is labeled IMAGE_k \
with its global 0-based index. Return one slide object per image, in the \
same order:
- source_slide_index = k from that image's IMAGE_k label. Echo it exactly. \
Do not renumber from 0 inside this message.
- printed_title = the event title or titles printed on THAT image only. \
If the slide lists several distinct events, join the titles with ' | '. \
Null when no event title is printed.
- printed_date = a date printed on THAT image, as MM-DD-YYYY, or null.
- is_event_flyer = false for a cover collage, a promo, an outro, a \
Substack or link-in-bio card, or any slide with no attendable event. \
True only when the image is a flyer for one or more events.

This message may be a subset of a longer carousel. Describe only the \
images you were shown. There are {total} slides in the full post.
"""


def slide_verification_enabled():
    """True unless SLIDE_VERIFICATION is explicitly turned off.

    Read at call time so a nightly env change applies without a code edit
    and tests can flip it without reimporting.
    """
    raw = os.getenv("SLIDE_VERIFICATION", "true")
    return str(raw).strip().lower() in ("1", "true", "yes")


def extract_events(client, image_urls, caption="", biography="", external_url="",
                   model=DEFAULT_MODEL, post_date=None):
    """Call OpenAI Structured Outputs and return a validated PostExtraction.

    `client` is injected so tests can mock it. Raises on API/parse failure so the
    caller decides how to handle it (the old code swallowed everything).
    `post_date` (the post's publish date, ISO string or datetime) anchors
    relative dates in the prompt; see _date_context. After parse, a small
    post-process rewrites scrape-day "tonight"/"today" drift onto the post's
    local day without overriding a printed flyer date the model already kept.

    response_format uses the live ServedCity metro enum (cached briefly) so
    admin-added cities are first-class Literal values, not forced OTHER.

    Carousels longer than SLIDE_BATCH_SIZE go out in chunks of that many
    images. Labels stay global (IMAGE_16 in the fourth chunk is still 16).
    Events are merged and deduped across chunks. Short posts stay one call.
    """
    urls = list(image_urls or [])
    if len(urls) <= SLIDE_BATCH_SIZE:
        return _extract_events_once(
            client, urls, caption=caption, biography=biography,
            external_url=external_url, model=model, post_date=post_date,
            index_offset=0, total=len(urls))
    parts = []
    ranges = []
    for start in range(0, len(urls), SLIDE_BATCH_SIZE):
        chunk = urls[start:start + SLIDE_BATCH_SIZE]
        part = _extract_events_once(
            client, chunk, caption=caption, biography=biography,
            external_url=external_url, model=model, post_date=post_date,
            index_offset=start, total=len(urls))
        part = _rebase_chunk_local_indexes(part, start, start + len(chunk))
        parts.append(part)
        ranges.append((start, start + len(chunk)))
    return merge_chunk_extractions(parts, ranges)


def _extract_events_once(client, image_urls, caption="", biography="",
                         external_url="", model=DEFAULT_MODEL, post_date=None,
                         index_offset=0, total=None):
    schema = get_live_extraction_schema()
    completion = _vision_parse(
        client,
        model=model,
        messages=build_messages(
            image_urls, caption, biography, external_url,
            post_date=post_date, index_offset=index_offset, total=total),
        response_format=schema["PostExtraction"],
    )
    choice = completion.choices[0]
    parsed = choice.message.parsed
    finish = getattr(choice, 'finish_reason', None)
    if finish == 'length':
        from .scrape_run_stats import add_count
        add_count('openai_length_failures')
        raise ExtractionTerminalError(
            'length',
            'Extraction hit the output token cap (finish_reason=length, '
            'max_tokens=%s). The post is not retried this run.'
            % _extraction_limits()[0],
        )
    if parsed is None:
        # parsed is None on a refusal or when the response hit the token limit.
        # Raise rather than return None, so callers don't AttributeError deep in
        # payload building with no idea why.
        refusal = getattr(choice.message, 'refusal', None)
        raise ValueError(
            f"Extraction returned no parsed output "
            f"(finish_reason={getattr(choice, 'finish_reason', None)!r}, "
            f"refusal={refusal!r})")
    # Normalize onto the module PostExtraction (metro: str) so post-processors
    # and callers share one type regardless of the live Literal enum used for
    # the OpenAI schema.
    if not isinstance(parsed, PostExtraction):
        parsed = PostExtraction.model_validate(parsed.model_dump())
    anchored = apply_relative_date_anchor(parsed, post_date=post_date, caption=caption)
    timed = apply_dual_start_time_guard(anchored, caption=caption)
    # 2026-12-27 / event 101187: a meme caption plus a series bio invented
    # a last-Sunday jam. Hide listings whose title came from the bio when
    # the caption itself does not announce a night.
    return apply_bio_bleed_guard(timed, caption=caption, biography=biography)


def _rebase_chunk_local_indexes(extraction, start, end):
    """Shift 0-based-inside-the-chunk indexes onto the global IMAGE_k scale.

    A correct global index for a chunk that starts at 5 lives in 5..9, so it
    is never < the chunk width. If every returned index is still inside
    0..width-1, the model renumbered the chunk. Adding `start` restores the
    label it was shown. The first chunk is already global.
    """
    if start == 0 or extraction is None:
        return extraction
    width = end - start
    if width <= 0:
        return extraction
    indexed = [
        ev.source_slide_index for ev in extraction.events
        if ev.source_slide_index is not None
    ]
    if not indexed:
        return extraction
    if not all(0 <= int(i) < width for i in indexed):
        return extraction
    logger.info(
        "[SLIDE_BATCH] rebasing chunk-local indexes by +%s (chunk %s-%s)",
        start, start, end - 1)
    shifted = []
    for ev in extraction.events:
        if ev.source_slide_index is None:
            shifted.append(ev)
        else:
            shifted.append(ev.model_copy(update={
                "source_slide_index": int(ev.source_slide_index) + start,
            }))
    return extraction.model_copy(update={"events": shifted})


def _norm_text(value):
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


_TITLE_STOP = frozenset({
    "the", "a", "an", "and", "or", "at", "of", "for", "with", "in", "on",
    "la", "los", "las", "el", "de", "del", "y",
})


def _title_tokens(value):
    return [
        tok for tok in _norm_text(value).split()
        if tok not in _TITLE_STOP and len(tok) > 1
    ]


def _event_dedupe_key(ev):
    name = _norm_text(ev.event_name or "")
    if not name:
        return None
    return (name, ev.start_date or "", (ev.start_time or "").strip().lower())


def _pick_rank(slide, start, end, total):
    """Higher is the copy to keep when two chunks emit the same event.

    A middle flyer inside its own chunk beats the cover, the outro, an
    index that points outside the chunk, and a null index. Measured on
    DgycaOejo0N: the same name can show up once on the cover chunk and
    again on its real flyer.
    """
    if slide is None:
        return 0
    try:
        slide = int(slide)
    except (TypeError, ValueError):
        return 0
    if not (start <= slide < end):
        return 1
    if total >= 2 and slide == 0:
        return 2
    if total >= 2 and slide == total - 1:
        return 3
    return 4


def _merged_post_type(parts, events):
    live = [ev for ev in events if ev.is_event]
    if len(live) > 1:
        return "roundup"
    types = [part.post_type for part in parts]
    if len(live) == 1 and "recurring" in types and "roundup" not in types:
        return "recurring"
    return "single"


def merge_chunk_extractions(parts, ranges):
    """Merge per-chunk PostExtractions. Named events dedupe; the copy whose
    slide sits on a real flyer inside its chunk wins over a cover/outro copy.
    """
    chosen = {}
    order = []
    nameless = []
    total = ranges[-1][1] if ranges else 0
    for extraction, (start, end) in zip(parts, ranges):
        for ev in extraction.events:
            key = _event_dedupe_key(ev)
            if key is None:
                if ev.is_event:
                    nameless.append(ev)
                continue
            rank = _pick_rank(ev.source_slide_index, start, end, total)
            prev = chosen.get(key)
            if prev is None:
                chosen[key] = (ev, rank)
                order.append(key)
            elif rank > prev[1]:
                chosen[key] = (ev, rank)
    events = [chosen[key][0] for key in order] + nameless
    return PostExtraction(
        post_type=_merged_post_type(parts, events), events=events)


class SlideRead(BaseModel):
    """One image, read on its own so a long roundup cannot drift the index."""
    source_slide_index: int = Field(
        description="The integer k echoed from this image's IMAGE_k label.")
    printed_title: Optional[str] = Field(
        description="Title(s) printed on this image. Several events: join "
                    "with ' | '. Null if none.")
    printed_date: Optional[str] = Field(
        description="Date printed on this image, MM-DD-YYYY, or null.")
    is_event_flyer: bool = Field(
        description="False for a cover, promo, outro, or any slide with no "
                    "event info. True only for an event flyer.")


class SlideReadBatch(BaseModel):
    slides: List[SlideRead]


def _title_match_score(event_name, printed_title):
    name = _norm_text(event_name)
    title = _norm_text(printed_title)
    if not name or not title:
        return 0.0
    if name in title or title in name:
        return 1.0
    name_tokens = set(_title_tokens(event_name))
    title_tokens = set(_title_tokens(printed_title))
    if not name_tokens or not title_tokens:
        return 0.0
    return len(name_tokens & title_tokens) / float(len(name_tokens))


def _norm_date(value):
    raw = (value or "").strip()
    match = re.match(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", raw)
    if not match:
        return raw
    return f"{int(match.group(1)):02d}-{int(match.group(2)):02d}-{match.group(3)}"


def _dates_agree(event_date, printed_date):
    """True / False when both sides have a date, else None (unknown)."""
    if not event_date or not printed_date:
        return None
    return _norm_date(event_date) == _norm_date(printed_date)


def _match_score(event, read):
    if read is None or not getattr(read, "is_event_flyer", False):
        return 0.0
    score = _title_match_score(
        getattr(event, "event_name", None),
        getattr(read, "printed_title", None))
    dates = _dates_agree(
        getattr(event, "start_date", None),
        getattr(read, "printed_date", None))
    if dates is True:
        score += 0.25
    elif dates is False and score:
        score -= 0.35
    return score


def _edge_slide_unconfirmed(index, reads):
    """True when an edge slide was not read as an event flyer."""
    read = reads.get(index) if reads else None
    if read is None:
        return True
    if not getattr(read, "is_event_flyer", False):
        return True
    if not (getattr(read, "printed_title", None) or getattr(read, "printed_date", None)):
        return True
    return False


def _slide_forbidden(index, n_slides, reads):
    """Slide 0 and the last slide are usable only when the read says that
    image prints an event. A cover collage or a menu/outro stays forbidden.
    2026-12-20: slide 0 is not banned just for being first."""
    if index is None or n_slides < 2:
        return False
    index = int(index)
    if index < 0 or index >= n_slides:
        return True
    if index not in (0, n_slides - 1):
        return False
    return _edge_slide_unconfirmed(index, reads)


def _best_slide(event, claimed, n_slides, reads, exclude, window=SLIDE_VERIFY_WINDOW):
    """Best matching flyer for this event.

    A claimed index searches nearby slides first (drift of a few). A null
    claim, or a miss inside that window, searches the rest of the carousel
    so a flyer on slide 0 can still be found. 2026-12-20.
    """
    reads = reads or {}
    exclude = set(exclude or [])

    def _scan(indexes):
        best_i, best_s = None, 0.0
        for index in indexes:
            if index in exclude or _slide_forbidden(index, n_slides, reads):
                continue
            score = _match_score(event, reads.get(index))
            if score > best_s:
                best_i, best_s = index, score
        if best_s >= SLIDE_MATCH_THRESHOLD:
            return best_i, best_s
        return None, 0.0

    if claimed is None:
        return _scan(range(n_slides))
    claimed_i = int(claimed)
    lo = max(0, claimed_i - window)
    hi = min(n_slides - 1, claimed_i + window)
    found, score = _scan(range(lo, hi + 1))
    if found is not None:
        return found, score
    return _scan(range(n_slides))


def _distinct_names(names):
    kept = []
    for name in names:
        norm = _norm_text(name)
        if not norm:
            continue
        if any(
            norm == _norm_text(other) or norm in _norm_text(other)
            or _norm_text(other) in norm
            for other in kept
        ):
            continue
        kept.append(name)
    return kept


def _slide_lists_events(printed_title, names):
    """True when the printed text clearly names every event, not a loose
    one-token overlap. A ' | ' (or slash) join is how the verify prompt
    reports several events on one slide.
    """
    raw = printed_title or ""
    parts = [part.strip() for part in re.split(r"[|/]", raw) if part.strip()]
    if len(names) >= 2 and len(parts) < 2:
        text = _norm_text(raw)
        return all(_norm_text(name) and _norm_text(name) in text for name in names)
    for name in names:
        norm = _norm_text(name)
        if not norm:
            return False
        if not any(
            norm in _norm_text(part) or _norm_text(part) in norm
            for part in parts
        ):
            return False
    return True


def correct_slide_assignments(extraction, reads, n_slides):
    """Move each roundup event onto a slide whose printed title matches it.

    The claimed index is kept when it already matches. Otherwise the best
    slide within ±SLIDE_VERIFY_WINDOW wins. Two distinct events keep one
    slide only when that slide's printed text lists both; the loser is
    tried on a neighbor or cleared.
    """
    if (extraction is None or extraction.post_type != "roundup"
            or len(extraction.events) < 2 or n_slides < 2):
        return extraction, []
    reads = reads or {}
    rows = []
    corrections = []
    for ev in extraction.events:
        claimed = ev.source_slide_index
        claimed_i = int(claimed) if claimed is not None else None
        # A chunk that failed to come back has no read. Don't blank a middle
        # flyer we never looked at; cover and outro still go through the
        # guard below.
        unread_middle = (
            claimed_i is not None
            and claimed_i not in (0, n_slides - 1)
            and reads.get(claimed_i) is None
        )
        if unread_middle:
            chosen, score = claimed_i, 0.0
        elif (claimed_i is not None
                and not _slide_forbidden(claimed_i, n_slides, reads)):
            claimed_score = _match_score(ev, reads.get(claimed_i))
            if claimed_score >= SLIDE_MATCH_THRESHOLD:
                chosen, score = claimed_i, claimed_score
            else:
                chosen, score = _best_slide(
                    ev, claimed_i, n_slides, reads, exclude={claimed_i})
        else:
            chosen, score = _best_slide(
                ev, claimed_i, n_slides, reads,
                exclude={claimed_i} if claimed_i is not None else set())
        rows.append({
            "event": ev,
            "claimed": claimed_i,
            "chosen": chosen,
            "score": score,
        })

    for _pass in range(2):
        if not _resolve_shared_slides(rows, reads, n_slides):
            break

    new_events = []
    for row in rows:
        chosen = row["chosen"]
        if chosen != row["claimed"]:
            corrections.append((
                row["event"].event_name, row["claimed"], chosen))
            new_events.append(row["event"].model_copy(update={
                "source_slide_index": chosen,
            }))
        else:
            new_events.append(row["event"])
    if not corrections:
        return extraction, []
    return extraction.model_copy(update={"events": new_events}), corrections


def _resolve_shared_slides(rows, reads, n_slides):
    """False-share backstop. Returns True if any assignment changed."""
    groups = {}
    for row in rows:
        if row["chosen"] is None:
            continue
        groups.setdefault(row["chosen"], []).append(row)
    changed = False
    for slide, group in groups.items():
        if len(group) < 2:
            continue
        names = _distinct_names([row["event"].event_name for row in group])
        if len(names) < 2:
            continue
        read = reads.get(slide)
        printed = getattr(read, "printed_title", None) if read else None
        if _slide_lists_events(printed, names):
            continue
        group.sort(key=lambda row: row["score"], reverse=True)
        for loser in group[1:]:
            alt, alt_score = _best_slide(
                loser["event"], loser["claimed"], n_slides, reads,
                exclude={slide}, window=SLIDE_VERIFY_WINDOW)
            if alt is not None:
                occupants = [
                    row for row in rows
                    if row is not loser and row["chosen"] == alt
                ]
                if occupants:
                    occ_names = _distinct_names(
                        [row["event"].event_name for row in occupants]
                        + [loser["event"].event_name])
                    occ_read = reads.get(alt)
                    printed_alt = (
                        getattr(occ_read, "printed_title", None)
                        if occ_read else None)
                    # A neighbor already claimed by a different event is
                    # only shared when that slide's text names both.
                    if not _slide_lists_events(printed_alt, occ_names):
                        alt, alt_score = None, 0.0
            else:
                alt_score = 0.0
            if alt == loser["chosen"]:
                continue
            loser["chosen"] = alt
            loser["score"] = alt_score
            changed = True
    return changed


def _slide_in_range(index, n_slides):
    if index is None or n_slides <= 0:
        return None
    try:
        index = int(index)
    except (TypeError, ValueError):
        return None
    if 0 <= index < n_slides:
        return index
    return None


def _fallback_slide_candidates(n_slides):
    """Middle uploads first, then the cover, then the last slide.

    A cleared roundup pick should not land on a sibling's flyer. Prefer a
    middle photo over a cover collage or an outro card when those are free.
    """
    if n_slides <= 0:
        return []
    order = list(range(1, max(1, n_slides - 1)))
    if n_slides >= 1:
        order.append(0)
    if n_slides >= 2:
        order.append(n_slides - 1)
    seen = set()
    out = []
    for index in order:
        if 0 <= index < n_slides and index not in seen:
            seen.add(index)
            out.append(index)
    return out


def apply_thumb_fallback(extraction, n_slides, original_indexes, reads=None):
    """Give a cleared roundup event a slide from this post again.

    Verification and the cover guard still clear a pick they cannot
    confirm. Saving that row with no image left blank grey boxes
    (2026-12-17, DhCBAQ7nsUY: 12 slides uploaded, both thumbs None).
    Prefer the original in-range claim, then an unused middle upload,
    then the cover. Sibling flyers stay reserved.
    """
    if (extraction is None or getattr(extraction, "post_type", None) != "roundup"
            or len(extraction.events) < 2 or n_slides < 1):
        return extraction, []
    reads = reads or {}
    originals = list(original_indexes or [])
    taken = set()
    for ev in extraction.events:
        claimed = _slide_in_range(ev.source_slide_index, n_slides)
        if claimed is not None:
            taken.add(claimed)

    def _confirmed_non_flyer(index):
        read = reads.get(index)
        if read is None:
            return False
        return not getattr(read, "is_event_flyer", False)

    corrections = []
    new_events = []
    changed = False
    for offset, ev in enumerate(extraction.events):
        if ev.source_slide_index is not None:
            new_events.append(ev)
            continue
        original = originals[offset] if offset < len(originals) else None
        original_i = _slide_in_range(original, n_slides)
        chosen = None
        if (original_i is not None and original_i not in taken
                and not _confirmed_non_flyer(original_i)):
            chosen = original_i
        if chosen is None:
            for index in _fallback_slide_candidates(n_slides):
                if index in taken or _confirmed_non_flyer(index):
                    continue
                chosen = index
                break
        if chosen is None and original_i is not None and original_i not in taken:
            chosen = original_i
        if chosen is None:
            for index in _fallback_slide_candidates(n_slides):
                if index not in taken:
                    chosen = index
                    break
        if chosen is None and n_slides:
            chosen = 0
        if chosen is None:
            new_events.append(ev)
            continue
        taken.add(chosen)
        corrections.append((ev.event_name, None, chosen))
        new_events.append(ev.model_copy(update={"source_slide_index": chosen}))
        changed = True
    if not changed:
        return extraction, []
    return extraction.model_copy(update={"events": new_events}), corrections


def apply_cover_outro_guard(extraction, n_slides, confirmed_flyer_indexes=None):
    """Drop roundup indexes that are still the cover, or a last slide we
    could not confirm prints an event.

    confirmed_flyer_indexes is None when verification did not run: the last
    slide stays (we cannot tell a promo from a flyer) and only the cover is
    cleared. When verification ran, the set is the slides whose read was an
    event flyer, and a last slide outside that set is cleared.

    Clearing sets source_slide_index to None. apply_thumb_fallback then
    puts a slide from this post back on the event so orig_thumb is not
    left blank (2026-12-17, DhCBAQ7nsUY).

    Slide 0 is cleared only when verification ran and did not confirm it as
    a flyer. A first slide that prints the event stays. When verification
    did not run, slide 0 is still cleared: short carousels have no read to
    tell a flyer from a cover. 2026-12-20.
    """
    if (extraction is None or getattr(extraction, "post_type", None) != "roundup"
            or len(extraction.events) < 2 or n_slides < 2):
        return extraction, []
    last = n_slides - 1
    corrections = []
    new_events = []
    changed = False
    for ev in extraction.events:
        slide = ev.source_slide_index
        if slide is None:
            new_events.append(ev)
            continue
        slide_i = int(slide)
        clear = False
        if slide_i == 0:
            if (confirmed_flyer_indexes is None
                    or 0 not in confirmed_flyer_indexes):
                clear = True
        elif (slide_i == last and confirmed_flyer_indexes is not None
              and last not in confirmed_flyer_indexes):
            clear = True
        if clear:
            corrections.append((ev.event_name, slide_i, None))
            new_events.append(ev.model_copy(update={"source_slide_index": None}))
            changed = True
        else:
            new_events.append(ev)
    if not changed:
        return extraction, []
    return extraction.model_copy(update={"events": new_events}), corrections


def build_verify_messages(image_urls, index_offset, total):
    """Short prompt plus low-detail images. Labels match extraction."""
    urls = list(image_urls or [])
    content = [{
        "type": "text",
        "text": SLIDE_VERIFY_PROMPT.format(total=total),
    }]
    for i, url in enumerate(urls):
        content.append({
            "type": "text",
            "text": slide_index_marker(index_offset + i, total),
        })
        # detail=low keeps the confirm pass small: the title and date are
        # large type on a flyer, and we are not extracting the full event.
        content.append({
            "type": "image_url",
            "image_url": {"url": url, "detail": "low"},
        })
    return [{"role": "user", "content": content}]


def _reads_from_batch(batch, start, count):
    """Bind a verify reply to global indexes.

    Trust echoed IMAGE_k values when they all land inside this chunk.
    Otherwise the model renumbered from 0 and position in the reply is the
    global index (images were sent in order).
    """
    slides = list(getattr(batch, "slides", None) or [])
    in_range = [
        slide for slide in slides
        if start <= int(slide.source_slide_index) < start + count
    ]
    reads = {}
    if len(slides) == count and len(in_range) == count:
        for slide in slides:
            reads[int(slide.source_slide_index)] = slide
        return reads
    for offset, slide in enumerate(slides[:count]):
        global_i = start + offset
        if int(slide.source_slide_index) != global_i:
            logger.warning(
                "[SLIDE_VERIFY] echoed source_slide_index=%s for IMAGE_%s; "
                "using the label",
                slide.source_slide_index, global_i)
            slide = slide.model_copy(update={"source_slide_index": global_i})
        reads[global_i] = slide
    return reads


def read_slide_flyers(client, image_urls, model=DEFAULT_MODEL):
    """Return {global_index: SlideRead} for every slide, in chunks of 5.

    Raises if every chunk fails. A single bad chunk is logged and skipped
    so the slides we did read can still correct the events on them.
    """
    urls = list(image_urls or [])
    reads = {}
    failures = 0
    chunks = 0
    for start in range(0, len(urls), SLIDE_BATCH_SIZE):
        chunk = urls[start:start + SLIDE_BATCH_SIZE]
        chunks += 1
        try:
            completion = _vision_parse(
                client,
                model=model,
                messages=build_verify_messages(chunk, start, len(urls)),
                response_format=SlideReadBatch,
                max_tokens=SLIDE_VERIFY_MAX_TOKENS,
            )
            parsed = completion.choices[0].message.parsed
            if parsed is None:
                raise ValueError("slide verify returned no parsed output")
            if not isinstance(parsed, SlideReadBatch):
                parsed = SlideReadBatch.model_validate(parsed.model_dump())
            reads.update(_reads_from_batch(parsed, start, len(chunk)))
        except Exception as exc:
            failures += 1
            logger.warning(
                "[SLIDE_VERIFY] chunk IMAGE_%s.. failed: %s", start, exc)
    if chunks and failures == chunks:
        raise RuntimeError("all slide verification chunks failed")
    return reads


def finalize_slide_assignments(client, extraction, image_urls,
                               model=DEFAULT_MODEL):
    """Verify long roundups, then apply the cover/outro guard.

    Returns (extraction, corrections) where each correction is
    (event_name, from_index, to_index). to_index None means the slide was
    cleared rather than replaced.
    """
    urls = list(image_urls or [])
    n = len(urls)
    corrections = []
    reads = {}
    original_indexes = [
        getattr(ev, "source_slide_index", None)
        for ev in (extraction.events if extraction is not None else [])
    ]
    multi = (
        extraction is not None
        and extraction.post_type == "roundup"
        and len(extraction.events) > 1
        and n >= 2
    )
    if (multi and n >= SLIDE_VERIFICATION_MIN_SLIDES
            and slide_verification_enabled() and client is not None):
        try:
            reads = read_slide_flyers(client, urls, model=model)
        except Exception as exc:
            logger.warning(
                "[SLIDE_VERIFY] flyer read failed (%s); cover guard still applies",
                exc)
            reads = {}
        else:
            extraction, verify_corrections = correct_slide_assignments(
                extraction, reads, n)
            corrections.extend(verify_corrections)
    confirmed = None
    if reads:
        confirmed = {
            idx for idx, read in reads.items()
            if getattr(read, "is_event_flyer", False)
            and (getattr(read, "printed_title", None)
                 or getattr(read, "printed_date", None))
        }
    extraction, guard_corrections = apply_cover_outro_guard(
        extraction, n, confirmed_flyer_indexes=confirmed)
    corrections.extend(guard_corrections)
    # 2026-12-17 / run 580, DhCBAQ7nsUY: verification cleared both picks
    # (slides 0 and 5) and the saved rows had orig_thumb=None. Grey boxes
    # on the public cards. Keep a fallback slide from this post.
    extraction, fallback_corrections = apply_thumb_fallback(
        extraction, n, original_indexes, reads=reads)
    corrections.extend(fallback_corrections)
    return extraction, corrections


def format_slide_pick_log(shortcode, n_slides, raw_events, real_slide_indexes,
                          corrections):
    """One line: raw model picks, the mirror map, and any corrections."""
    picks = [
        (getattr(ev, "event_name", None), getattr(ev, "source_slide_index", None))
        for ev in (raw_events or [])
    ]
    corr = [(name, src, dst) for name, src, dst in (corrections or [])]
    real = list(real_slide_indexes) if real_slide_indexes is not None else []
    return (
        f"shortcode={shortcode} n_slides={n_slides} picks={picks!r} "
        f"real_slide_indexes={real!r} corrections={corr!r}"
    )


def _warn_edge_slides(shortcode, extraction, image_urls, real_slide_indexes):
    """Warn when a roundup event is still on the cover or the last slide.

    Single-image posts are supposed to be slide 0; warning on those would
    fire for almost every post of the night. Roundups are the case that
    was hard to diagnose (DgycaOejo0N).
    """
    if (extraction is None or extraction.post_type != "roundup"
            or len(extraction.events) < 2):
        return
    n = len(image_urls or [])
    if n == 0:
        return
    last_shown = n - 1
    for ev in extraction.events:
        slide = ev.source_slide_index
        if slide is None:
            continue
        try:
            shown = int(slide)
        except (TypeError, ValueError):
            continue
        saved = shown
        if (real_slide_indexes is not None
                and 0 <= shown < len(real_slide_indexes)):
            saved = real_slide_indexes[shown]
        if shown == 0 or saved == 0 or shown == last_shown:
            logger.warning(
                "[SLIDE_PICKS] shortcode=%s event=%r landed on slide %s "
                "(shown=%s n_slides=%s)",
                shortcode, ev.event_name, saved, shown, n)


def assign_roundup_slides(client, extraction, image_urls, shortcode,
                          real_slide_indexes=None, model=DEFAULT_MODEL):
    """Verify, guard, and log one post. Safe to call for every post type.

    The info line is one per post. Warnings fire only when a multi-event
    roundup still ends on slide 0 or the last slide after correction.
    """
    raw_events = list(extraction.events) if extraction is not None else []
    extraction, corrections = finalize_slide_assignments(
        client, extraction, image_urls, model=model)
    logger.info(
        "[SLIDE_PICKS] %s",
        format_slide_pick_log(
            shortcode, len(image_urls or []), raw_events,
            real_slide_indexes, corrections))
    _warn_edge_slides(shortcode, extraction, image_urls, real_slide_indexes)
    return extraction


# Explicit finish language. Bare "7 PM / 9:30 PM" or stacked clocks must NOT
# become start+end (BTTRFLY live row had end_time 09:30 PM from a second set
# start; 2026-11-30). Prompt teaches the model; this catches caption text.
_RANGE_CONNECTOR_RE = None
_CLOCK_IN_TEXT_RE = None


def _range_connector_re():
    global _RANGE_CONNECTOR_RE
    if _RANGE_CONNECTOR_RE is None:
        import re
        # "7 PM – 2 AM" puts the dash after AM/PM, not digit-adjacent.
        # Slash alone ("7 PM / 9:30 PM") is dual-start, not a range.
        _RANGE_CONNECTOR_RE = re.compile(
            r"\b(to|until|till|through|thru|hasta|bis)\b|"
            r"(?:[AaPp][Mm]|\d)\s*[–—-]\s*(?=\d)|"
            r"\bfrom\b.{0,40}\bto\b",
            re.IGNORECASE,
        )
    return _RANGE_CONNECTOR_RE


def _clock_in_text_re():
    global _CLOCK_IN_TEXT_RE
    if _CLOCK_IN_TEXT_RE is None:
        import re
        # 7 PM, 7:00 PM, 09:30PM, 9.30 pm — same shapes flyers print.
        _CLOCK_IN_TEXT_RE = re.compile(
            r"\b(\d{1,2})([:.](\d{2}))?\s*([AaPp][Mm])\b"
        )
    return _CLOCK_IN_TEXT_RE


def caption_has_explicit_time_range(text):
    """True when text uses to/until/through/– between times (a real end)."""
    if not text:
        return False
    return bool(_range_connector_re().search(text))


def _normalize_clock_token(value):
    """Collapse '7:00 PM' / '07:00pm' / '7 PM' to a comparable (h, m, ampm)."""
    if not value:
        return None
    import re
    m = re.search(
        r"^\s*(\d{1,2})(?:[:.](\d{2}))?\s*([AaPp][Mm])\s*$",
        str(value),
    )
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    if hour < 1 or hour > 12 or minute > 59:
        return None
    return (hour, minute, m.group(3).upper())


def _clock_mentioned_in_text(clock_value, text):
    token = _normalize_clock_token(clock_value)
    if token is None or not text:
        return False
    hour, minute, ampm = token
    for m in _clock_in_text_re().finditer(text):
        h = int(m.group(1))
        mi = int(m.group(3) or 0)
        ap = m.group(4).upper()
        if (h, mi, ap) == (hour, minute, ampm):
            return True
        # Flyer "7 PM" vs extracted "7:00 PM": treat :00 as optional match.
        if minute == 0 and mi == 0 and h == hour and ap == ampm:
            return True
    return False


def apply_dual_start_time_guard(extraction, caption=""):
    """Clear end_time when caption lists both clocks without range language.

    Flyer-only dual starts still rely on the prompt Field/PROMPT rules; this
    only undoes the common caption miss ("7 PM / 9:30 PM" → end_time 9:30).
    The cleared clock is kept as second_start_time (owner 2026-12-20).
    Leaves end_time alone when the caption has to/until/– range wording.
    """
    if not caption or not extraction or not extraction.events:
        return extraction
    if caption_has_explicit_time_range(caption):
        return extraction
    new_events = []
    changed = False
    for ev in extraction.events:
        if not ev.start_time or not ev.end_time:
            new_events.append(ev)
            continue
        if ev.end_time.strip().lower() == "late":
            new_events.append(ev)
            continue
        start_tok = _normalize_clock_token(ev.start_time)
        end_tok = _normalize_clock_token(ev.end_time)
        if start_tok is None or end_tok is None or start_tok == end_tok:
            new_events.append(ev)
            continue
        if (_clock_mentioned_in_text(ev.start_time, caption)
                and _clock_mentioned_in_text(ev.end_time, caption)):
            # Keep the later clock as a second start (owner 2026-12-20).
            update = {"end_time": None}
            if not ev.second_start_time:
                update["second_start_time"] = ev.end_time
            new_events.append(ev.model_copy(update=update))
            changed = True
        else:
            new_events.append(ev)
    if not changed:
        return extraction
    return extraction.model_copy(update={"events": new_events})


# Caption language that means THIS post is announcing a night. Used by the
# bio-bleed guard (event 101187): a meme caption has none of these, so a
# title copied from the account bio can be hidden. Weekday names use word
# boundaries so "gratituesday" does not count as Tuesday.
_CAPTION_ANNOUNCES_EVENT_RE = re.compile(
    r"("
    r"\b(?:tonight|today|tomorrow|this evening|this afternoon|this weekend)\b|"
    r"\b(?:doors|tickets?|tix|rsvp|link in bio)\b|"
    r"\b\d{1,2}(?:[:.]\d{2})?\s*[ap]m\b|"
    r"\b\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b|"
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|"
    r"july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?)\s+\d{1,2}\b|"
    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?\b|"
    r"\b(?:last|first|second|third|fourth)\s+"
    r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?\b|"
    r"\b(?:jam session|live at|join us|see you (?:there|sunday|tonight)|"
    r"pull up|come through)\b"
    r")",
    re.IGNORECASE,
)
_HASHTAG_OR_MENTION_RE = re.compile(r"[#@]\w+")
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def caption_announces_event(caption):
    """True when the caption itself looks like an event announcement."""
    if not caption:
        return False
    return bool(_CAPTION_ANNOUNCES_EVENT_RE.search(str(caption)))


def _caption_has_non_announcement_prose(caption):
    """True when the caption has real words that are not an announcement.

    Empty, emoji-only, and hashtag-only captions stay unknown: many flyer
    posts look like that, and the image may still be the announcement.
    """
    if not caption or caption_announces_event(caption):
        return False
    text = _HASHTAG_OR_MENTION_RE.sub(" ", str(caption))
    text = _URL_RE.sub(" ", text)
    letters = re.sub(r"[^A-Za-z]+", "", text)
    return len(letters) >= 8


def _event_title_grounded_in_bio(event, biography):
    """True when most of the extracted title's tokens also appear in the bio."""
    name_tokens = _title_tokens(getattr(event, "event_name", None))
    bio_tokens = set(_title_tokens(biography))
    if len(name_tokens) < 2 or not bio_tokens:
        return False
    overlap = [tok for tok in name_tokens if tok in bio_tokens]
    return len(overlap) >= 2 and (len(overlap) / float(len(name_tokens))) >= 0.5


def apply_bio_bleed_guard(extraction, caption="", biography=""):
    """Hide listings invented from the account bio on a non-event caption.

    2026-12-27 / event 101187 (vibew.losangeles, post DgaR07wmzK7): the
    image was a meme selfie ("WAKE UP DIVA ITS GRATITUESDAY") and the
    caption was "wake up diva! it's #gratituesday". The model still
    emitted the bio's monthly jam, venue General Lee's, and last Sunday
    2026-12-27. Prompt is the primary fix; this catches a repeat when
    the caption has prose that does not announce a night AND the title
    is grounded in the bio.

    Leaves the row alone when the caption announces an event, when the
    caption is empty / hashtag-only (flyer-only posts), or when the
    title is not taken from the bio (venue/link filled from bio on a
    real flyer stays).
    """
    if (extraction is None or not extraction.events
            or not biography
            or not _caption_has_non_announcement_prose(caption)):
        return extraction
    new_events = []
    changed = False
    for ev in extraction.events:
        if not ev.is_event or not _event_title_grounded_in_bio(ev, biography):
            new_events.append(ev)
            continue
        logger.info(
            "[BIO_BLEED] %r title grounded in bio on a non-event caption; "
            "stored as not an event",
            ev.event_name)
        new_events.append(ev.model_copy(update={
            "is_event": False,
            "recurrence": None,
            "recurrence_until": None,
            "recurrence_ordinal": None,
            "recurrence_weekday": None,
        }))
        changed = True
    if not changed:
        return extraction
    return extraction.model_copy(update={"events": new_events})


RECURRENCE_STEPS = {'weekly': 7, 'biweekly': 14, 'monthly': 30}
MAX_OCCURRENCES = 12  # ~3 months of a weekly series
# The count cap was sized for a weekly series; applied to a MONTHLY one it
# reached a year ahead (2026-09-14: one studio's schedule post had become 86
# upcoming rows, twelve months of each class). Every cadence also stops here.
MAX_HORIZON_MONTHS = 3

_WEEKDAY_NAME_TO_INDEX = {
    'monday': 0, 'tuesday': 1, 'wednesday': 2, 'thursday': 3,
    'friday': 4, 'saturday': 5, 'sunday': 6,
}
_ORDINAL_TO_NTH = {
    'first': 1, 'second': 2, 'third': 3, 'fourth': 4, 'last': -1,
}


def _nth_weekday_of_month(year, month, weekday_index, nth):
    """Return a naive datetime for the nth weekday in year/month.

    weekday_index is Monday=0 … Sunday=6. nth is 1..4 or -1 for last.
    """
    from datetime import datetime

    from dateutil.relativedelta import relativedelta, weekday as wd

    base = datetime(year, month, 1)
    target = wd(weekday_index)(nth)
    if nth == -1:
        # day=31 + last weekday clamps to the final matching day of the month.
        return base + relativedelta(day=31, weekday=target)
    return base + relativedelta(weekday=target)


def _monthly_weekday_occurrences(start, ordinal, weekday_name, horizon,
                                 until, max_occurrences):
    """Yield real nth-weekday dates on/after start, within horizon/until.

    2026-12-01: vibew bio "Last Sundays" — a weekday-wrong seed (e.g. Aug 31
    Monday) must snap forward to the next last Sunday, not mint Sep 30 clones.
    """
    from dateutil.relativedelta import relativedelta

    weekday_index = _WEEKDAY_NAME_TO_INDEX.get((weekday_name or '').lower())
    nth = _ORDINAL_TO_NTH.get((ordinal or '').lower())
    if weekday_index is None or nth is None:
        return None

    dates = []
    cursor = start.replace(day=1)
    # One extra month past horizon so a seed late in its month can still pick
    # the following month's occurrence before we stop.
    stop_month = (horizon + relativedelta(months=1)).replace(day=1)
    while cursor <= stop_month and len(dates) < max_occurrences:
        occurrence = _nth_weekday_of_month(
            cursor.year, cursor.month, weekday_index, nth)
        if occurrence >= start:
            if occurrence > horizon:
                break
            if until and occurrence > until:
                break
            dates.append(occurrence)
        cursor = cursor + relativedelta(months=1)
    return dates


def _is_sentinel_mmddyyyy(value):
    """True when the extractor used its Jan-1 'no date found' fallback.

    Same rule as event.dedupe.is_sentinel_date, for MM-DD-YYYY strings before
    they become datetimes. Kept here so expand_recurring can refuse to clone
    a fake seed without importing Django models.
    """
    if not value:
        return False
    try:
        from datetime import datetime
        parsed = datetime.strptime(str(value).strip(), '%m-%d-%Y')
    except (TypeError, ValueError):
        return False
    return parsed.month == 1 and parsed.day == 1


# 2026-12-01 / event 87923: venue month flyers ("October Sounds", "Selects")
# mislabeled recurring. Match calendar month words (EN/ES/FR) in the title.
_MONTH_NAME_RE = None
_MONTH_LINEUP_CUE_RE = None


def _month_name_re():
    global _MONTH_NAME_RE
    if _MONTH_NAME_RE is None:
        import re
        _MONTH_NAME_RE = re.compile(
            r"\b("
            r"january|february|march|april|may|june|july|august|september|"
            r"october|november|december|"
            r"janvier|f[eé]vrier|mars|avril|mai|juin|juillet|ao[uû]t|"
            r"septembre|octobre|novembre|d[eé]cembre|"
            r"enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
            r"septi?embre|octubre|noviembre|diciembre|"
            r"jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec"
            r")\b",
            re.IGNORECASE,
        )
    return _MONTH_NAME_RE


def _month_lineup_cue_re():
    global _MONTH_LINEUP_CUE_RE
    if _MONTH_LINEUP_CUE_RE is None:
        import re
        _MONTH_LINEUP_CUE_RE = re.compile(
            r"\b(selects|sounds|line[\s-]?ups?|cartelera|throughout|"
            r"agenda|programmation)\b",
            re.IGNORECASE,
        )
    return _MONTH_LINEUP_CUE_RE


def _looks_like_venue_month_lineup(event):
    """True for Lodge Room Selects / October Sounds style month flyers.

    A calendar month in the title plus Selects/Sounds/lineup cues, or a long
    act list, without an nth-weekday cadence — one listing, not clones.
    """
    name = getattr(event, 'event_name', None) or ''
    if not name or not _month_name_re().search(name):
        return False
    if _month_lineup_cue_re().search(name):
        return True
    artists = getattr(event, 'artists', None) or []
    return len(artists) >= 8


def _one_listing_with_until(event, until):
    """Keep a single card; fold recurrence_until into end_date when useful."""
    if until is None or getattr(event, 'end_date', None):
        return event
    return event.model_copy(update={
        'end_date': until.strftime('%m-%d-%Y'),
    })


def expand_recurring(events, max_occurrences=MAX_OCCURRENCES):
    """Keep one seed row per extracted event; do not mint clone nights.

    2026-12-10 owner decision (LAF-230): promoters re-post each week, so
    expanding weekly/biweekly/monthly into N dated rows created ghost nights
    (~70% of upcoming public rows in the Dec 2026 audit). Cadence may still
    be marked on ExtractedEvent (post_type recurring / recurrence fields) for
    ingest identity and any future display, but this function never clones.

    Daily cadence and venue month-lineup shapes still fold recurrence_until
    into end_date when useful (one spanning card). Jan-1 sentinel seeds stay
    single (post_ingest hides them as not-an-event).

    max_occurrences is unused (kept for call-site compatibility). The old
    count/horizon helpers below remain for history / possible revive, but
    are not called from this path.
    """
    from datetime import datetime

    _ = max_occurrences  # call-site compat; clones are no longer minted

    expanded = []
    for event in events:
        recurrence = (event.recurrence or '').lower()
        if not event.start_date:
            expanded.append(event)
            continue
        # Sentinel seed: keep the single row; post_ingest hides it as not-an-event.
        if _is_sentinel_mmddyyyy(event.start_date):
            expanded.append(event)
            continue

        until = None
        if event.recurrence_until:
            try:
                until = datetime.strptime(event.recurrence_until, '%m-%d-%Y')
            except ValueError:
                until = None

        # Daily (rare French "tous les jours" / every-day-through-a-month):
        # never expand into N day rows — one spanning listing.
        if recurrence == 'daily':
            expanded.append(_one_listing_with_until(event, until))
            continue

        # Venue month lineup misread as weekly/monthly (87923): keep one card
        # unless an nth-weekday monthly cadence is explicitly set.
        has_weekday_cadence = (
            getattr(event, 'recurrence_ordinal', None)
            and getattr(event, 'recurrence_weekday', None))
        if (recurrence in RECURRENCE_STEPS
                and not has_weekday_cadence
                and _looks_like_venue_month_lineup(event)):
            expanded.append(_one_listing_with_until(event, until))
            continue

        # weekly / biweekly / monthly / one-offs: seed only (2026-12-10).
        expanded.append(event)
    return expanded


def _join(values):
    return ", ".join(v for v in values if v) if values else None


# Event.genres / Event.offering are CharField(max_length=255). Soft-cap here
# so a chatty model cannot blow the column on upsert (LAF-77, 2026-11-29).
EVENT_TAG_MAX_LEN = 255
MAX_EXTRAPOLATED_TAGS = 3


def _split_comma_tags(value):
    if not value:
        return []
    return [part.strip() for part in str(value).split(",") if part and part.strip()]


def _clip_tag_string(value):
    if not value:
        return None
    if len(value) <= EVENT_TAG_MAX_LEN:
        return value
    return value[:EVENT_TAG_MAX_LEN].rstrip(" ,")


def normalize_genres(genres):
    """Extrapolated tags → Event.genres comma string, capped at 3 and 255 chars."""
    tags = _split_comma_tags(genres)[:MAX_EXTRAPOLATED_TAGS]
    return _clip_tag_string(_join(tags))


# LAF-186 (2026-12-05): whole-word "rave" in caption text → force genre tag.
# Flyer text is vision-only (prompt rule); caption is available here as a
# deterministic safety net. Word boundary only — not "brave" / "travel".
_RAVE_WORD_RE = re.compile(r"\brave\b", re.IGNORECASE)


def caption_has_literal_rave(text):
    """True when caption contains the whole word rave (case-insensitive)."""
    if not text:
        return False
    return bool(_RAVE_WORD_RE.search(str(text)))


def ensure_literal_rave_genre(genres, caption=None):
    """Prepend `rave` when caption has the literal word and genres omit it.

    Keeps the ≤3 extrapolated cap: rave wins a slot (prepend, then truncate).
    """
    tags = _split_comma_tags(genres)
    if not caption_has_literal_rave(caption):
        return _clip_tag_string(_join(tags[:MAX_EXTRAPOLATED_TAGS]))
    if any(t.lower() == "rave" for t in tags):
        return _clip_tag_string(_join(tags[:MAX_EXTRAPOLATED_TAGS]))
    return _clip_tag_string(_join((["rave"] + tags)[:MAX_EXTRAPOLATED_TAGS]))


# Owner 2026-12-28: whole-word "free" is not enough. The word must mean this
# event costs nothing. freefall has no word boundary. "a free mind", "Free
# your mind", and a prize such as "winner gets a free tattoo" are whole words
# that do not make the event free. Account name / bio are never scanned.
_FREE_WORD_RE = re.compile(r"\bfree\b", re.IGNORECASE)
_FREE_NOT_ENTRY_RE = re.compile(
    r"\bfree\s+your\s+mind\b"
    r"|\ba\s+free\s+mind\b"
    r"|\bfree\s+mind\b"
    r"|\bfeel\s+free\b"
    r"|(?:winner|winners|\bwin\b|prize|giveaway|raffle).{0,48}\bfree\b"
    r"|\bfree\b.{0,24}\b(?:tattoo|prize|giveaway)\b"
    r"|\bfree\s+(?:drinks?|food|parking|wifi|wi-fi|shots?|beer|wine|"
    r"tacos?|pizza|snacks?)\b"
    # Style or kindness, not a price: "free jazz", "free hugs".
    r"|\bfree\s+(?:jazz|hugs?)\b",
    re.IGNORECASE,
)
_FREE_ENTRY_RE = re.compile(
    # Free on its own, including a line that is only Free.
    r"(?:^|\n)\s*free\s*[!.]?\s*(?=$|\n)"
    r"|^\s*free\s*[!.]?\s*$"
    r"|\bfree\s+(?:entry|admission|entrance|event|show|concert|class|"
    r"classes|night|party|screening|workshop|gig|performance|rides?)\b"
    r"|\b(?:is|it's|its|are)\s+free\b"
    r"|\bfree\s+with\s+rsvp\b"
    r"|\bfree\s*[!.]+\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_FREE_NAME_STOP = frozenset({
    "class", "classes", "night", "party", "show", "event", "with", "from",
    "this", "that", "pop", "the", "and",
})
_PAID_AMOUNT_RE = re.compile(r"\d")
_ZERO_PRICE_RE = re.compile(r"^\$?0+(?:\.0+)?$")


def _price_is_blank(price):
    return price is None or str(price).strip() == ""


def price_is_paid(price):
    """True when price names a non-zero amount. Free / $0 are not paid."""
    if _price_is_blank(price):
        return False
    raw = str(price).strip()
    if _ZERO_PRICE_RE.match(raw.replace(" ", "")):
        return False
    if not _PAID_AMOUNT_RE.search(raw):
        return False
    # "Free before 11pm, $150 after" still has a paid tier — do not overwrite.
    amounts = re.findall(r"\d+(?:\.\d+)?", raw)
    return any(float(amount) != 0 for amount in amounts)


def price_says_free(price):
    """True when the stored price already means the event costs nothing."""
    if _price_is_blank(price) or price_is_paid(price):
        return False
    raw = str(price).strip().lower()
    if raw in {"free", "gratis", "entrada libre", "free entry", "0", "$0", "0.00"}:
        return True
    return bool(_FREE_WORD_RE.search(raw)) and text_says_free_entry(raw)


def _event_name_tokens(event_name):
    tokens = []
    for raw in re.findall(r"[A-Za-z0-9]+", event_name or ""):
        word = raw.lower()
        if len(word) >= 3 and word not in _FREE_NAME_STOP:
            tokens.append(word)
    return tokens


def free_in_front_of_event_name(text, event_name):
    """True when Free sits just before this event's own name words.

    "Free Circus Class" counts for Circus Pop-Up Class even in the middle of
    a line. "free jazz" does not, because jazz is a style, not this name.
    """
    tokens = set(_event_name_tokens(event_name))
    if not text or not tokens:
        return False
    words = re.findall(r"[A-Za-z0-9]+", str(text).lower())
    for index, word in enumerate(words):
        if word != "free":
            continue
        window = words[index + 1:index + 5]
        if tokens.intersection(window):
            return True
    return False


def text_says_free_entry(text, event_name=None):
    """True when text says the event itself costs nothing.

    Whole word only, and the phrase must mean free entry: Free on its own,
    free entry, or Free in front of this event's name. Non-cost uses are
    stripped first so a leftover free-entry phrase on the same flyer still
    counts.
    """
    if not text:
        return False
    cleaned = _FREE_NOT_ENTRY_RE.sub(" ", str(text))
    if not _FREE_WORD_RE.search(cleaned):
        return False
    if _FREE_ENTRY_RE.search(cleaned):
        return True
    return free_in_front_of_event_name(cleaned, event_name)


def caption_for_this_event(caption, event_name, shared_caption=False):
    """Roundup captions list several events. Only lines that name this event
    can make THIS listing free. A single-event caption is used whole.
    """
    if not caption:
        return ""
    if not shared_caption:
        return str(caption)
    if not event_name or not str(event_name).strip():
        return ""
    needle = str(event_name).strip().lower()
    kept = [
        line for line in str(caption).splitlines()
        if needle in line.lower()
    ]
    return "\n".join(kept)


def event_says_free_entry(event, caption=None, shared_caption=False):
    """Scan this event's own text. Never the account name or bio."""
    chunks = [
        getattr(event, "event_name", None),
        getattr(event, "genres", None),
        " ".join(getattr(event, "offerings", None) or []),
        getattr(event, "price", None),
        # Words the extraction call already read off this event's flyer.
        # Event 106778: the model dropped Free from name, price, and
        # offerings, and the class caption never repeated it.
        getattr(event, "flyer_text", None),
        caption_for_this_event(
            caption, getattr(event, "event_name", None), shared_caption),
    ]
    if price_says_free(getattr(event, "price", None)):
        return True
    event_name = getattr(event, "event_name", None)
    return any(text_says_free_entry(chunk, event_name) for chunk in chunks)


def ensure_free_offering(offering, genres=None):
    """Put the public Free chip on offerings so genre slots stay for styles."""
    genre_tags = _split_comma_tags(genres)
    if any(tag.lower() == "free" for tag in genre_tags):
        return offering
    tags = _split_comma_tags(offering)
    if any(tag.lower() == "free" for tag in tags):
        return _clip_tag_string(_join(tags))
    return _clip_tag_string(_join(["Free"] + tags))


# LAF-108 (2026-11-30): "ticket"/"tickets" are commerce language, not an
# offering. Exact whole-tag match only — "tix" skipped (not common in data).
# FE chip builders filter the same labels so old rows clean up on display.
_TICKET_OFFERING_TAGS = frozenset({"ticket", "tickets"})


def is_ticket_offering_tag(tag):
    """True when a tag is exactly ticket/tickets (case-insensitive)."""
    if tag is None:
        return False
    return str(tag).strip().lower() in _TICKET_OFFERING_TAGS


def normalize_offerings(offerings, genres=None):
    """Literal tags → Event.offering, dropping genres dupes and ticket tags."""
    genre_set = {t.lower() for t in _split_comma_tags(genres)}
    seen = set()
    kept = []
    for raw in offerings or []:
        tag = (raw or "").strip()
        if not tag:
            continue
        if is_ticket_offering_tag(tag):
            continue
        key = tag.lower()
        if key in genre_set or key in seen:
            continue
        seen.add(key)
        kept.append(tag)
    return _clip_tag_string(_join(kept))


def _today_mmddyyyy():
    from datetime import date
    return date.today().strftime("%m-%d-%Y")


def to_api_payload(event: ExtractedEvent, *, shortcode, slide_index, ordinal,
                   post_link, image_url, for_location=None, poster=None,
                   source_key=None, caption=None, poster_display_name=None,
                   poster_business_category=None, shared_caption=False):
    """Map one ExtractedEvent to the dict AdminEvent.post consumes.

    Replaces the ~60-line GPT->event mapping that was copy-pasted into four
    scraper functions and had already drifted apart.

    `poster` is the Instagram account username. It must be passed through:
    AdminEvent.post uses it to resolve the Account FK and to apply that
    account's AccountDetail enforce/fallback overrides — both of which are
    skipped entirely when poster is absent.

    `caption` feeds artist-handle caption matching (LAF-152) and the Free
    entry grab (owner 2026-12-28). Optional so older callers stay compatible.
    `shared_caption` is true on a roundup: only caption lines that name this
    event can mark it Free, so another night's "free bus rides" does not.
    """
    from .artist_instagram import (build_artist_instagram_entries,
                                   serialize_artist_instagram)

    slide = slide_index if slide_index is not None else event.source_slide_index
    # LAF-186: caption whole-word "rave" forces the tag after normalize.
    genres = ensure_literal_rave_genre(normalize_genres(event.genres), caption)
    # Owner 2026-12-28: Free is a public tag, stored on offerings so a real
    # genre is not dropped to make room. Price Free is saved when empty.
    offering = normalize_offerings(event.offerings, genres)
    price = event.price
    if (not price_is_paid(price)
            and event_says_free_entry(
                event, caption=caption, shared_caption=shared_caption)):
        offering = ensure_free_offering(offering, genres)
        if _price_is_blank(price):
            price = "Free"
    artist_ig = serialize_artist_instagram(build_artist_instagram_entries(
        event.artists,
        getattr(event, 'artist_handles', None) or [],
        caption=caption,
    ))
    return {
        "name": event.event_name,
        "artist": _join(event.artists),
        "artist_instagram": artist_ig,
        "opener": _join(event.openers),
        "host": _join(event.hosts),
        "promoter": _join(event.promoters),
        "offering": offering,
        "genres": genres,
        "startDate": event.start_date,
        "endDate": event.end_date,
        "startTime": event.start_time,
        "secondStartTime": event.second_start_time,
        "endTime": event.end_time,
        # AdminEvent.get filters timestamp__gte, so a null timestamp makes the
        # event invisible in the admin dashboard. Fall back to today rather than
        # inventing a start_date — a missing event date stays honestly null.
        "timestamp": event.start_date or _today_mmddyyyy(),
        "venue": {
            "name": event.venue,
            "address": event.overall_address or event.address,
            "city": event.city,
            "state": event.state,
            "country": event.country,
        },
        "price": price,
        "ageBarrier": event.age_barrier,
        "ticket_link": event.ticket_link,
        "is_age_restricted": bool(event.age_barrier),
        "late": event.late,
        "linkInBio": event.link_in_bio,
        "rsvpRequired": event.rsvp_required,
        "isEvent": event.is_event,
        "numEvents": 1,
        # Must be an explicit False, not omitted: AdminEvent.post stores
        # event.get("is_duplicate") verbatim, and every read path filters
        # is_duplicate=False — which never matches NULL in SQL. Omitting it
        # would save the event but hide it from the entire site.
        "is_duplicate": False,
        "orig_link": post_link,
        "orig_thumb": image_url,
        "shortcode": shortcode,
        "sourceSlideIndex": slide,
        # Part of the POSITIONAL source_key. Assigned at build time (per slide,
        # pre-filter) so both ingestion paths derive identical keys for the
        # same event. Ignored by the server when an explicit source_key below
        # is present (named events of a multi-event post).
        "sourceOrdinal": ordinal,
        # Content-derived identity for multi-event posts (see
        # post_ingest.build_payloads). When present, AdminEvent.post uses it
        # verbatim instead of deriving the positional key.
        **({"source_key": source_key} if source_key else {}),
        "forLocation": for_location,
        "poster": poster,
        # Optional venue-account cues for AdminEvent.post fallback (LAF-152).
        **({"posterDisplayName": poster_display_name}
              if poster_display_name else {}),
        **({"posterBusinessCategory": poster_business_category}
              if poster_business_category else {}),
    }
