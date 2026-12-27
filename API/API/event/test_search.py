"""Ticket 3 regression tests: search and filter correctness.

Pins the specific defects that made search "miss events":
  * venue NAME was never searched (only address/city/state/country)
  * events with no start_date were excluded outright
  * filter_events kept only the LAST filter and 500'd on unknown types
  * price filtering enumerated candidate strings and matched almost nothing

Run: python manage.py test event.test_search
"""

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from event.fixture_dates import upcoming_utc_when
from event.models import Event, Venue
from event.views import _parse_price_bounds, _price_within


class PriceMatchingTests(TestCase):
    """price is free text ("$200", "MXN 150", "Free"), not a number."""

    def test_currency_symbols_and_codes(self):
        self.assertTrue(_price_within("$200", 100, 300))
        self.assertTrue(_price_within("MXN 150", 100, 300))
        self.assertTrue(_price_within("150 pesos", 100, 300))
        self.assertTrue(_price_within("€50", 0, 100))

    def test_thousands_separator(self):
        self.assertTrue(_price_within("$1,500", 1000, 2000))

    def test_free_counts_as_zero(self):
        self.assertTrue(_price_within("Free", 0, 50))
        self.assertTrue(_price_within("no cover", 0, 50))
        self.assertTrue(_price_within("Gratis", 0, 50))
        self.assertFalse(_price_within("Free", 10, 50))

    def test_tiered_free_and_paid(self):
        # "Free before 11pm, $150 after" has BOTH a free tier and a $150 tier,
        # so it matches a cheap filter (free) and a mid filter ($150), but not a
        # gap between them. "11pm" must not be read as a $11 price.
        tiered = "Free before 11pm, $150 after"
        self.assertTrue(_price_within(tiered, 0, 50))     # free tier
        self.assertTrue(_price_within(tiered, 100, 200))  # $150 tier
        self.assertFalse(_price_within(tiered, 60, 90))   # neither tier

    def test_age_barrier_not_read_as_price(self):
        # "18+" is an age restriction, not an $18 price.
        self.assertFalse(_price_within("18+", 10, 30))

    def test_price_with_plus_suffix_still_matches(self):
        # "$50+" is a price, not an age barrier. A generic digit+plus stripper
        # deleted it and made the event unmatchable by every price filter.
        self.assertTrue(_price_within("$50+", 0, 100))
        self.assertTrue(_price_within("MXN 90 + fees", 50, 100))
        self.assertFalse(_price_within("$50+", 100, 200))
        # Real age barriers are still ignored.
        self.assertFalse(_price_within("18+", 10, 30))
        self.assertFalse(_price_within("21 +", 15, 30))

    def test_age_stripping_does_not_eat_price_digits(self):
        # The age regex must be \b-anchored: unanchored, "MXN 250 + service fee"
        # matched the "50 +" inside 250 and left "MXN 2", so a 250-peso event
        # answered a $0-50 filter.
        self.assertTrue(_price_within("MXN 250 + service fee", 200, 300))
        self.assertFalse(_price_within("MXN 250 + service fee", 0, 50))

    def test_multiple_tiers_any_in_range(self):
        self.assertTrue(_price_within("$150, $200, $300", 250, 350))
        self.assertFalse(_price_within("$150, $200, $300", 400, 500))

    def test_outside_range_and_unusable(self):
        self.assertFalse(_price_within("$500", 0, 100))
        self.assertFalse(_price_within(None, 0, 100))
        self.assertFalse(_price_within("", 0, 100))
        self.assertFalse(_price_within("ask us", 0, 100))

    def test_bounds_parsing(self):
        self.assertEqual(_parse_price_bounds("between", ["10", "20"]), (10.0, 20.0))
        self.assertEqual(_parse_price_bounds("equal", ["15"]), (15.0, 15.0))
        self.assertIsNone(_parse_price_bounds("between", ["x", "y"]))
        self.assertIsNone(_parse_price_bounds("between", ["10"]))
        self.assertIsNone(_parse_price_bounds("bogus", ["10"]))


class SearchVisibilityTests(TestCase):
    def setUp(self):
        soon = upcoming_utc_when(7)
        self.venue = Venue.objects.create(
            name="Bohnengold", address="Reichenberger Str. 153", city="Berlin")
        # Venue name is NOT in the address -> only findable if venue__name is searched.
        self.by_venue = Event.objects.create(
            name="Klubnacht", venue=self.venue, start_date=soon,
            is_event=True, is_duplicate=False)
        # Real event with no extracted date -> was excluded outright.
        self.undated = Event.objects.create(
            name="Undated Klubnacht", start_date=None,
            is_event=True, is_duplicate=False)
        # Not an event, and a duplicate: both should stay hidden.
        self.not_event = Event.objects.create(
            name="Klubnacht poster", start_date=soon,
            is_event=False, is_duplicate=False)
        self.dupe = Event.objects.create(
            name="Klubnacht dupe", start_date=soon,
            is_event=True, is_duplicate=True)

    def _search(self, q):
        res = self.client.get('/v1/event/search/', {'query': q})
        self.assertEqual(res.status_code, 200)
        return [e['id'] for e in res.json()['data']]

    def test_venue_name_is_searchable(self):
        # 6,738 production venues have a name absent from their address.
        self.assertIn(self.by_venue.id, self._search("Bohnengold"))

    def test_undated_event_is_findable(self):
        # 2,534 real production events have no start_date.
        self.assertIn(self.undated.id, self._search("Undated"))

    def test_non_events_and_duplicates_stay_hidden(self):
        ids = self._search("Klubnacht")
        self.assertNotIn(self.not_event.id, ids)
        self.assertNotIn(self.dupe.id, ids)

    def test_suppressed_event_hidden(self):
        self.by_venue.suppressed = True
        self.by_venue.save(update_fields=['suppressed'])
        self.assertNotIn(self.by_venue.id, self._search("Bohnengold"))

    def test_suppressed_event_is_listed_and_restorable(self):
        """The UI promises "you can restore it later" — so a suppressed event
        must appear in the recovery list AND come back after restoring."""
        self.by_venue.suppressed = True
        self.by_venue.is_duplicate = True
        self.by_venue.save(update_fields=['suppressed', 'is_duplicate'])

        # These two endpoints sit behind the auth middleware. Mint the token
        # through the app's own helper so the signing key lives in exactly one
        # place (c_auth.authentication) and key rotation can't strand a copy
        # here.
        from c_auth.authentication import create_jwt_token
        from c_auth.models import User
        user = User.objects.create(email='t@t.co', password='x')
        token, _refresh = create_jwt_token(user.id, 60)
        auth = {'HTTP_AUTHORIZATION': 'Token ' + token}

        listed = self.client.get('/v1/event/getDuplicateEvents/', **auth)
        ids = [e['id'] for e in listed.json()['duplicate_events']]
        self.assertIn(self.by_venue.id, ids)          # visible to recover

        self.client.post('/v1/event/recoverDuplicate/',
                         {'event_id': str(self.by_venue.id)},
                         content_type='application/json', **auth)
        self.by_venue.refresh_from_db()
        self.assertFalse(self.by_venue.suppressed)    # both flags cleared
        self.assertFalse(self.by_venue.is_duplicate)
        self.assertIn(self.by_venue.id, self._search("Bohnengold"))  # back on site


class FilterEventsTests(TestCase):
    def setUp(self):
        self.soon = upcoming_utc_when(5)
        self.cheap = Event.objects.create(
            name="Cheap Night", artist="DJ One", price="$50",
            start_date=self.soon, is_event=True, is_duplicate=False)
        self.pricey = Event.objects.create(
            name="Pricey Night", artist="DJ Two", price="MXN 900",
            start_date=self.soon, is_event=True, is_duplicate=False)

    def _filter(self, filters):
        res = self.client.post('/v1/event/filter/', {'filters': filters},
                               content_type='application/json')
        self.assertEqual(res.status_code, 200)
        return [e['id'] for e in res.json()['data']]

    def test_unknown_filter_type_is_rejected(self):
        # "run" is offered by the admin UI but has no server handler. Combined
        # with other filters, silently dropping it produced plausible-looking,
        # wrong results; rejecting tells the caller the constraint didn't apply.
        res = self.client.post('/v1/event/filter/',
                               {'filters': [{"type": "run", "condition": "equal",
                                             "values": ["x"]}]},
                               content_type='application/json')
        self.assertNotEqual(res.status_code, 200)

    def test_price_or_conjunction_is_rejected(self):
        # Price is Python-matched post-SQL and always ANDs; honoring "Or" is
        # unimplemented, and returning an intersection labelled success when
        # the user asked for a union is worse than a clean error.
        res = self.client.post('/v1/event/filter/',
                               {'filters': [
                                   {"type": "artist", "condition": "equal",
                                    "values": ["DJ One"]},
                                   {"type": "price", "condition": "between",
                                    "values": ["0", "100"], "conjugation": "or"}]},
                               content_type='application/json')
        self.assertNotEqual(res.status_code, 200)

    def test_known_account_filter_still_works(self):
        ids = self._filter([{"type": "account", "condition": "equal",
                             "values": ["nobody-by-this-name"]}])
        self.assertEqual(ids, [])

    def test_or_conjugation_returns_union_not_intersection(self):
        # The UI sends conjugation per filter; it was ignored and everything
        # ANDed, so an "Or" selection wrongly returned the intersection.
        ids = self._filter([
            {"type": "artist", "condition": "equal", "values": ["DJ One"],
             "conjugation": "or"},
            {"type": "artist", "condition": "equal", "values": ["DJ Two"],
             "conjugation": "or"},
        ])
        self.assertIn(self.cheap.id, ids)
        self.assertIn(self.pricey.id, ids)

    def test_or_works_with_the_payload_the_UI_actually_sends(self):
        # Filter.tsx renders the conjugation dropdown only from the SECOND
        # filter onward, so filter 0 always arrives as "and". ANDing it before
        # applying or_q made "DJ One Or DJ Two" return zero rows.
        ids = self._filter([
            {"type": "artist", "condition": "equal", "values": ["DJ One"],
             "conjugation": "and"},
            {"type": "artist", "condition": "equal", "values": ["DJ Two"],
             "conjugation": "or"},
        ])
        self.assertIn(self.cheap.id, ids)
        self.assertIn(self.pricey.id, ids)

    def test_malformed_date_filter_rejected(self):
        res = self.client.post(
            '/v1/event/filter/',
            {'filters': [{"type": "date", "condition": "between",
                          "values": ["not-a-date"]}]},
            content_type='application/json')
        self.assertNotEqual(res.status_code, 200)

    def test_non_date_filter_still_excludes_past_events(self):
        # The date cutoff must apply to every filter type, not just "date".
        past = Event.objects.create(
            name="Old Night", artist="DJ One", price="$50",
            start_date=timezone.now() - timedelta(days=60),
            is_event=True, is_duplicate=False)
        ids = self._filter([{"type": "artist", "condition": "equal",
                             "values": ["DJ One"]}])
        self.assertNotIn(past.id, ids)
        self.assertIn(self.cheap.id, ids)

    def test_multiple_filters_are_combined_not_overwritten(self):
        # Previously only the LAST filter applied, so this returned the pricey
        # event too. Both filters must narrow the result together.
        ids = self._filter([
            {"type": "price", "condition": "between", "values": ["0", "100"]},
            {"type": "artist", "condition": "equal", "values": ["DJ One"]},
        ])
        self.assertIn(self.cheap.id, ids)
        self.assertNotIn(self.pricey.id, ids)

    def test_price_filter_matches_currency_strings(self):
        ids = self._filter([{"type": "price", "condition": "between",
                             "values": ["0", "100"]}])
        self.assertIn(self.cheap.id, ids)
        self.assertNotIn(self.pricey.id, ids)

    def test_empty_filter_list_is_rejected(self):
        res = self.client.post('/v1/event/filter/', {'filters': []},
                               content_type='application/json')
        self.assertNotEqual(res.status_code, 500)


class SamePostRedundancyTests(TestCase):
    """Guards the --exact pass from suppressing distinct events.

    Legacy carousel rows all carry the parent post URL as orig_link, so
    migration 0010 backfills every slide of a roundup to ONE shortcode.
    Collapsing on shortcode alone would permanently hide real events.
    """

    def _sig(self, name, day=None):
        from datetime import date
        return {'id': 0, 'name': (name or '').casefold(), 'artist': '',
                'venue': '', 'date': day or date(2026, 9, 1)}

    def test_no_titles_counts_as_rescrape(self):
        # 72% of production rows have no name; two nameless rows of one post
        # are the re-scrape case that made 23k surplus rows.
        from event.dedupe import same_post_is_redundant
        self.assertTrue(same_post_is_redundant(self._sig(''), self._sig('')))

    def test_same_title_counts_as_rescrape(self):
        from event.dedupe import same_post_is_redundant
        self.assertTrue(same_post_is_redundant(
            self._sig('cosecha de maiz'), self._sig('cosecha del maiz')))

    def test_different_titles_are_distinct_events(self):
        # A roundup carousel: two real events in one post must NOT be collapsed.
        from event.dedupe import same_post_is_redundant
        self.assertFalse(same_post_is_redundant(
            self._sig('friday warehouse rave'), self._sig('sunday rooftop brunch')))

    def test_different_dates_are_distinct_events(self):
        from datetime import date
        from event.dedupe import same_post_is_redundant
        self.assertFalse(same_post_is_redundant(
            self._sig('weekly session', date(2026, 9, 1)),
            self._sig('weekly session', date(2026, 9, 8))))

    def test_weekday_prefix_on_the_same_post_is_the_same_event(self):
        # 2026-12-17 / run 580, sofarsoundsla DhCBAQ7nsUY, events 105299 and
        # 105300. distinctive_titles is False because "thursday" is leftover
        # on one side (token_sort of the cores is 80, and partial overlap
        # refuses a subset). Same post, same night: one title merely
        # prepends the weekday.
        from event.dedupe import distinctive_titles, same_post_is_redundant
        a = self._sig('thursday winter series with visa')
        b = self._sig('winter series with visa')
        self.assertFalse(distinctive_titles(a, b))
        self.assertTrue(same_post_is_redundant(a, b))

    def test_weekday_prefix_on_different_dates_stays_distinct(self):
        from datetime import date
        from event.dedupe import same_post_is_redundant
        self.assertFalse(same_post_is_redundant(
            self._sig('thursday winter series with visa', date(2026, 12, 17)),
            self._sig('winter series with visa', date(2026, 12, 19))))

    def test_early_and_late_sets_on_one_post_stay_distinct(self):
        from event.dedupe import same_post_is_redundant
        self.assertFalse(same_post_is_redundant(
            self._sig('night market early'),
            self._sig('night market late')))

    def test_different_headliners_on_one_post_stay_distinct(self):
        from event.dedupe import same_post_is_redundant
        self.assertFalse(same_post_is_redundant(
            self._sig('garden hosted by remoto rec'),
            self._sig('green hosted by handmade dj')))


class SamePostAsymmetryTests(TestCase):
    """A nameless row next to a named one on a DIFFERENT day must queue for
    review, not auto-hide — plausibly a roundup with one unnamed slide."""

    def _sig(self, name, day):
        from datetime import date
        return {'id': 0, 'name': (name or ''), 'artist': '', 'venue': '',
                'date': day}

    def test_nameless_vs_named_different_day_queues(self):
        from datetime import date
        from event.dedupe import same_post_is_redundant
        self.assertFalse(same_post_is_redundant(
            self._sig('fri rave', date(2026, 9, 4)),
            self._sig('', date(2026, 9, 5))))

    def test_nameless_vs_named_same_day_is_rescrape(self):
        from datetime import date
        from event.dedupe import same_post_is_redundant
        self.assertTrue(same_post_is_redundant(
            self._sig('fri rave', date(2026, 9, 4)),
            self._sig('', date(2026, 9, 4))))


class SearchVariantsAndHandleTests(TestCase):
    """Owner feedback 2026-08-30: "hip-hop, hiphop, hip hop should return the
    same results" and "you should be able to search the Instagram handle that
    the event was posted by"."""

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from c_admin.models import Account
        from c_auth.models import User
        import jwt
        u = User.objects.create(email='s@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        soon = upcoming_utc_when(7)
        self.acct = Account.objects.create(user='bar_oriente')
        self.hyphen = Event.objects.create(name='Friday Night', genres='hip-hop, rap',
                                           start_date=soon, is_event=True,
                                           is_duplicate=False)
        self.solid = Event.objects.create(name='HipHop Sundays', start_date=soon,
                                          is_event=True, is_duplicate=False)
        self.by_acct = Event.objects.create(name='Oriente Takeover', poster=self.acct,
                                            start_date=soon, is_event=True,
                                            is_duplicate=False)

    def _search(self, q):
        r = self.client.get(f'/v1/event/search/?query={q}',
                            HTTP_AUTHORIZATION='Token ' + self.tok).json()
        return {e['name'] for e in (r.get('data') or [])}

    def test_spelling_variants_meet_in_the_middle(self):
        # every spelling finds both the hyphenated genre and the solid title
        for q in ('hiphop', 'hip-hop', 'hip%20hop'):
            names = self._search(q)
            self.assertIn('Friday Night', names, q)
            self.assertIn('HipHop Sundays', names, q)

    def test_instagram_handle_finds_the_accounts_events(self):
        self.assertIn('Oriente Takeover', self._search('bar_oriente'))

    def test_handle_with_space_instead_of_underscore(self):
        # a person types "bar oriente"; the handle is bar_oriente
        self.assertIn('Oriente Takeover', self._search('bar%20oriente'))

    def test_unrelated_term_still_empty(self):
        self.assertEqual(self._search('zzqqxx'), set())
