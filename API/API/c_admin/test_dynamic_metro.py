"""Phase 1 (LAF-147): dynamic AI metro enum from ServedCity registry.

Proves offline (no OpenAI spend) that:
  * adding a fake ServedCity makes that name a legal structured-output metro;
  * the prompt lists live cities (Tokyo-shaped), not only the hardcoded four;
  * alias examples in the prompt are capped;
  * metro=Tokyo keeps via the primary path (not only OTHER+alias);
  * fail-open / Osaka-as-OTHER drop behaviour is unchanged.
"""
from django.test import TestCase

from c_admin.city_registry import create_served_city
from c_admin.extraction import (
    _ALIAS_EXAMPLES_PER_CITY,
    ExtractedEvent,
    PostExtraction,
    allowed_metro_values,
    build_messages,
    clear_metro_schema_cache,
    extract_events,
    get_live_extraction_schema,
)
from c_admin.post_ingest import build_payloads
from c_admin.test_extraction import mk_event, mock_openai


class DynamicMetroEnumTests(TestCase):
    def setUp(self):
        clear_metro_schema_cache()

    def tearDown(self):
        clear_metro_schema_cache()

    def test_builtins_remain_legal_metros(self):
        allowed = allowed_metro_values()
        for name in ("Los Angeles", "Mexico City", "Berlin", "Bali",
                     "OTHER", "UNKNOWN"):
            self.assertIn(name, allowed)
        schema = get_live_extraction_schema()
        enum = schema["PostExtraction"].model_json_schema()["$defs"][
            "ExtractedEventLive"]["properties"]["metro"]["enum"]
        self.assertEqual(tuple(enum), allowed)

    def test_fake_served_city_is_legal_metro_in_schema_and_model(self):
        create_served_city(
            "Tokyo",
            center_lat=35.6812,
            center_lng=139.7671,
            aliases=["Shibuya", "Harajuku", "Shimokitazawa"],
        )
        clear_metro_schema_cache()
        allowed = allowed_metro_values()
        self.assertIn("Tokyo", allowed)
        self.assertEqual(allowed[-2:], ("OTHER", "UNKNOWN"))

        schema = get_live_extraction_schema()
        enum = schema["PostExtraction"].model_json_schema()["$defs"][
            "ExtractedEventLive"]["properties"]["metro"]["enum"]
        self.assertIn("Tokyo", enum)
        self.assertIn("OTHER", enum)
        self.assertIn("UNKNOWN", enum)

        # Offline ExtractedEvent accepts the live name (metro is str).
        ev = mk_event(event_name="Shibuya night", city="Shibuya", metro="Tokyo")
        self.assertEqual(ev.metro, "Tokyo")
        live_ev = schema["ExtractedEvent"].model_validate(ev.model_dump())
        self.assertEqual(live_ev.metro, "Tokyo")

    def test_prompt_lists_tokyo_and_not_only_four_cities(self):
        create_served_city(
            "Tokyo",
            center_lat=35.6812,
            center_lng=139.7671,
            aliases=["Shibuya", "Harajuku", "Shimokitazawa"],
        )
        clear_metro_schema_cache()
        text = build_messages(
            ["http://img/1.jpg"], "Shibuya party", "", "")[-1]["content"][0]["text"]
        self.assertIn("Tokyo", text)
        self.assertIn("Shibuya", text)
        self.assertIn("Allowed metro values", text)
        # Old hardcoded closer that forced every new city to OTHER.
        self.assertNotIn(
            "not Mexico City, Berlin, Los Angeles or Bali", text)

    def test_alias_examples_in_prompt_are_capped(self):
        many = [f"Ward-{i}" for i in range(40)]
        create_served_city(
            "Tokyo",
            center_lat=35.6812,
            center_lng=139.7671,
            aliases=many,
        )
        clear_metro_schema_cache()
        text = build_messages(
            ["http://img/1.jpg"], "x", "", "")[-1]["content"][0]["text"]
        shown = [a for a in many if a in text]
        self.assertEqual(len(shown), _ALIAS_EXAMPLES_PER_CITY)
        self.assertIn("Ward-0", text)
        self.assertNotIn("Ward-39", text)

    def test_extract_events_passes_live_response_format(self):
        create_served_city(
            "Tokyo",
            center_lat=35.6812,
            center_lng=139.7671,
            aliases=["Shibuya"],
        )
        clear_metro_schema_cache()
        extraction = PostExtraction(
            post_type="single",
            events=[mk_event(event_name="X", metro="Tokyo")],
        )
        client = mock_openai(extraction)
        result = extract_events(client, ["http://a.jpg"], caption="c")
        self.assertEqual(result.events[0].metro, "Tokyo")
        _, kwargs = client.beta.chat.completions.parse.call_args
        live = get_live_extraction_schema()["PostExtraction"]
        self.assertIs(kwargs["response_format"], live)
        enum = kwargs["response_format"].model_json_schema()["$defs"][
            "ExtractedEventLive"]["properties"]["metro"]["enum"]
        self.assertIn("Tokyo", enum)


class TokyoMetroKeepTests(TestCase):
    """Tokyo acceptance for Phase 1: primary metro path, not only aliases."""

    def setUp(self):
        clear_metro_schema_cache()
        create_served_city(
            "Tokyo",
            center_lat=35.6812,
            center_lng=139.7671,
            # Suggest stores local-script + Latin forms; both must match.
            aliases=["渋谷", "下北沢", "Shibuya", "Harajuku", "Shimokitazawa"],
        )
        clear_metro_schema_cache()

    def tearDown(self):
        clear_metro_schema_cache()

    def _payloads(self, events):
        return build_payloads(
            PostExtraction(post_type="roundup", events=events),
            shortcode="TYO", post_link="https://insta/p/TYO/",
            slide_urls=["s0.jpg"])

    def test_metro_tokyo_keeps_without_relying_only_on_aliases(self):
        # Primary path: model returns metro=Tokyo (enum includes it). The drop
        # filter only acts on OTHER, so this keep must not need city∈aliases.
        p = self._payloads([
            mk_event(event_name="Shibuya night", city="Shibuya", metro="Tokyo"),
            mk_event(event_name="Mystery ward", city="SomeTokyoWard",
                     metro="Tokyo"),
        ])
        self.assertEqual(
            [x["name"] for x in p],
            ["Shibuya night", "Mystery ward"],
        )

    def test_osaka_other_still_dropped(self):
        p = self._payloads([
            mk_event(event_name="Osaka stop", city="Osaka", metro="OTHER"),
            mk_event(event_name="Kept Tokyo", city="Shibuya", metro="Tokyo"),
        ])
        self.assertEqual([x["name"] for x in p], ["Kept Tokyo"])

    def test_other_with_listed_local_script_alias_is_kept(self):
        # LAF-156: OTHER + flyer city in any listed script must hit aliases
        # (same as Latin). No transliteration converter. Assert alias match
        # explicitly: broken normalize emptied non-Latin → fail-open "no
        # place", which also keeps the row and looks green for the wrong reason.
        from c_admin.post_ingest import served_metro_for
        self.assertEqual(served_metro_for("渋谷"), "Tokyo")
        self.assertEqual(served_metro_for("下北沢"), "Tokyo")
        p = self._payloads([
            mk_event(event_name="Shibuya night", city="渋谷", metro="OTHER"),
            mk_event(event_name="Shimokita show", city="下北沢", metro="OTHER"),
            mk_event(event_name="Dropped tour", city="Melbourne", metro="OTHER"),
        ])
        self.assertEqual(
            [x["name"] for x in p],
            ["Shibuya night", "Shimokita show"],
        )

    def test_unknown_and_hollow_other_still_fail_open(self):
        p = self._payloads([
            mk_event(event_name="No location", metro="UNKNOWN"),
            mk_event(event_name="Hollow OTHER", city=None, metro="OTHER"),
        ])
        self.assertEqual(len(p), 2)

    def test_extracted_event_schema_rejects_unserved_metro_on_live_model(self):
        live = get_live_extraction_schema()["ExtractedEvent"]
        with self.assertRaises(Exception):
            live.model_validate(
                mk_event(event_name="Osaka", city="Osaka", metro="Osaka")
                .model_dump())
        # Static ExtractedEvent stays permissive for offline fixtures.
        ev = ExtractedEvent.model_validate(
            mk_event(event_name="Osaka", city="Osaka", metro="Osaka")
            .model_dump())
        self.assertEqual(ev.metro, "Osaka")
