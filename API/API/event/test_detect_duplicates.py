"""Tests for the detect_duplicates management command (Ticket 1)."""
from datetime import date, timedelta

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from event.management.commands.detect_duplicates import completeness, suggested_keep
from event.dedupe import FUZZY_THRESHOLD, score_pair, street_numbers
from c_admin.models import Account
from event.fixture_dates import upcoming_utc_when
from event.models import Event, EventMatch, Venue


class KeeperChoiceTests(TestCase):
    """The keeper of a same-post group must be the row that best IDENTIFIES the
    event. Reproduces production rows #73564 (dated, sparse) vs #73561
    (undated, but artist+genres filled): the dated row must win."""

    def test_dated_sparse_row_beats_undated_row_with_more_fields(self):
        dated = Event(name=None, start_date=timezone.now(),
                      ticket_link='https://www.instagram.com/p/x/',
                      orig_thumb='https://img/x__0.jpg')
        undated = Event(name=None, start_date=None,
                        artist='Girl Ultra', genres='trance, dark pop',
                        ticket_link='https://www.instagram.com/p/x/',
                        orig_thumb='https://img/x__1.jpg')
        self.assertGreater(completeness(dated), completeness(undated))

    def test_titled_row_beats_untitled_row_with_more_fields(self):
        titled = Event(name='Slow It Down', orig_thumb='https://img/a.jpg')
        untitled = Event(name=None, artist='a', genres='b', price='10',
                         orig_thumb='https://img/b.jpg')
        self.assertGreater(completeness(titled), completeness(untitled))

    def test_the_flyer_with_more_extracted_text_wins_a_field_count_tie(self):
        # Owner 2026-11-14: on the duplicates page the fuller flyer is
        # obviously the one to keep, but presence-only scoring tied two
        # rows that both had a name, artist and time, so the older id won.
        day = timezone.now()
        thin = Event(name='Party', start_date=day, artist='DJ',
                     start_time='22:00')
        full = Event(name='Party at Club X with a long lineup',
                     start_date=day,
                     artist='DJ Foo, DJ Bar, DJ Baz',
                     start_time='22:00')
        self.assertEqual(
            completeness(thin)[0], completeness(full)[0],
            'guard: both rows identify the event, so volume can decide')
        self.assertGreater(completeness(full)[1], completeness(thin)[1])
        self.assertGreater(completeness(full), completeness(thin))

    def test_more_flyer_text_beats_a_row_with_more_fields_but_less_text(self):
        # Owner 2026-11-14: the image with more words on it first, then the
        # listing with more information. A short title with time/price/genre
        # filled must not beat a long lineup pulled off the fuller flyer.
        day = timezone.now()
        wordy = Event(
            name='Paint and Sound Workshop at Poppy Wellness Lounge tonight',
            start_date=day)
        terse = Event(name='Workshop', start_date=day, artist='A Painter',
                      start_time='18:00', price='20', genres='art')
        self.assertGreater(completeness(wordy), completeness(terse))


class SuggestedKeepReasonTests(TestCase):
    """The review page used to label every suggested keep "More text".
    The pick itself already used every completeness() tier; the label
    must name the tier that actually decided (owner 2027-01-02). Ranking
    stays completeness() then oldest id — this only names the winner."""

    def _pick(self, *rows):
        saved = []
        for row in rows:
            row.save()
            saved.append(row)
        winner, reason = suggested_keep(saved)
        return winner, reason

    def test_a_dated_or_titled_row_is_kept_for_title_or_date(self):
        day = timezone.now()
        dated = Event(name='Party', start_date=day)
        undated = Event(name='Party at Club X with a long lineup',
                        start_date=None, artist='DJ Foo, DJ Bar, DJ Baz')
        self.assertGreater(completeness(dated), completeness(undated),
                           'guard: identifying fields still decide the pick')
        winner, reason = self._pick(dated, undated)
        self.assertEqual(winner.name, 'Party')
        self.assertEqual(reason, 'Title or date')

    def test_the_fuller_flyer_is_kept_for_more_text(self):
        day = timezone.now()
        thin = Event(name='Party', start_date=day, artist='DJ',
                     start_time='22:00')
        full = Event(name='Party at Club X with a long lineup',
                     start_date=day,
                     artist='DJ Foo, DJ Bar, DJ Baz',
                     start_time='22:00')
        winner, reason = self._pick(thin, full)
        self.assertEqual(winner.name, full.name)
        self.assertEqual(reason, 'More text')

    def test_equal_text_with_more_filled_fields_says_so(self):
        # Same identifying fields and the same character count; one row
        # filled two descriptive fields, the other filled one.
        day = timezone.now()
        one_field = Event(name='Show', start_date=day, artist='AB')
        two_fields = Event(name='Show', start_date=day,
                           start_time='A', artist='B')
        self.assertEqual(completeness(one_field)[:2], completeness(two_fields)[:2],
                         'guard: identifying and volume tie so fields can decide')
        self.assertGreater(completeness(two_fields)[2], completeness(one_field)[2])
        winner, reason = self._pick(one_field, two_fields)
        self.assertEqual(winner.start_time, 'A')
        self.assertEqual(reason, 'More filled fields')

    def test_a_ticket_link_or_thumbnail_is_named_when_that_decides(self):
        day = timezone.now()
        bare = Event(name='Show', start_date=day, artist='DJ')
        with_media = Event(name='Show', start_date=day, artist='DJ',
                           ticket_link='https://tickets.example/show',
                           orig_thumb='https://img/show.jpg')
        self.assertEqual(completeness(bare)[:3], completeness(with_media)[:3],
                         'guard: only media can decide this pair')
        winner, reason = self._pick(bare, with_media)
        self.assertEqual(winner.ticket_link, with_media.ticket_link)
        self.assertEqual(reason, 'Ticket link or thumbnail')

    def test_a_full_tie_keeps_the_older_listing(self):
        day = timezone.now()
        older = Event(name='Show', start_date=day, artist='DJ')
        newer = Event(name='Show', start_date=day, artist='DJ')
        winner, reason = self._pick(older, newer)
        self.assertEqual(winner.id, older.id)
        self.assertEqual(reason, 'Older listing')

    def test_a_three_row_group_names_the_reason_against_the_runner_up(self):
        # Winner beats one rival on title/date and the other on text.
        # The closest rival lost on text, so that is the deciding reason.
        day = timezone.now()
        thin = Event(name='Party', start_date=day, artist='DJ')
        full = Event(name='Party at Club X with a long lineup',
                     start_date=day, artist='DJ Foo, DJ Bar')
        undated = Event(name='Party at Club X with an even longer lineup',
                        start_date=None, artist='DJ Foo, DJ Bar, DJ Baz')
        winner, reason = self._pick(thin, full, undated)
        self.assertEqual(winner.name, full.name)
        self.assertEqual(reason, 'More text')


class BlankPairGuardTests(TestCase):
    """Keyed nameless rows from the same post are ambiguous (one event split
    per slide, or N distinct events?) and normally queue for review. But a
    row with NO extracted text at all is not a listing a reviewer could
    rescue — it cannot show in the date feed or match a search — so --exact
    collapses it behind its post-mate instead of queueing a blank card. When
    BOTH sides carry some text, the pair still queues."""

    def _row(self, key, **kw):
        base = dict(shortcode='ABC123', source_key=key, is_duplicate=False,
                    suppressed=False, is_event=False,
                    orig_link='https://www.instagram.com/p/ABC123/',
                    orig_thumb='https://img/%s.jpg' % key)   # thumbs differ per slide
        base.update(kw)
        return Event.objects.create(**base)

    def _assert_collapsed(self, expected_keeper):
        self.assertEqual(EventMatch.objects.filter(status='pending').count(), 0)
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 1)
        hidden = Event.objects.get(suppressed=True)
        self.assertEqual(hidden.canonical_id, expected_keeper.id)
        self.assertFalse(Event.objects.get(id=expected_keeper.id).suppressed)

    def _assert_queued(self):
        self.assertEqual(EventMatch.objects.filter(status='pending').count(), 1)
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_two_textless_rows_collapse(self):
        a = self._row('ABC123__0__0', name=None, start_date=None)
        self._row('ABC123__1__0', name=None, start_date=None)
        call_command('detect_duplicates', '--exact')
        self._assert_collapsed(expected_keeper=a)

    def test_textless_row_collapses_behind_artist_row(self):
        self._row('ABC123__0__0', name=None, start_date=None)
        with_artist = self._row('ABC123__1__0', name=None, start_date=None,
                                artist='Girl Ultra')
        call_command('detect_duplicates', '--exact')
        self._assert_collapsed(expected_keeper=with_artist)

    def test_textless_row_collapses_behind_dated_row(self):
        self._row('ABC123__0__0', name=None, start_date=None)
        dated = self._row('ABC123__1__0', name=None, start_date=timezone.now())
        call_command('detect_duplicates', '--exact')
        self._assert_collapsed(expected_keeper=dated)

    def test_two_artist_rows_without_title_or_date_still_queue(self):
        # Both sides carry text a reviewer can compare: could be two distinct
        # roundup events the extractor could not title — a human decides.
        # is_event=True is explicit here: the ambiguity rule is about rows a
        # visitor can actually see. A pair where BOTH sides are non-events is
        # collapsed instead (see RoundupClusterTests).
        self._row('ABC123__0__0', name=None, start_date=None, artist='DJ A', is_event=True)
        self._row('ABC123__1__0', name=None, start_date=None, artist='DJ B', is_event=True)
        call_command('detect_duplicates', '--exact')
        self._assert_queued()

    def test_dated_row_vs_artist_row_still_queues(self):
        self._row('ABC123__0__0', name=None, start_date=timezone.now(), is_event=True)
        self._row('ABC123__1__0', name=None, start_date=None, artist='DJ B', is_event=True)
        call_command('detect_duplicates', '--exact')
        self._assert_queued()

    def test_legacy_row_vs_keyed_row_both_with_text_still_queues(self):
        # The common production shape: an old row with no source_key next to
        # a new keyed one. Keying must not change the reviewability rule.
        self._row(None, name=None, start_date=None, artist='DJ A', is_event=True)
        self._row('ABC123__1__0', name=None, start_date=None, artist='DJ B', is_event=True)
        call_command('detect_duplicates', '--exact')
        self._assert_queued()

    def test_thumbnail_only_row_never_outranks_text_row(self):
        # A row that is only a thumbnail + link must lose to a row carrying
        # real extracted text, even if the text row has no thumbnail at all.
        media_only = self._row('ABC123__0__0', name=None, start_date=None,
                               ticket_link='https://www.instagram.com/p/ABC123/')
        text_row = self._row('ABC123__1__0', name=None, start_date=None,
                             artist='Girl Ultra', orig_thumb=None)
        call_command('detect_duplicates', '--exact')
        self._assert_collapsed(expected_keeper=text_row)
        self.assertTrue(Event.objects.get(id=media_only.id).suppressed)

    def test_full_tie_keeps_oldest_row(self):
        # Two rows identical on every scored field: the tie-break is the
        # lowest id (first seen), so re-runs are deterministic.
        first = self._row('ABC123__0__0', name=None, start_date=None,
                          orig_thumb='https://img/same.jpg')
        self._row('ABC123__1__0', name=None, start_date=None,
                  orig_thumb='https://img/same.jpg')
        call_command('detect_duplicates', '--exact')
        self._assert_collapsed(expected_keeper=first)


class RoundupClusterTests(TestCase):
    """A post that yields several DISTINCT events must keep one row per
    event, collapse drift twins WITHIN each event, and must not queue the
    distinct events against each other. Replays the 2026-08-27 finding: with
    one keeper per post, 3 of 4 drift twins were queued and every distinct
    event became a 'same-post pair' for the owner."""

    def _row(self, key, name, day, shortcode='RENATE', **kw):
        base = dict(shortcode=shortcode, source_key=key, name=name,
                    start_date=upcoming_utc_when(day),
                    is_duplicate=False, suppressed=False, is_event=True,
                    orig_link='https://www.instagram.com/p/%s/' % shortcode,
                    orig_thumb='https://img/%s.jpg' % key)
        base.update(kw)
        return Event.objects.create(**base)

    def _pending(self):
        return EventMatch.objects.filter(status='pending').count()

    def test_distinct_events_of_one_post_are_not_queued_or_hidden(self):
        self._row('RENATE__ea', 'GARDEN hosted by Remoto Rec', 0)
        self._row('RENATE__eb', 'GREEN hosted by Handmade DJ', 1)
        self._row('RENATE__ec', 'RED hosted by Franz Scala', 2)
        call_command('detect_duplicates', '--exact')
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)
        self.assertEqual(self._pending(), 0)

    def test_weekday_prefix_twins_of_one_carousel_collapse(self):
        # Run 580 / DhCBAQ7nsUY: "Thursday Winter Series with Visa" (105299)
        # and "Winter Series with Visa" (105300) were left as two rows.
        keeper = self._row(
            'DhCBAQ7nsUY__ea', 'Thursday Winter Series with Visa', 0,
            shortcode='DhCBAQ7nsUY', artist='Saburnia, Dj Merbear, The Aces')
        twin = self._row(
            'DhCBAQ7nsUY__eb', 'Winter Series with Visa', 0,
            shortcode='DhCBAQ7nsUY', artist='Saburniaaa, Djmerbear, The Aces')
        call_command('detect_duplicates', '--exact')
        keeper.refresh_from_db()
        twin.refresh_from_db()
        hidden = [e for e in (keeper, twin) if e.suppressed]
        kept = [e for e in (keeper, twin) if not e.suppressed]
        self.assertEqual(len(hidden), 1)
        self.assertEqual(len(kept), 1)
        self.assertEqual(hidden[0].canonical_id, kept[0].id)
        self.assertEqual(self._pending(), 0)

    def test_same_series_name_on_two_nights_of_one_post_stays_apart(self):
        self._row('DhCBAQ7nsUY__ea', 'Thursday Winter Series with Visa', 0,
                  shortcode='DhCBAQ7nsUY')
        self._row('DhCBAQ7nsUY__eb', 'Winter Series with Visa', 2,
                  shortcode='DhCBAQ7nsUY')
        call_command('detect_duplicates', '--exact')
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)
        self.assertEqual(self._pending(), 0)

    def test_drift_twin_collapses_into_its_own_event_not_the_first_row(self):
        a = self._row('RENATE__ea', 'GARDEN hosted by Remoto Rec', 0, artist='Atomlui')
        b = self._row('RENATE__eb', 'GREEN hosted by Handmade DJ', 1)
        twin = self._row('RENATE__eb2', 'Green hosted by Handmade DJ', 1)  # re-extraction drift
        call_command('detect_duplicates', '--exact')
        for e in (a, b, twin):
            e.refresh_from_db()
        self.assertTrue(twin.suppressed)
        self.assertEqual(twin.canonical_id, b.id)           # its own event, not row A
        self.assertFalse(a.suppressed)
        self.assertFalse(b.suppressed)
        self.assertEqual(self._pending(), 0)

    def test_single_event_post_behaviour_unchanged(self):
        keeper = self._row('P__0__0', 'Klubnacht', 0, shortcode='P', artist='X')
        self._row('P__0__1', 'Klubnacht', 0, shortcode='P')
        call_command('detect_duplicates', '--exact')
        hidden = Event.objects.filter(shortcode='P', suppressed=True)
        self.assertEqual(hidden.count(), 1)
        self.assertEqual(hidden.get().canonical_id, keeper.id)
        self.assertEqual(self._pending(), 0)

    def test_re_scrape_with_blank_shortcode_still_collapses_via_orig_link(self):
        # Exact used to require shortcode IS NOT NULL, so a twin that only
        # carried the Instagram URL never joined the post cluster and could
        # later fuzzy-match as a weak review card (LAF-218).
        keeper = self._row('De9o1__0__0', 'The Dark Monday', 0,
                           shortcode='De9o1Lwoqip', artist='DJ Luidor')
        twin = self._row('De9o1__0__1', 'The Dark Monday', 0,
                         shortcode=None,
                         orig_link='https://www.instagram.com/reel/De9o1Lwoqip/')
        call_command('detect_duplicates', '--exact')
        twin.refresh_from_db(); keeper.refresh_from_db()
        self.assertTrue(twin.suppressed)
        self.assertEqual(twin.canonical_id, keeper.id)
        self.assertEqual(twin.shortcode, 'De9o1Lwoqip')
        self.assertEqual(self._pending(), 0)

    def test_pair_of_non_events_is_collapsed_not_queued(self):
        # Owner feedback 2026-08-30: "most of the events in the duplicate
        # pairs section are not actually events". Measured: 85 of 165 pending
        # pairs had BOTH sides is_event != True. Such a row shows nowhere (the
        # feed filters duplicates, search excludes is_event=False), so there is
        # nothing for a reviewer to rescue and nothing to compare.
        a = self._row('P__0__0', None, 0, shortcode='P', is_event=False,
                      start_date=None, venue=None, artist='DJ A')
        self._row('P__0__1', None, 0, shortcode='P', is_event=False,
                  start_date=None, artist='DJ B')
        call_command('detect_duplicates', '--exact')
        self.assertEqual(self._pending(), 0)
        self.assertEqual(Event.objects.filter(shortcode='P', suppressed=True).count(), 1)
        self.assertEqual(Event.objects.get(shortcode='P', suppressed=True).canonical_id, a.id)

    def test_non_event_pair_one_day_apart_collapses_deliberately(self):
        # Decided behaviour (review 2026-08-31), not an accident: two rows
        # that are BOTH explicitly not-an-event collapse even when their dates
        # sit within the ±1-day nightlife tolerance and secondary fields
        # differ. Neither row can appear in any feed or search, so review
        # would be a choice between two invisible rows; the loser stays
        # restorable from the merged scope.
        self._row('P__0__0', None, 0, shortcode='P', is_event=False,
                  artist='DJ A', genres='house')
        self._row('P__0__1', None, 1, shortcode='P', is_event=False,
                  artist='DJ B', genres='techno')
        call_command('detect_duplicates', '--exact')
        self.assertEqual(self._pending(), 0)
        hidden = Event.objects.filter(shortcode='P', suppressed=True)
        visible = Event.objects.filter(shortcode='P', suppressed=False)
        self.assertEqual(hidden.count(), 1)
        self.assertEqual(visible.count(), 1)
        self.assertEqual(hidden.get().canonical_id, visible.get().id)

    def test_unclassified_row_is_not_treated_as_a_non_event(self):
        # is_event NULL means "never classified", not "not an event":
        # search_events filters ~Q(is_event=False) precisely so NULL rows stay
        # findable. A findable row must keep its review.
        self._row('P__0__0', None, 0, shortcode='P', is_event=None,
                  start_date=None, artist='DJ A')
        self._row('P__0__1', None, 0, shortcode='P', is_event=False,
                  start_date=None, artist='DJ B')
        call_command('detect_duplicates', '--exact')
        self.assertEqual(self._pending(), 1)
        self.assertEqual(Event.objects.filter(shortcode='P', suppressed=True).count(), 0)

    def test_non_event_beside_a_real_event_still_queues(self):
        # Only a pair where BOTH sides are non-events is safe to collapse: if
        # one side is a real listing the classification may simply be wrong on
        # the other, so a human decides.
        self._row('P__0__0', None, 0, shortcode='P', is_event=False,
                  start_date=None, artist='DJ A')
        self._row('P__0__1', None, 0, shortcode='P', is_event=True,
                  start_date=None, artist='DJ B')
        call_command('detect_duplicates', '--exact')
        self.assertEqual(self._pending(), 1)
        self.assertEqual(Event.objects.filter(shortcode='P', suppressed=True).count(), 0)

    def test_oldest_textless_row_does_not_swallow_a_roundup(self):
        # Review finding 2026-08-28: a nameless/dateless row that is the
        # OLDEST of the post seeded a cluster that absorbed every distinct
        # titled event (an empty signature contradicts nothing), re-queueing
        # them all. It must attach last and hide; the events stay distinct.
        blank = self._row('RENATE__0__0', None, 0, artist='DJ A', start_date=None)
        a = self._row('RENATE__ea', 'GARDEN hosted by Remoto Rec', 0)
        self._row('RENATE__eb', 'GREEN hosted by Handmade DJ', 1)
        self._row('RENATE__ec', 'RED hosted by Franz Scala', 2)
        call_command('detect_duplicates', '--exact')
        blank.refresh_from_db()
        self.assertTrue(blank.suppressed)
        self.assertEqual(blank.canonical_id, a.id)
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 1)
        self.assertEqual(self._pending(), 0)

    def test_existing_pending_pair_that_now_qualifies_is_collapsed(self):
        # Found live (2026-08-28): an identical-title, identical-date pair sat
        # in the owner's queue because an existing EventMatch, even a merely
        # PENDING one, made the collapse branch skip it.
        keeper = self._row('P__0__0', 'ferrazmusic', 0, shortcode='P', artist='X')
        twin = self._row('P__0__1', 'ferrazmusic', 0, shortcode='P')
        EventMatch.objects.create(event_a=keeper, event_b=twin, score=0.0,
                                  match_type='exact_link', status='pending')
        call_command('detect_duplicates', '--exact')
        twin.refresh_from_db()
        self.assertTrue(twin.suppressed)
        self.assertEqual(twin.canonical_id, keeper.id)
        self.assertEqual(EventMatch.objects.get(event_a=keeper, event_b=twin).status, 'confirmed')
        self.assertEqual(self._pending(), 0)

    def test_rejected_pair_is_never_reopened(self):
        # The owner said "not duplicates": the nightly pass must respect it
        # even though the rows look identical.
        a = self._row('P__0__0', 'ferrazmusic', 0, shortcode='P', artist='X')
        b = self._row('P__0__1', 'ferrazmusic', 0, shortcode='P')
        EventMatch.objects.create(event_a=a, event_b=b, score=0.0,
                                  match_type='exact_link', status='rejected')
        call_command('detect_duplicates', '--exact')
        b.refresh_from_db()
        self.assertFalse(b.suppressed)
        self.assertEqual(EventMatch.objects.get(event_a=a, event_b=b).status, 'rejected')

    def test_confirmed_pair_is_never_reopened_even_after_owner_restores_the_row(self):
        # The critical case: a pair was collapsed (confirmed), then the owner
        # restored the row via remove_duplicate_label, which clears the Event
        # fields but never touches EventMatch. The match stays 'confirmed' and
        # a re-run must not re-hide the row the owner explicitly brought back.
        keeper = self._row('P__0__0', 'ferrazmusic', 0, shortcode='P', artist='X')
        twin = self._row('P__0__1', 'ferrazmusic', 0, shortcode='P')
        EventMatch.objects.create(event_a=keeper, event_b=twin, score=100.0,
                                  match_type='exact_link', status='confirmed')
        twin.suppressed = False; twin.canonical = None
        twin.is_duplicate = False; twin.duplicate_link = None
        twin.save()
        call_command('detect_duplicates', '--exact')
        twin.refresh_from_db()
        self.assertFalse(twin.suppressed)
        self.assertEqual(EventMatch.objects.get(event_a=keeper, event_b=twin).status, 'confirmed')

    def test_nameless_rows_collapse_behind_the_titled_event(self):
        # Unchanged behaviour: nameless, dateless per-slide rows join the
        # titled event's cluster and hide behind it (they carry no evidence of
        # being a distinct event), exactly as the 25k-row collapse did.
        titled = self._row('RENATE__ea', 'GARDEN hosted by Remoto Rec', 0)
        self._row('RENATE__0__1', None, 0, artist='DJ A', start_date=None)
        self._row('RENATE__0__2', None, 0, artist='DJ B', start_date=None)
        call_command('detect_duplicates', '--exact')
        hidden = Event.objects.filter(shortcode='RENATE', suppressed=True)
        self.assertEqual(hidden.count(), 2)
        self.assertTrue(all(h.canonical_id == titled.id for h in hidden))
        self.assertEqual(self._pending(), 0)


class ResolveDeleteBothTests(TestCase):
    """Owner feedback 2026-08-30: "there should be a way to delete both of
    the suggested duplicates". delete_both hard-deletes both events of a pair
    and blacklists their posts (same rule as AdminEvent.delete) so the
    nightly scrape cannot re-ingest either."""

    def setUp(self):
        from c_auth.models import User
        import jwt
        u = User.objects.create(email='del@test.dev', usertype='admin')
        u.set_password('x'); u.save()
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        self.a = Event.objects.create(name='A', orig_link='https://ig/p/AA/', is_event=True)
        self.b = Event.objects.create(name='B', orig_link='https://ig/p/BB/', is_event=True)
        self.m = EventMatch.objects.create(event_a=self.a, event_b=self.b,
                                           score=0.0, match_type='exact_link',
                                           status='pending')

    def _resolve(self, action):
        return self.client.post('/v1/event/matches/resolve/',
                                {'match_id': self.m.id, 'action': action},
                                content_type='application/json',
                                HTTP_AUTHORIZATION='Token ' + self.tok)

    def test_delete_both_removes_events_and_blacklists(self):
        from event.models import BlacklistedLink
        r = self._resolve('delete_both')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Event.objects.filter(id__in=[self.a.id, self.b.id]).exists())
        self.assertFalse(EventMatch.objects.filter(id=self.m.id).exists())
        self.assertEqual(BlacklistedLink.objects.filter(
            url__in=['https://ig/p/AA/', 'https://ig/p/BB/']).count(), 2)

    def test_unknown_action_still_rejected(self):
        r = self._resolve('obliterate')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Event.objects.filter(id=self.a.id, suppressed=True).exists())
        self.assertTrue(EventMatch.objects.filter(id=self.m.id, status='pending').exists())

    def test_delete_both_spares_the_link_a_third_event_still_uses(self):
        # exact-link cluster of 3: deleting one pair must NOT blacklist the
        # shared post, or the scrape could never refresh the survivor.
        from event.models import BlacklistedLink
        shared = 'https://ig/p/SHARED/'
        for ev in (self.a, self.b):
            ev.orig_link = shared
            ev.save(update_fields=['orig_link'])
        survivor = Event.objects.create(name='C', orig_link=shared,
                                        is_event=True)
        r = self._resolve('delete_both')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Event.objects.filter(id__in=[self.a.id, self.b.id]).exists())
        self.assertTrue(Event.objects.filter(id=survivor.id).exists())
        self.assertFalse(BlacklistedLink.objects.filter(url=shared).exists())

    def test_admin_delete_spares_the_link_a_survivor_still_uses(self):
        # The cluster review's "keep this one" deletes the losers through
        # admin/event/ DELETE; the keeper shares their orig_link. The keeper's
        # post must stay scrapeable.
        from event.models import BlacklistedLink
        shared = 'https://ig/p/KEEPME/'
        keeper = Event.objects.create(name='keeper', orig_link=shared,
                                      is_event=True)
        losers = [Event.objects.create(name=f'loser{i}', orig_link=shared,
                                       is_event=True) for i in range(2)]
        solo = Event.objects.create(name='solo junk',
                                    orig_link='https://ig/p/JUNK/',
                                    is_event=True)
        r = self.client.delete('/v1/admin/event/',
                               {'events': [e.id for e in losers] + [solo.id]},
                               content_type='application/json',
                               HTTP_AUTHORIZATION='Token ' + self.tok)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(Event.objects.filter(id=keeper.id).exists())
        self.assertFalse(Event.objects.filter(
            id__in=[e.id for e in losers] + [solo.id]).exists())
        # shared link spared, solo junk's link blacklisted as before
        self.assertFalse(BlacklistedLink.objects.filter(url=shared).exists())
        self.assertTrue(BlacklistedLink.objects.filter(
            url='https://ig/p/JUNK/').exists())

    def test_admin_delete_blacklists_when_the_only_other_row_has_passed(self):
        # Deleting a recurring series from the admin page deletes every FUTURE
        # occurrence; the past ones stay until the purge, but nobody can see
        # them and nothing refreshes them, so they must not hold the post
        # open: without the blacklist a recovery re-scrape would put the
        # deleted dates straight back.
        from event.models import BlacklistedLink
        shared = 'https://ig/p/SERIES/'
        past = Event.objects.create(name='weekly', orig_link=shared, is_event=True,
                                    start_date=timezone.now() - timedelta(days=10))
        future = [Event.objects.create(name='weekly', orig_link=shared, is_event=True,
                                       start_date=upcoming_utc_when(7 * i))
                  for i in (1, 2)]
        r = self.client.delete('/v1/admin/event/',
                               {'events': [e.id for e in future]},
                               content_type='application/json',
                               HTTP_AUTHORIZATION='Token ' + self.tok)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(Event.objects.filter(id=past.id).exists())
        self.assertFalse(Event.objects.filter(id__in=[e.id for e in future]).exists())
        self.assertTrue(BlacklistedLink.objects.filter(url=shared).exists())

    def test_delete_both_blacklists_when_the_third_row_has_passed(self):
        # Same rule on the review page's delete_both.
        from event.models import BlacklistedLink
        shared = 'https://ig/p/SHARED/'
        for ev in (self.a, self.b):
            ev.orig_link = shared
            ev.save(update_fields=['orig_link'])
        Event.objects.create(name='C', orig_link=shared, is_event=True,
                             start_date=timezone.now() - timedelta(days=10))
        r = self._resolve('delete_both')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(BlacklistedLink.objects.filter(url=shared).exists())


class RecoveryScopeTests(TestCase):
    """The recovery list must be able to answer "what was this hidden behind?"
    (owner, 2026-08-30: otherwise "I would have to go back to the main page
    and search each event"). Default scope stays the restorable auto-flags so
    they are not buried under ~25k collapses."""

    def setUp(self):
        from c_auth.models import User
        self.user = User.objects.create(email='rec@test.dev', usertype='admin')
        self.user.set_password('x'); self.user.save()
        import jwt
        self.tok = jwt.encode({'id': self.user.id}, 'secret', algorithm='HS256')
        self.keeper = Event.objects.create(name='Real Event', is_duplicate=False,
                                           suppressed=False, is_event=True,
                                           orig_link='https://insta/p/A/')
        self.merged = Event.objects.create(name='Re-scrape', is_duplicate=True,
                                           suppressed=True, canonical=self.keeper,
                                           is_event=True)
        self.flagged = Event.objects.create(name='Old auto-flag', is_duplicate=True,
                                            suppressed=False, canonical=None,
                                            is_event=True)

    def _get(self, scope=None):
        url = '/v1/event/getDuplicateEvents/' + (f'?scope={scope}' if scope else '')
        return self.client.get(url, HTTP_AUTHORIZATION='Token ' + self.tok).json()

    def test_default_scope_excludes_merged_rows(self):
        ids = [e['id'] for e in self._get()['duplicate_events']]
        self.assertIn(self.flagged.id, ids)
        self.assertNotIn(self.merged.id, ids)

    def test_merged_scope_reports_what_it_was_kept_instead_of(self):
        rows = self._get('merged')['duplicate_events']
        ids = [e['id'] for e in rows]
        self.assertIn(self.merged.id, ids)
        self.assertNotIn(self.flagged.id, ids)
        row = next(e for e in rows if e['id'] == self.merged.id)
        self.assertEqual(row['hidden_reason'], 'duplicate')
        self.assertEqual(row['kept_instead']['id'], self.keeper.id)
        self.assertEqual(row['kept_instead']['name'], 'Real Event')

    def test_flagged_rows_say_why_without_a_keeper(self):
        row = next(e for e in self._get()['duplicate_events'] if e['id'] == self.flagged.id)
        self.assertEqual(row['hidden_reason'], 'flagged_by_scraper')
        self.assertIsNone(row['kept_instead'])


class FuzzyAutoMergeTests(TestCase):
    """Task 4 (owner feedback 2026-08-30, Hood Rave x Dance Mania): identical
    same-day cross-post listings should merge without review, but ONLY above
    a high bar — score >= threshold AND the exact same day. Everything in the
    82-95 band, and anything a day apart, still goes to a human."""

    def _ev(self, name, day, shortcode, **kw):
        base = dict(name=name, shortcode=shortcode,
                    start_date=upcoming_utc_when(day),
                    orig_link='https://www.instagram.com/p/%s/' % shortcode,
                    is_duplicate=False, suppressed=False, is_event=True)
        base.update(kw)
        return Event.objects.create(**base)

    def _run(self, **kw):
        call_command('detect_duplicates', '--fuzzy',
                     '--auto-merge-threshold', '95', **kw)

    def test_identical_same_day_pair_is_auto_merged(self):
        # the more complete row (artist + time) must be the keeper
        keeper = self._ev('Hood Rave Summer Jam', 3, 'POSTA',
                          artist='Dance Mania', start_time='22:00')
        loser = self._ev('Hood Rave Summer Jam', 3, 'POSTB')
        self._run()
        loser.refresh_from_db(); keeper.refresh_from_db()
        self.assertTrue(loser.suppressed)
        self.assertEqual(loser.canonical_id, keeper.id)
        self.assertTrue(loser.is_duplicate)
        self.assertFalse(keeper.suppressed)
        m = EventMatch.objects.get(event_a__in=[keeper, loser],
                                   event_b__in=[keeper, loser])
        self.assertEqual(m.status, 'confirmed')

    def test_same_instagram_url_is_not_a_fuzzy_pair_when_shortcode_missing(self):
        # Fuzzy only skipped pairs when BOTH sides already had the same
        # shortcode field. A blank-shortcode re-scrape of the same URL must
        # not become a pending review card (LAF-218).
        a = self._ev('The Dark Monday', 3, 'De9o1Lwoqip', artist='DJ Luidor')
        b = self._ev('The Dark Monday', 3, None, artist='DJ Luidor',
                     orig_link='https://www.instagram.com/reel/De9o1Lwoqip/')
        # Avoid the exact pass so this isolates the fuzzy same-post filter.
        call_command('detect_duplicates', '--fuzzy')
        self.assertEqual(EventMatch.objects.count(), 0)
        a.refresh_from_db(); b.refresh_from_db()
        self.assertFalse(a.suppressed or b.suppressed)

    def test_mid_band_pair_is_queued_not_merged(self):
        # Conflicting lineups cut fused below 82 (owner 2026-12-02); the
        # same distinctive title still queues via the wide net, never merges.
        from event.dedupe import FUZZY_THRESHOLD, event_signature, score_pair
        a = self._ev('Taco Tuesday Fiesta', 3, 'POSTA',
                     artist='Sonido Gallo')
        b = self._ev('Taco Tuesday Fiesta', 3, 'POSTB',
                     artist='Sonido Martines')
        s = score_pair(event_signature(a), event_signature(b))
        self.assertLess(s, FUZZY_THRESHOLD, f'fixture score {s} should be cut')
        self._run()
        a.refresh_from_db(); b.refresh_from_db()
        self.assertFalse(a.suppressed or b.suppressed)
        self.assertEqual(EventMatch.objects.filter(status='pending').count(), 1)

    def test_conflicting_lineups_at_one_room_queue_not_auto_merge(self):
        # Owner 2026-12-02: same title + place with disagreeing artists must
        # not hide one bill behind the other unattended.
        room = Venue.objects.create(name='Salón Los Ángeles',
                                    address='Lerdo 206')
        thin = self._ev('Taco Tuesday Fiesta', 3, 'POSTA',
                        artist='Sonido Gallo', venue=room)
        full = self._ev('Taco Tuesday Fiesta live band guests and more', 3,
                        'POSTB', artist='Sonido Martines', venue=room)
        self._run()
        thin.refresh_from_db(); full.refresh_from_db()
        self.assertFalse(thin.suppressed or full.suppressed)
        self.assertEqual(EventMatch.objects.filter(status='pending').count(), 1)

    def test_mid_band_same_place_keeps_the_flyer_with_more_text(self):
        # Owner 2026-11-14: same room, same night, agreeing lineups, one
        # flyer clearly says more — keep the fuller card.
        room = Venue.objects.create(name='Salón Los Ángeles',
                                    address='Lerdo 206')
        thin = self._ev('Taco Tuesday Fiesta', 3, 'POSTA',
                        artist='Sonido Gallo', venue=room)
        full = self._ev('Taco Tuesday Fiesta live band guests and more', 3,
                        'POSTB', artist='Sonido Gallo', venue=room)
        self._run()
        thin.refresh_from_db(); full.refresh_from_db()
        self.assertTrue(thin.suppressed)
        self.assertFalse(full.suppressed)
        self.assertEqual(thin.canonical_id, full.id)

    def test_mid_band_different_places_still_queued(self):
        # Paga lo que puedas @ Outline vs Mamma Ricotta: citywide day,
        # two restaurants, must not hide one behind the other.
        from event.dedupe import event_signature, score_pair
        a = self._ev('Paga lo que puedas', 3, 'POSTA',
                     venue=Venue.objects.create(name='Outline',
                                                address='Calle 1'))
        b = self._ev('Paga lo que puedas', 3, 'POSTB',
                     venue=Venue.objects.create(name='Mamma Ricotta',
                                                address='Calle 99'))
        s = score_pair(event_signature(a), event_signature(b))
        self.assertGreaterEqual(s, 82, f'fixture score {s} is not a candidate')
        self._run()
        a.refresh_from_db(); b.refresh_from_db()
        self.assertFalse(a.suppressed or b.suppressed)
        self.assertEqual(EventMatch.objects.filter(status='pending').count(), 1)

    def test_next_day_pair_is_never_auto_merged(self):
        # LADW3 shape: identical listing, one day apart -> review, not merge
        a = self._ev('LADW Group Show', 3, 'POSTA')
        b = self._ev('LADW Group Show', 4, 'POSTB')
        self._run()
        a.refresh_from_db(); b.refresh_from_db()
        self.assertFalse(a.suppressed or b.suppressed)
        self.assertEqual(EventMatch.objects.filter(status='pending').count(), 1)

    def test_rejected_verdict_is_never_overridden(self):
        a = self._ev('Cumbia Night', 3, 'POSTA')
        b = self._ev('Cumbia Night', 3, 'POSTB')
        EventMatch.objects.create(event_a=a, event_b=b, score=100.0,
                                  match_type='fuzzy', status='rejected')
        self._run()
        a.refresh_from_db(); b.refresh_from_db()
        self.assertFalse(a.suppressed or b.suppressed)
        self.assertEqual(EventMatch.objects.get(event_a=a, event_b=b).status,
                         'rejected')

    def test_triple_converges_to_one_keeper_without_chains(self):
        rows = [self._ev('Techno Marathon', 3, 'POST%d' % i,
                         artist='Same Artist') for i in range(3)]
        rows[0].start_time = '23:00'
        rows[0].save(update_fields=['start_time'])  # most complete -> keeper
        self._run()
        for r in rows:
            r.refresh_from_db()
        keepers = [r for r in rows if not r.suppressed]
        losers = [r for r in rows if r.suppressed]
        self.assertEqual(len(keepers), 1)
        # every loser points STRAIGHT at the keeper — no loser->loser chain
        for l in losers:
            self.assertEqual(l.canonical_id, keepers[0].id)

    def test_dry_run_writes_nothing(self):
        self._ev('Hood Rave Summer Jam', 3, 'POSTA')
        self._ev('Hood Rave Summer Jam', 3, 'POSTB')
        self._run(dry_run=True)
        self.assertEqual(EventMatch.objects.count(), 0)
        self.assertFalse(Event.objects.filter(suppressed=True).exists())

    def test_ascending_completeness_triple_leaves_no_chain(self):
        # The nasty ordering: completeness INCREASES with id, so the first
        # pair's keeper later loses to the third row. The earlier loser must
        # be re-pointed at the final keeper, never left aiming at a
        # suppressed row.
        r1 = self._ev('Techno Marathon', 3, 'POST1', artist='Same Artist')
        r2 = self._ev('Techno Marathon', 3, 'POST2', artist='Same Artist',
                      start_time='23:00')
        r3 = self._ev('Techno Marathon', 3, 'POST3', artist='Same Artist',
                      start_time='23:00', price='150')
        self._run()
        for r in (r1, r2, r3):
            r.refresh_from_db()
        self.assertFalse(r3.suppressed)
        self.assertTrue(r1.suppressed and r2.suppressed)
        self.assertEqual(r1.canonical_id, r3.id)
        self.assertEqual(r2.canonical_id, r3.id)

    def test_keeper_with_stale_duplicate_flag_is_unhidden(self):
        # keep_a clears the keeper's legacy over-flagging; the auto path
        # must too, or the merge hides BOTH rows.
        keeper = self._ev('Hood Rave Summer Jam', 3, 'POSTA',
                          artist='Dance Mania', start_time='22:00',
                          is_duplicate=True)
        loser = self._ev('Hood Rave Summer Jam', 3, 'POSTB')
        self._run()
        keeper.refresh_from_db(); loser.refresh_from_db()
        self.assertFalse(keeper.is_duplicate)
        self.assertFalse(keeper.suppressed)
        self.assertTrue(loser.suppressed)

    def test_dry_run_counts_match_a_real_run(self):
        import io
        from django.core.management import call_command as cc
        for i in range(3):
            self._ev('Techno Marathon', 3, 'POST%d' % i,
                     artist='Same Artist',
                     start_time='23:00' if i else None)
        def merged_count(dry):
            out = io.StringIO()
            cc('detect_duplicates', '--fuzzy', '--auto-merge-threshold', '95',
               dry_run=dry, stdout=out)
            import re as _re
            return int(_re.search(r'auto-merge[d]? (\d+)', out.getvalue()).group(1))
        dry_n = merged_count(True)
        self.assertEqual(EventMatch.objects.count(), 0)  # dry wrote nothing
        real_n = merged_count(False)
        self.assertEqual(dry_n, real_n)


class NamelessVenueAnchorTests(TestCase):
    """The owner's 2026-09-01 screenshot: one account re-promoting one bazaar
    across four separate posts, every row untitled, so score_pair's both-names
    gate scored each pair 0 and all four stayed visible.

    Every NEGATIVE test below gives both sides a MATCHING street number, so it
    can only pass by way of the gate it names. An earlier version of these
    tests used digit-free venues ('same place', 'berlin, germany'), which the
    street-number gate rejected outright — deleting the account gate, the
    similarity gate, or weakening number equality left them all green.
    """

    def _sig(self, **kw):
        base = dict(id=1, name='', artist='', venue='', venue_name='',
                    date=None, poster=None)
        base.update(kw)
        return base

    def test_nameless_matching_lineups_at_one_place_score(self):
        # Owner 2026-12-02: account+place+date alone is not enough; matching
        # lineups (or flyers) are the primary evidence.
        a = self._sig(id=1, poster=7, date=date(2026, 9, 4),
                      artist='diplo, four tet',
                      venue_name='bazaar', venue='tonala 308 eoma sur')
        b = self._sig(id=2, poster=7, date=date(2026, 9, 4),
                      artist='four tet, diplo',
                      venue_name='bazaar', venue='tonala 308, roma sur, mexico')
        self.assertGreaterEqual(score_pair(a, b), FUZZY_THRESHOLD)

    def test_anchored_lineup_pairs_stay_below_the_auto_merge_bar(self):
        a = self._sig(id=1, poster=7, date=date(2026, 9, 4),
                      artist='diplo', venue_name='bazaar',
                      venue='tonala 308 roma sur')
        b = self._sig(id=2, poster=7, date=date(2026, 9, 4),
                      artist='diplo', venue_name='bazaar',
                      venue='tonala 308, roma sur, mexico')
        self.assertLess(score_pair(a, b), 95.0)

    def test_bare_venue_anchor_without_primary_does_not_score(self):
        a = self._sig(id=1, poster=7, date=date(2026, 9, 4), name='bazar',
                      venue='tonala 308, roma sur')
        b = self._sig(id=2, poster=7, date=date(2026, 9, 4),
                      venue='tonala 308, roma sur')
        self.assertEqual(score_pair(a, b), 0.0)

    def test_different_accounts_do_not_anchor(self):
        # identical venue AND number: only the account gate can reject this
        a = self._sig(id=1, poster=7, date=date(2026, 9, 4),
                      venue='tonala 308, roma sur, mexico')
        b = self._sig(id=2, poster=9, date=date(2026, 9, 4),
                      venue='tonala 308, roma sur, mexico')
        self.assertEqual(score_pair(a, b), 0.0)

    def test_different_days_do_not_anchor(self):
        # +/-1 day is fine for titled nightlife; with no title it is not evidence
        a = self._sig(id=1, poster=7, date=date(2026, 9, 4),
                      venue='tonala 308, roma sur, mexico')
        b = self._sig(id=2, poster=7, date=date(2026, 9, 5),
                      venue='tonala 308, roma sur, mexico')
        self.assertEqual(score_pair(a, b), 0.0)

    def test_same_number_but_unrelated_venue_text_does_not_anchor(self):
        # pins VENUE_ANCHOR_SIM: same house number, different street entirely
        a = self._sig(id=1, poster=7, date=date(2026, 9, 4),
                      venue='tonala 308, roma sur, mexico city')
        b = self._sig(id=2, poster=7, date=date(2026, 9, 4),
                      venue='obentrautstrasse 308, kreuzberg, berlin')
        self.assertEqual(score_pair(a, b), 0.0)

    def test_same_street_different_building_does_not_anchor(self):
        # measured: these score 92.9 by string similarity, HIGHER than the
        # same venue spelled two ways - the street number is what separates them
        a = self._sig(id=1, poster=7, date=date(2026, 9, 4),
                      venue='tonala 308, roma sur, mexico')
        b = self._sig(id=2, poster=7, date=date(2026, 9, 4),
                      venue='tonala 250, roma sur, mexico')
        self.assertEqual(score_pair(a, b), 0.0)

    def test_city_only_addresses_never_anchor(self):
        # two different venues whose address degraded to the city score 100
        a = self._sig(id=1, poster=7, date=date(2026, 9, 4), venue='berlin, germany')
        b = self._sig(id=2, poster=7, date=date(2026, 9, 4), venue='berlin, germany')
        self.assertEqual(score_pair(a, b), 0.0)

    def test_undated_nameless_rows_never_anchor(self):
        a = self._sig(id=1, poster=7, date=None, venue='tonala 308')
        b = self._sig(id=2, poster=7, date=None, venue='tonala 308')
        self.assertEqual(score_pair(a, b), 0.0)

    def test_two_venues_at_one_address_do_not_anchor(self):
        # real production rows: separate rooms sharing a building
        a = self._sig(id=1, poster=7, date=date(2026, 9, 4),
                      venue_name='departamento',
                      venue='departamento, alvaro obregon 154, roma norte')
        b = self._sig(id=2, poster=7, date=date(2026, 9, 4),
                      venue_name='pb',
                      venue='pb, alvaro obregon 154, roma norte')
        self.assertEqual(score_pair(a, b), 0.0)

    def test_shared_postcode_alone_does_not_anchor(self):
        # Berlin postcodes appear in most German addresses; 5-digit runs are
        # not house numbers
        a = self._sig(id=1, poster=7, date=date(2026, 9, 4),
                      venue='club, 10245 berlin')
        b = self._sig(id=2, poster=7, date=date(2026, 9, 4),
                      venue='bar, 10245 berlin')
        self.assertEqual(score_pair(a, b), 0.0)

    def test_year_in_a_venue_name_is_not_a_street_number(self):
        a = self._sig(id=1, poster=7, date=date(2026, 9, 4), venue='studio 2026')
        b = self._sig(id=2, poster=7, date=date(2026, 9, 4), venue='studio 2026')
        self.assertEqual(score_pair(a, b), 0.0)

    def test_a_stray_postcode_does_not_block_a_true_match(self):
        # numbers are compared by intersection: one side keeping the postcode
        # must not lose the match. Lineups supply the required primary.
        a = self._sig(id=1, poster=7, date=date(2026, 9, 4),
                      artist='ben klock', venue_name='renate',
                      venue='renate, alt-stralau 70, 10245 berlin')
        b = self._sig(id=2, poster=7, date=date(2026, 9, 4),
                      artist='ben klock', venue_name='renate',
                      venue='renate, alt-stralau 70, berlin')
        self.assertGreaterEqual(score_pair(a, b), FUZZY_THRESHOLD)

    def test_street_numbers_filters_and_normalises(self):
        self.assertEqual(street_numbers('tonala 308 roma sur'), {'308'})
        self.assertEqual(street_numbers('club, 10245 berlin'), set())
        self.assertEqual(street_numbers('studio 2026'), set())
        self.assertEqual(street_numbers('calle 08'), {'8'})


class VenueAnchorKeeperTests(TestCase):
    """The venue anchor can pair an untitled row with a TITLED one. The whole
    safety case for auto-merging those rests on the titled row always winning
    the keeper contest, so that a merge can only ever hide the untitled copy.
    If completeness tiers are ever reordered, this must fail loudly."""

    def test_titled_row_always_outranks_an_untitled_one(self):
        from django.utils import timezone
        day = upcoming_utc_when(5)
        titled = Event.objects.create(name='JEAN TONIQUE', start_date=day,
                                      is_event=True, is_duplicate=False)
        # give the untitled row MORE descriptive fields; it must still lose,
        # because a title is identifying and the rest merely describes
        untitled = Event.objects.create(name=None, start_date=day,
                                        artist='Someone', genres='house',
                                        price='200', start_time='22:00',
                                        is_event=True, is_duplicate=False)
        self.assertGreater(completeness(titled), completeness(untitled))


class AnchorAmbiguityGuardTests(TestCase):
    """Untitled venue-anchor merges need primary evidence (owner 2026-12-02).
    Matching lineups at one place may still queue/merge; bare account+place
    does not. A star of distinct titled concerts stays untouched."""

    def _row(self, name, day, addr='motolinia 20, centro', poster=None,
             artist=None, image_dhash=None):
        return Event.objects.create(
            name=name, start_date=upcoming_utc_when(day),
            poster=poster, artist=artist, image_dhash=image_dhash,
            venue=Venue.objects.create(address=addr),
            is_event=True, is_duplicate=False, suppressed=False)

    def _run(self):
        call_command('detect_duplicates', '--fuzzy',
                     '--auto-merge-threshold', '95')

    def test_untitled_row_without_primary_does_not_attach_to_concerts(self):
        acct = Account.objects.create(user='zincojazz')
        self._row('bravo brubeck', 3, poster=acct)
        self._row('bossa e foda', 3, poster=acct)
        self._row(None, 3, poster=acct)
        self._run()
        self.assertFalse(Event.objects.filter(suppressed=True).exists())
        self.assertEqual(EventMatch.objects.filter(status='pending').count(), 0)

    def test_untitled_twin_with_same_flyer_merges_into_titled_row(self):
        acct = Account.objects.create(user='adiosclosetbazar')
        h = 'a1b2c3d4e5f60718'
        keeper = self._row('bazar', 3, addr='tonala 308, roma sur', poster=acct,
                           image_dhash=h)
        loser = self._row(None, 3, addr='tonala 308, roma sur, mexico',
                          poster=acct, image_dhash=h)
        self._run()
        loser.refresh_from_db(); keeper.refresh_from_db()
        self.assertTrue(loser.suppressed)
        self.assertEqual(loser.canonical_id, keeper.id)
        self.assertFalse(keeper.suppressed)

    def test_two_untitled_rows_with_matching_lineups_merge(self):
        acct = Account.objects.create(user='adiosclosetbazar')
        a = self._row(None, 3, addr='tonala 308, roma sur', poster=acct,
                      artist='diplo, four tet')
        b = self._row(None, 3, addr='tonala 308 roma sur, cdmx', poster=acct,
                      artist='four tet, diplo')
        self._run()
        a.refresh_from_db(); b.refresh_from_db()
        # Lineup+place queues at 90; clique merge with matching artists collapses.
        self.assertEqual([a.suppressed, b.suppressed].count(True), 1)

    def test_titled_pairs_are_unaffected_by_the_guard(self):
        # a near-identical titled same-day pair must still auto-merge
        acct = Account.objects.create(user='someclub')
        a = self._row('Techno Marathon', 3, addr='calle 5', poster=acct)
        b = self._row('Techno Marathon', 3, addr='calle 5', poster=acct)
        self._run()
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual([a.suppressed, b.suppressed].count(True), 1)


class AnchorCliqueTests(TestCase):
    """Bazaar-style clique collapse still works when primary evidence exists
    (shared flyer or matching lineups). Bare account+place no longer merges
    (owner 2026-12-02)."""

    def _row(self, name, day, addr, poster, start_time=None, artist=None,
             image_dhash=None):
        return Event.objects.create(
            name=name, start_date=upcoming_utc_when(day),
            start_time=start_time, poster=poster, artist=artist,
            image_dhash=image_dhash,
            venue=Venue.objects.create(address=addr),
            is_event=True, is_duplicate=False, suppressed=False)

    def _run(self):
        call_command('detect_duplicates', '--fuzzy',
                     '--auto-merge-threshold', '95')

    def test_the_owners_bazaar_clique_collapses_to_one(self):
        # four posts of one market, every row untitled, same flyer (primary).
        acct = Account.objects.create(user='adiosclosetbazar')
        h = 'a1b2c3d4e5f60718'
        rows = [self._row(None, 3, a, acct, image_dhash=h) for a in (
            'tonala 308 eoma sur',
            'tonala 308, roma sur, mexico',
            'tonala 308 roma sur, mexico city, mexico',
            'tonala 308, roma sur, mexico')]
        self._run()
        for r in rows:
            r.refresh_from_db()
        self.assertEqual([r.suppressed for r in rows].count(False), 1,
                         'exactly one bazaar row should remain visible')

    def test_bare_bazaar_without_flyer_or_lineup_does_not_collapse(self):
        acct = Account.objects.create(user='adiosclosetbazar2')
        rows = [self._row(None, 3, a, acct) for a in (
            'tonala 308 eoma sur',
            'tonala 308, roma sur, mexico')]
        self._run()
        for r in rows:
            r.refresh_from_db()
        self.assertEqual([r.suppressed for r in rows].count(True), 0)

    def test_a_star_of_distinct_concerts_is_never_merged(self):
        acct = Account.objects.create(user='zincojazz')
        titled = [self._row(n, 3, 'motolinia 20, centro', acct) for n in
                  ('bravo brubeck', 'bossa e foda', 'la gran locumbia')]
        loose = self._row(None, 3, 'motolinia 20, centro, cdmx', acct)
        self._run()
        loose.refresh_from_db()
        for t in titled:
            t.refresh_from_db()
        self.assertFalse(loose.suppressed)
        self.assertFalse(any(t.suppressed for t in titled))

    def test_contradicting_start_times_block_a_merge(self):
        acct = Account.objects.create(user='homagebrewing')
        h = 'a1b2c3d4e5f60718'
        a = self._row('Colombia vs Ghana', 3,
                      'homage brewing, 100 chestnut st, pomona', acct,
                      start_time='05:00 PM', image_dhash=h)
        b = self._row(None, 3,
                      'homage brewing, 100 chestnut st, pomona, la', acct,
                      start_time='10:00 PM', image_dhash=h)
        self._run()
        a.refresh_from_db(); b.refresh_from_db()
        self.assertFalse(a.suppressed or b.suppressed)

    def test_agreeing_times_still_merge(self):
        acct = Account.objects.create(user='somebar')
        h = 'a1b2c3d4e5f60718'
        a = self._row('Cumbia Night', 3,
                      'bar sonora, calle orizaba 55, roma norte', acct,
                      start_time='10:00 PM', image_dhash=h)
        b = self._row(None, 3,
                      'bar sonora, calle orizaba 55, roma norte, cdmx', acct,
                      start_time='10:00 PM', image_dhash=h)
        self._run()
        a.refresh_from_db(); b.refresh_from_db()
        self.assertTrue(b.suppressed)
        self.assertFalse(a.suppressed)

    def test_one_sided_time_is_not_a_contradiction(self):
        acct = Account.objects.create(user='somebar')
        h = 'a1b2c3d4e5f60718'
        a = self._row('Cumbia Night', 3,
                      'bar sonora, calle orizaba 55, roma norte', acct,
                      start_time='10:00 PM', image_dhash=h)
        b = self._row(None, 3,
                      'bar sonora, calle orizaba 55, roma norte, cdmx', acct,
                      start_time=None, image_dhash=h)
        self._run()
        b.refresh_from_db()
        self.assertTrue(b.suppressed)


class NonEventRecoveryScopeTests(TestCase):
    """Hiding is_event=False rows from the feeds (2026-09-02) had no undo: no
    admin surface listed them, so a wrong classifier verdict was invisible and
    permanent. scope=non_event is that surface, and Restore overrides the
    verdict — a restore that leaves the row invisible is not a restore."""

    def setUp(self):
        from c_auth.models import User
        import jwt
        u = User.objects.create(email='ne@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        self.non_event = Event.objects.create(
            name='Remodeling Closure', is_event=False,
            is_duplicate=False, suppressed=False)
        self.dup = Event.objects.create(
            name='Old duplicate', is_event=True, is_duplicate=True,
            suppressed=False)

    def _scope(self, scope):
        r = self.client.get(f'/v1/event/getDuplicateEvents/?scope={scope}',
                            HTTP_AUTHORIZATION='Token ' + self.tok).json()
        return r.get('data') or r

    def test_non_event_scope_lists_only_classification_hides(self):
        body = self._scope('non_event')
        names = [e['name'] for e in body['duplicate_events']]
        self.assertEqual(names, ['Remodeling Closure'])
        self.assertEqual(body['duplicate_events'][0]['hidden_reason'],
                         'classified_non_event')

    def test_other_scopes_do_not_leak_non_events(self):
        for scope in ('flagged', 'merged', 'all'):
            names = [e['name']
                     for e in self._scope(scope)['duplicate_events']]
            self.assertNotIn('Remodeling Closure', names, scope)

    def test_restore_overrides_the_classifier_verdict(self):
        r = self.client.post('/v1/event/recoverDuplicate/',
                             {'event_id': str(self.non_event.id)},
                             content_type='application/json',
                             HTTP_AUTHORIZATION='Token ' + self.tok)
        self.assertEqual(r.status_code, 200)
        self.non_event.refresh_from_db()
        self.assertTrue(self.non_event.is_event)

    def test_restoring_a_duplicate_does_not_touch_a_true_verdict(self):
        # clearing duplicate flags must not flip is_event=True rows to
        # anything else, and must not invent classifications for NULL rows
        null_row = Event.objects.create(name='Never classified', is_event=None,
                                        is_duplicate=True, suppressed=False)
        for row in (self.dup, null_row):
            self.client.post('/v1/event/recoverDuplicate/',
                             {'event_id': str(row.id)},
                             content_type='application/json',
                             HTTP_AUTHORIZATION='Token ' + self.tok)
            row.refresh_from_db()
        self.assertTrue(self.dup.is_event)
        self.assertIsNone(null_row.is_event)


class NamelessProgrammeNightsTests(TestCase):
    """A programme post with no titles: lokschuppenberlin Dcsm426tWgF
    (ingested 2026-09-01) listed PHASE:ONE on the 15th, SIGNALS on the 16th,
    F90 on the 18th and NEER on the 19th. Four events. The exact pass allows
    one day of date drift between re-scrapes of one post, so consecutive
    nights clustered together and, both sides being nameless with text, were
    queued as "same Instagram post" pairs. Scored 0, they sorted to the very
    top of the owner's review page (2026-09-14: 11 of the first rows).

    Different artists on different dates is positive evidence of two events,
    the same kind the rule already accepts from two different titles."""

    def _row(self, key, artist, day, **kw):
        base = dict(shortcode='LOK1', source_key=key, name=None, artist=artist,
                    start_date=upcoming_utc_when(day),
                    is_duplicate=False, suppressed=False, is_event=True,
                    orig_link='https://www.instagram.com/p/LOK1/',
                    orig_thumb='https://img/%s.jpg' % key)
        base.update(kw)
        return Event.objects.create(**base)

    def test_different_artists_on_different_nights_are_left_alone(self):
        self._row('LOK1__0__5', 'PHASE:ONE', 1)
        self._row('LOK1__0__6', 'SIGNALS', 2)
        call_command('detect_duplicates', '--exact')
        self.assertEqual(EventMatch.objects.count(), 0)
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_same_artist_a_day_apart_still_goes_to_review(self):
        # The one-day tolerance exists for re-scrape date drift; with the
        # same artist there is no evidence of two events, so a human decides.
        self._row('LOK1__0__5', 'PHASE:ONE', 1)
        self._row('LOK1__0__6', 'PHASE:ONE', 2)
        call_command('detect_duplicates', '--exact')
        self.assertEqual(EventMatch.objects.filter(status='pending').count(), 1)

    def test_different_artists_on_the_same_night_still_go_to_review(self):
        # Two rooms, or one event split across slides: not ours to decide.
        self._row('LOK1__0__5', 'PHASE:ONE', 1)
        self._row('LOK1__0__6', 'SIGNALS', 1)
        call_command('detect_duplicates', '--exact')
        self.assertEqual(EventMatch.objects.filter(status='pending').count(), 1)

    def test_a_pending_pair_between_distinct_nights_is_closed(self):
        # The 25 such pairs already in the owner's queue must not stay there
        # after the rule that queued them is corrected.
        a = self._row('LOK1__0__5', 'PHASE:ONE', 1)
        b = self._row('LOK1__0__6', 'SIGNALS', 2)
        stale = EventMatch.objects.create(event_a=a, event_b=b, score=0.0,
                                          match_type='exact_link', status='pending')
        call_command('detect_duplicates', '--exact')
        stale.refresh_from_db()
        self.assertEqual(stale.status, 'rejected')

    def test_an_owner_decision_on_such_a_pair_is_kept(self):
        a = self._row('LOK1__0__5', 'PHASE:ONE', 1)
        b = self._row('LOK1__0__6', 'SIGNALS', 2)
        decided = EventMatch.objects.create(event_a=a, event_b=b, score=0.0,
                                            match_type='exact_link', status='confirmed')
        call_command('detect_duplicates', '--exact')
        decided.refresh_from_db()
        self.assertEqual(decided.status, 'confirmed')

    def test_two_non_events_still_collapse_whatever_their_artists(self):
        # Decided in review 2026-08-31 (PR #4): two rows BOTH classified
        # not-an-event collapse without review even when secondary fields
        # differ, because neither can appear anywhere and review would be a
        # choice between two invisible rows. The programme-nights rule must
        # not reopen that: with no listing on either side there is no second
        # event to protect. (The pinned test survived the rule only because
        # 'DJ A' / 'DJ B' score 75; these two score 27.)
        keeper = self._row('LOK1__0__5', 'Bass Collective', 1, is_event=False)
        self._row('LOK1__0__6', 'Ambient Sunrise', 2, is_event=False)
        call_command('detect_duplicates', '--exact')
        self.assertEqual(EventMatch.objects.filter(status='pending').count(), 0)
        hidden = Event.objects.filter(suppressed=True)
        self.assertEqual(hidden.count(), 1)
        self.assertEqual(hidden.get().canonical_id, keeper.id)


class SeriesVerdictInNightlyPassTests(TestCase):
    """A decided pair covers the other dates of the same two posts in the
    NIGHTLY pass too. The Essex Club Thursday (five accounts, expanded
    weekly) came back as a fresh pending pair every week even after the
    owner had judged it; a new occurrence pair now takes the verdict its
    siblings already have instead of asking again."""

    def _ev(self, name, day, shortcode, **kw):
        base = dict(name=name, shortcode=shortcode,
                    start_date=upcoming_utc_when(day),
                    orig_link='https://www.instagram.com/p/%s/' % shortcode,
                    is_duplicate=False, suppressed=False, is_event=True)
        base.update(kw)
        return Event.objects.create(**base)

    def _run(self):
        call_command('detect_duplicates', '--fuzzy', '--auto-merge-threshold', '95')

    def _mid_band_pair(self, day):
        a = self._ev('Taco Tuesday Fiesta', day, 'POSTA', artist='Sonido Gallo')
        b = self._ev('Taco Tuesday Fiesta', day, 'POSTB', artist='Sonido Martines')
        return a, b

    def test_a_rejected_verdict_carries_to_a_new_week(self):
        a3, b3 = self._mid_band_pair(3)
        EventMatch.objects.create(event_a=a3, event_b=b3, score=90, match_type='fuzzy',
                                  status='rejected', reviewed_at=timezone.now())
        a10, b10 = self._mid_band_pair(10)
        self._run()
        m = EventMatch.objects.get(event_a__in=[a10, b10], event_b__in=[a10, b10])
        self.assertEqual(m.status, 'rejected')
        self.assertEqual(EventMatch.objects.filter(status='pending').count(), 0)

    def test_a_keep_verdict_carries_to_a_new_week_in_the_same_direction(self):
        a3, b3 = self._mid_band_pair(3)
        b3.suppressed = True; b3.is_duplicate = True; b3.canonical = a3; b3.save()
        EventMatch.objects.create(event_a=a3, event_b=b3, score=90, match_type='fuzzy',
                                  status='confirmed', reviewed_at=timezone.now())
        a10, b10 = self._mid_band_pair(10)
        self._run()
        m = EventMatch.objects.get(event_a__in=[a10, b10], event_b__in=[a10, b10])
        self.assertEqual(m.status, 'confirmed')
        b10.refresh_from_db(); a10.refresh_from_db()
        self.assertTrue(b10.suppressed)
        self.assertEqual(b10.canonical_id, a10.id)
        self.assertFalse(a10.suppressed)

    def test_without_a_decided_sibling_the_pair_is_queued_as_before(self):
        a10, b10 = self._mid_band_pair(10)
        self._run()
        self.assertEqual(EventMatch.objects.filter(status='pending').count(), 1)
