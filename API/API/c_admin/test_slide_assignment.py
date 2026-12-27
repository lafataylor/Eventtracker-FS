"""Roundup slide assignment: cover/outro guard, chunked extraction, verify.

2026-12-12, likeafriendsaid DgycaOejo0N: 20 slides, one gpt-4.1-mini call,
drift of 1–3 from about slide 7. Txoko Brekky was saved as 19 (the Substack
outro); its flyer was 16. These tests mock the model and spend nothing.

Run: python manage.py test c_admin.test_slide_assignment
"""

import os
from unittest.mock import MagicMock, patch

from django.test import TestCase

from c_admin.extraction import (
    PostExtraction, SlideRead, SlideReadBatch, apply_cover_outro_guard,
    assign_roundup_slides, build_messages, correct_slide_assignments,
    extract_events, slide_index_marker,
)
from c_admin.post_ingest import build_payloads
from c_admin.test_extraction import mk_event


def _completion(parsed):
    choice = MagicMock()
    choice.message.parsed = parsed
    choice.message.refusal = None
    choice.finish_reason = "stop"
    completion = MagicMock()
    completion.choices = [choice]
    return completion


def _client(side_effect):
    client = MagicMock()
    client.beta.chat.completions.parse.side_effect = side_effect
    return client


def _labels(content):
    indexes = []
    for part in content:
        text = part.get("text") or ""
        if text.startswith("IMAGE_"):
            indexes.append(int(text.split(":", 1)[0].split("_", 1)[1]))
    return indexes


def _read(index, title, date=None, flyer=True):
    return SlideRead(
        source_slide_index=index,
        printed_title=title,
        printed_date=date,
        is_event_flyer=flyer,
    )


class CoverOutroGuardTests(TestCase):
    def test_prompt_names_cover_and_outro_as_non_flyers(self):
        text = build_messages(
            ["http://img/0.jpg", "http://img/1.jpg"], "this week", "", "",
        )[-1]["content"][0]["text"]
        self.assertIn("IMAGE_0", text)
        self.assertIn("if THAT image", text)
        self.assertIn("prints this event's title and date", text)
        self.assertRegex(text, r"promo|outro|Substack")
        self.assertIn("CAROUSEL_CHUNK", text)
        self.assertIn("IMAGE_16", text)

    def test_marker_requires_the_model_to_echo_image_k(self):
        marker = slide_index_marker(16, 20)
        self.assertIn("IMAGE_16", marker)
        self.assertIn("Slide 16 of 20", marker)
        self.assertIn("source_slide_index=16", marker)

    def test_roundup_cover_is_not_used_as_the_thumb(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Ojala", source_slide_index=0),
            mk_event(event_name="Cosas", source_slide_index=2),
        ])
        # Cover clearing happens in the guard, not by refusing every slide 0.
        cleared, _corrections = apply_cover_outro_guard(
            extraction, 4, confirmed_flyer_indexes={2})
        payloads = build_payloads(
            cleared, shortcode="DgycaOejo0N", post_link="L",
            slide_urls=["cover.jpg", "fly1.jpg", "cosas.jpg", "outro.jpg"])
        ojala = payloads[0]
        self.assertEqual(ojala["name"], "Ojala")
        # Guard still drops the cover assignment. The saved row keeps a
        # fallback upload so the card is not a grey box (2026-12-17).
        self.assertIsNone(cleared.events[0].source_slide_index)
        self.assertIsNotNone(ojala["orig_thumb"])
        self.assertNotEqual(ojala["orig_thumb"], "cosas.jpg")
        self.assertEqual(payloads[1]["orig_thumb"], "cosas.jpg")
        self.assertEqual(payloads[1]["sourceSlideIndex"], 2)

    def test_cleared_roundup_index_does_not_steal_the_sibling_flyer(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Txoko Brekky", source_slide_index=None),
            mk_event(event_name="Ojala", source_slide_index=8),
        ])
        urls = [f"s{i}.jpg" for i in range(10)]
        payloads = build_payloads(
            extraction, shortcode="DgycaOejo0N", post_link="L", slide_urls=urls)
        txoko = next(p for p in payloads if p["name"] == "Txoko Brekky")
        self.assertIsNotNone(txoko["orig_thumb"])
        self.assertIn(txoko["orig_thumb"], urls)
        self.assertNotEqual(txoko["orig_thumb"], urls[8])

    def test_shown_zero_is_kept_when_the_cover_failed_to_mirror(self):
        # real_slide_indexes[0] == 1: the cover upload failed, so the first
        # image the model saw is the next flyer, not slide 0.
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Ojala", source_slide_index=0),
            mk_event(event_name="Cosas", source_slide_index=1),
        ])
        payloads = build_payloads(
            extraction, shortcode="abc", post_link="L",
            slide_urls=["flyer1.jpg", "flyer2.jpg"],
            real_slide_indexes=[1, 2])
        self.assertEqual(payloads[0]["orig_thumb"], "flyer1.jpg")
        self.assertEqual(payloads[0]["sourceSlideIndex"], 1)

    def test_single_event_on_slide_zero_keeps_its_image(self):
        extraction = PostExtraction(post_type="single", events=[
            mk_event(event_name="One Big Party", source_slide_index=0),
        ])
        urls = [f"i{n}" for n in range(8)]
        payloads = build_payloads(
            extraction, shortcode="single8", post_link="L", slide_urls=urls)
        self.assertEqual(payloads[0]["orig_thumb"], "i0")
        self.assertEqual(payloads[0]["sourceSlideIndex"], 0)

    def test_guard_clears_cover_and_unconfirmed_outro(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Ojala", source_slide_index=0),
            mk_event(event_name="Txoko Brekky", source_slide_index=19),
        ])
        # Verification ran and did not confirm the last slide as a flyer.
        result, corrections = apply_cover_outro_guard(
            extraction, 20, confirmed_flyer_indexes=set())
        self.assertIsNone(result.events[0].source_slide_index)
        self.assertIsNone(result.events[1].source_slide_index)
        self.assertEqual(
            corrections,
            [("Ojala", 0, None), ("Txoko Brekky", 19, None)])

    def test_guard_keeps_a_last_slide_that_prints_an_event(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Drum Circle", source_slide_index=15),
            mk_event(event_name="Other", source_slide_index=4),
        ])
        result, corrections = apply_cover_outro_guard(
            extraction, 16, confirmed_flyer_indexes={4, 15})
        self.assertEqual(result.events[0].source_slide_index, 15)
        self.assertEqual(corrections, [])

    def test_guard_leaves_the_last_slide_when_verification_did_not_run(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Ojala", source_slide_index=0),
            mk_event(event_name="Last Flyer", source_slide_index=4),
        ])
        result, corrections = apply_cover_outro_guard(
            extraction, 5, confirmed_flyer_indexes=None)
        self.assertIsNone(result.events[0].source_slide_index)
        self.assertEqual(result.events[1].source_slide_index, 4)
        self.assertEqual(corrections, [("Ojala", 0, None)])


class BatchIndexTests(TestCase):
    def _empty(self, **kwargs):
        return _completion(PostExtraction(post_type="single", events=[]))

    def test_five_slides_stay_one_call_and_six_are_chunked(self):
        client = _client(self._empty)
        extract_events(client, [f"http://img/{i}.jpg" for i in range(5)])
        self.assertEqual(client.beta.chat.completions.parse.call_count, 1)

        client = _client(self._empty)
        extract_events(client, [f"http://img/{i}.jpg" for i in range(6)])
        self.assertEqual(client.beta.chat.completions.parse.call_count, 2)
        second = client.beta.chat.completions.parse.call_args_list[1]
        content = second.kwargs["messages"][0]["content"]
        self.assertEqual(_labels(content), [5])
        self.assertTrue(any(
            (part.get("text") or "").startswith("CAROUSEL_CHUNK")
            for part in content))
        # Global label, not "slide 0 of this chunk".
        self.assertIn("IMAGE_5:", content[-2]["text"])
        self.assertNotIn("detail", content[-1]["image_url"])

    def test_chunks_keep_global_indexes_and_drop_the_cover_copy(self):
        urls = [f"http://img/{i}.jpg" for i in range(12)]

        def side_effect(**kwargs):
            indexes = _labels(kwargs["messages"][0]["content"])
            events = []
            if 2 in indexes:
                events.append(mk_event(
                    event_name="Ojala", source_slide_index=2,
                    start_date="12-13-2026"))
            if 10 in indexes:
                events.append(mk_event(
                    event_name="Cider LA", source_slide_index=10,
                    start_date="12-17-2026"))
            # Same event also emitted from the cover chunk, on slide 0.
            if indexes and indexes[0] == 0:
                events.append(mk_event(
                    event_name="Cider LA", source_slide_index=0,
                    start_date="12-17-2026"))
            return _completion(PostExtraction(post_type="roundup", events=events))

        client = _client(side_effect)
        result = extract_events(client, urls, caption="this week")
        self.assertEqual(client.beta.chat.completions.parse.call_count, 3)
        calls = client.beta.chat.completions.parse.call_args_list
        self.assertEqual(_labels(calls[0].kwargs["messages"][0]["content"]),
                         [0, 1, 2, 3, 4])
        self.assertEqual(_labels(calls[1].kwargs["messages"][0]["content"]),
                         [5, 6, 7, 8, 9])
        self.assertEqual(_labels(calls[2].kwargs["messages"][0]["content"]),
                         [10, 11])
        cider = [ev for ev in result.events if ev.event_name == "Cider LA"]
        self.assertEqual(len(cider), 1)
        self.assertEqual(cider[0].source_slide_index, 10)
        ojala = next(ev for ev in result.events if ev.event_name == "Ojala")
        self.assertEqual(ojala.source_slide_index, 2)
        self.assertEqual(result.post_type, "roundup")

    def test_chunk_local_indexes_are_shifted_onto_global_labels(self):
        # Second chunk is IMAGE_5..IMAGE_9. The model answers 2, meaning the
        # third image it was shown. That is global 7, not slide 2.
        urls = [f"http://img/{i}.jpg" for i in range(10)]

        def side_effect(**kwargs):
            indexes = _labels(kwargs["messages"][0]["content"])
            events = []
            if indexes == [5, 6, 7, 8, 9]:
                events.append(mk_event(
                    event_name="Cosas", source_slide_index=2,
                    start_date="12-14-2026"))
            elif 0 in indexes:
                events.append(mk_event(
                    event_name="Ojala", source_slide_index=3,
                    start_date="12-13-2026"))
            return _completion(PostExtraction(post_type="roundup", events=events))

        result = extract_events(_client(side_effect), urls, caption="week")
        cosas = next(ev for ev in result.events if ev.event_name == "Cosas")
        self.assertEqual(cosas.source_slide_index, 7)
        ojala = next(ev for ev in result.events if ev.event_name == "Ojala")
        self.assertEqual(ojala.source_slide_index, 3)


class SlideVerifyTests(TestCase):
    def _roundup(self):
        return PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Txoko Brekky", source_slide_index=19,
                     start_date="12-14-2026"),
            mk_event(event_name="Ojala", source_slide_index=8,
                     start_date="12-13-2026"),
        ])

    def _reads_off_by_three(self):
        reads = {
            0: _read(0, "This week", flyer=False),
            8: _read(8, "Ojala", "12-13-2026"),
            16: _read(16, "Txoko Brekky", "12-14-2026"),
            17: _read(17, "Cider LA", "12-18-2026"),
            18: _read(18, "Late Set", "12-19-2026"),
            19: _read(19, "Subscribe on Substack", flyer=False),
        }
        return reads

    def test_off_by_three_moves_to_the_matching_flyer(self):
        result, corrections = correct_slide_assignments(
            self._roundup(), self._reads_off_by_three(), 20)
        txoko = next(ev for ev in result.events if ev.event_name == "Txoko Brekky")
        ojala = next(ev for ev in result.events if ev.event_name == "Ojala")
        self.assertEqual(txoko.source_slide_index, 16)
        self.assertEqual(ojala.source_slide_index, 8)
        self.assertIn(("Txoko Brekky", 19, 16), corrections)
        self.assertNotIn(("Ojala", 8, 8), [(c[0], c[1], c[2]) for c in corrections])

    def test_off_by_four_still_binds_to_the_named_flyer(self):
        # A miss outside the ±3 window still takes the slide whose printed
        # title names the event. Guessing a neighbor with no title match
        # stays forbidden. 2026-12-20.
        reads = {
            8: _read(8, "Ojala", "12-13-2026"),
            15: _read(15, "Txoko Brekky", "12-14-2026"),
            19: _read(19, "Subscribe on Substack", flyer=False),
        }
        result, corrections = correct_slide_assignments(
            self._roundup(), reads, 20)
        txoko = next(ev for ev in result.events if ev.event_name == "Txoko Brekky")
        self.assertEqual(txoko.source_slide_index, 15)
        self.assertIn(("Txoko Brekky", 19, 15), corrections)
        urls = [f"s{i}.jpg" for i in range(20)]
        payloads = build_payloads(
            result, shortcode="DgycaOejo0N", post_link="L", slide_urls=urls)
        saved = next(p for p in payloads if p["name"] == "Txoko Brekky")
        self.assertEqual(saved["orig_thumb"], urls[15])
        self.assertNotEqual(saved["orig_thumb"], urls[19])
        self.assertNotEqual(saved["orig_thumb"], urls[0])

    def test_a_slide_that_was_not_read_is_left_alone(self):
        # A failed verify chunk must not blank every event on those slides.
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Ojala", source_slide_index=10),
            mk_event(event_name="Cosas", source_slide_index=12),
        ])
        reads = {9: _read(9, "Ojala"), 12: _read(12, "Cosas")}
        result, corrections = correct_slide_assignments(extraction, reads, 14)
        self.assertEqual(result.events[0].source_slide_index, 10)
        self.assertEqual(result.events[1].source_slide_index, 12)
        self.assertEqual(corrections, [])

    def test_a_matching_pick_is_not_moved_toward_a_neighbor(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Ojala", source_slide_index=10),
            mk_event(event_name="Cosas", source_slide_index=12),
        ])
        reads = {
            9: _read(9, "Ojala"),
            10: _read(10, "Ojala"),
            12: _read(12, "Cosas"),
        }
        result, corrections = correct_slide_assignments(extraction, reads, 14)
        self.assertEqual(result.events[0].source_slide_index, 10)
        self.assertEqual(corrections, [])

    def test_two_events_do_not_share_a_slide_unless_it_lists_both(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Ojala", source_slide_index=4),
            mk_event(event_name="Cosas", source_slide_index=4),
        ])
        reads = {
            4: _read(4, "Ojala"),
            5: _read(5, "Cosas"),
        }
        result, corrections = correct_slide_assignments(extraction, reads, 12)
        by_name = {ev.event_name: ev.source_slide_index for ev in result.events}
        self.assertEqual(by_name, {"Ojala": 4, "Cosas": 5})
        self.assertIn(("Cosas", 4, 5), corrections)

    def test_one_slide_may_list_two_events(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Ojala", source_slide_index=4),
            mk_event(event_name="Cosas", source_slide_index=4),
        ])
        reads = {4: _read(4, "Ojala | Cosas")}
        result, corrections = correct_slide_assignments(extraction, reads, 12)
        self.assertEqual(
            [ev.source_slide_index for ev in result.events], [4, 4])
        self.assertEqual(corrections, [])

    def test_loose_title_overlap_does_not_count_as_listing_both(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Night Market Early", source_slide_index=4),
            mk_event(event_name="Night Market Late", source_slide_index=4),
        ])
        reads = {4: _read(4, "Night Market")}
        result, _corrections = correct_slide_assignments(extraction, reads, 12)
        indexes = [ev.source_slide_index for ev in result.events]
        self.assertEqual(indexes.count(4), 1)
        self.assertIn(None, indexes)

    def test_finalize_asks_in_global_chunks_and_corrects(self):
        n = 20
        urls = [f"http://img/{i}.jpg" for i in range(n)]
        catalog = self._reads_off_by_three()

        def side_effect(**kwargs):
            content = kwargs["messages"][0]["content"]
            self.assertIn("SLIDE_VERIFY", content[0]["text"])
            indexes = _labels(content)
            slides = []
            for i in indexes:
                image = next(
                    part for part in content
                    if part["type"] == "image_url"
                    and part["image_url"]["url"] == urls[i])
                self.assertEqual(image["image_url"]["detail"], "low")
                slides.append(catalog.get(i) or _read(i, None, flyer=False))
            return _completion(SlideReadBatch(slides=slides))

        client = _client(side_effect)
        with self.assertLogs("django", level="INFO") as logs:
            result = assign_roundup_slides(
                client, self._roundup(), urls, shortcode="DgycaOejo0N",
                real_slide_indexes=list(range(n)))
        self.assertEqual(client.beta.chat.completions.parse.call_count, 4)
        txoko = next(ev for ev in result.events if ev.event_name == "Txoko Brekky")
        self.assertEqual(txoko.source_slide_index, 16)
        payloads = build_payloads(
            result, shortcode="DgycaOejo0N", post_link="L", slide_urls=urls,
            real_slide_indexes=list(range(n)))
        saved = next(p for p in payloads if p["name"] == "Txoko Brekky")
        self.assertEqual(saved["orig_thumb"], urls[16])
        self.assertEqual(saved["sourceSlideIndex"], 16)
        joined = "\n".join(logs.output)
        self.assertIn("[SLIDE_PICKS]", joined)
        self.assertIn("shortcode=DgycaOejo0N", joined)
        self.assertIn("n_slides=20", joined)
        self.assertIn("('Txoko Brekky', 19)", joined)
        self.assertIn("real_slide_indexes=", joined)
        self.assertIn("('Txoko Brekky', 19, 16)", joined)
        self.assertNotIn("landed on slide", joined)

    def test_short_roundup_skips_verify_but_still_drops_the_cover(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Ojala", source_slide_index=0),
            mk_event(event_name="Cosas", source_slide_index=2),
        ])
        client = _client(lambda **kwargs: None)
        result = assign_roundup_slides(
            client, extraction, ["cover", "a", "b"], shortcode="short")
        self.assertEqual(client.beta.chat.completions.parse.call_count, 0)
        # Cover assignment is still cleared, then a fallback slide is kept
        # so the saved event is not a blank thumb (2026-12-17).
        self.assertIsNotNone(result.events[0].source_slide_index)
        self.assertNotEqual(result.events[0].source_slide_index, 2)
        self.assertEqual(result.events[1].source_slide_index, 2)
        payloads = build_payloads(
            result, shortcode="short", post_link="L",
            slide_urls=["cover", "a", "b"])
        self.assertIsNotNone(payloads[0]["orig_thumb"])
        self.assertNotEqual(payloads[0]["orig_thumb"], "b")
        self.assertEqual(payloads[1]["orig_thumb"], "b")

    def test_setting_off_skips_verify_on_a_long_roundup(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Ojala", source_slide_index=0),
            mk_event(event_name="Kept", source_slide_index=10),
            mk_event(event_name="Outro", source_slide_index=19),
        ])
        urls = [f"http://img/{i}.jpg" for i in range(20)]
        client = _client(lambda **kwargs: None)
        with patch.dict(os.environ, {"SLIDE_VERIFICATION": "false"}):
            with self.assertLogs("django", level="WARNING") as logs:
                result = assign_roundup_slides(
                    client, extraction, urls, shortcode="DgycaOejo0N",
                    real_slide_indexes=list(range(20)))
        self.assertEqual(client.beta.chat.completions.parse.call_count, 0)
        by_name = {ev.event_name: ev.source_slide_index for ev in result.events}
        # Cover pick is cleared, then a fallback slide from this post is kept.
        self.assertIsNotNone(by_name["Ojala"])
        self.assertNotEqual(by_name["Ojala"], 10)
        self.assertEqual(by_name["Kept"], 10)
        # No flyer read, so a last-slide claim is kept and warned about.
        self.assertEqual(by_name["Outro"], 19)
        joined = "\n".join(logs.output)
        self.assertIn("Outro", joined)
        self.assertIn("landed on slide 19", joined)
        # Fallback may restore the original cover claim so the card is not
        # blank; that still warns, which is how a cover thumb is spotted.
        if by_name["Ojala"] in (0, 19):
            self.assertIn("Ojala", joined)


class FlyerOnFirstSlideTests(TestCase):
    """2026-12-20 owner cases: a carousel whose first slide is the flyer.

    livingearth.la Dg--mVAEjxm: slide 0 and slide 1 print Closing Reception
    for Sunday Dec 20; later slides are photos. Event 105098 was saved with
    no slide after the cover guard wiped index 0.

    gcfwines DhBjhDYI46y: slide 0 is the Sunday Supper flyer; slide 8 is a
    menu photo. Event 105281 lost slide 0 the same way.

    Slide 0 is not automatically a cover. Keep it when that image is the
    flyer. A true cover collage still must not become the thumb.
    """

    def test_prompt_allows_slide_zero_when_it_is_the_flyer(self):
        text = build_messages(
            ["http://img/0.jpg", "http://img/1.jpg"], "this week", "", "",
        )[-1]["content"][0]["text"]
        self.assertNotIn("Never set source_slide_index to 0", text)
        self.assertRegex(text, r"IMAGE_0|Slide 0|slide 0")
        self.assertRegex(text, r"flyer")

    def test_build_payloads_keeps_slide_zero_when_it_is_still_assigned(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Closing Reception", source_slide_index=0,
                     start_date="12-20-2026"),
            mk_event(event_name="Constructive Interference",
                     source_slide_index=1, start_date="12-20-2026"),
        ])
        urls = [f"s{i}.jpg" for i in range(4)]
        payloads = build_payloads(
            extraction, shortcode="Dg--mVAEjxm", post_link="L",
            slide_urls=urls)
        closing = next(p for p in payloads if p["name"] == "Closing Reception")
        self.assertEqual(closing["orig_thumb"], "s0.jpg")
        self.assertEqual(closing["sourceSlideIndex"], 0)

    def test_guard_keeps_slide_zero_when_verify_says_it_is_the_flyer(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Sunday Supper", source_slide_index=0,
                     start_date="12-20-2026"),
            mk_event(event_name="Other Night", source_slide_index=3,
                     start_date="12-21-2026"),
        ])
        result, corrections = apply_cover_outro_guard(
            extraction, 9, confirmed_flyer_indexes={0, 3})
        self.assertEqual(result.events[0].source_slide_index, 0)
        self.assertEqual(corrections, [])

    def test_guard_still_clears_a_cover_that_is_not_a_flyer(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Ojala", source_slide_index=0),
            mk_event(event_name="Cosas", source_slide_index=2),
        ])
        result, corrections = apply_cover_outro_guard(
            extraction, 4, confirmed_flyer_indexes={2})
        self.assertIsNone(result.events[0].source_slide_index)
        self.assertEqual(result.events[1].source_slide_index, 2)
        self.assertEqual(corrections, [("Ojala", 0, None)])

    def test_null_index_binds_to_the_flyer_that_names_the_event(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Closing Reception", source_slide_index=None,
                     start_date="12-20-2026"),
            mk_event(event_name="Constructive Interference — Closing Reception",
                     source_slide_index=1, start_date="12-20-2026"),
        ])
        reads = {
            0: _read(0, "Constructive Interference — Closing Reception",
                     "12-20-2026"),
            1: _read(1, "Constructive Interference — Closing Reception",
                     "12-20-2026"),
            2: _read(2, None, flyer=False),
        }
        result, corrections = correct_slide_assignments(extraction, reads, 19)
        closing = next(
            ev for ev in result.events if ev.event_name == "Closing Reception")
        self.assertIn(closing.source_slide_index, (0, 1))
        self.assertIn(
            ("Closing Reception", None, closing.source_slide_index),
            corrections)

    def test_sunday_supper_null_index_gets_the_first_slide_flyer(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Sunday Supper Christmas Jamz Edition",
                     source_slide_index=None, start_date="12-20-2026"),
            mk_event(event_name="Sunday; Supper - Christmas Jams Edition",
                     source_slide_index=8, start_date="12-20-2026"),
        ])
        reads = {
            0: _read(0, "Sunday Supper Christmas Jamz Edition", "12-20-2026"),
            8: _read(8, "Sunday Supper", flyer=False),
        }
        result, _corrections = correct_slide_assignments(extraction, reads, 9)
        jamz = next(
            ev for ev in result.events
            if ev.event_name == "Sunday Supper Christmas Jamz Edition")
        self.assertEqual(jamz.source_slide_index, 0)
        payloads = build_payloads(
            result, shortcode="DhBjhDYI46y", post_link="L",
            slide_urls=[f"s{i}.jpg" for i in range(9)])
        saved = next(
            p for p in payloads
            if p["name"] == "Sunday Supper Christmas Jamz Edition")
        self.assertEqual(saved["orig_thumb"], "s0.jpg")
        self.assertEqual(saved["sourceSlideIndex"], 0)

    def test_true_cover_is_not_chosen_for_a_null_index(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Txoko Brekky", source_slide_index=None,
                     start_date="12-14-2026"),
            mk_event(event_name="Ojala", source_slide_index=8,
                     start_date="12-13-2026"),
        ])
        reads = {
            0: _read(0, "This week", flyer=False),
            8: _read(8, "Ojala", "12-13-2026"),
            16: _read(16, "Txoko Brekky", "12-14-2026"),
            19: _read(19, "Subscribe on Substack", flyer=False),
        }
        result, _corrections = correct_slide_assignments(extraction, reads, 20)
        txoko = next(ev for ev in result.events if ev.event_name == "Txoko Brekky")
        self.assertEqual(txoko.source_slide_index, 16)
        self.assertNotEqual(txoko.source_slide_index, 0)


class ClearedSlideThumbFallbackTests(TestCase):
    """2026-12-17 / run 580, sofarsoundsla DhCBAQ7nsUY.

    All 12 slides uploaded. Slide verification cleared both picks (0 and 5)
    to None, and build_payloads stored orig_thumb=None. The public cards
    then rendered as blank grey boxes. A cleared pick must still keep a
    thumbnail from that post's uploaded slides.
    """

    def _photo_reads(self, n=12):
        # Recap photos: verification does not see a printed event title, so
        # a claimed index cannot be confirmed or rematched.
        return {
            i: _read(i, None, flyer=False)
            for i in range(n)
        }

    def test_dhcbaq7nsuy_cleared_picks_keep_a_thumbnail(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Thursday Winter Series with Visa",
                     source_slide_index=0, start_date="12-17-2026"),
            mk_event(event_name="Winter Series with Visa",
                     source_slide_index=5, start_date="12-17-2026"),
        ])
        n = 12
        urls = [f"DhCBAQ7nsUY__{i}.jpg" for i in range(n)]
        reads = self._photo_reads(n)
        cleared, corrections = correct_slide_assignments(extraction, reads, n)
        # Guard: verification really does drop both picks on unread photos.
        self.assertEqual(
            [ev.source_slide_index for ev in cleared.events], [None, None])
        self.assertIn(("Thursday Winter Series with Visa", 0, None), corrections)
        self.assertIn(("Winter Series with Visa", 5, None), corrections)

        catalog = reads

        def side_effect(**kwargs):
            indexes = _labels(kwargs["messages"][0]["content"])
            slides = [catalog.get(i) or _read(i, None, flyer=False)
                      for i in indexes]
            return _completion(SlideReadBatch(slides=slides))

        result = assign_roundup_slides(
            _client(side_effect), extraction, urls, shortcode="DhCBAQ7nsUY",
            real_slide_indexes=list(range(n)))
        payloads = build_payloads(
            result, shortcode="DhCBAQ7nsUY", post_link="L", slide_urls=urls,
            real_slide_indexes=list(range(n)))
        self.assertEqual(len(payloads), 2)
        thumbs = [p["orig_thumb"] for p in payloads]
        self.assertTrue(all(thumbs), thumbs)
        for thumb in thumbs:
            self.assertIn(thumb, urls)
        # Distinct fallbacks so identical-thumb series collapse cannot hide
        # one of the two saved rows behind the other.
        self.assertEqual(len(set(thumbs)), 2)

    def test_cleared_roundup_index_uses_an_uploaded_slide_not_a_blank(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Txoko Brekky", source_slide_index=None),
            mk_event(event_name="Ojala", source_slide_index=8),
        ])
        urls = [f"s{i}.jpg" for i in range(10)]
        payloads = build_payloads(
            extraction, shortcode="DgycaOejo0N", post_link="L", slide_urls=urls)
        txoko = next(p for p in payloads if p["name"] == "Txoko Brekky")
        ojala = next(p for p in payloads if p["name"] == "Ojala")
        self.assertIsNotNone(txoko["orig_thumb"])
        self.assertIn(txoko["orig_thumb"], urls)
        self.assertEqual(ojala["orig_thumb"], urls[8])
        self.assertNotEqual(txoko["orig_thumb"], ojala["orig_thumb"])

    def test_fallback_does_not_steal_a_sibling_flyer(self):
        extraction = PostExtraction(post_type="roundup", events=[
            mk_event(event_name="Ojala", source_slide_index=None),
            mk_event(event_name="Cosas", source_slide_index=2),
        ])
        payloads = build_payloads(
            extraction, shortcode="short", post_link="L",
            slide_urls=["cover", "a", "b"])
        by_name = {p["name"]: p for p in payloads}
        self.assertEqual(by_name["Cosas"]["orig_thumb"], "b")
        self.assertIsNotNone(by_name["Ojala"]["orig_thumb"])
        self.assertNotEqual(
            by_name["Ojala"]["orig_thumb"], by_name["Cosas"]["orig_thumb"])
