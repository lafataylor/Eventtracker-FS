"""Offline regression tests for Ticket 2 carousel extraction.

Proves the H1/H2 fixes WITHOUT any OpenAI spend, by mocking the client and
running the real parse -> to_api_payload -> source_key upsert flow:

  * a single event across many slides -> ONE event   (no more over-splitting)
  * a roundup post                    -> N events     (no more collapse)
  * re-scraping the same post         -> zero new rows (upsert dedupe)
  * two null-name events on one slide -> two rows      (positional-key collision fix)

Run: python manage.py test c_admin.test_extraction
"""

import re
from datetime import datetime, timezone as dt_timezone
from unittest import mock
from unittest.mock import MagicMock

from django.test import TestCase
from django.utils import timezone

from c_admin.extraction import (ExtractedEvent, PostExtraction, extract_events,
                                to_api_payload)
from event.ingest import (build_source_key, coerce_int, content_source_key,
                          upsert_event)
from event.models import Event


def _freeze_la(year, month, day, hour=8, minute=45):
    """Return a UTC-aware instant that is this local LA wall clock."""
    import zoneinfo
    la = zoneinfo.ZoneInfo('America/Los_Angeles')
    return datetime(year, month, day, hour, minute, tzinfo=la).astimezone(
        dt_timezone.utc)


class ContentSourceKeyTests(TestCase):
    def test_normalises_case_and_accents(self):
        self.assertEqual(content_source_key("abc", "Café Klubnacht", "08-27-2026"),
                         content_source_key("abc", "cafe KLUBNACHT", "08-27-2026"))

    def test_date_is_part_of_identity(self):
        self.assertNotEqual(content_source_key("abc", "Klubnacht", "08-27-2026"),
                            content_source_key("abc", "Klubnacht", "08-28-2026"))

    def test_none_without_title_or_shortcode(self):
        self.assertIsNone(content_source_key("abc", None, "08-27-2026"))
        self.assertIsNone(content_source_key("abc", "  ", "08-27-2026"))
        self.assertIsNone(content_source_key(None, "Klubnacht", "08-27-2026"))

    def test_same_name_no_date_no_time_uses_ordinal_so_no_collision(self):
        # Two "TBA" slots with the same title in one roundup must not share a
        # key (a shared key would let one overwrite the other on refresh).
        a = content_source_key("abc", "Secret Set", None, None, ordinal=0)
        b = content_source_key("abc", "Secret Set", None, None, ordinal=1)
        self.assertNotEqual(a, b)
        # ...but the same undated event re-extracted at the same slot matches.
        self.assertEqual(a, content_source_key("abc", "secret set", "", "", ordinal=0))

    def test_ordinal_ignored_when_a_date_or_time_exists(self):
        self.assertEqual(content_source_key("abc", "X", "08-27-2026", None, ordinal=0),
                         content_source_key("abc", "X", "08-27-2026", None, ordinal=5))

    def test_cannot_collide_with_positional_keys(self):
        # positional keys are {shortcode}__{int}__{int}; content keys carry a
        # non-numeric marker so the two namespaces can never overlap.
        self.assertTrue(content_source_key("abc", "X", None).startswith("abc__e"))

    def test_refresh_replay_never_overwrites_a_different_event(self):
        """The incident, end to end at the upsert layer: run 2 returns a subset
        in another order; with content keys each upsert lands on its own row
        and the manual refresh (overwrite=True) only ever touches the same
        event."""
        run1 = [("GARDEN hosted by Remoto Rec", "08-26-2026", "6:00 PM"),
                ("GREEN hosted by Remoto Rec", "08-26-2026", "10:00 PM"),
                ("RED hosted by Franz Scala", "08-28-2026", None)]
        for name, day, t in run1:
            upsert_event(Event, content_source_key("RENATE", name, day), "RENATE", 0,
                         dict(name=name, start_time=t, is_duplicate=False))
        run2 = [("Red hosted by Franz Scala", "08-28-2026", "11:00 PM"),
                ("Garden hosted by Remoto Rec", "08-26-2026", "6:00 PM")]
        for name, day, t in run2:
            upsert_event(Event, content_source_key("RENATE", name, day), "RENATE", 1,
                         dict(name=name, start_time=t, is_duplicate=False), overwrite=True)
        self.assertEqual(Event.objects.filter(shortcode="RENATE").count(), 3)
        green = Event.objects.get(name="GREEN hosted by Remoto Rec")
        self.assertEqual(green.start_time, "10:00 PM")          # untouched by run 2
        red = Event.objects.get(source_key=content_source_key("RENATE", "RED hosted by Franz Scala", "08-28-2026"))
        self.assertEqual(red.start_time, "11:00 PM")            # refreshed in place


def mk_event(**over):
    """An ExtractedEvent with sane empty defaults; override what a test cares about."""
    base = dict(
        is_event=True, event_name=None, artists=[], artist_handles=[],
        openers=[], hosts=[],
        promoters=[], offerings=[], genres=None, start_date=None, end_date=None,
        start_time=None, second_start_time=None, end_time=None, venue=None, address=None, city=None,
        state=None, country=None, overall_address=None, price=None, currency=None,
        age_barrier=None, ticket_link=None, late=False, link_in_bio=False,
        rsvp_required=False, source_slide_index=None,
        recurrence=None, recurrence_until=None,
        recurrence_ordinal=None, recurrence_weekday=None,
        flyer_text=None,
        # Default UNKNOWN: tests that do not care about geography must never
        # be silently dropped by the served-metro filter.
        metro="UNKNOWN",
    )
    base.update(over)
    return ExtractedEvent(**base)


def mock_openai(extraction):
    """A client whose parse() returns the given PostExtraction."""
    client = MagicMock()
    client.beta.chat.completions.parse.return_value.choices = [MagicMock()]
    client.beta.chat.completions.parse.return_value.choices[0].message.parsed = extraction
    return client


def ingest(extraction, shortcode, post_link="https://insta/p/x/", image_urls=None):
    """Mirror AdminEvent.post's per-post ordinal counter + upsert, for the fields
    that matter to counting/dedupe. Returns the list of row ids touched."""
    image_urls = image_urls or ["http://img/0.jpg"]
    ordinals, ids = {}, []
    for ev in extraction.events:
        slide = ev.source_slide_index
        okey = (shortcode, coerce_int(slide))
        ordinal = ordinals.get(okey, 0)
        ordinals[okey] = ordinal + 1
        source_key = build_source_key(shortcode, slide, ordinal)
        payload = to_api_payload(
            ev, shortcode=shortcode, slide_index=slide, ordinal=ordinal,
            post_link=post_link, image_url=image_urls[0])
        defaults = dict(
            name=payload["name"], artist=payload["artist"],
            is_event=payload["isEvent"], orig_link=payload["orig_link"],
            orig_thumb=payload["orig_thumb"], forLocation=payload["forLocation"])
        obj, _ = upsert_event(Event, source_key, shortcode, slide, defaults)
        ids.append(obj.id)
    return ids


class ExtractionParseTests(TestCase):
    def test_extract_events_uses_structured_output(self):
        extraction = PostExtraction(post_type="single", events=[mk_event(event_name="X")])
        client = mock_openai(extraction)
        result = extract_events(client, ["http://a.jpg", "http://b.jpg"], caption="c")
        self.assertEqual(result.post_type, "single")
        self.assertEqual(len(result.events), 1)
        # all slide images went in ONE request
        _, kwargs = client.beta.chat.completions.parse.call_args
        images = [c for c in kwargs["messages"][0]["content"] if c["type"] == "image_url"]
        self.assertEqual(len(images), 2)

    def test_build_messages_labels_each_carousel_slide(self):
        # 2026-12-05 LAF-187: unlabeled image blobs made the model lose count on
        # dense roundups (DgWEe8mI4Ez Santa Cruise 13→14, Concert/Holiday 8↔9).
        # Each slide must be preceded by an explicit 0-based label matching the
        # source_slide_index the model should return.
        from c_admin.extraction import build_messages
        urls = [f"http://img/{i}.jpg" for i in range(4)]
        content = build_messages(urls, "Sat: @gellermusic public sounds", "", "")[-1]["content"]
        # Prompt text first, then (label, image) pairs.
        self.assertEqual(content[0]["type"], "text")
        labeled = content[1:]
        self.assertEqual(len(labeled), 8)
        for i in range(4):
            marker = labeled[2 * i]
            image = labeled[2 * i + 1]
            self.assertEqual(marker["type"], "text")
            self.assertIn(f"source_slide_index={i}", marker["text"])
            self.assertIn(f"Slide {i} of 4", marker["text"])
            self.assertEqual(image["type"], "image_url")
            self.assertEqual(image["image_url"]["url"], urls[i])

    def test_prompt_maps_caption_handles_to_labeled_slides(self):
        # Caption lines/handles must bind to the flyer slide that depicts them;
        # skipping a captioned slide must not shift later flyer-only events.
        from c_admin.extraction import build_messages
        text = build_messages(
            ["http://img/0.jpg", "http://img/1.jpg"],
            "Sat 12/5: @gellermusic public sounds",
            "", "",
        )[-1]["content"][0]["text"]
        self.assertRegex(
            text, re.compile(r"caption.*(@|handle)|@handle|caption line", re.I))
        self.assertRegex(text, r"source_slide_index")
        self.assertRegex(
            text,
            re.compile(
                r"(do not|don't|never).{0,40}(shift|renumber|re-?number)|"
                r"skip(ping)?.{0,60}(must not|does not|don't).{0,40}shift",
                re.I,
            ),
        )
        self.assertRegex(
            text,
            re.compile(
                r"flyer[- ]only|not (named|mentioned) in the caption|caption never",
                re.I,
            ),
        )

    def test_prompt_anchors_on_post_date_when_given(self):
        # Weekday-only flyers ("Wed / Thu / Fri") resolved to different calendar
        # dates run to run because the prompt anchored on TODAY. The post's
        # publish date is the right anchor for "this week"-style wording.
        from c_admin.extraction import build_messages
        msgs = build_messages(["http://img/1.jpg"], "Wed: X / Thu: Y", "", "",
                              post_date="2026-08-24")
        text = msgs[-1]["content"][0]["text"]
        # Long form, never ISO: an ISO anchor made the model emit ISO
        # start_dates, which the server could not parse (stored as null).
        self.assertIn("published on August 24, 2026", text)
        self.assertNotIn("2026-08-24", text)
        self.assertIn("relative to the PUBLISH date", text)
        self.assertIn("MM-DD-YYYY regardless", text)

    def test_prompt_survives_an_unparseable_post_date(self):
        from c_admin.extraction import build_messages
        text = build_messages(["http://img/1.jpg"], "x", "", "", post_date=1754500397)[-1]["content"][0]["text"]
        self.assertIn("Today's date is", text)
        self.assertNotIn("published on", text)

    def test_prompt_falls_back_to_today_without_post_date(self):
        from c_admin.extraction import build_messages
        text = build_messages(["http://img/1.jpg"], "x", "", "")[-1]["content"][0]["text"]
        self.assertNotIn("published on", text)
        self.assertIn("Today's date is", text)

    def test_prompt_requires_explicit_cadence_for_recurring(self):
        # 2026-11-29: homagebrewing "Doors are open…" (DdM1dSfS21s) was labeled
        # recurring/weekly with no cadence on the flyer or caption, then
        # expand_recurring planted 12 Sundays through Nov 29. Soft guard: the
        # prompt must demand an explicit cadence and reject open-hours vibes.
        from c_admin.extraction import build_messages
        text = build_messages(
            ["http://img/1.jpg"],
            "Doors are open come have a COLD BEER!",
            "Brewery · Open daily",
            "https://example.com/rsvp",
        )[-1]["content"][0]["text"]
        self.assertIn("recurring", text)
        self.assertRegex(text, r"explicit (cadence|recurrence)|cadence language")
        self.assertRegex(
            text,
            r"doors are open|open[- ]hours|business hours|we're (here|open)",
            msg="prompt should give a negative example for venue open-hours posts",
        )
        self.assertRegex(
            text,
            r"every (Thursday|Sunday|week)|weekly|cada |todos los",
            msg="prompt should keep positive cadence examples",
        )

    def test_extract_events_passes_post_date_through(self):
        extraction = PostExtraction(post_type="single", events=[mk_event(event_name="X")])
        client = mock_openai(extraction)
        extract_events(client, ["http://a.jpg"], caption="c", post_date="2026-08-24T18:00:00.000Z")
        _, kwargs = client.beta.chat.completions.parse.call_args
        text = kwargs["messages"][0]["content"][0]["text"]
        self.assertIn("published on August 24, 2026", text)   # ISO timestamp -> long-form date

    def test_payload_sets_visibility_fields(self):
        """Regression: omitting these saved the event but hid it from the site.

        AdminEvent.post stores is_duplicate verbatim and every read path filters
        is_duplicate=False, which never matches NULL. AdminEvent.get filters
        timestamp__gte, so a null timestamp hides the event from admin too.
        """
        p = to_api_payload(mk_event(event_name="X", start_date=None),
                           shortcode="s", slide_index=0, ordinal=0,
                           post_link="L", image_url="I", poster="acct")
        self.assertIs(p["is_duplicate"], False)      # not None
        self.assertIsNotNone(p["timestamp"])         # falls back to today
        self.assertIsNone(p["startDate"])            # but the real date stays honest
        self.assertEqual(p["poster"], "acct")        # Account FK + AccountDetail overrides

    def test_payload_prefers_real_start_date_for_timestamp(self):
        p = to_api_payload(mk_event(event_name="X", start_date="09-01-2026"),
                           shortcode="s", slide_index=0, ordinal=0,
                           post_link="L", image_url="I")
        self.assertEqual(p["timestamp"], "09-01-2026")

    def test_payload_maps_lists_and_slide(self):
        ev = mk_event(event_name="Rave", artists=["A", "B"], source_slide_index=2,
                      venue="Warehouse", city="Berlin")
        p = to_api_payload(ev, shortcode="abc", slide_index=2, ordinal=0,
                           post_link="L", image_url="I")
        self.assertEqual(p["name"], "Rave")
        self.assertEqual(p["artist"], "A, B")          # list -> joined string
        self.assertEqual(p["sourceSlideIndex"], 2)
        self.assertEqual(p["shortcode"], "abc")
        self.assertEqual(p["venue"]["city"], "Berlin")

    def test_prompt_teaches_venue_account_fallback_and_artist_handles(self):
        # LAF-152: flyer venue first; venue accounts may fill venue; artist
        # handles only for artists (not every @mention).
        from c_admin.extraction import PROMPT
        self.assertRegex(
            PROMPT,
            r"posting Instagram account is clearly\s+a venue|clubteegee|"
            r"Never invent a venue for a DJ",
            msg="prompt should teach venue-account fallback without inventing",
        )
        self.assertRegex(
            PROMPT,
            r"artist_handles",
            msg="prompt must name artist_handles",
        )
        self.assertRegex(
            PROMPT,
            r"never host|Never host|not (host|promoter|venue).+@mention|"
            r"Do NOT put host",
            msg="artist_handles must exclude non-artist @mentions",
        )


class TonightPostDayTests(TestCase):
    """2026-11-29: event 100644 Late Nite Tip — flyer 11/28, caption
    "Tonight", Instagram post Nov 28 evening, Sunday-morning scrape stored
    Nov 29. Relative words must use the post's local calendar day; an
    explicit printed flyer date still beats relative caption language.
    """

    def test_prompt_names_tonight_and_flyer_date_precedence(self):
        from c_admin.extraction import build_messages
        frozen = _freeze_la(2026, 11, 29, 8, 45)
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            text = build_messages(
                ["http://img/1.jpg"],
                "Tonight we're going to party Late Nite Tip 9pm",
                "", "",
                post_date="2026-11-28T19:56:49.000Z",
            )[-1]["content"][0]["text"]
        self.assertIn("published on November 28, 2026", text)
        self.assertIn("November 29, 2026", text)  # scrape "today" still named
        self.assertRegex(text, r"tonight", msg="prompt must name tonight")
        self.assertRegex(
            text,
            r"PUBLISH|publish(ed)? (date|day)|post('s)? (local )?day",
            msg="tonight must resolve against the post/publish day",
        )
        self.assertRegex(
            text,
            r"flyer|printed",
            msg="prompt must say an explicit printed flyer date wins",
        )
        self.assertRegex(
            text,
            r"wins? over|override|beats?|prefer|takes? precedence|ALWAYS",
            msg="prompt must prefer printed flyer dates over relative words",
        )

    def test_utc_evening_post_anchors_on_local_calendar_day(self):
        # Sibling of 100644: publish 2026-11-29T04:55 UTC is still Saturday
        # evening Nov 28 in America/Los_Angeles. UTC [:10] would wrongly say
        # November 29 and send "tonight" to the scrape day.
        from c_admin.extraction import build_messages
        frozen = _freeze_la(2026, 11, 29, 8, 45)
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            text = build_messages(
                ["http://img/1.jpg"], "champagne tonight", "", "",
                post_date="2026-11-29T04:55:00.000Z",
            )[-1]["content"][0]["text"]
        self.assertIn("published on November 28, 2026", text)
        self.assertNotIn("published on November 29, 2026", text)

    def test_tonight_scrape_next_morning_lands_on_post_day(self):
        # Model chased scrape-day "today" for caption "Tonight". Post-process
        # (and the prompt) must put the event on the Instagram post day.
        extraction = PostExtraction(
            post_type="single",
            events=[mk_event(event_name="Late Nite Tip",
                             start_date="11-29-2026", end_date="11-29-2026",
                             start_time="9:00 PM", late=True)])
        client = mock_openai(extraction)
        frozen = _freeze_la(2026, 11, 29, 8, 45)
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            result = extract_events(
                client, ["http://flyer.jpg"],
                caption="Tonight we're going to party Late Nite Tip 9pm",
                post_date="2026-11-28T19:56:49.000Z")
        self.assertEqual(result.events[0].start_date, "11-28-2026")
        self.assertEqual(result.events[0].end_date, "11-28-2026")

    def test_printed_flyer_date_is_not_rewritten_to_post_day(self):
        # Caption says Tonight on a Nov 28 post, but the model already
        # preferred an explicit flyer date (11/30). That printed date wins —
        # do not force the post day over it.
        extraction = PostExtraction(
            post_type="single",
            events=[mk_event(event_name="Future Party",
                             start_date="11-30-2026", start_time="10:00 PM")])
        client = mock_openai(extraction)
        frozen = _freeze_la(2026, 11, 29, 8, 45)
        with mock.patch('django.utils.timezone.now', return_value=frozen):
            result = extract_events(
                client, ["http://flyer.jpg"],
                caption="Tonight — see flyer",
                post_date="2026-11-28T19:56:49.000Z")
        self.assertEqual(result.events[0].start_date, "11-30-2026")


class VenueRecapPromptTests(TestCase):
    """2026-12-01 / event 101143: Sound Nightclub "Thanksgiving leftovers"
    was a venue lookback photo, not a night to attend. The prompt must name
    recap/lookback non-events so the model sets is_event=false."""

    def test_prompt_marks_recap_lookbacks_as_non_events(self):
        from c_admin.extraction import build_messages
        text = build_messages(
            ["http://img/1.jpg"],
            "Thanksgiving leftovers",
            "Sound Nightclub",
            "",
        )[-1]["content"][0]["text"]
        self.assertRegex(
            text,
            r"recap|lookback|leftovers?|throwback|aftermovie|photo\s*dump",
            msg="prompt should name venue recap/lookback non-events",
        )
        self.assertRegex(
            text,
            r"is_event\s*=\s*false|is_event=false",
            msg="prompt must tell the model to set is_event=false",
        )
        self.assertRegex(
            text,
            r"no specific (upcoming )?night|not a listing|past night|"
            r"atmosphere|backward[- ]looking",
            msg="prompt should contrast atmosphere/past night vs a listing",
        )

    def test_prompt_marks_rich_past_gratitude_lookbacks_as_non_events(self):
        # 2026-12-10 / share 103791: Blue Note "made history… Deep gratitude…
        # An honor to witness history" with a named guest list is still a
        # lookback, not a night to attend. Assert against PROMPT (not the
        # user caption blob) so the instruction itself carries the rule.
        from c_admin.extraction import PROMPT
        self.assertRegex(
            PROMPT,
            r"made history|deep gratitude|honor to witness",
            msg="prompt should name rich past-gratitude lookback markers",
        )
        self.assertRegex(
            PROMPT,
            r"Naming the guests\s*/\s*lineup does NOT make it a listing|"
            r"named lineup alone|lineup alone does not",
            msg="prompt must say a named lineup alone does not make a listing",
        )

    def test_prompt_marks_photographer_past_night_recaps_as_non_events(self):
        # 2026-12-11 / share 104253: Blue Note live-band photo + past-tense
        # caption ("Katalyst gave Blue Note LA a holiday party… 📸") is a
        # lookback, not a night to attend. Assert against PROMPT so the
        # instruction itself carries the rule.
        from c_admin.extraction import PROMPT
        self.assertRegex(
            PROMPT,
            r"photographer|photo credit|📸",
            msg="prompt should name photographer / photo-credit recaps",
        )
        self.assertRegex(
            PROMPT,
            r"past[- ]tense|gave .{0,40}holiday party|closed out",
            msg="prompt should name past-tense photographer recap captions",
        )
        self.assertRegex(
            PROMPT,
            r"is_event\s*=\s*false|is_event=false",
            msg="prompt must tell the model to set is_event=false",
        )

    def test_prompt_marks_past_show_recap_carousels_as_non_events(self):
        # 2026-12-17 / run 580, sofarsoundsla DhCBAQ7nsUY: a 12-slide recap
        # of the Dec 10 Winter Series named the artists, title, and venue,
        # and "Thursday" became start_date Dec 17. Recap slides are not
        # listings; a real upcoming slide in the same carousel still is.
        from c_admin.extraction import PROMPT
        self.assertRegex(
            PROMPT,
            r"forever on replay|thanks to everyone|sent it on a Thursday",
            msg="prompt should name the Winter Series recap wording",
        )
        self.assertRegex(
            PROMPT,
            r"last Thursday|thank you for coming|what a night|was magic",
            msg="prompt should name past-show recap wording",
        )
        self.assertRegex(
            PROMPT,
            r"DhCBAQ7nsUY|sofarsoundsla",
            msg="prompt should cite the Winter Series recap carousel",
        )
        self.assertRegex(
            PROMPT,
            r"is_event\s*=\s*false|is_event=false",
            msg="prompt must tell the model to set is_event=false",
        )
        self.assertRegex(
            PROMPT,
            r"do NOT turn it into start_date|not a date|weekday word",
            msg="prompt must not let a recap weekday become a start date",
        )
        self.assertRegex(
            PROMPT,
            r"Throwback Thursdays",
            msg="prompt must keep a Throwback Thursdays series",
        )
        self.assertRegex(
            PROMPT,
            r"[Mm]ixed carousel",
            msg="prompt must keep upcoming slides in a mixed carousel",
        )


class VenueVibePromptTests(TestCase):
    """2026-12-02 / jupiter.cdmx: drummer atmosphere photo captioned
    "this is how our Saturdays are" is a vibe promo, not a weekly series.
    Soft guard: the prompt must mark vibe/atmosphere posts is_event=false
    and say day-of-week vibe language is not recurrence cadence."""

    def test_prompt_marks_venue_vibe_posts_as_non_events(self):
        from c_admin.extraction import PROMPT
        self.assertRegex(
            PROMPT,
            r"venue vibe|atmosphere promo|how our Saturdays are|"
            r"days that call for live music",
            msg="prompt should name venue vibe / atmosphere non-events",
        )
        self.assertRegex(
            PROMPT,
            r"is_event\s*=\s*false|is_event=false",
            msg="prompt must tell the model to set is_event=false",
        )
        self.assertRegex(
            PROMPT,
            r"NOT recurrence cadence|not recurrence cadence|"
            r"are NOT recurrence|day-of-week atmosphere",
            msg="prompt must reject day-of-week vibe phrases as cadence",
        )
        self.assertRegex(
            PROMPT,
            r"named act|every-weekday|concrete flyer date|real weekly",
            msg="prompt must preserve real Saturday series with act/date",
        )


class NextWeekPromptTests(TestCase):
    """2026-12-09 / walkgoodla event 93047 + owner 2026-12-10: "next
    Wednesday" / "see you next week" is not weekly cadence (cancel or not).
    Soft guard: next-week makeup language → single, not a series."""

    def test_prompt_rejects_next_week_as_recurring(self):
        from c_admin.extraction import PROMPT
        self.assertRegex(
            PROMPT,
            r"(?i)next Wednesday|see you next week|next week",
            msg="prompt should name next-week / next-weekday makeup language",
        )
        self.assertRegex(
            PROMPT,
            r"(?i)NOT recurrence cadence|not recurrence cadence|"
            r"not (a )?weekly|is NOT recurrence",
            msg="prompt must say next-week language is not cadence",
        )
        self.assertRegex(
            PROMPT,
            r"(?i)whether or not|cancel or not|cancel\s*/\s*rainout",
            msg="prompt must say the rule is not cancel-only",
        )
        self.assertRegex(
            PROMPT,
            r'post_type "single"|ONE occurrence|one occurrence',
            msg="prompt must steer next-week posts to a single listing",
        )


class OneshotDatedPromptTests(TestCase):
    """2026-12-09 / bouge.la event 89352: flyer Friday Oct 9th + caption
    "This Friday 10/9… we're back … another night" was labeled recurring/
    monthly and expanded so share /89352/ showed Dec 9 (clone ordinal 2).
    Soft guard: one dated night is single; we're back / another night is
    not monthly cadence."""

    def test_prompt_rejects_oneshot_dated_night_as_monthly(self):
        from c_admin.extraction import PROMPT
        self.assertRegex(
            PROMPT,
            r"(?i)This Friday 10/9|Friday Oct 9|we.?re back|another night",
            msg="prompt should name one-shot dated nights / we're back phrasing",
        )
        self.assertRegex(
            PROMPT,
            r"(?i)NOT (recurrence )?cadence|not monthly|is NOT recurrence|"
            r"not .{0,20}monthly",
            msg="prompt must say we're back / another night is not monthly cadence",
        )
        self.assertRegex(
            PROMPT,
            r'post_type "single"|ONE (occurrence|listing|event)|one (occurrence|listing|night)',
            msg="prompt must steer one-shot dated nights to a single listing",
        )


class ArtistStyleTagTests(TestCase):
    """LAF-77: fold extrapolated (≤3) + literal tags into genres/offerings.

    Owner-approved product rules live in the project store doc
    ai-artist-tags-cost.md. Storage reuses Event.genres (extrapolated,
    comma string) and Event.offering (literal printed tags) so mobile
    list chips and event-details Genre/Includes pick them up without a
    FE rewrite or migration.
    """

    def test_prompt_teaches_extrapolated_and_literal_tag_rules(self):
        from c_admin.extraction import build_messages
        text = build_messages(["http://img/1.jpg"], "lineup tonight", "", "")[-1]["content"][0]["text"]
        self.assertRegex(text, r"extrapolat", msg="prompt must name extrapolated tags")
        self.assertRegex(text, r"literal", msg="prompt must name literal tags")
        self.assertRegex(text, r"(at most|≤|<=)\s*3|cap(ped)? at 3|max(imum)? of 3",
                         msg="extrapolated tags must be capped at 3")
        self.assertRegex(
            text,
            r"artist.?names|person names|never.*artist",
            msg="extrapolated must forbid artist names",
        )
        self.assertRegex(
            text,
            r"tickets|free entry|generic.*(nightlife|dj|party)|nightlife.*/.*dj",
            msg="extrapolated must forbid tickets/free/generic nightlife tags",
        )
        # LAF-154 (2026-12-04): middle path — flyer/caption grounding OR
        # known-lineup training knowledge of a real style. Keep #123 bans
        # on filler invent and venue/promoter/vibe guesses.
        self.assertRegex(
            text,
            r"FLYER/CAPTION GROUNDING|flyer or caption|named style",
            msg="prompt must keep flyer/caption grounding path for genres",
        )
        self.assertRegex(
            text,
            r"named style|explicit printed|materials themselves state",
            msg="prompt must list legit flyer/caption genre grounds",
        )
        self.assertRegex(
            text,
            r"KNOWN-LINEUP TRAINING KNOWLEDGE|training knowledge|"
            r"reasonably known",
            msg="prompt must allow known-lineup training-knowledge genres",
        )
        self.assertRegex(
            text,
            r"[Pp]refer a concrete genre over (leaving genres )?null",
            msg="prompt must prefer concrete genre over empty for known acts",
        )
        self.assertRegex(
            text,
            r"vibe photo|unknown or ambiguous|Prefer null when",
            msg="prompt must prefer null for vibe-only + unknown acts",
        )
        self.assertRegex(
            text,
            r"venue reputation|promoter brand|vibe photos|visual mood",
            msg="prompt must forbid venue/promoter/vibe inference",
        )
        self.assertRegex(
            text,
            r"house-leaning.*underground.*garage.*lofi|Never invent "
            r"house-leaning",
            msg="prompt must keep #123 ban on invented filler genres",
        )
        self.assertRegex(
            text,
            r"case[- ]insensitive|duplicates? an extrapolated|drop.*literal.*duplicat",
            msg="literal must drop case-insensitive dupes of extrapolated",
        )
        self.assertRegex(
            text,
            r"genres|offerings",
            msg="prompt must say where tags land in the schema fields",
        )

    def test_genres_field_description_is_extrapolated_style_tags(self):
        desc = ExtractedEvent.model_fields["genres"].description or ""
        self.assertRegex(
            desc,
            r"flyer/caption|flyer or caption|names a style",
            msg="genres Field must keep flyer/caption grounding path",
        )
        self.assertRegex(
            desc,
            r"reasonably known|training knowledge|known acts",
            msg="genres Field must allow known-lineup training knowledge",
        )
        self.assertRegex(desc, r"3|three",
                         msg="genres Field must mention the ≤3 cap")
        self.assertRegex(
            desc,
            r"Prefer a concrete genre over null|prefer a concrete genre",
            msg="genres Field must prefer concrete genre for known acts",
        )
        self.assertRegex(
            desc,
            r"vibe photo|unknown|ambiguous",
            msg="genres Field must prefer null for vibe + unknown acts",
        )
        self.assertRegex(
            desc,
            r"house-leaning|underground|garage|lofi",
            msg="genres Field must ban filler invent words",
        )
        self.assertRegex(
            desc,
            r"venue|promoter|vibe",
            msg="genres Field must forbid vibe/venue/promoter guesses",
        )
        # LAF-186 (2026-12-05): literal "rave" on flyer/caption → include tag.
        self.assertRegex(
            desc,
            r"\brave\b",
            msg="genres Field must name the literal rave tag rule",
        )
        self.assertRegex(
            desc,
            r"literal|appears|printed|word",
            msg="genres Field must tie rave to literal text, not vibe",
        )

    def test_prompt_teaches_literal_rave_genre_tag(self):
        # Owner rule 2026-12-05 / LAF-186: if the word "rave" appears on the
        # flyer or in caption text used for genres, include `rave` as a tag.
        # Literal text only — do not invent from vibe/atmosphere alone.
        from c_admin.extraction import build_messages
        text = build_messages(["http://img/1.jpg"], "lineup tonight", "", "")[-1]["content"][0]["text"]
        self.assertRegex(
            text,
            r"\brave\b",
            msg="prompt must name the rave genre/tag",
        )
        self.assertRegex(
            text,
            r"(word\s+)?rave.*(flyer|caption)|(flyer|caption).*rave",
            msg="prompt must tie rave to flyer/caption text",
        )
        self.assertRegex(
            text,
            r"literal|appears|printed|do not invent|not.*vibe",
            msg="prompt must require literal rave text, not vibe invent",
        )

    def test_payload_injects_rave_when_caption_has_literal_word(self):
        # Deterministic caption safety net: whole-word "rave" in caption
        # forces the tag even if the model omitted it.
        ev = mk_event(genres="techno, house")
        p = to_api_payload(
            ev, shortcode="abc", slide_index=0, ordinal=0,
            post_link="L", image_url="I",
            caption="Tonight: warehouse RAVE with local DJs",
        )
        tags = [t.strip().lower() for t in p["genres"].split(",")]
        self.assertIn("rave", tags)
        self.assertLessEqual(len(tags), 3)

    def test_payload_does_not_invent_rave_without_literal_word(self):
        # No whole-word "rave" in caption → do not invent the tag from vibe
        # words or substrings ("brave", "travel").
        ev = mk_event(genres="techno")
        p = to_api_payload(
            ev, shortcode="abc", slide_index=0, ordinal=0,
            post_link="L", image_url="I",
            caption="Brave night — travel deep into the warehouse vibe",
        )
        self.assertEqual(p["genres"], "techno")
        self.assertNotIn("rave", (p["genres"] or "").lower().split(","))

    def test_offerings_field_description_is_literal_printed_tags(self):
        desc = ExtractedEvent.model_fields["offerings"].description or ""
        self.assertRegex(desc, r"literal|printed",
                         msg="offerings Field must describe literal printed tags")

    def test_payload_maps_extrapolated_genres_and_literal_offerings(self):
        # Extrapolated → genres comma string; literal → offering comma string.
        ev = mk_event(
            event_name="Reflections",
            artists=["Michael Fam", "$coe"],
            genres="house-leaning, garage, underground",
            offerings=["FREE ENTRY 21+", "REFLECTIONS"],
        )
        p = to_api_payload(ev, shortcode="abc", slide_index=0, ordinal=0,
                           post_link="L", image_url="I")
        self.assertEqual(p["genres"], "house-leaning, garage, underground")
        # FREE ENTRY is free-entry language: keep the printed offering and
        # also add the Free tag (owner 2026-12-28). Price was empty, so Free.
        self.assertEqual(p["offering"], "Free, FREE ENTRY 21+, REFLECTIONS")
        self.assertEqual(p["price"], "Free")
        self.assertEqual(p["artist"], "Michael Fam, $coe")

    def test_payload_caps_genres_at_three(self):
        # Soft guard: even if the model returns more than three, store ≤3 so
        # Event.genres (max 255) and mobile chips stay short.
        ev = mk_event(genres="house, techno, garage, disco, funk")
        p = to_api_payload(ev, shortcode="abc", slide_index=0, ordinal=0,
                           post_link="L", image_url="I")
        self.assertEqual(p["genres"], "house, techno, garage")

    def test_payload_drops_literal_offerings_that_duplicate_genres(self):
        ev = mk_event(
            genres="Jazz, House",
            offerings=["jazz", "Live Music", "HOUSE", "Food"],
        )
        p = to_api_payload(ev, shortcode="abc", slide_index=0, ordinal=0,
                           post_link="L", image_url="I")
        self.assertEqual(p["genres"], "Jazz, House")
        self.assertEqual(p["offering"], "Live Music, Food")

    def test_payload_drops_ticket_tags_from_offerings(self):
        # LAF-108: ticket/tickets never land in Event.offering (exact tag only).
        from c_admin.extraction import is_ticket_offering_tag

        self.assertTrue(is_ticket_offering_tag("Tickets"))
        self.assertTrue(is_ticket_offering_tag(" ticket "))
        self.assertFalse(is_ticket_offering_tag("tix"))
        self.assertFalse(is_ticket_offering_tag("Buy Tickets"))

        ev = mk_event(
            offerings=["DJ Set", "Tickets", "Open Bar", "TICKET", "ticket"],
        )
        p = to_api_payload(ev, shortcode="abc", slide_index=0, ordinal=0,
                           post_link="L", image_url="I")
        self.assertEqual(p["offering"], "DJ Set, Open Bar")

    def test_payload_truncates_genres_and_offering_to_charfield(self):
        # Event.genres / Event.offering are CharField(max_length=255).
        long_genre = "x" * 300
        long_offering = ["y" * 200, "z" * 200]
        ev = mk_event(genres=long_genre, offerings=long_offering)
        p = to_api_payload(ev, shortcode="abc", slide_index=0, ordinal=0,
                           post_link="L", image_url="I")
        self.assertLessEqual(len(p["genres"]), 255)
        self.assertLessEqual(len(p["offering"]), 255)


class CarouselIngestTests(TestCase):
    def test_single_event_many_slides_becomes_one(self):
        # H1/H2: 8-slide post, but it's ONE event -> exactly one row.
        extraction = PostExtraction(
            post_type="single",
            events=[mk_event(event_name="One Big Party", source_slide_index=0)])
        ids = ingest(extraction, "single8", image_urls=[f"i{n}" for n in range(8)])
        self.assertEqual(len(ids), 1)
        self.assertEqual(Event.objects.filter(shortcode="single8").count(), 1)

    def test_roundup_becomes_many(self):
        # H1/H2: roundup -> one row per distinct event.
        extraction = PostExtraction(
            post_type="roundup",
            events=[mk_event(event_name=n, source_slide_index=i)
                    for i, n in enumerate(["Fri Party", "Sat Rave", "Sun Chill"])])
        ids = ingest(extraction, "round3")
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(Event.objects.filter(shortcode="round3").count(), 3)

    def test_rescrape_does_not_duplicate(self):
        extraction = PostExtraction(
            post_type="roundup",
            events=[mk_event(event_name=n, source_slide_index=i)
                    for i, n in enumerate(["A", "B", "C"])])
        ingest(extraction, "rescrape")
        ingest(extraction, "rescrape")   # scraped again
        ingest(extraction, "rescrape")   # and again
        self.assertEqual(Event.objects.filter(shortcode="rescrape").count(), 3)

    def test_two_nameless_events_one_slide_dont_collide(self):
        # positional-key collision fix: both events null-name, same slide.
        extraction = PostExtraction(
            post_type="roundup",
            events=[mk_event(source_slide_index=0), mk_event(source_slide_index=0)])
        ids = ingest(extraction, "nameless")
        self.assertEqual(len(set(ids)), 2)
        self.assertEqual(Event.objects.filter(shortcode="nameless").count(), 2)

    def test_weekly_recurring_keeps_seed_only(self):
        # 2026-12-10 owner decision: stop minting weekly/monthly clone chains.
        # Keep the next/first dated night (seed); people re-post each week.
        from c_admin.extraction import expand_recurring
        series = mk_event(event_name="Every Thursday", source_slide_index=0,
                          start_date="09-03-2026", recurrence="weekly",
                          recurrence_until="09-24-2026")
        out = expand_recurring([series])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].start_date, "09-03-2026")
        self.assertEqual(out[0].recurrence, "weekly")

    def test_open_ended_weekly_series_is_not_cloned(self):
        from c_admin.extraction import expand_recurring
        series = mk_event(event_name="Every Thursday", start_date="09-03-2026",
                          recurrence="weekly")
        self.assertEqual(len(expand_recurring([series])), 1)

    def test_non_recurring_event_untouched(self):
        from c_admin.extraction import expand_recurring
        one_off = mk_event(event_name="One Night", start_date="09-03-2026")
        self.assertEqual(len(expand_recurring([one_off])), 1)

    def test_recurring_without_date_not_expanded(self):
        from c_admin.extraction import expand_recurring
        bad = mk_event(event_name="Weekly", start_date=None, recurrence="weekly")
        self.assertEqual(len(expand_recurring([bad])), 1)

    def test_jan1_sentinel_recurring_is_not_expanded(self):
        # 2026-12-01 / event 82441: velour.la brand feature about JIJI's Jazz
        # Club had no attendable date. The model still set recurring/monthly
        # from descriptive "monthly live jazz performances", then used the
        # prompt's Jan-1 fallback as the seed. expand_recurring minted a year
        # of clones (source_key …__0__11 = Dec 1). Never expand a Jan-1 seed —
        # that date is the extractor's "no date" sentinel (see is_sentinel_date
        # / the 3,319-row production cluster), not a real first occurrence.
        from c_admin.extraction import expand_recurring
        seed = mk_event(
            event_name="JIJI’s Jazz Club Monthly Live Jazz Performances",
            start_date="01-01-2026", recurrence="monthly",
            start_time=None)
        out = expand_recurring([seed])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].start_date, "01-01-2026")

    def test_prompt_marks_venue_brand_features_as_non_events(self):
        # Soft guard for the same 82441 path: a "about this club/space"
        # editorial with no specific night must be is_event=false, and
        # descriptive "monthly performances" must not count as cadence.
        from c_admin.extraction import build_messages
        text = build_messages(
            ["http://img/1.jpg"],
            "JIJI’s Jazz Club is much more than a place to hear live music… "
            "Through monthly live jazz performances, open jams and artist "
            "markets… We look forward to highlighting more this week.",
            "Velour",
            "",
        )[-1]["content"][0]["text"]
        self.assertRegex(
            text,
            r"brand|venue feature|about (this |the )?(club|space|venue)|"
            r"profile|editorial|highlighting",
            msg="prompt should name brand/venue-feature non-events",
        )
        self.assertRegex(
            text,
            r"is_event\s*=\s*false|is_event=false",
            msg="prompt must tell the model to set is_event=false",
        )
        self.assertRegex(
            text,
            r"null.*start_date|start_date.*null|never .+Jan(uary)?\s*1|"
            r"do not (use|invent|default to) .+01-01|forced fallback",
            msg="prompt must prefer null over inventing Jan 1",
        )

    def test_prompt_treats_venue_month_lineup_as_one_listing(self):
        # 2026-12-01 / event 87923: lodgeroom "LODGE ROOM SELECTS / OCTOBER '26"
        # is a venue month flyer (acts throughout October, no per-night dates).
        # Model set recurring/monthly from the month header and expand cloned
        # Nov/Dec/Jan. Prompt must prefer post_type single / one listing, and
        # say a bare month name is not cadence. Read PROMPT directly so a
        # fixture caption cannot fake the match.
        from c_admin.extraction import PROMPT
        self.assertRegex(
            PROMPT,
            r"month (lineup|flyer)|acts throughout|Selects|"
            r"throughout (the )?month|venue month",
            msg="prompt should name venue month-lineup / Selects flyers",
        )
        self.assertRegex(
            PROMPT,
            r"one listing|ONE listing|keep .{0,20}single|use \"single\"",
            msg="prompt should prefer one listing over expanding",
        )
        self.assertRegex(
            PROMPT,
            r"month (name|header|title).{0,100}not .{0,60}cadence|"
            r"not .{0,40}(recurrence |cadence).{0,60}month|"
            r"bare month|month name alone",
            msg="prompt must say a month header alone is not cadence",
        )

    def test_prompt_prefers_one_listing_for_daily_month_span(self):
        # Daily "every day / tous les jours" through a month is a rare French
        # edge case; still prefer one spanning listing, not N daily clones.
        from c_admin.extraction import PROMPT
        self.assertRegex(
            PROMPT,
            r"tous les jours|every day",
            msg="prompt should mention the daily / tous-les-jours edge case",
        )
        self.assertRegex(
            PROMPT,
            r"one (listing|event|card).{0,80}(daily|every day|tous)|"
            r"(daily|every day|tous les jours).{0,120}"
            r"(one (listing|event|card)|do not expand|without expanding|"
            r"not expand)",
            msg="prompt should prefer one listing over daily expansion",
        )

    def test_daily_recurrence_stays_one_listing(self):
        # Expand must never mint a day-per-row series. Fold recurrence_until
        # into end_date so the one card spans the stated window.
        from c_admin.extraction import expand_recurring
        series = mk_event(
            event_name="Programmation Octobre",
            start_date="10-01-2026",
            recurrence="daily",
            recurrence_until="10-31-2026",
            artists=["A", "B", "C"],
        )
        out = expand_recurring([series])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].start_date, "10-01-2026")
        self.assertEqual(out[0].end_date, "10-31-2026")

    def test_october_selects_month_lineup_is_not_expanded_monthly(self):
        # Regression for https://lafaslist.com/event/share/87923/ : if the
        # model still returns monthly for a Selects / October Sounds flyer,
        # expand must keep one listing (not Oct/Nov/Dec/Jan clones).
        from c_admin.extraction import expand_recurring
        series = mk_event(
            event_name="October Sounds at Lodge Room",
            start_date="10-01-2026",
            recurrence="monthly",
            artists=[
                "Darkside", "Charlie Burg", "Mama's Broke", "Nick Hakim",
                "Balkans", "Yhwh Nailgun", "Y La Bamba", "The Blasting Company",
                "Giraffe", "Tyler Ballgame", "Automatic", "Los Retros",
            ],
        )
        out = expand_recurring([series])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].start_date, "10-01-2026")

    def test_real_monthly_without_month_lineup_name_keeps_seed(self):
        # Plain monthly studio classes used to clone months ahead; now keep
        # the seed only. Cadence may still be marked on the ExtractedEvent.
        from c_admin.extraction import expand_recurring
        series = mk_event(
            event_name="Sound Bath",
            start_date="09-04-2026",
            recurrence="monthly",
        )
        out = expand_recurring([series])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].start_date, "09-04-2026")
        self.assertEqual(out[0].recurrence, "monthly")

    def test_recurrence_until_before_start_keeps_the_event(self):
        # A backwards recurrence_until used to break at n=0 having appended
        # nothing, silently deleting the event instead of degrading to one.
        from c_admin.extraction import expand_recurring
        backwards = mk_event(event_name="Bad Range", start_date="09-10-2026",
                             recurrence="weekly", recurrence_until="09-01-2026")
        out = expand_recurring([backwards])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].start_date, "09-10-2026")

    def test_rescrape_does_not_resurrect_owner_hidden_duplicate(self):
        # The owner hides a duplicate (is_duplicate/suppressed True). The nightly
        # scraper re-ingests the same source_key with is_duplicate=False. The
        # owner's decision must survive.
        key = build_source_key("hidden", 0, 0)
        obj, _ = upsert_event(Event, key, "hidden", 0,
                              dict(name="Rave", is_event=True, orig_link="L"))
        obj.is_duplicate = True
        obj.suppressed = True
        obj.save()
        upsert_event(Event, key, "hidden", 0,
                     dict(name="Rave", is_event=True, orig_link="L",
                          is_duplicate=False, suppressed=False))
        obj.refresh_from_db()
        self.assertTrue(obj.is_duplicate)   # still hidden
        self.assertTrue(obj.suppressed)


class RecurrenceHorizonTests(TestCase):
    """2026-12-10: expand is a no-op for weekly/biweekly/monthly. The old
    count/time horizons (12 weeks / 3 months) no longer mint clone rows —
    promoters re-post each week. Keep these cases as seed-only regressions."""

    def test_monthly_series_keeps_seed_only(self):
        from c_admin.extraction import expand_recurring
        series = mk_event(event_name="Sound Bath", start_date="09-04-2026",
                          recurrence="monthly")
        out = expand_recurring([series])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].start_date, "09-04-2026")

    def test_biweekly_series_keeps_seed_only(self):
        from c_admin.extraction import expand_recurring
        series = mk_event(event_name="Fortnightly", start_date="09-01-2026",
                          recurrence="biweekly")
        out = expand_recurring([series])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].start_date, "09-01-2026")

    def test_weekly_series_keeps_seed_only(self):
        from c_admin.extraction import expand_recurring
        series = mk_event(event_name="Every Thursday", start_date="09-03-2026",
                          recurrence="weekly")
        self.assertEqual(len(expand_recurring([series])), 1)


class MonthlyWeekdayCadenceTests(TestCase):
    """2026-12-01 taught the model last-Sunday monthly fields. 2026-12-10
    stopped clone minting, so expand keeps the seed date only — still mark
    ordinal/weekday on the ExtractedEvent for cadence, but do not project
    later months.
    """

    def test_last_sunday_monthly_keeps_seed_only(self):
        from c_admin.extraction import expand_recurring
        series = mk_event(
            event_name="Monthly Open Soul/HipHop/Jazz Jam Session",
            start_date="08-30-2026",
            recurrence="monthly",
            recurrence_ordinal="last",
            recurrence_weekday="sunday",
        )
        out = expand_recurring([series])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].start_date, "08-30-2026")
        self.assertEqual(out[0].recurrence_ordinal, "last")
        self.assertEqual(out[0].recurrence_weekday, "sunday")

    def test_weekday_wrong_seed_is_not_cloned(self):
        # Aug 31 2026 is a Monday after the last Sunday. Old expand snapped
        # forward and cloned later last-Sundays; now keep the seed as-is
        # without minting a chain.
        from c_admin.extraction import expand_recurring
        series = mk_event(
            event_name="Monthly Jam",
            start_date="08-31-2026",
            recurrence="monthly",
            recurrence_ordinal="last",
            recurrence_weekday="sunday",
        )
        out = expand_recurring([series])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].start_date, "08-31-2026")

    def test_plain_monthly_keeps_seed_only(self):
        from c_admin.extraction import expand_recurring
        series = mk_event(event_name="Sound Bath", start_date="09-04-2026",
                          recurrence="monthly")
        out = expand_recurring([series])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].start_date, "09-04-2026")

    def test_prompt_teaches_last_sunday_monthly_fields(self):
        from c_admin.extraction import build_messages
        # Empty bio so "Last Sundays" cannot match from account text alone —
        # the instruction block must name the fields / cadence pattern.
        text = build_messages(
            ["http://img/1.jpg"],
            "gorgeous edit #jamsession",
            "",
            "",
        )[-1]["content"][0]["text"]
        self.assertIn("recurrence_ordinal", text)
        self.assertIn("recurrence_weekday", text)
        self.assertRegex(
            text,
            r"last Sunday|Last Sundays",
            msg="prompt must teach last-Sunday monthly flyer/caption cadence",
        )

    def test_prompt_says_server_keeps_one_listing_not_clones(self):
        # Soft guard (2026-12-10): recurring may still mark cadence, but the
        # prompt must not tell the model the server mints one row per date.
        from c_admin.extraction import PROMPT
        self.assertRegex(
            PROMPT,
            r"ONE (listing|entry|card|seed)|keeps? (ONE|one) (listing|entry|card)|"
            r"does not (expand|mint|clone)|without expanding|not mint",
            msg="prompt must say the server keeps one listing for recurring",
        )
        self.assertNotRegex(
            PROMPT,
            r"server expands it into one event per date",
            msg="old expand-into-clones instruction must be gone",
        )


class DualStartTimeTests(TestCase):
    """2026-11-30: flyer shows two evening clocks (7 PM and 9:30 PM) as
    starts/sets, not start+end. Live BTTRFLY (id 77641) got end_time
    09:30 PM from the second start and floated on Tomorrow via #76.
    #95 midday demote was the wrong lever — teach extraction instead.
    """

    def test_prompt_teaches_dual_clocks_are_starts_not_end(self):
        from c_admin.extraction import build_messages
        text = build_messages(
            ["http://img/1.jpg"],
            "BTTRFLY Mon Tue 7 PM 9:30 PM",
            "", "",
        )[-1]["content"][0]["text"]
        self.assertRegex(
            text,
            r"to\s*/\s*until|until|/ – /|- between|range (language|connectors?)",
            msg="prompt must name explicit end/range connectors",
        )
        self.assertRegex(
            text,
            r"BOTH starts|both (are )?starts|two (evening )?clocks|dual[- ]start",
            msg="prompt must say two bare clocks are starts",
        )
        self.assertRegex(
            text,
            r"end_time null|leave end_time null|not .*end",
            msg="prompt must leave end_time null without range language",
        )
        # Owner 2026-12-20: two showtimes stay one listing. Both clocks are
        # starts. Do not split the show into two cards.
        self.assertRegex(
            text,
            r"second_start_time",
            msg="prompt must store the later start in second_start_time",
        )
        self.assertRegex(
            text,
            r"one listing|do not split|stay.? one",
            msg="prompt must keep two showtimes as one listing",
        )
        self.assertNotRegex(
            text,
            r"prefer post_type \"roundup\" with one event per set",
            msg="two showtimes of one show must not become two cards",
        )

    def test_field_descriptions_forbid_second_clock_as_end(self):
        start_desc = ExtractedEvent.model_fields["start_time"].description or ""
        end_desc = ExtractedEvent.model_fields["end_time"].description or ""
        second_desc = (
            ExtractedEvent.model_fields["second_start_time"].description or ""
        )
        self.assertRegex(start_desc, r"two clocks|second clock|not.*end_time")
        self.assertRegex(end_desc, r"to/until|range|Null when two clocks")
        self.assertRegex(second_desc, r"second start|later start|second clock")

    def test_caption_dual_starts_clear_invented_end_time(self):
        from c_admin.extraction import apply_dual_start_time_guard
        extraction = PostExtraction(
            post_type="single",
            events=[mk_event(
                event_name="BTTRFLY",
                start_date="11-30-2026",
                end_date="12-01-2026",
                start_time="7:00 PM",
                end_time="9:30 PM",
            )],
        )
        result = apply_dual_start_time_guard(
            extraction, caption="BTTRFLY — 7 PM / 9:30 PM Blue Note")
        self.assertEqual(result.events[0].start_time, "7:00 PM")
        self.assertIsNone(result.events[0].end_time)
        # The cleared second clock is still a start (owner 2026-12-20).
        self.assertEqual(result.events[0].second_start_time, "9:30 PM")

    def test_caption_range_language_keeps_end_time(self):
        from c_admin.extraction import apply_dual_start_time_guard
        extraction = PostExtraction(
            post_type="single",
            events=[mk_event(
                event_name="All night",
                start_time="7:00 PM",
                end_time="2:00 AM",
            )],
        )
        result = apply_dual_start_time_guard(
            extraction, caption="Doors 7 PM – 2 AM")
        self.assertEqual(result.events[0].end_time, "2:00 AM")
        self.assertIsNone(result.events[0].second_start_time)

        until = apply_dual_start_time_guard(
            extraction, caption="from 7 PM until 2 AM")
        self.assertEqual(until.events[0].end_time, "2:00 AM")

    def test_late_end_string_is_not_cleared(self):
        from c_admin.extraction import apply_dual_start_time_guard
        extraction = PostExtraction(
            post_type="single",
            events=[mk_event(start_time="10:00 PM", end_time="Late", late=True)],
        )
        result = apply_dual_start_time_guard(
            extraction, caption="10 PM until Late")
        self.assertEqual(result.events[0].end_time, "Late")

    def test_extract_events_runs_dual_start_guard(self):
        extraction = PostExtraction(
            post_type="single",
            events=[mk_event(
                event_name="BTTRFLY",
                start_date="11-30-2026",
                start_time="7 PM",
                end_time="9:30 PM",
            )],
        )
        client = mock_openai(extraction)
        result = extract_events(
            client, ["http://flyer.jpg"],
            caption="Mon–Tue · 7 PM / 9:30 PM",
            post_date="2026-11-28T19:00:00.000Z",
        )
        self.assertEqual(result.events[0].start_time, "7 PM")
        self.assertIsNone(result.events[0].end_time)
        self.assertEqual(result.events[0].second_start_time, "9:30 PM")

    def test_payload_maps_null_end_after_dual_start_clear(self):
        from c_admin.extraction import apply_dual_start_time_guard
        cleared = apply_dual_start_time_guard(
            PostExtraction(
                post_type="single",
                events=[mk_event(
                    event_name="X", start_time="7:00 PM", end_time="9:30 PM")],
            ),
            caption="7:00 PM 9:30 PM",
        )
        p = to_api_payload(
            cleared.events[0], shortcode="s", slide_index=0, ordinal=0,
            post_link="L", image_url="I")
        self.assertEqual(p["startTime"], "7:00 PM")
        self.assertIsNone(p["endTime"])
        self.assertEqual(p["secondStartTime"], "9:30 PM")

    def test_payload_keeps_explicit_second_start(self):
        p = to_api_payload(
            mk_event(
                event_name="R&B Christmas Jamz",
                start_time="6:00 PM",
                second_start_time="9:00 PM",
                end_time=None,
            ),
            shortcode="DhBsS5qmHTS", slide_index=1, ordinal=0,
            post_link="L", image_url="I")
        self.assertEqual(p["startTime"], "6:00 PM")
        self.assertEqual(p["secondStartTime"], "9:00 PM")
        self.assertIsNone(p["endTime"])


# Production repro 2026-12-27 / event 101187: vibew.losangeles posted a
# meme selfie (DgaR07wmzK7, "WAKE UP DIVA ITS GRATITUESDAY") and the
# extractor invented the monthly jam from the account bio, including a
# last-Sunday date the post never announced.
VIBEW_BIO = (
    "Monthly Open Soul/HipHop/Jazz Jam Session\n"
    "Last Sundays @generalleesla\n"
    "See u in January :*"
)
GRATITUESDAY_CAPTION = "wake up diva! it's #gratituesday 🧃"


def _vibew_bio_bleed_extraction():
    """The invented listing from event 101187, as the model returned it."""
    return PostExtraction(
        post_type="recurring",
        events=[mk_event(
            event_name="VIBEwLA Monthly Open Soul/HipHop/Jazz Jam Session",
            start_date="12-27-2026",
            venue="General Lee's",
            city="Los Angeles",
            recurrence="monthly",
            recurrence_ordinal="last",
            recurrence_weekday="sunday",
            metro="Los Angeles",
        )],
    )


class BioBleedPromptTests(TestCase):
    """Bio is supporting metadata. It must not invent an event or a date
    when the post itself is not an announcement (event 101187)."""

    def test_prompt_forbids_inventing_an_event_or_date_from_the_bio(self):
        from c_admin.extraction import PROMPT
        self.assertRegex(
            PROMPT,
            r"101187|DgaR07wmzK7|GRATITUESDAY|gratituesday",
            msg="prompt should cite the vibew meme / bio-bleed repro",
        )
        self.assertRegex(
            PROMPT,
            r"supporting metadata|bio is (only|strictly)|"
            r"Instagram bio is SUPPORTING",
            msg="prompt must say the bio is supporting metadata only",
        )
        self.assertRegex(
            PROMPT,
            r"never (use|invent).{0,80}bio|bio.{0,80}never|"
            r"cannot (invent|compute).{0,40}(event|date)|"
            r"do not (invent|compute).{0,60}(from )?(the )?bio",
            msg="prompt must forbid inventing an event or date from the bio",
        )
        self.assertRegex(
            PROMPT,
            r"is_event\s*=\s*false|is_event=false",
            msg="prompt must tell the model to set is_event=false",
        )
        self.assertRegex(
            PROMPT,
            r"meme|selfie|joke",
            msg="prompt should name meme / selfie non-event posts",
        )

    def test_prompt_still_allows_bio_venue_and_link_when_post_announces(self):
        from c_admin.extraction import PROMPT
        self.assertRegex(
            PROMPT,
            r"venue.{0,40}(address|city)|address.{0,40}city|"
            r"link[- ]in[- ]bio",
            msg="prompt must keep bio venue/address/city/link-in-bio uses",
        )
        self.assertRegex(
            PROMPT,
            r"when the post (itself )?(announces|is an event)|"
            r"only when.{0,40}(caption|flyer|image).{0,40}(event|announce)",
            msg="bio metadata is allowed only when the post announces an event",
        )


class BioBleedGuardTests(TestCase):
    """Deterministic backstop: if the model still copies the bio onto a
    non-event caption, hide the listing. Flyer posts that only needed the
    bio for venue or tickets still list."""

    def test_meme_post_invented_from_vibew_bio_is_not_an_event(self):
        from c_admin.extraction import apply_bio_bleed_guard
        result = apply_bio_bleed_guard(
            _vibew_bio_bleed_extraction(),
            caption=GRATITUESDAY_CAPTION,
            biography=VIBEW_BIO,
        )
        event = result.events[0]
        self.assertFalse(event.is_event)
        self.assertIsNone(event.recurrence)
        self.assertIsNone(event.recurrence_ordinal)
        self.assertIsNone(event.recurrence_weekday)

    def test_extract_events_applies_bio_bleed_guard(self):
        client = mock_openai(_vibew_bio_bleed_extraction())
        result = extract_events(
            client, ["http://meme.jpg"],
            caption=GRATITUESDAY_CAPTION,
            biography=VIBEW_BIO,
            post_date="2026-12-01T20:00:00.000Z",
        )
        self.assertFalse(result.events[0].is_event)

    def test_announced_jam_keeps_venue_and_ticket_link_from_bio(self):
        from c_admin.extraction import apply_bio_bleed_guard
        extraction = PostExtraction(
            post_type="single",
            events=[mk_event(
                event_name="Open Soul Jam Session",
                start_date="12-27-2026",
                start_time="7:00 PM",
                venue="General Lee's",
                address="Los Angeles",
                city="Los Angeles",
                ticket_link="https://example.com/jam-tickets",
                link_in_bio=True,
                metro="Los Angeles",
            )],
        )
        result = apply_bio_bleed_guard(
            extraction,
            caption="This Sunday 7pm — open jam. Tickets link in bio.",
            biography=VIBEW_BIO + "\nTickets https://example.com/jam-tickets",
        )
        event = result.events[0]
        self.assertTrue(event.is_event)
        self.assertEqual(event.venue, "General Lee's")
        self.assertEqual(event.city, "Los Angeles")
        self.assertEqual(event.ticket_link, "https://example.com/jam-tickets")
        self.assertEqual(event.start_date, "12-27-2026")

    def test_flyer_only_empty_caption_keeps_bio_assisted_venue(self):
        # Caption-less flyer posts are common. Empty caption is not proof
        # the image failed to announce the night, so the guard must leave
        # a bio-filled venue on a dated listing.
        from c_admin.extraction import apply_bio_bleed_guard
        extraction = PostExtraction(
            post_type="single",
            events=[mk_event(
                event_name="Open Soul Jam Session",
                start_date="12-27-2026",
                start_time="8:00 PM",
                venue="General Lee's",
                city="Los Angeles",
                metro="Los Angeles",
            )],
        )
        result = apply_bio_bleed_guard(
            extraction, caption="", biography=VIBEW_BIO)
        event = result.events[0]
        self.assertTrue(event.is_event)
        self.assertEqual(event.venue, "General Lee's")
        self.assertEqual(event.start_time, "8:00 PM")

    def test_series_caption_keeps_listing_when_title_matches_bio(self):
        from c_admin.extraction import apply_bio_bleed_guard
        extraction = PostExtraction(
            post_type="recurring",
            events=[mk_event(
                event_name="Monthly Open Soul/HipHop/Jazz Jam Session",
                start_date="12-27-2026",
                venue="General Lee's",
                recurrence="monthly",
                recurrence_ordinal="last",
                recurrence_weekday="sunday",
                metro="Los Angeles",
            )],
        )
        result = apply_bio_bleed_guard(
            extraction,
            caption="Last Sunday jam session at General Lee's — see you there",
            biography=VIBEW_BIO,
        )
        event = result.events[0]
        self.assertTrue(event.is_event)
        self.assertEqual(event.recurrence, "monthly")
        self.assertEqual(event.venue, "General Lee's")


def _payload_tags(payload):
    """Public chips: genres first, then offerings (same order as the site)."""
    tags = []
    for field in (payload.get("genres"), payload.get("offering")):
        if not field:
            continue
        for part in str(field).split(","):
            label = part.strip()
            if label:
                tags.append(label)
    return tags


def _has_free_tag(payload):
    return any(tag.lower() == "free" for tag in _payload_tags(payload))


class FreeEntryTagTests(TestCase):
    """Owner rule 2026-12-28: when the flyer or caption says the event itself
    costs nothing, always add a Free tag and save price Free. Whole word only,
    and free must mean free entry — not freefall, a free mind, Free your mind,
    or a prize such as a free tattoo. Do not invent Free from the account name.
    """

    def _payload(self, caption=None, poster=None, **event_fields):
        ev = mk_event(**event_fields)
        return to_api_payload(
            ev, shortcode="abc", slide_index=0, ordinal=0,
            post_link="L", image_url="I",
            caption=caption, poster=poster,
        )

    def test_free_circus_class_flyer_text_adds_tag_and_price(self):
        # Event 106778: flyer prints "Free Circus Class Pop Up". Price was
        # empty and no Free chip was stored.
        p = self._payload(
            event_name="Circus Pop-Up Class",
            offerings=["circus pop-up class"],
            caption="Free Circus Class Pop Up",
            price=None,
            genres=None,
        )
        self.assertTrue(_has_free_tag(p), p)
        self.assertEqual(p["price"], "Free")

    def test_visible_flyer_text_free_survives_when_model_drops_it(self):
        # Event 106778: the flyer prints Free, the caption for that class
        # does not, and the model can leave price, name, and offerings
        # without the word. The kept flyer words still have to grab Free.
        p = self._payload(
            event_name="Circus Pop-Up Class",
            offerings=["circus pop-up class"],
            genres=None,
            price=None,
            flyer_text="Free Circus Class Pop Up",
            caption="Tue 12/29 circus pop-up class @dancespacela",
            poster="la_freebies",
        )
        self.assertTrue(_has_free_tag(p), p)
        self.assertEqual(p["price"], "Free")
        self.assertNotIn("flyer_text", p)

    def test_one_line_flyer_text_catches_free_circus_class_mid_line(self):
        # The circus slide prints DEC 29, then Free, then Circus Class, then
        # Pop Up. If those words come back as one line, Free is not first.
        # Name, price, offerings, and caption all omit Free.
        flyer_text = (
            "DEC 29 Free Circus Class Pop Up CIRCUS POP-UP CLASS "
            "aerial circus experience featuring silks and lyra "
            "(kids and adults) 8250 w 3rd st, beverly grove | 4:30-6:30 pm"
        )
        caption = "Tue 12/29 circus pop-up class @dancespacela"
        self.assertFalse(flyer_text.lower().startswith("free"))
        self.assertNotIn("free", "Circus Pop-Up Class".lower())
        self.assertNotIn("free", "circus pop-up class")
        self.assertNotIn("free", caption.lower())
        p = self._payload(
            event_name="Circus Pop-Up Class",
            offerings=["circus pop-up class"],
            genres=None,
            price=None,
            flyer_text=flyer_text,
            caption=caption,
            poster="la_freebies",
        )
        self.assertTrue(_has_free_tag(p), p)
        self.assertEqual(p["price"], "Free")

    def test_free_jazz_alone_does_not_add_tag_or_price(self):
        # "free jazz" is a style, not a statement that the event costs nothing.
        p = self._payload(
            event_name="Sunday Session",
            genres="jazz",
            offerings=["live set"],
            flyer_text="free jazz",
            caption="doors at 8",
            price=None,
        )
        self.assertFalse(_has_free_tag(p), p)
        self.assertIsNone(p["price"])

    def test_visible_flyer_exclusions_do_not_add_free(self):
        for flyer_text in (
            "freefall into the weekend",
            "come with a free mind",
            "Free your mind",
            "WINNER GETS A FREE TATTOO",
            "DEC 29 freefall into the weekend",
            "DEC 29 come with a free mind",
            "DEC 29 Free your mind Pop Up",
            "DEC 29 WINNER GETS A FREE TATTOO",
        ):
            p = self._payload(
                event_name="Talent Show",
                flyer_text=flyer_text,
                caption="doors at 8",
                price=None,
            )
            self.assertFalse(_has_free_tag(p), flyer_text)
            self.assertIsNone(p["price"], flyer_text)

    def test_free_entry_adds_tag_and_price(self):
        p = self._payload(
            event_name="Disco Delirio",
            caption="free entry tonight",
            price=None,
        )
        self.assertTrue(_has_free_tag(p), p)
        self.assertEqual(p["price"], "Free")

    def test_freefall_does_not_match(self):
        p = self._payload(
            event_name="Freefall Night",
            caption="freefall into the weekend",
            price=None,
            genres="techno",
        )
        self.assertFalse(_has_free_tag(p), p)
        self.assertIsNone(p["price"])

    def test_a_free_mind_does_not_match(self):
        p = self._payload(
            event_name="Open Studio",
            caption="come with a free mind",
            price=None,
        )
        self.assertFalse(_has_free_tag(p), p)
        self.assertIsNone(p["price"])

    def test_free_your_mind_does_not_match(self):
        p = self._payload(
            event_name="Sunday Session",
            caption="Free your mind and dance",
            price=None,
        )
        self.assertFalse(_has_free_tag(p), p)
        self.assertIsNone(p["price"])

    def test_free_tattoo_prize_does_not_match(self):
        # Event 106792: "WINNER GETS A FREE TATTOO" is a prize, not free entry.
        p = self._payload(
            event_name="Talent Show",
            caption="WINNER GETS A FREE TATTOO",
            price=None,
        )
        self.assertFalse(_has_free_tag(p), p)
        self.assertIsNone(p["price"])

    def test_account_name_alone_does_not_invent_free(self):
        p = self._payload(
            event_name="Circus Pop-Up Class",
            caption="Tue 12/29 circus pop-up class",
            poster="la_freebies",
            price=None,
        )
        self.assertFalse(_has_free_tag(p), p)
        self.assertIsNone(p["price"])

    def test_empty_price_becomes_free_when_event_is_free(self):
        p = self._payload(
            event_name="Circus Pop-Up Class",
            caption="Free Circus Class Pop Up",
            price="",
        )
        self.assertEqual(p["price"], "Free")
        self.assertTrue(_has_free_tag(p), p)

    def test_existing_paid_price_is_not_overwritten(self):
        p = self._payload(
            event_name="Paid Night",
            caption="Free Circus Class Pop Up",
            price="$20",
            genres="house",
        )
        self.assertEqual(p["price"], "$20")

    def test_free_tag_does_not_drop_existing_genres(self):
        # Offerings are uncapped, so Free can land there without spending a
        # genre slot.
        p = self._payload(
            event_name="Circus Pop-Up Class",
            caption="Free Circus Class Pop Up",
            genres="house, techno, garage",
            offerings=["silks"],
            price=None,
        )
        self.assertEqual(p["genres"], "house, techno, garage")
        self.assertTrue(_has_free_tag(p), p)
        self.assertIn("silks", (p["offering"] or "").lower())

    def test_model_price_free_still_gets_the_tag(self):
        # Flyer text may only survive as the model's price. Still add the tag.
        p = self._payload(
            event_name="Circus Pop-Up Class",
            caption="circus pop-up class",
            price="Free",
        )
        self.assertTrue(_has_free_tag(p), p)
        self.assertEqual(p["price"], "Free")

    def test_roundup_caption_free_on_another_event_does_not_tag_this_one(self):
        # Same la_freebies post as 106778 also listed free bus rides. A
        # shared caption must not mark every event in the roundup Free.
        from c_admin.extraction import PostExtraction
        from c_admin.post_ingest import build_payloads

        extraction = PostExtraction(
            post_type="roundup",
            events=[
                mk_event(
                    event_name="Circus Pop-Up Class",
                    offerings=["circus pop-up class"],
                    source_slide_index=0,
                    price=None,
                ),
                mk_event(
                    event_name="Gallery Talk",
                    source_slide_index=1,
                    price="$15",
                ),
            ],
        )
        payloads = build_payloads(
            extraction,
            shortcode="roundfree",
            post_link="L",
            slide_urls=["http://img/0.jpg", "http://img/1.jpg"],
            caption=(
                "Tue 12/29 circus pop-up class\n"
                "Wed 12/30 free bus and train rides\n"
                "Thu gallery talk $15"
            ),
            poster="la_freebies",
        )
        by_name = {p["name"]: p for p in payloads}
        self.assertFalse(_has_free_tag(by_name["Circus Pop-Up Class"]))
        self.assertIsNone(by_name["Circus Pop-Up Class"]["price"])
        self.assertFalse(_has_free_tag(by_name["Gallery Talk"]))
        self.assertEqual(by_name["Gallery Talk"]["price"], "$15")

    def test_prompt_says_free_means_the_event_costs_nothing(self):
        from c_admin.extraction import build_messages
        text = build_messages(
            ["http://img/1.jpg"], "lineup tonight", "", "")[-1]["content"][0]["text"]
        self.assertRegex(text, r"\bFree\b", msg="prompt must name the Free tag")
        self.assertRegex(
            text,
            r"free entry|costs nothing|event itself is free",
            msg="prompt must tie Free to free entry, not any use of the word",
        )
        self.assertRegex(
            text,
            r"freefall|free mind|Free your mind|free tattoo",
            msg="prompt must reject non-cost uses of free",
        )
        self.assertRegex(
            text,
            r"flyer_text",
            msg="prompt must ask the model to keep the flyer words it read",
        )
