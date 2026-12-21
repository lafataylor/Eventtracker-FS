"""Offline tests for Apify post-shape handling (Ticket 2, phase C).

The manual add-by-URL bug was that only `displayUrl` was read, so a carousel
could never yield more than one event. These pin down every payload shape the
actor returns — no network, no API spend.

Run: python manage.py test c_admin.test_post_ingest
"""

from django.test import SimpleTestCase

from c_admin.extraction import PostExtraction
from c_admin.post_ingest import (build_payloads, mirror_slides, post_shortcode,
                                 shortcode_from_url, slide_image_urls,
                                 split_child_shortcode)
from c_admin.test_extraction import mk_event


class SlideUrlTests(SimpleTestCase):
    def test_sidecar_childposts_preferred(self):
        post = {
            "type": "Sidecar",
            "displayUrl": "cover.jpg",
            "childPosts": [{"displayUrl": "s0.jpg"}, {"displayUrl": "s1.jpg"},
                           {"displayUrl": "s2.jpg"}],
            "images": ["ignored.jpg"],
        }
        self.assertEqual(slide_image_urls(post), ["s0.jpg", "s1.jpg", "s2.jpg"])

    def test_sidecar_images_fallback(self):
        post = {"type": "Sidecar", "images": ["a.jpg", "b.jpg"], "displayUrl": "c.jpg"}
        self.assertEqual(slide_image_urls(post), ["a.jpg", "b.jpg"])

    def test_images_as_dicts(self):
        post = {"type": "Sidecar", "images": [{"url": "a.jpg"}, {"displayUrl": "b.jpg"}]}
        self.assertEqual(slide_image_urls(post), ["a.jpg", "b.jpg"])

    def test_single_image_post(self):
        # The old code's ONLY case — must still work.
        self.assertEqual(slide_image_urls({"type": "Image", "displayUrl": "one.jpg"}),
                         ["one.jpg"])

    def test_malformed_carousel_falls_back_to_display_url(self):
        post = {"type": "Sidecar", "childPosts": [{}], "images": [], "displayUrl": "d.jpg"}
        self.assertEqual(slide_image_urls(post), ["d.jpg"])

    def test_duplicates_removed_order_preserved(self):
        post = {"images": ["a.jpg", "b.jpg", "a.jpg", "c.jpg"]}
        self.assertEqual(slide_image_urls(post), ["a.jpg", "b.jpg", "c.jpg"])

    def test_empty_and_garbage(self):
        self.assertEqual(slide_image_urls({}), [])
        self.assertEqual(slide_image_urls(None), [])

    def test_shortcode_key_spellings(self):
        self.assertEqual(post_shortcode({"shortCode": "A"}), "A")
        self.assertEqual(post_shortcode({"shortcode": "B"}), "B")
        self.assertIsNone(post_shortcode({}))


class SplitChildShortcodeTests(SimpleTestCase):
    """The batch path keys images as "{shortcode}__{idx}"; parsing it back is
    what lets the nightly scraper upsert instead of re-inserting."""

    def test_carousel_slide(self):
        self.assertEqual(split_child_shortcode("DDz_j5Cpz9s__3"), ("DDz_j5Cpz9s", 3))
        self.assertEqual(split_child_shortcode("abc__0"), ("abc", 0))

    def test_single_image_post_has_no_slide(self):
        self.assertEqual(split_child_shortcode("DDz_j5Cpz9s"), ("DDz_j5Cpz9s", None))

    def test_shortcode_containing_double_underscore(self):
        # Real production shortcodes contain "__" (e.g. DC2LX__qOJ3). Only a
        # trailing all-digit segment is a slide index — otherwise the audit's
        # "72 slide markers" false positive repeats here.
        self.assertEqual(split_child_shortcode("DC2LX__qOJ3"), ("DC2LX__qOJ3", None))
        self.assertEqual(split_child_shortcode("DF__sAxRaTs"), ("DF__sAxRaTs", None))
        # ...and that same shortcode WITH a slide still parses correctly
        self.assertEqual(split_child_shortcode("DC2LX__qOJ3__5"), ("DC2LX__qOJ3", 5))

    def test_story_key(self):
        self.assertEqual(split_child_shortcode("story_12345"), ("story_12345", None))

    def test_empty(self):
        self.assertEqual(split_child_shortcode(None), (None, None))
        self.assertEqual(split_child_shortcode(""), (None, None))


class ShortcodeFromUrlTests(SimpleTestCase):
    def test_plain_post_url(self):
        self.assertEqual(
            shortcode_from_url("https://www.instagram.com/p/DDz_j5Cpz9s/"),
            "DDz_j5Cpz9s")

    def test_share_link_query_string_stripped(self):
        # A naive split('/') would fold "?igsh=..." into the shortcode, giving a
        # different source_key on every paste and defeating the upsert.
        self.assertEqual(
            shortcode_from_url("https://www.instagram.com/p/DDz_j5Cpz9s/?igsh=MXY123=="),
            "DDz_j5Cpz9s")

    def test_reel_and_tv(self):
        self.assertEqual(shortcode_from_url("https://instagram.com/reel/ABC123/"), "ABC123")
        self.assertEqual(shortcode_from_url("https://instagram.com/tv/XYZ789/"), "XYZ789")

    def test_story_url(self):
        self.assertEqual(
            shortcode_from_url("https://www.instagram.com/stories/venue/3881994638587956331/"),
            "story_3881994638587956331")

    def test_no_shortcode(self):
        self.assertIsNone(shortcode_from_url("https://instagram.com/someuser/"))
        self.assertIsNone(shortcode_from_url(None))

    def test_matches_migration_backfill(self):
        # Must agree with migration 0010's POST_RE, or a URL parsed here would
        # produce a different shortcode than the backfilled rows.
        from event.migrations import __name__ as _  # noqa: F401
        import importlib
        mod = importlib.import_module('event.migrations.0010_backfill_shortcode'
                                      .replace('0010', '0010'))
        url = "https://www.instagram.com/p/DDz_j5Cpz9s/"
        self.assertEqual(mod.extract_shortcode(url), shortcode_from_url(url))


class MirrorSlideTests(SimpleTestCase):
    def test_all_slides_mirrored(self):
        seen = []
        mirrored, real_indexes = mirror_slides(
            ["u0", "u1", "u2"], exec_id="-1", user="acct", output_file_path="p",
            downloader=lambda url, path: seen.append(url),
            uploader=lambda e, u, f, p, link: f"http://hosted/{link}")
        self.assertEqual(seen, ["u0", "u1", "u2"])
        self.assertEqual(mirrored,
                         ["http://hosted/u0", "http://hosted/u1", "http://hosted/u2"])
        self.assertEqual(real_indexes, [0, 1, 2])

    def test_one_bad_slide_does_not_kill_the_post_and_indexes_stay_real(self):
        def flaky(url, path):
            if url == "u1":
                raise IOError("CDN hiccup")
        mirrored, real_indexes = mirror_slides(
            ["u0", "u1", "u2"], exec_id="-1", user="a", output_file_path="p",
            downloader=flaky, uploader=lambda e, u, f, p, link: f"http://h/{link}")
        self.assertEqual(mirrored, ["http://h/u0", "http://h/u2"])
        # The surviving slides keep their ORIGINAL numbers — this is what lets
        # callers remap the model's shown-index back before building source_key.
        self.assertEqual(real_indexes, [0, 2])

    def test_error_body_from_uploader_is_rejected(self):
        # saveImage returns the HTTP response body, truthy even for an error
        # page. A non-URL return must be skipped, not treated as a hosted URL.
        def uploader(e, u, f, p, link):
            return "Error: could not handle the request" if link == "u1" else f"http://h/{link}"
        mirrored, real_indexes = mirror_slides(
            ["u0", "u1", "u2"], exec_id="-1", user="a", output_file_path="p",
            downloader=lambda u, p: None, uploader=uploader)
        self.assertEqual(mirrored, ["http://h/u0", "http://h/u2"])
        self.assertEqual(real_indexes, [0, 2])

    def test_carousel_capped_at_20(self):
        mirrored, _ = mirror_slides(
            [f"u{i}" for i in range(30)], exec_id="-1", user="a",
            output_file_path="p", downloader=lambda u, p: None,
            uploader=lambda e, u, f, p, link: f"http://x/{link}")
        self.assertEqual(len(mirrored), 20)


class BuildPayloadTests(SimpleTestCase):
    def test_each_event_gets_its_own_slide_image(self):
        # Slide 0 is the cover on a multi-event roundup (2026-12-12) and is
        # not an event image. These two flyers sit on later slides.
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="A", source_slide_index=1),
            mk_event(event_name="B", source_slide_index=2)])
        payloads = build_payloads(
            extraction, shortcode="abc", post_link="L",
            slide_urls=["i0", "i1", "i2"], for_location="Mexico City")
        self.assertEqual(len(payloads), 2)
        self.assertEqual(payloads[0]["orig_thumb"], "i1")
        self.assertEqual(payloads[1]["orig_thumb"], "i2")
        self.assertEqual(payloads[0]["sourceSlideIndex"], 1)
        self.assertEqual(payloads[1]["sourceSlideIndex"], 2)
        self.assertEqual(payloads[0]["shortcode"], "abc")
        self.assertEqual(payloads[0]["forLocation"], "Mexico City")

    def test_roundup_shift_bug_wires_thumb_from_claimed_index(self):
        # LAF-187 / DgWEe8mI4Ez: model skipped Geller (slide 13) and assigned
        # Santa Cruise→13 and Drum Circle→14 (true flyers are 14 and 15).
        # build_payloads must stay index-faithful (LAF-119); the extraction
        # message labels + prompt stop the wrong claim. This locks the cascade
        # shape so a future "helpful" zip-by-order remap cannot land.
        urls = [f"DgWEe8mI4Ez__{i}.jpg" for i in range(16)]
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Santa Cruise", source_slide_index=13,
                     venue="Santa Monica City Hall"),
            mk_event(event_name="Drum Circle Gathering", source_slide_index=14)])
        payloads = build_payloads(
            extraction, shortcode="DgWEe8mI4Ez", post_link="L", slide_urls=urls)
        self.assertEqual(
            [(p["name"], p["sourceSlideIndex"], p["orig_thumb"]) for p in payloads],
            [("Santa Cruise", 13, "DgWEe8mI4Ez__13.jpg"),
             ("Drum Circle Gathering", 14, "DgWEe8mI4Ez__14.jpg")])
        # Correct claims (after labeled extraction) bind the true flyers.
        fixed = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="public sounds", source_slide_index=13),
            mk_event(event_name="Santa Cruise", source_slide_index=14,
                     venue="Santa Monica City Hall"),
            mk_event(event_name="Drum Circle Gathering", source_slide_index=15)])
        fixed_payloads = build_payloads(
            fixed, shortcode="DgWEe8mI4Ez", post_link="L", slide_urls=urls)
        self.assertEqual(
            [(p["name"], p["sourceSlideIndex"], p["orig_thumb"])
             for p in fixed_payloads],
            [("public sounds", 13, "DgWEe8mI4Ez__13.jpg"),
             ("Santa Cruise", 14, "DgWEe8mI4Ez__14.jpg"),
             ("Drum Circle Gathering", 15, "DgWEe8mI4Ez__15.jpg")])

    def test_out_of_range_slide_is_dropped(self):
        # 2026-12-01 LAF-119: falling back to slide_urls[0] put the wrong
        # flyer on the event. Out-of-range indices are rejected instead.
        extraction = PostExtraction(post_type="single", events=[
            mk_event(event_name="A", source_slide_index=9)])
        payloads = build_payloads(extraction, shortcode="abc", post_link="L",
                                  slide_urls=["only.jpg"])
        self.assertEqual(payloads, [])

    def test_negative_slide_is_dropped(self):
        extraction = PostExtraction(post_type="single", events=[
            mk_event(event_name="A", source_slide_index=-1)])
        payloads = build_payloads(extraction, shortcode="abc", post_link="L",
                                  slide_urls=["i0", "i1"])
        self.assertEqual(payloads, [])

    def test_oor_sibling_does_not_steal_valid_event(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Good", source_slide_index=1),
            mk_event(event_name="Bad", source_slide_index=99)])
        payloads = build_payloads(extraction, shortcode="abc", post_link="L",
                                  slide_urls=["i0", "i1"])
        self.assertEqual(len(payloads), 1)
        self.assertEqual(payloads[0]["name"], "Good")
        self.assertEqual(payloads[0]["orig_thumb"], "i1")
        self.assertEqual(payloads[0]["sourceSlideIndex"], 1)

    def test_duplicate_slide_indices_are_allowed(self):
        # Multi-event on one real flyer (and recurring expansion) legitimately
        # share a source_slide_index; both keep that slide's thumb. A true
        # cover on slide 0 is cleared earlier by the slide guard, not here.
        # Verification may split a false share before payloads are built.
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="A", source_slide_index=1),
            mk_event(event_name="B", source_slide_index=1)])
        payloads = build_payloads(extraction, shortcode="abc", post_link="L",
                                  slide_urls=["i0", "i1", "i2"])
        self.assertEqual(len(payloads), 2)
        self.assertEqual([p["orig_thumb"] for p in payloads], ["i1", "i1"])

    def test_null_slide_still_uses_first_image(self):
        extraction = PostExtraction(post_type="single", events=[
            mk_event(event_name="Solo", source_slide_index=None)])
        payloads = build_payloads(extraction, shortcode="abc", post_link="L",
                                  slide_urls=["only.jpg"])
        self.assertEqual(len(payloads), 1)
        self.assertEqual(payloads[0]["orig_thumb"], "only.jpg")

    def test_no_images_does_not_crash(self):
        extraction = PostExtraction(post_type="single", events=[mk_event()])
        payloads = build_payloads(extraction, shortcode="abc", post_link="L",
                                  slide_urls=[])
        self.assertIsNone(payloads[0]["orig_thumb"])


class ContentIdentityTests(SimpleTestCase):
    """Multi-event posts must key each event on WHAT it is, not WHERE the
    extractor listed it. Replays the 2026-08-27 incident: re-extracting a
    roundup returned a subset, reordered, on a different slide, and the
    positional key made a different event overwrite an existing row."""

    def _payloads(self, events):
        return build_payloads(PostExtraction(post_type="roundup", events=events),
                              shortcode="RENATE", post_link="L",
                              slide_urls=["s0", "s1"])

    def test_multi_event_post_gets_content_keys(self):
        p = self._payloads([
            mk_event(event_name="GARDEN hosted by Remoto Rec", start_date="08-26-2026", source_slide_index=0),
            mk_event(event_name="GREEN hosted by Remoto Rec", start_date="08-26-2026", source_slide_index=0)])
        self.assertTrue(p[0]["source_key"].startswith("RENATE__e"))
        self.assertNotEqual(p[0]["source_key"], p[1]["source_key"])

    def test_reordered_subset_on_other_slide_keeps_same_keys(self):
        run1 = self._payloads([
            mk_event(event_name="GARDEN hosted by Remoto Rec", start_date="08-26-2026", source_slide_index=0),
            mk_event(event_name="GREEN hosted by Remoto Rec", start_date="08-26-2026", source_slide_index=0),
            mk_event(event_name="RED hosted by Franz Scala", start_date="08-28-2026", source_slide_index=0)])
        run2 = self._payloads([                      # subset, reversed, slide 1
            mk_event(event_name="red hosted by FRANZ SCALA", start_date="08-28-2026", source_slide_index=1),
            mk_event(event_name="Garden hosted by Remoto Rec", start_date="08-26-2026", source_slide_index=1)])
        keys1 = {x["name"].lower(): x["source_key"] for x in run1}
        keys2 = {x["name"].lower(): x["source_key"] for x in run2}
        self.assertEqual(keys2["red hosted by franz scala"], keys1["red hosted by franz scala"])
        self.assertEqual(keys2["garden hosted by remoto rec"], keys1["garden hosted by remoto rec"])

    def test_same_title_different_dates_are_different_events(self):
        p = self._payloads([
            mk_event(event_name="Klubnacht", start_date="08-27-2026"),
            mk_event(event_name="Klubnacht", start_date="08-28-2026")])
        self.assertNotEqual(p[0]["source_key"], p[1]["source_key"])

    def test_nameless_event_in_multi_post_keeps_positional_identity(self):
        p = self._payloads([
            mk_event(event_name="Named", start_date="08-27-2026", source_slide_index=0),
            mk_event(event_name=None, source_slide_index=0)])
        self.assertNotIn("source_key", p[1])          # server derives __0__1
        self.assertEqual(p[1]["sourceOrdinal"], 1)

    def test_single_recurring_series_stays_positional_seed_only(self):
        # 2026-12-10: expand keeps the seed only (no clone chain). Positional
        # key for a single recurring seed stays stable (ordinal 0).
        p = build_payloads(PostExtraction(post_type="recurring", events=[
            mk_event(event_name="Klubnacht", start_date="08-27-2026",
                     recurrence="weekly", recurrence_until="09-10-2026")]),
            shortcode="abc", post_link="L", slide_urls=["s0"])
        self.assertEqual(len(p), 1)
        self.assertNotIn("source_key", p[0])
        self.assertEqual(p[0]["sourceOrdinal"], 0)
        self.assertEqual(p[0]["startDate"], "08-27-2026")

    def test_recurring_series_inside_a_roundup_keeps_seed_positional(self):
        # A roundup holding one recurring series plus one distinct event: the
        # series seed keeps a positional key; the distinct event gets a
        # content key. No clone nights.
        p = self._payloads([
            mk_event(event_name="Weekly Jam", start_date="08-27-2026",
                     recurrence="weekly", recurrence_until="09-10-2026"),
            mk_event(event_name="One Off Gala", start_date="08-30-2026")])
        series = [x for x in p if x["name"] == "Weekly Jam"]
        gala = [x for x in p if x["name"] == "One Off Gala"]
        self.assertEqual(len(series), 1)
        self.assertNotIn("source_key", series[0])
        self.assertEqual(series[0]["sourceOrdinal"], 0)
        self.assertEqual(len(gala), 1)
        self.assertTrue(gala[0]["source_key"].startswith("RENATE__e"))

    def test_same_name_same_date_different_time_are_distinct(self):
        p = self._payloads([
            mk_event(event_name="Late Set", start_date="08-27-2026", start_time="10:00 PM"),
            mk_event(event_name="Late Set", start_date="08-27-2026", start_time="2:00 AM")])
        self.assertNotEqual(p[0]["source_key"], p[1]["source_key"])

    def test_single_event_post_stays_positional(self):
        p = build_payloads(PostExtraction(post_type="single", events=[
            mk_event(event_name="Only one", start_date="08-27-2026")]),
            shortcode="abc", post_link="L", slide_urls=["s0"])
        self.assertNotIn("source_key", p[0])
        self.assertEqual(p[0]["sourceOrdinal"], 0)


class ServedMetroFilterTests(SimpleTestCase):
    """Owner rule (2026-09-01): "when one post grabs events from a whole tour
    with other cities I would like to just drop them unless they are cities
    that are currently on my list", i.e. Berlin, Bali, LA, Mexico City.

    The filter acts ONLY on an explicit OTHER. Deciding on the city string was
    measured against 14 days of production rows and would have deleted ~146
    real events whose city is a neighbourhood, so everything else is kept."""

    def _payloads(self, events):
        return build_payloads(
            PostExtraction(post_type="roundup", events=events),
            shortcode="TOUR", post_link="https://insta/p/TOUR/",
            slide_urls=["s0.jpg"])

    def test_tour_drops_only_the_other_metro_stops(self):
        p = self._payloads([
            mk_event(event_name="Berlin show", city="Berlin", metro="Berlin"),
            mk_event(event_name="Hamburg show", city="Hamburg", metro="OTHER"),
            mk_event(event_name="London show", city="London", metro="OTHER"),
        ])
        self.assertEqual([x["name"] for x in p], ["Berlin show"])

    def test_neighbourhoods_are_kept(self):
        # the ~146-events-per-fortnight regression this design exists to avoid
        p = self._payloads([
            mk_event(event_name="Roma Norte party", city="Roma Norte",
                     metro="Mexico City"),
            mk_event(event_name="Neukoelln rave", city="Neukoelln",
                     metro="Berlin"),
            mk_event(event_name="Seminyak beach", city="Seminyak", metro="Bali"),
            mk_event(event_name="DTLA gig", city="DTLA", metro="Los Angeles"),
        ])
        self.assertEqual(len(p), 4)

    def test_unknown_metro_is_kept(self):
        p = self._payloads([mk_event(event_name="No location given",
                                     metro="UNKNOWN")])
        self.assertEqual(len(p), 1)

    def test_non_event_payload_is_never_dropped(self):
        # non-events mark the post processed; dropping them re-bills OpenAI
        p = self._payloads([mk_event(is_event=False, event_name="promo flyer",
                                     city="Paris", metro="OTHER")])
        self.assertEqual(len(p), 1)

    def test_surviving_rows_keep_their_source_keys(self):
        events = [
            mk_event(event_name="Berlin show", start_date="09-10-2026",
                     metro="Berlin"),
            mk_event(event_name="Hamburg show", start_date="09-11-2026",
                     metro="OTHER"),
            mk_event(event_name="Bali show", start_date="09-12-2026",
                     metro="Bali"),
        ]
        filtered = self._payloads(events)
        # same keys as if nothing had been dropped: ordinals are assigned
        # before the filter runs
        unfiltered = self._payloads(
            [mk_event(event_name=e.event_name, start_date=e.start_date,
                      metro="UNKNOWN") for e in events])
        keys = {x["name"]: x.get("source_key") for x in unfiltered}
        for row in filtered:
            self.assertEqual(row.get("source_key"), keys[row["name"]])

    # Validation on 2026-09-05 against the real model: a Uluwatu post came back
    # metro=OTHER although the prompt lists Uluwatu under Bali. The safety net
    # below keeps any OTHER row whose city/state names a known served area.
    def test_other_with_a_known_served_area_is_kept(self):
        p = self._payloads([
            mk_event(event_name="Motel Mexicola Uluwatu Grand Opening",
                     city="Uluwatu", metro="OTHER"),
            mk_event(event_name="Rave", city="Neukölln", metro="OTHER"),
            mk_event(event_name="Dinner", city="Colonia Roma Norte",
                     metro="OTHER"),
            mk_event(event_name="Beach day", city=None, state="Bali",
                     metro="OTHER"),
            mk_event(event_name="Show", city="Highland Park, Los Angeles",
                     metro="OTHER"),
        ])
        self.assertEqual(len(p), 5)

    def test_other_with_an_unknown_place_still_drops(self):
        # The "No city" case that used to live here asserted the opposite and
        # was wrong: production showed on 2026-09-08 that a metro=OTHER with
        # no location is a broken verdict, not a foreign event. It now has its
        # own test, test_other_without_any_location_is_kept.
        p = self._payloads([
            mk_event(event_name="Hamburg show", city="Hamburg", metro="OTHER"),
            # "la" is an alias only as the whole string, never inside "La Paz"
            mk_event(event_name="La Paz show", city="La Paz", metro="OTHER"),
            mk_event(event_name="Kept", city="Kreuzberg", metro="OTHER"),
        ])
        self.assertEqual([x["name"] for x in p], ["Kept"])

    def test_desert_venues_the_la_accounts_programme_are_kept(self):
        # Found on the filter's first production night (2026-09-07): a
        # Pioneertown show was dropped, though the site has carried 78 events
        # from there, all tagged for the Los Angeles page. Pending the owner's
        # scope call, they stay - a dropped post is never offered again.
        p = self._payloads([
            mk_event(event_name="Arlo Parks with Baird", city="Pioneertown",
                     metro="OTHER"),
            mk_event(event_name="Desert show", city="Joshua Tree",
                     metro="OTHER"),
        ])
        self.assertEqual(len(p), 2)

    def test_other_without_any_location_is_kept(self):
        # 2026-09-08: a holzmarkt_25 roundup (a Berlin venue) came back with
        # metro=OTHER and no city on every row, so all seven real Berlin
        # events were dropped and the post yielded nothing. An OTHER with no
        # location contradicts the prompt, which says answer UNKNOWN when the
        # location is absent, and nothing in the row can corroborate it.
        p = self._payloads([
            mk_event(event_name="SPREEMARKT X GEORGIAN CULTURE", city=None,
                     metro="OTHER"),
            mk_event(event_name="10 Jahre Jubilaeumskonzert", city=None,
                     state=None, metro="OTHER"),
        ])
        self.assertEqual(len(p), 2)

    def test_other_with_a_placeholder_location_is_kept(self):
        # Same loss as the holzmarkt_25 incident, one step removed: these are
        # truthy strings, so the "no location" guard let them through to the
        # drop, but none of them names a place. The city field is free text
        # from the model, which writes these when a flyer omits the venue.
        for placeholder in ("TBA", "tbd", "N/A", "Unknown", "none", "-", "  "):
            p = self._payloads([
                mk_event(event_name=f"gig ({placeholder})", city=placeholder,
                         metro="OTHER"),
            ])
            self.assertEqual(len(p), 1, f"dropped on city={placeholder!r}")

    def test_other_with_a_city_still_drops(self):
        # The case the filter exists for is unaffected: tour stops name their
        # cities, and those keep dropping.
        p = self._payloads([
            mk_event(event_name="HOER ON TOUR - Melbourne", city="Melbourne",
                     metro="OTHER"),
            mk_event(event_name="Kept", city="Kreuzberg", metro="OTHER"),
        ])
        self.assertEqual([x["name"] for x in p], ["Kept"])

    def test_other_with_only_a_state_still_drops(self):
        p = self._payloads([
            mk_event(event_name="Somewhere in Bavaria", city=None,
                     state="Bavaria", metro="OTHER"),
        ])
        self.assertEqual(p, [])

    def test_served_metro_for_matching_rules(self):
        from c_admin.post_ingest import served_metro_for
        self.assertEqual(served_metro_for("Uluwatu"), "Bali")
        self.assertEqual(served_metro_for("uluwatu, bali"), "Bali")
        self.assertEqual(served_metro_for("Neukölln"), "Berlin")
        self.assertEqual(served_metro_for("CDMX"), "Mexico City")
        self.assertEqual(served_metro_for("LA"), "Los Angeles")
        self.assertIsNone(served_metro_for("La Paz"))
        self.assertIsNone(served_metro_for("Hamburg"))
        self.assertIsNone(served_metro_for(None))
        self.assertIsNone(served_metro_for("   "))


class NoDateNoListingTests(SimpleTestCase):
    """Owner rule (2026-09-18): "if something doesn't have a start or end
    date, it should not make it through, this is a new problem". It was new:
    the old scraper refused to save an event missing 11 or more fields, so a
    row with nothing but a picture never existed; the structured path saved
    75 such rows as events in two weeks. An extracted event with neither
    date is now stored as not-an-event: never on the site, never in the
    admin list, still in the database (and purged after 90 days) in case the
    post is re-read."""

    def _payloads(self, events, post_type="single"):
        return build_payloads(PostExtraction(post_type=post_type, events=events),
                              shortcode="NODATE", post_link="L", slide_urls=["s0"])

    def test_an_event_with_no_dates_is_stored_as_not_an_event(self):
        p = self._payloads([mk_event(event_name="Mystery Night", start_date=None, end_date=None)])
        self.assertEqual(len(p), 1)
        self.assertFalse(p[0]["isEvent"])

    def test_a_picture_only_row_is_stored_as_not_an_event(self):
        p = self._payloads([mk_event(event_name=None, artists=[], start_date=None)])
        self.assertFalse(p[0]["isEvent"])

    def test_a_dated_event_is_untouched(self):
        p = self._payloads([mk_event(event_name="Dated", start_date="10-02-2026")])
        self.assertTrue(p[0]["isEvent"])

    def test_an_end_date_alone_is_enough(self):
        p = self._payloads([mk_event(event_name="Ends", start_date=None, end_date="10-02-2026")])
        self.assertTrue(p[0]["isEvent"])

    def test_a_roundup_keeps_its_dated_events_and_hides_the_undated_one(self):
        p = self._payloads([mk_event(event_name="A", start_date="10-02-2026", source_slide_index=0),
                            mk_event(event_name="B", start_date=None, source_slide_index=0)],
                           post_type="roundup")
        by_name = {x["name"]: x["isEvent"] for x in p}
        self.assertEqual(by_name, {"A": True, "B": False})

    def test_the_row_still_carries_its_key_so_a_rescrape_updates_it(self):
        # Hidden, not dropped: the payload must still reach the server so the
        # post counts as processed and is not re-billed every night.
        p = self._payloads([mk_event(event_name="Mystery Night", start_date=None)])
        self.assertTrue(p[0].get("shortcode"))

    def test_jan1_sentinel_is_stored_as_not_an_event(self):
        # Same owner undated rule: Jan 1 is the extractor's "could not read a
        # date" fallback (event.dedupe.is_sentinel_date; 3,319 prod rows), not
        # a real night. Treat it like a missing date so it never lists.
        p = self._payloads([mk_event(
            event_name="Fallback Night", start_date="01-01-2026",
            end_date=None, start_time=None)])
        self.assertEqual(len(p), 1)
        self.assertFalse(p[0]["isEvent"])

    def test_jiji_brand_monthly_jan1_seed_does_not_list(self):
        # Regression for https://lafaslist.com/event/share/82441/ (DdRsXcNmuXI):
        # a Velour brand feature (no flyer date/time) became a monthly series
        # seeded on Jan 1 and expanded into public cards. Seed must stay a
        # single hidden non-event — no Dec/Feb clones on the site.
        p = self._payloads([mk_event(
            event_name="JIJI’s Jazz Club Monthly Live Jazz Performances "
                       "and Open Jams",
            start_date="01-01-2026", end_date=None, start_time=None,
            recurrence="monthly", source_slide_index=0)],
            post_type="recurring")
        self.assertEqual(len(p), 1)
        self.assertFalse(p[0]["isEvent"])
        self.assertEqual(p[0]["startDate"], "01-01-2026")

    def test_real_dated_january_night_with_a_clock_still_lists(self):
        # A real Jan 2 (or any non-sentinel) night is untouched. Jan 1 WITH a
        # start_time is rare; still hide the sentinel day itself — NYE on
        # Dec 31 / parties on Jan 2 keep listing. Purge already treats every
        # Jan 1 as undated.
        p = self._payloads([mk_event(
            event_name="First Friday Jazz", start_date="01-02-2026",
            start_time="08:00 PM")])
        self.assertTrue(p[0]["isEvent"])


class VenueRecapLookbackTests(SimpleTestCase):
    """Owner case https://lafaslist.com/event/share/101143/ (DgYu06Xku0N):
    Sound Nightclub posted an atmosphere photo with caption "Thanksgiving
    leftovers" — a venue lookback, not a night to attend. The model still
    set is_event=true and invented Dec 1 with null name/artists/time.
    Caption-aware post_ingest must hide hollow recap shells without killing
    real nights that name a lineup or a clock."""

    def _payloads(self, events, *, caption="", post_type="single"):
        return build_payloads(
            PostExtraction(post_type=post_type, events=events),
            shortcode="DgYu06Xku0N", post_link="L", slide_urls=["s0"],
            caption=caption)

    def test_thanksgiving_leftovers_hollow_shell_is_not_an_event(self):
        p = self._payloads([mk_event(
            event_name=None, artists=[], start_date="12-01-2026",
            start_time=None, venue="Sound Nightclub")],
            caption="Thanksgiving leftovers")
        self.assertEqual(len(p), 1)
        self.assertFalse(p[0]["isEvent"])

    def test_lookback_title_without_lineup_or_clock_is_hidden(self):
        p = self._payloads([mk_event(
            event_name="Weekend lookback", artists=[], start_date="11-30-2026",
            start_time=None)],
            caption="photos from the floor")
        self.assertFalse(p[0]["isEvent"])

    def test_recap_caption_with_lineup_and_clock_still_lists(self):
        # Mixed caption: looking back AND announcing a next night. Keep the
        # attendable extraction (artists + start_time).
        p = self._payloads([mk_event(
            event_name="Friday at Sound", artists=["DJ X"],
            start_date="12-05-2026", start_time="10:00 PM")],
            caption="Thanksgiving leftovers — and this Friday DJ X at 10pm")
        self.assertTrue(p[0]["isEvent"])

    def test_dated_venue_night_without_recap_language_still_lists(self):
        # Hollow-ish flyer (venue + date, no artists/time) but NOT a recap
        # caption — do not over-hide real quiet announcements.
        p = self._payloads([mk_event(
            event_name=None, artists=[], start_date="12-06-2026",
            start_time=None, venue="Sound Nightclub")],
            caption="Saturday. Doors open.")
        self.assertTrue(p[0]["isEvent"])

    def test_recurring_throwback_series_with_cadence_still_lists(self):
        # "Throwback Thursdays" as a real weekly series must not be killed
        # just because the title contains throwback.
        p = self._payloads([mk_event(
            event_name="Throwback Thursdays", artists=[],
            start_date="12-04-2026", start_time=None, recurrence="weekly")],
            caption="Throwback Thursdays every week",
            post_type="recurring")
        self.assertTrue(p[0]["isEvent"])

    def test_hidden_recap_row_still_carries_its_key(self):
        p = self._payloads([mk_event(
            event_name=None, start_date="12-01-2026", start_time=None)],
            caption="aftermovie from last night")
        self.assertFalse(p[0]["isEvent"])
        self.assertTrue(p[0].get("shortcode"))


class RichPastLookbackRecapTests(SimpleTestCase):
    """Owner case https://lafaslist.com/event/share/103791/ (DgvSREso-3V):
    Blue Note LA posted a textless group photo thanking guests who already
    played ("made history with three extraordinary nights… Deep gratitude…
    An honor to witness history"). The model still set is_event=true with a
    full lineup and invented Dec 9 (publish day) with no clock/tickets.
    Hollow-shell filter (#111) skipped because artists were filled and the
    caption matched none of leftovers/recap/last night. Rich past-lookback
    captions must hide even with a named lineup when there is no clock,
    ticket CTA, or recurrence — without killing real upcoming nights that
    name artists + a start time or ticket link."""

    BLUE_NOTE_103791_CAPTION = (
        "Legends and Legendary. The genius that is Yasiin Bey made history "
        "with three extraordinary nights, bringing together some of the most "
        "brilliant, creative and visionary forces in music and culture.\n\n"
        "A magnificent gathering of icons, innovators and cultural architects. "
        "Deep gratitude to The Alchemist, Kid ’n Play, Ty Dolla $ign, "
        "Roc Marciano, Jimmy Jam, Babyface, Robert Glasper, Chris Dave, "
        "Jesse Williams, Craig Robinson, Keyon Harrold, James Poyser and so "
        "many legends and visionaries who graced Blue Note LA with their "
        "presence…..to witness, celebrate and honor the great and mighty "
        "Yasiin Bey.\n\n"
        "So much beauty. So much brilliance. So much gratitude. An honor to "
        "witness history. Yasiin Bey.\n\n"
        "📸 @rickyhornejr"
    )

    LINEUP_103791 = [
        "Yasiin Bey", "The Alchemist", "Kid ’n Play", "Ty Dolla $ign",
        "Roc Marciano", "Jimmy Jam", "Babyface", "Robert Glasper",
        "Chris Dave", "Jesse Williams", "Craig Robinson", "Keyon Harrold",
        "James Poyser",
    ]

    def _payloads(self, events, *, caption="", post_type="single"):
        return build_payloads(
            PostExtraction(post_type=post_type, events=events),
            shortcode="DgvSREso-3V", post_link="L", slide_urls=["s0"],
            caption=caption)

    def test_103791_rich_gratitude_lookback_with_lineup_is_hidden(self):
        p = self._payloads([mk_event(
            event_name="Yasiin Bey Historical Music Nights at Blue Note LA",
            artists=self.LINEUP_103791,
            start_date="12-09-2026", start_time=None, ticket_link=None,
            venue="Blue Note Jazz Club")],
            caption=self.BLUE_NOTE_103791_CAPTION)
        self.assertEqual(len(p), 1)
        self.assertFalse(p[0]["isEvent"])

    def test_made_history_gratitude_caption_without_clock_is_hidden(self):
        p = self._payloads([mk_event(
            event_name="Weekend at the club", artists=["DJ X", "DJ Y"],
            start_date="12-09-2026", start_time=None)],
            caption="We made history. Deep gratitude to everyone who came.")
        self.assertFalse(p[0]["isEvent"])

    def test_rich_lookback_with_lineup_and_clock_still_lists(self):
        # Looking back AND announcing a timed night — keep the attendable row.
        p = self._payloads([mk_event(
            event_name="Friday at Blue Note", artists=["Yasiin Bey"],
            start_date="12-12-2026", start_time="8:00 PM")],
            caption="An honor to witness history — and this Friday 8pm "
                    "Yasiin Bey returns")
        self.assertTrue(p[0]["isEvent"])

    def test_rich_lookback_with_ticket_link_still_lists(self):
        p = self._payloads([mk_event(
            event_name="Yasiin Bey at Blue Note", artists=["Yasiin Bey"],
            start_date="12-12-2026", start_time=None,
            ticket_link="https://tickets.example/yasiin")],
            caption="Deep gratitude for last week's run — tickets for "
                    "the next night")
        self.assertTrue(p[0]["isEvent"])

    def test_weak_photo_dump_caption_with_lineup_still_lists(self):
        # Weak keyword + named lineup + date, no clock: keep (could be a
        # real "Photo Dump" party or mixed announce). Rich-gratitude path
        # must stay narrower than leftovers/photo-dump hollow shells.
        p = self._payloads([mk_event(
            event_name="Photo Dump Night", artists=["DJ X"],
            start_date="12-12-2026", start_time=None)],
            caption="Photo dump — DJ X this Saturday")
        self.assertTrue(p[0]["isEvent"])

    def test_quiet_upcoming_lineup_without_lookback_language_still_lists(self):
        p = self._payloads([mk_event(
            event_name="Yasiin Bey at Blue Note", artists=["Yasiin Bey"],
            start_date="12-12-2026", start_time=None)],
            caption="Yasiin Bey live at Blue Note Jazz Club Los Angeles")
        self.assertTrue(p[0]["isEvent"])


class PhotographerPastNightRecapTests(SimpleTestCase):
    """Owner case https://lafaslist.com/event/share/104253/ (Dgy1UyhFNMR):
    Blue Note LA posted a live-band photo with a past-tense caption
    ("Katalyst gave Blue Note LA a holiday party… 📸 @hirshowitzmusic").
    The model still set is_event=true, titled a holiday party, filled the
    artist, and invented Dec 11 (scrape day) with no clock or tickets.
    Hollow + rich-gratitude nets skipped: caption has none of leftovers /
    recap / made history / deep gratitude, and the named artist escaped
    the hollow path. Photographer past-night recaps must hide even with a
    named lineup when there is no clock, ticket CTA, or recurrence —
    without killing real upcoming nights that still have a clock or
    ticket link, or a quiet promo photo of a night still to attend."""

    BLUE_NOTE_104253_CAPTION = (
        "Katalyst gave Blue Note LA a holiday party with a pulse. "
        "Big sound, bigger energy. 🥂\n\n"
        "📸: @hirshowitzmusic \n\n"
        "#BlueNoteLA #Katalyst"
    )

    def _payloads(self, events, *, caption="", post_type="single"):
        return build_payloads(
            PostExtraction(post_type=post_type, events=events),
            shortcode="Dgy1UyhFNMR", post_link="L", slide_urls=["s0"],
            caption=caption)

    def test_104253_photographer_recap_with_lineup_is_hidden(self):
        p = self._payloads([mk_event(
            event_name="Katalyst Holiday Party", artists=["Katalyst"],
            start_date="12-11-2026", start_time=None, ticket_link=None,
            venue="Blue Note Jazz Club")],
            caption=self.BLUE_NOTE_104253_CAPTION)
        self.assertEqual(len(p), 1)
        self.assertFalse(p[0]["isEvent"])

    def test_closed_out_photographer_recap_with_lineup_is_hidden(self):
        # Same night's photographer write-up of a finished residency.
        p = self._payloads([mk_event(
            event_name="Yasiin Bey Three-Night Residency",
            artists=["Yasiin Bey"], start_date="12-11-2026",
            start_time=None, ticket_link=None, venue="Blue Note Jazz Club")],
            caption="Yasiin Bey closed out his three-night residency at "
                    "Blue Note LA.\n\n📸 Images & Words by: Major Caldwell IV")
        self.assertFalse(p[0]["isEvent"])

    def test_photographer_recap_with_lineup_and_clock_still_lists(self):
        p = self._payloads([mk_event(
            event_name="Friday at Blue Note", artists=["Katalyst"],
            start_date="12-12-2026", start_time="8:00 PM")],
            caption="Katalyst gave Blue Note LA a holiday party — and "
                    "this Friday 8pm they return. 📸 @hirshowitzmusic")
        self.assertTrue(p[0]["isEvent"])

    def test_photographer_recap_with_ticket_link_still_lists(self):
        p = self._payloads([mk_event(
            event_name="Katalyst at Blue Note", artists=["Katalyst"],
            start_date="12-12-2026", start_time=None,
            ticket_link="https://tickets.example/katalyst")],
            caption="Katalyst gave Blue Note LA a holiday party. Tickets "
                    "for the next night. 📸 @hirshowitzmusic")
        self.assertTrue(p[0]["isEvent"])

    def test_upcoming_holiday_party_with_tickets_still_lists(self):
        # Real Christmas Eve listing from the same account, same ingest.
        p = self._payloads([mk_event(
            event_name="Mobetta Holiday Party with Maurice Mobetta Brown",
            artists=["Maurice Mobetta Brown"], start_date="12-24-2026",
            start_time="7:00 PM",
            ticket_link="https://linktr.ee/BlueNoteLosAngeles")],
            caption="Dinner, drinks, and a holiday party that swings. "
                    "Celebrate Christmas Eve at Blue Note LA with Mobetta "
                    "and friends. Tickets available at the link in bio.")
        self.assertTrue(p[0]["isEvent"])

    def test_promo_photo_credit_without_past_tense_still_lists(self):
        p = self._payloads([mk_event(
            event_name="Katalyst at Blue Note", artists=["Katalyst"],
            start_date="12-12-2026", start_time=None)],
            caption="Katalyst this Saturday at Blue Note LA. "
                    "📸 @hirshowitzmusic")
        self.assertTrue(p[0]["isEvent"])


class VenueVibeNonEventTests(SimpleTestCase):
    """Owner case jupiter.cdmx (2026-12-02): atmosphere drummer photo with
    caption "There are days that call for live music, this is how our
    Saturdays are…" — not a flyer, not a weekly series. Safety net must
    demote hollow vibe shells BEFORE expand_recurring so a wrongly labeled
    weekly seed cannot mint ~12 cards. Real Saturday series with a named
    act or a clock still expand."""

    JUPITER_CAPTION = (
        "There are days that call for live music, "
        "this is how our Saturdays are…"
    )

    def _payloads(self, events, *, caption="", post_type="single"):
        return build_payloads(
            PostExtraction(post_type=post_type, events=events),
            shortcode="jupiterVibe", post_link="L", slide_urls=["s0"],
            caption=caption)

    def test_jupiter_saturday_vibe_weekly_shell_is_not_expanded(self):
        # Model treats "our Saturdays" as weekly + invents a seed date.
        # Must stay ONE non-event row — not a quarter of Saturdays.
        p = self._payloads([mk_event(
            event_name=None, artists=[], start_date="10-04-2026",
            start_time=None, venue="Jupiter", recurrence="weekly",
            source_slide_index=0)],
            caption=self.JUPITER_CAPTION,
            post_type="recurring")
        self.assertEqual(len(p), 1)
        self.assertFalse(p[0]["isEvent"])

    def test_vibe_caption_without_recurrence_still_hidden(self):
        p = self._payloads([mk_event(
            event_name=None, artists=[], start_date="10-01-2026",
            start_time=None, venue="Jupiter")],
            caption=self.JUPITER_CAPTION)
        self.assertEqual(len(p), 1)
        self.assertFalse(p[0]["isEvent"])

    def test_real_saturday_series_with_named_act_keeps_one_seed(self):
        # Explicit every-Saturday cadence still lists — but as ONE seed card,
        # not a minted weekly clone chain (2026-12-10).
        p = self._payloads([mk_event(
            event_name="Saturday Live", artists=["House Band"],
            start_date="10-04-2026", start_time="09:00 PM",
            recurrence="weekly", source_slide_index=0)],
            caption="Every Saturday — House Band live at Jupiter",
            post_type="recurring")
        self.assertEqual(len(p), 1)
        self.assertTrue(p[0]["isEvent"])
        self.assertEqual(p[0]["startDate"], "10-04-2026")

    def test_vibe_caption_with_lineup_and_clock_still_lists(self):
        # Mixed caption: vibe language AND a real night. Keep the
        # attendable extraction (artists + start_time).
        p = self._payloads([mk_event(
            event_name="Saturday Live", artists=["DJ X"],
            start_date="10-04-2026", start_time="10:00 PM")],
            caption=self.JUPITER_CAPTION + " this Saturday DJ X at 10pm")
        self.assertEqual(len(p), 1)
        self.assertTrue(p[0]["isEvent"])

    def test_quiet_saturday_doors_open_without_vibe_language_still_lists(self):
        # Regression: do not over-hide quiet announcements that merely
        # mention Saturday without vibe/atmosphere promo language.
        p = self._payloads([mk_event(
            event_name=None, artists=[], start_date="10-04-2026",
            start_time=None, venue="Jupiter")],
            caption="Saturday. Doors open.")
        self.assertTrue(p[0]["isEvent"])

    def test_hidden_vibe_row_still_carries_its_key(self):
        p = self._payloads([mk_event(
            event_name=None, start_date="10-04-2026", start_time=None,
            recurrence="weekly")],
            caption=self.JUPITER_CAPTION,
            post_type="recurring")
        self.assertFalse(p[0]["isEvent"])
        self.assertTrue(p[0].get("shortcode"))


class NextWeekFalseSeriesTests(SimpleTestCase):
    """Owner case walkgoodla / event 93047 (2026-12-09) + correction
    (2026-12-10): "catch y'all next Wednesday" / "see you next week" is
    NOT weekly cadence — cancel or not. Model still set recurring/weekly
    and expand_recurring minted ~12 cards; share /93047/ was ordinal 6 =
    Dec 9. Collapse to ONE seed card unless the same post also states
    every/weekly language."""

    WALKGOOD_CAPTION = (
        "We know y'all were ready to run, but Mother Nature had other plans. "
        "It's okay to take a day off. Rest is part of the journey too. "
        "Stay dry, recover, and we'll catch y'all next Wednesday. WalkGood!"
    )

    def _payloads(self, events, *, caption="", post_type="single"):
        return build_payloads(
            PostExtraction(post_type=post_type, events=events),
            shortcode="DexX522yuxA", post_link="L", slide_urls=["s0"],
            caption=caption)

    def test_walkgood_rain_cancel_next_wednesday_is_not_expanded(self):
        p = self._payloads([mk_event(
            event_name="The People's Pace Run by WalkGood",
            artists=[], start_date="10-28-2026", start_time="6:30 PM",
            venue="The WalkGood Yard", recurrence="weekly",
            source_slide_index=0)],
            caption=self.WALKGOOD_CAPTION,
            post_type="recurring")
        self.assertEqual(len(p), 1)
        self.assertTrue(p[0]["isEvent"])
        self.assertEqual(p[0]["startDate"], "10-28-2026")

    def test_see_you_next_week_without_cancel_is_not_expanded(self):
        # Owner 2026-12-10: next-week language alone is enough; no cancel
        # required. This is the non-cancel fixture that #193's cancel gate
        # would have missed.
        p = self._payloads([mk_event(
            event_name="Wednesday Run Club",
            artists=[], start_date="10-28-2026", start_time="6:30 PM",
            venue="The Yard", recurrence="weekly", source_slide_index=0)],
            caption="Great session tonight — see you next week!",
            post_type="recurring")
        self.assertEqual(len(p), 1)
        self.assertTrue(p[0]["isEvent"])
        self.assertEqual(p[0]["startDate"], "10-28-2026")

    def test_see_you_next_wednesday_without_cancel_stays_one_card(self):
        p = self._payloads([mk_event(
            event_name="Wednesday Run",
            artists=[], start_date="10-28-2026", start_time="6:30 PM",
            recurrence="weekly", source_slide_index=0)],
            caption="See you next Wednesday.",
            post_type="recurring")
        self.assertEqual(len(p), 1)

    def test_real_weekly_series_with_next_week_and_every_keeps_seed(self):
        # Next-week pointer plus explicit every-Wednesday cadence still
        # lists as ONE seed (no clone chain; 2026-12-10).
        p = self._payloads([mk_event(
            event_name="The People's Pace Run by WalkGood",
            artists=[], start_date="10-28-2026", start_time="6:30 PM",
            recurrence="weekly", source_slide_index=0)],
            caption=(
                "This Wednesday is cancelled — rain. "
                "Every Wednesday 6:30 PM at The WalkGood Yard."
            ),
            post_type="recurring")
        self.assertEqual(len(p), 1)
        self.assertTrue(p[0]["isEvent"])
        self.assertEqual(p[0]["startDate"], "10-28-2026")

    def test_next_wednesday_plus_every_wednesday_keeps_seed(self):
        p = self._payloads([mk_event(
            event_name="Wednesday Run", artists=[], start_date="10-28-2026",
            start_time="6:30 PM", recurrence="weekly", source_slide_index=0)],
            caption="Next Wednesday we run. Every Wednesday at the yard.",
            post_type="recurring")
        self.assertEqual(len(p), 1)


class OneshotDatedFalseSeriesTests(SimpleTestCase):
    """Owner case bouge.la / event 89352 (2026-12-09): flyer printed
    Friday Oct 9th, caption "This Friday 10/9… we're back … another night".
    One dated night. Model still set recurring/monthly seeded at Oct 9 and
    expand_recurring minted Nov/Dec/Jan clones — share /89352/ was ordinal
    2 = Dec 9. "we're back" / "another night" is not monthly cadence.
    Collapse to ONE seed card unless the same post also states every/monthly
    language."""

    BOUGE_CAPTION = (
        "This Friday 10/9… we're back at @nosmokingbar with another night "
        "of infectious vibrations, delicious cocktails, and music that keeps "
        "your feet on the dance floor. We hear y'all complaining about LA "
        "nightlife… so here's a place where you can let your guard down, "
        "come as you are, and actually enjoy yourself. No pressure. No "
        "pretension. See you Friday."
    )

    def _payloads(self, events, *, caption="", post_type="single"):
        return build_payloads(
            PostExtraction(post_type=post_type, events=events),
            shortcode="DeMo6IqTYZq", post_link="L", slide_urls=["s0"],
            caption=caption)

    def test_bouge_this_friday_10_9_is_not_expanded_monthly(self):
        p = self._payloads([mk_event(
            event_name="SOULSTICE",
            artists=["Yaya", "Las", "Jay Burn", "Esq8c"],
            start_date="10-09-2026", start_time="9:00 PM",
            venue="No Smoking Bar", recurrence="monthly",
            source_slide_index=0)],
            caption=self.BOUGE_CAPTION,
            post_type="recurring")
        self.assertEqual(len(p), 1)
        self.assertTrue(p[0]["isEvent"])
        self.assertEqual(p[0]["startDate"], "10-09-2026")

    def test_friday_oct_9th_in_caption_without_cadence_stays_one_card(self):
        p = self._payloads([mk_event(
            event_name="SOULSTICE", artists=[], start_date="10-09-2026",
            start_time="9:00 PM", recurrence="monthly",
            source_slide_index=0)],
            caption="Friday Oct 9th at No Smoking Bar. See you there.",
            post_type="recurring")
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]["startDate"], "10-09-2026")

    def test_real_monthly_series_that_names_this_friday_keeps_seed(self):
        # One-shot date language plus explicit monthly cadence still lists
        # as ONE seed (no Nov/Dec/Jan clones; 2026-12-10).
        p = self._payloads([mk_event(
            event_name="SOULSTICE", artists=[], start_date="10-09-2026",
            start_time="9:00 PM", recurrence="monthly",
            source_slide_index=0)],
            caption=(
                "This Friday 10/9 kicks off SOULSTICE — every month on the "
                "9th at No Smoking Bar."
            ),
            post_type="recurring")
        self.assertEqual(len(p), 1)
        self.assertTrue(p[0]["isEvent"])
        self.assertEqual(p[0]["startDate"], "10-09-2026")

    def test_quiet_monthly_without_oneshot_date_language_keeps_seed(self):
        # Ordinary monthly seeds still list once — expand no longer clones.
        p = self._payloads([mk_event(
            event_name="Studio Class", artists=[], start_date="10-09-2026",
            start_time="7:00 PM", recurrence="monthly",
            source_slide_index=0)],
            caption="Monthly studio class on the 9th. See you then.",
            post_type="recurring")
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]["startDate"], "10-09-2026")


class PastShowRecapCarouselTests(SimpleTestCase):
    """Run 580 (2026-12-17), sofarsoundsla DhCBAQ7nsUY.

    A 12-slide carousel recapping the Dec 10 Winter Series (The Aces,
    Saburnia / Saburniaaa, DJ Merbear, Hollywood Distillery, presented
    with Visa). The model called it post_type roundup and invented Thu
    Dec 17 from the word "Thursday", saving two upcoming rows (105299,
    105300) with artists, title, and venue but no clock. Unlike the
    hollow leftovers case, the lineup is real — it is just the lineup of
    a night that already happened.

    Past-tense wording hides those rows. A mixed carousel keeps the
    upcoming slide. "Throwback Thursdays" and a caption that also
    announces a timed show stay listed.
    """

    # Public caption of https://www.instagram.com/p/DhCBAQ7nsUY/ on
    # 2026-12-17. "on a Thursday" is the night that already happened.
    # The NYE sentence has no date, time, or lineup.
    WINTER_SERIES_CAPTION = (
        "Forever on replay 🔂 Thanks to everyone to sent it on a Thursday "
        "to our Winter series with Visa. An absolute dream lineup: "
        "@saburniaaa @djmerbear @theaces\n\n"
        "Captured by: @benjamin.saprid\n\n"
        "🌟 Fomo got you down? Our NYE show at @hollywooddistillery will "
        "lift those spirits (pun intended). Hope to see you there! 🥂 🥃"
    )

    def _payloads(self, events, *, caption="", post_type="roundup",
                  n_slides=12):
        return build_payloads(
            PostExtraction(post_type=post_type, events=events),
            shortcode="DhCBAQ7nsUY",
            post_link="https://www.instagram.com/p/DhCBAQ7nsUY/",
            slide_urls=["s%d" % i for i in range(n_slides)],
            caption=caption)

    def _recap_events(self):
        # The two rows run 580 actually saved. Both are the same past show.
        return [
            mk_event(
                event_name="Thursday Winter Series with Visa",
                artists=["Saburnia", "Dj Merbear", "The Aces"],
                venue="Hollywood Distillery",
                start_date="12-17-2026", start_time=None,
                source_slide_index=3),
            mk_event(
                event_name="Winter Series with Visa",
                artists=["Saburniaaa", "Djmerbear", "The Aces"],
                venue=None,
                start_date="12-17-2026", start_time=None,
                source_slide_index=7),
        ]

    def test_dhcbaq7nsuy_winter_series_recap_does_not_list(self):
        p = self._payloads(
            self._recap_events(), caption=self.WINTER_SERIES_CAPTION)
        self.assertEqual(len(p), 2)
        self.assertFalse(p[0]["isEvent"])
        self.assertFalse(p[1]["isEvent"])
        self.assertEqual(p[0]["name"], "Thursday Winter Series with Visa")
        self.assertEqual(p[1]["name"], "Winter Series with Visa")
        self.assertTrue(p[0].get("shortcode"))
        self.assertTrue(p[1].get("shortcode"))

    def test_nye_plug_without_a_clock_does_not_keep_the_recap_rows(self):
        # The real caption mentions an NYE show with no date, time, or
        # lineup. That aside is not the two Thursday rows, and it does
        # not save them. A dated NYE flyer with a doors time still lists.
        recap_a, recap_b = self._recap_events()
        nye = mk_event(
            event_name="NYE at Hollywood Distillery",
            artists=["House Band"],
            venue="Hollywood Distillery",
            start_date="12-31-2026", start_time="9:00 PM",
            source_slide_index=10)
        p = self._payloads(
            [recap_a, recap_b, nye], caption=self.WINTER_SERIES_CAPTION)
        by_name = {row["name"]: row for row in p}
        self.assertFalse(by_name["Thursday Winter Series with Visa"]["isEvent"])
        self.assertFalse(by_name["Winter Series with Visa"]["isEvent"])
        self.assertTrue(by_name["NYE at Hollywood Distillery"]["isEvent"])

    def test_weekday_in_the_title_without_past_tense_still_lists(self):
        # "Thursday" alone is not a recap. A quiet upcoming night that
        # happens to be titled for a weekday still lists.
        p = self._payloads([mk_event(
            event_name="Thursday Winter Series with Visa",
            artists=["Saburnia", "Dj Merbear", "The Aces"],
            venue="Hollywood Distillery",
            start_date="12-17-2026", start_time=None,
            source_slide_index=0)],
            caption="Thursday Winter Series with Visa at Hollywood Distillery",
            post_type="single", n_slides=1)
        self.assertTrue(p[0]["isEvent"])

    def test_false_weekly_from_a_weekday_mention_is_still_hidden(self):
        # The model can treat "Thursday" as weekly cadence. The caption is
        # still a finished show, so the seed must not list.
        p = self._payloads([mk_event(
            event_name="Thursday Winter Series with Visa",
            artists=["Saburnia", "Dj Merbear", "The Aces"],
            venue="Hollywood Distillery",
            start_date="12-17-2026", start_time=None,
            recurrence="weekly", source_slide_index=0)],
            caption=self.WINTER_SERIES_CAPTION,
            post_type="recurring", n_slides=1)
        self.assertEqual(len(p), 1)
        self.assertFalse(p[0]["isEvent"])

    def test_mixed_carousel_keeps_the_upcoming_slide(self):
        # Same post: one slide recaps last Thursday, the next is a real
        # flyer with its own date and doors time.
        recap, _other = self._recap_events()
        upcoming = mk_event(
            event_name="Winter Series",
            artists=["The Aces"],
            venue="Hollywood Distillery",
            start_date="12-19-2026", start_time="8:00 PM",
            source_slide_index=9)
        p = self._payloads(
            [recap, upcoming],
            caption=(
                "Forever on replay. Thanks to everyone who sent it on a "
                "Thursday. This Friday 12/19 the next Winter Series "
                "returns — doors 8:00 PM."
            ))
        self.assertEqual(len(p), 2)
        by_name = {row["name"]: row for row in p}
        self.assertFalse(by_name["Thursday Winter Series with Visa"]["isEvent"])
        self.assertTrue(by_name["Winter Series"]["isEvent"])
        self.assertEqual(by_name["Winter Series"]["startDate"], "12-19-2026")
        self.assertEqual(by_name["Winter Series"]["startTime"], "8:00 PM")

    def test_recap_slide_text_does_not_hide_the_upcoming_slide(self):
        # Caption is neutral. The recap wording lives on the recap slide's
        # title; the upcoming flyer in the same post still lists.
        p = self._payloads([
            mk_event(
                event_name="Last Thursday was magic",
                artists=["Saburnia", "Dj Merbear", "The Aces"],
                venue="Hollywood Distillery",
                start_date="12-17-2026", start_time=None,
                source_slide_index=2),
            mk_event(
                event_name="Winter Series",
                artists=["The Aces"],
                venue="Hollywood Distillery",
                start_date="12-24-2026", start_time="8:00 PM",
                source_slide_index=8),
        ], caption="Sofar Sounds LA")
        by_name = {row["name"]: row for row in p}
        self.assertFalse(by_name["Last Thursday was magic"]["isEvent"])
        self.assertTrue(by_name["Winter Series"]["isEvent"])

    def test_mixed_caption_with_upcoming_time_and_lineup_still_lists(self):
        p = self._payloads([mk_event(
            event_name="Winter Series",
            artists=["The Aces"],
            venue="Hollywood Distillery",
            start_date="12-19-2026", start_time="8:00 PM",
            source_slide_index=0)],
            caption=(
                "Forever on replay — thanks to everyone who sent it on a "
                "Thursday. This Friday 12/19 Winter Series is back with "
                "The Aces, doors 8:00 PM."
            ),
            post_type="single", n_slides=1)
        self.assertEqual(len(p), 1)
        self.assertTrue(p[0]["isEvent"])

    def test_throwback_thursdays_series_still_lists(self):
        p = self._payloads([mk_event(
            event_name="Throwback Thursdays",
            artists=["DJ Nostalgia"],
            start_date="12-17-2026", start_time=None,
            recurrence="weekly", source_slide_index=0)],
            caption="Throwback Thursdays every week",
            post_type="recurring", n_slides=1)
        self.assertTrue(p[0]["isEvent"])

    def test_last_thursday_of_the_month_series_still_lists(self):
        p = self._payloads([mk_event(
            event_name="Last Thursday of the month",
            artists=["House Band"],
            start_date="12-31-2026", start_time="9:00 PM",
            recurrence="monthly", source_slide_index=0)],
            caption="Last Thursday of the month — every month, doors 9pm",
            post_type="recurring", n_slides=1)
        self.assertTrue(p[0]["isEvent"])
