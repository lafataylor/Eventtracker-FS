"""The review page shows GROUPS, not pairs.

Owner, 2026-09-14 and 2026-09-18: "Seeing a ton of events over and over
again in the duplicate section, they should all be grouped together if they
have any similarity especially image, or similar title, or similar date and
location"; "in a case like this the admin should be able to keep all"; "when
you get to the bottom of the page it should load more events".

Measured 2026-09-18: 137 pending pairs connected into 76 groups, 21 of them
with 3 to 6 events, so one event was judged up to five times. And the weekly
expansion repeated the same group for every week of a recurring party (the
Essex Club Thursday, five accounts, judged once per week for ten weeks).

Owner 2026-11-29 (36 listings @ "up to 91%"): transitive union over every
pending edge glued a busy venue night of weak same_place_day / mid-flyer
flags (80–85) into one blob around a single strong lookalike. Owner
2026-12-01 briefly collapsed weak pairs again so similar_flyer all-pairs
would not flood rows; owner 2026-12-02 (17 Dec 5 CDMX @85%, Flyer+Title+
Place+Time/day chips lit while venues/titles/flyers differ) restored the
pairwise rule: weak edges must not transitive-union, and chips must reflect
real pairwise reasons — not a union across unrelated edges.

Rules pinned here:
* a STRONG group is every pending strong pair connected through shared
  events, plus events on that day carrying the identical flyer image;
* a WEAK review pair (score under the strong bar) is its own group and
  must not transitively glue other pending pairs into one blob;
* the same image on a different day from different posts does NOT join;
* later weeks of the SAME posts are one review group (soonest), not a copy
  for every Thursday (Toledo Rooftop / Ololo, owner 2026-11-14);
* groups list soonest first and page with offset;
* keep one / keep all / delete all act on the whole group at once;
* a verdict on one date carries to the other dates of the same posts.
"""
from datetime import datetime, time, timedelta

import jwt
from django.test import TestCase
from django.utils import timezone

from c_auth.models import User
from .fixture_dates import upcoming_local_day
from .models import BlacklistedLink, Event, EventMatch, Venue


class GroupFixtureMixin:
    def setUp(self):
        u = User.objects.create(email='g@test.dev', usertype='admin')
        self.tok = jwt.encode({'id': u.id}, 'secret', algorithm='HS256')
        self.day = upcoming_local_day(3)
        self.next_week = self.day + timedelta(days=7)

    def _ev(self, name, day=None, post=None, thumb=None, **kw):
        day = day or self.day
        post = post or ('P' + name.replace(' ', ''))
        base = dict(name=name, start_date=timezone.make_aware(datetime.combine(day, time(21, 0))),
                    shortcode=post, orig_link='https://www.instagram.com/p/%s/' % post,
                    orig_thumb=thumb or ('https://img/%s.jpg' % post),
                    is_event=True, is_duplicate=False, suppressed=False,
                    venue=Venue.objects.create(address='x'))
        base.update(kw)
        return Event.objects.create(**base)

    def _pair(self, a, b, score=90.0, match_type='fuzzy'):
        lo, hi = sorted((a, b), key=lambda e: e.id)
        return EventMatch.objects.create(event_a=lo, event_b=hi, score=score,
                                         match_type=match_type, status='pending')

    def _groups(self, **params):
        res = self.client.get('/v1/event/matches/groups/', params,
                              HTTP_AUTHORIZATION='Token ' + self.tok)
        self.assertEqual(res.status_code, 200, res.content[:300])
        return res.json()   # Success(dict) answers with the dict itself, like the pairs view

    def _resolve_group(self, match_ids, action, keep_id=None, keep_ids=None):
        body = {'match_ids': match_ids, 'action': action}
        if keep_id is not None:
            body['keep_id'] = keep_id
        if keep_ids is not None:
            body['keep_ids'] = keep_ids
        return self.client.post('/v1/event/matches/groups/resolve/', body,
                                content_type='application/json',
                                HTTP_AUTHORIZATION='Token ' + self.tok)

    def _resolve_pair(self, match, action):
        return self.client.post('/v1/event/matches/resolve/',
                                {'match_id': match.id, 'action': action},
                                content_type='application/json',
                                HTTP_AUTHORIZATION='Token ' + self.tok)


class GroupingTests(GroupFixtureMixin, TestCase):
    def test_the_group_names_the_fuller_flyer_as_the_suggested_keep(self):
        # Owner 2026-11-14: looking at two cards, the one with more text
        # on the flyer is the one to keep. The page should say which.
        # Owner 2027-01-02: the reason travels with the id, so the page
        # can stop calling every pick "More text".
        thin = self._ev('Party', artist='DJ')
        full = self._ev('Party at Club X with a long lineup',
                        artist='DJ Foo, DJ Bar, DJ Baz')
        self._pair(thin, full)
        data = self._groups()
        self.assertEqual(data['groups'][0]['suggested_keep_id'], full.id)
        self.assertEqual(data['groups'][0]['suggested_keep_reason'], 'More text')

    def test_the_group_names_title_or_date_when_that_decided_the_keep(self):
        dated = self._ev('Party')
        undated = self._ev('Party at Club X with a long lineup',
                           artist='DJ Foo, DJ Bar, DJ Baz', start_date=None)
        self._pair(dated, undated)
        g = self._groups()['groups'][0]
        self.assertEqual(g['suggested_keep_id'], dated.id)
        self.assertEqual(g['suggested_keep_reason'], 'Title or date')

    def test_the_group_names_more_filled_fields_when_that_decided_the_keep(self):
        one_field = self._ev('Show', artist='AB')
        two_fields = self._ev('Show', start_time='A', artist='B')
        self._pair(one_field, two_fields)
        g = self._groups()['groups'][0]
        self.assertEqual(g['suggested_keep_id'], two_fields.id)
        self.assertEqual(g['suggested_keep_reason'], 'More filled fields')

    def test_the_group_names_ticket_or_thumbnail_when_that_decided_the_keep(self):
        bare = self._ev('Show', artist='DJ', orig_thumb='')
        Event.objects.filter(id=bare.id).update(orig_thumb='')
        with_media = self._ev('Show', artist='DJ',
                              ticket_link='https://tickets.example/show')
        self._pair(bare, with_media)
        g = self._groups()['groups'][0]
        self.assertEqual(g['suggested_keep_id'], with_media.id)
        self.assertEqual(g['suggested_keep_reason'], 'Ticket link or thumbnail')

    def test_the_group_names_the_older_listing_on_a_full_tie(self):
        older = self._ev('Show', artist='DJ')
        newer = self._ev('Show', artist='DJ')
        self._pair(older, newer)
        g = self._groups()['groups'][0]
        self.assertEqual(g['suggested_keep_id'], older.id)
        self.assertEqual(g['suggested_keep_reason'], 'Older listing')

    def test_pairs_sharing_an_event_form_one_group(self):
        # Default score 90 is the strong-group bar: a real same-show chain
        # (multi-repost) must still collapse to one review card.
        a, b, c = self._ev('Kinshasa Vibes'), self._ev('Kinshasa Nights'), self._ev('Nights at Kinshasa')
        p1, p2 = self._pair(a, b), self._pair(b, c)
        data = self._groups()
        self.assertEqual(data['total_groups'], 1)
        g = data['groups'][0]
        self.assertEqual({e['id'] for e in g['events']}, {a.id, b.id, c.id})
        self.assertEqual({p['match_id'] for p in g['pairs']}, {p1.id, p2.id})
        self.assertTrue(g['strong'])

    def test_each_pair_carries_atomic_why_matched_chips(self):
        # Owner 2026-12-01 / LAF-128: six atomic chips, not one mashed label.
        a, b = self._ev('Same Post A'), self._ev('Same Post B')
        self._pair(a, b, score=100.0, match_type='exact_link')
        g = self._groups()['groups'][0]
        pair = g['pairs'][0]
        self.assertEqual(pair['reason'], 'exact_link')
        self.assertEqual(
            [(c['id'], c['label'], c['color']) for c in pair['chips']],
            [('instagram', 'Instagram link', '#34D399')])

    def test_weak_pairs_sharing_an_event_stay_separate(self):
        # Owner 2026-11-29 / 2026-12-02: same_place_day / mid-flyer at 80
        # must not transitively glue into one card. A-B @80 and B-C @80
        # are two review cards, not one blob of three.
        from event.dedupe import SAME_PLACE_DAY_REVIEW_SCORE, STRONG_GROUP_SCORE
        self.assertLess(SAME_PLACE_DAY_REVIEW_SCORE, STRONG_GROUP_SCORE)
        a, b, c = (self._ev('Kids of Immigrants'),
                   self._ev('Small Business Saturday'),
                   self._ev('Vinyl Night'))
        p1 = self._pair(a, b, score=SAME_PLACE_DAY_REVIEW_SCORE)
        p2 = self._pair(b, c, score=SAME_PLACE_DAY_REVIEW_SCORE)
        data = self._groups()
        self.assertEqual(data['total_groups'], 2)
        by_pairs = {frozenset(p['match_id'] for p in g['pairs']): g
                    for g in data['groups']}
        self.assertEqual(set(by_pairs), {frozenset([p1.id]), frozenset([p2.id])})
        for g in data['groups']:
            self.assertFalse(g['strong'])
            self.assertEqual(len(g['events']), 2)

    def test_similar_flyer_star_stays_pairwise(self):
        # similar_flyer / wide_net enqueue all-pairs on a day: A≈B, A≈C, A≈D.
        # Prefer three honest pair cards over one transitive blob that then
        # unions Flyer chips with unrelated Place/Title edges (owner 2026-12-02).
        from event.dedupe import SIMILAR_FLYER_REVIEW_SCORE
        hub = self._ev('Brand Template Hub')
        a = self._ev('Crop Cousin A')
        b = self._ev('Crop Cousin B')
        c = self._ev('Crop Cousin C')
        pairs = [
            self._pair(hub, a, score=SIMILAR_FLYER_REVIEW_SCORE),
            self._pair(hub, b, score=SIMILAR_FLYER_REVIEW_SCORE),
            self._pair(hub, c, score=SIMILAR_FLYER_REVIEW_SCORE),
        ]
        data = self._groups()
        self.assertEqual(data['total_groups'], 3)
        for g in data['groups']:
            self.assertFalse(g['strong'])
            self.assertEqual(len(g['events']), 2)
            self.assertEqual(len(g['pairs']), 1)
        self.assertEqual(
            {p['match_id'] for g in data['groups'] for p in g['pairs']},
            {p.id for p in pairs})

    def test_weak_edges_do_not_glue_onto_a_strong_cluster(self):
        # The 36@91% shape: one fused lookalike at 91 next to a chain of
        # venue-night flags at 80. The strong pair stays a cluster; each
        # weak pair is its own card — the 80s must not pull into the 91.
        from event.dedupe import SAME_PLACE_DAY_REVIEW_SCORE, STRONG_GROUP_SCORE
        sunset_a = self._ev('Sunset Music Sessions')
        sunset_b = self._ev('Sunset Music Sessions at Terraza')
        other_a = self._ev('Kids of Immigrants')
        other_b = self._ev('Small Business Saturday')
        other_c = self._ev('Brand Night Open')
        strong = self._pair(sunset_a, sunset_b, score=91.0)
        glue = self._pair(sunset_b, other_a, score=SAME_PLACE_DAY_REVIEW_SCORE)
        w1 = self._pair(other_a, other_b, score=SAME_PLACE_DAY_REVIEW_SCORE)
        w2 = self._pair(other_b, other_c, score=SAME_PLACE_DAY_REVIEW_SCORE)
        data = self._groups()
        self.assertEqual(data['total_groups'], 4)
        strong_groups = [g for g in data['groups'] if g['strong']]
        weak_groups = [g for g in data['groups'] if not g['strong']]
        self.assertEqual(len(strong_groups), 1)
        self.assertEqual({e['id'] for e in strong_groups[0]['events']},
                         {sunset_a.id, sunset_b.id})
        self.assertEqual({p['match_id'] for p in strong_groups[0]['pairs']},
                         {strong.id})
        self.assertEqual(len(weak_groups), 3)
        weak_pair_ids = {frozenset(p['match_id'] for p in g['pairs'])
                         for g in weak_groups}
        self.assertEqual(weak_pair_ids,
                         {frozenset([glue.id]), frozenset([w1.id]),
                          frozenset([w2.id])})
        self.assertGreaterEqual(STRONG_GROUP_SCORE, 90.0)

    def test_dec5_cdmx_wide_net_clique_stays_pairwise(self):
        # Owner 2026-12-02 screenshots: 17 Dec 5 CDMX listings @85% with
        # Flyer+Title+Place+Time/day chips all lit while venues/titles/flyers
        # clearly differ. A WIDE_NET_SCORE star/clique must not become one
        # card; each weak edge is its own pair so chips stay pairwise.
        from event.dedupe import WIDE_NET_SCORE
        names = [
            'Jazz at Zinco', 'Techno Warehouse', 'Rooftop Sunset',
            'Vinyl Night Roma', 'Cumbia Social', 'Afterhours Warehouse',
            'Gallery Opening', 'Comedy Club Set', 'Salsa Social',
            'House Night Polanco', 'Indie Showcase', 'Poetry Slam',
            'Drum Circle', 'Film Screening', 'Taco Pop-up',
            'DJ Battle Finals', 'Acoustic Session',
        ]
        events = [self._ev(n) for n in names]
        hub = events[0]
        pairs = [self._pair(hub, other, score=WIDE_NET_SCORE)
                 for other in events[1:]]
        data = self._groups()
        self.assertEqual(data['total_groups'], len(pairs))
        for g in data['groups']:
            self.assertFalse(g['strong'])
            self.assertEqual(len(g['events']), 2)
            self.assertEqual(len(g['pairs']), 1)
            self.assertEqual(g['pairs'][0]['score'], WIDE_NET_SCORE)
            # Chips on a lone weak pair must come from that pair only —
            # never a transitive union of Flyer+Title+Place+Time.
            chip_ids = {c['id'] for c in g['pairs'][0]['chips']}
            self.assertTrue(chip_ids)
            self.assertLessEqual(len(chip_ids), 3)

    def test_exact_link_chain_still_groups_regardless_of_score(self):
        # Same Instagram post re-scraped as several rows: score is 0 but
        # match_type exact_link is a strong edge (multi-repost clustering).
        a, b, c = self._ev('Klubnacht', post='PSAME'), self._ev('Klubnacht', post='PSAME'), self._ev('Klubnacht', post='PSAME')
        p1 = self._pair(a, b, score=0.0, match_type='exact_link')
        p2 = self._pair(b, c, score=0.0, match_type='exact_link')
        data = self._groups()
        self.assertEqual(data['total_groups'], 1)
        g = data['groups'][0]
        self.assertTrue(g['strong'])
        self.assertEqual({e['id'] for e in g['events']}, {a.id, b.id, c.id})
        self.assertEqual({p['match_id'] for p in g['pairs']}, {p1.id, p2.id})

    def test_mid_band_wide_net_score_is_weak(self):
        # WIDE_NET_SCORE (85) and SIMILAR_FLYER_REVIEW_SCORE (80) sit under
        # the strong bar; a chain of them must not become one component.
        from event.dedupe import SIMILAR_FLYER_REVIEW_SCORE, WIDE_NET_SCORE
        a, b, c = self._ev('Alpha Night'), self._ev('Beta Party'), self._ev('Gamma Set')
        self._pair(a, b, score=SIMILAR_FLYER_REVIEW_SCORE)
        self._pair(b, c, score=WIDE_NET_SCORE)
        self.assertEqual(self._groups()['total_groups'], 2)

    def test_the_same_flyer_on_the_same_day_joins_two_pairs(self):
        a = self._ev('Thu Thu', thumb='https://img/same.jpg')
        b = self._ev('Essex Thursday')
        c = self._ev('Long Weekend', thumb='https://img/same.jpg')
        d = self._ev('Thu Thu at Essex')
        self._pair(a, b); self._pair(c, d)
        data = self._groups()
        self.assertEqual(data['total_groups'], 1)
        self.assertEqual({e['id'] for e in data['groups'][0]['events']}, {a.id, b.id, c.id, d.id})
        self.assertTrue(data['groups'][0]['strong'])

    def test_the_same_flyer_on_another_day_does_not_join(self):
        # Different posts, even with the same artwork: two Thursdays are two
        # groups. Same two posts on two Thursdays collapse (see below).
        a = self._ev('Thu Thu', thumb='https://img/same.jpg')
        b = self._ev('Essex Thursday')
        c = self._ev('Thu Thu', day=self.next_week, post='PThuThu2', thumb='https://img/same.jpg')
        d = self._ev('Essex Thursday', day=self.next_week, post='PEssex2')
        self._pair(a, b); self._pair(c, d)
        self.assertEqual(self._groups()['total_groups'], 2)

    def test_later_weeks_of_the_same_posts_are_one_review_group(self):
        # Owner 2026-11-14: "I keep seeing the same groups again and again".
        # The Essex Club Thursday is two posts expanded weekly; a verdict on
        # this week already covers next week, so next week must not sit on
        # the page as a second copy of the same flyers.
        a1, b1 = (self._ev('Thu Thu', post='PA'),
                  self._ev('Essex Thursday', post='PB'))
        self._ev('Thu Thu', day=self.next_week, post='PA')
        self._ev('Essex Thursday', day=self.next_week, post='PB')
        self._pair(a1, b1)
        self._pair(
            Event.objects.get(shortcode='PA', start_date__date=self.next_week),
            Event.objects.get(shortcode='PB', start_date__date=self.next_week))
        data = self._groups()
        self.assertEqual(data['total_groups'], 1)
        g = data['groups'][0]
        self.assertEqual({e['id'] for e in g['events']}, {a1.id, b1.id})
        self.assertEqual(g['later_dates'], 1)

    def test_later_weeks_collapse_when_one_side_only_has_orig_link(self):
        # Same Instagram post identified two ways: shortcode on this week's
        # rows, blank shortcode + full URL on next week. Without normalizing,
        # _group_posts treats 'PA' and 'https://.../p/PA/' as different posts
        # and the owner sees the same pair again (LAF-218 / De9o1Lwoqip shape).
        from event.dedupe import SIMILAR_FLYER_REVIEW_SCORE
        a1 = self._ev('Dark Monday', post='De9o1Lwoqip')
        b1 = self._ev('Other Monday', post='POTHER')
        a2 = self._ev('Dark Monday', day=self.next_week, post='De9o1Lwoqip',
                      shortcode=None,
                      orig_link='https://www.instagram.com/reel/De9o1Lwoqip/')
        b2 = self._ev('Other Monday', day=self.next_week, post='POTHER')
        self._pair(a1, b1, score=SIMILAR_FLYER_REVIEW_SCORE)
        self._pair(a2, b2, score=SIMILAR_FLYER_REVIEW_SCORE)
        data = self._groups()
        self.assertEqual(data['total_groups'], 1, data)
        self.assertEqual(data['groups'][0]['later_dates'], 1)

    def test_hub_shortcode_weak_star_stays_three_pairwise_cards(self):
        # LAF-218 / prefs 2026-12-02: one flyer as the hub of three weak
        # edges is three review cards on purpose — not one glued star.
        from event.dedupe import SIMILAR_FLYER_REVIEW_SCORE
        hub = self._ev('The Dark Monday', post='De9o1Lwoqip')
        partners = [
            self._ev('Crop A', post='PA'),
            self._ev('Crop B', post='PB'),
            self._ev('Crop C', post='PC'),
        ]
        for p in partners:
            self._pair(hub, p, score=SIMILAR_FLYER_REVIEW_SCORE)
        data = self._groups()
        self.assertEqual(data['total_groups'], 3)
        for g in data['groups']:
            self.assertFalse(g['strong'])
            self.assertEqual(len(g['events']), 2)

    def test_a_weekend_cluster_does_not_repeat_next_week(self):
        # Toledo Rooftop screenshots 2026-11-14: Sat tiki + Sun golden hour,
        # then the same two posts next weekend. Fuzzy joins adjacent days
        # into one group; the later weekend must not sit on the page again.
        sat, sun = self.day, self.day + timedelta(days=1)
        next_sat = self.next_week
        next_sun = self.next_week + timedelta(days=1)
        a1 = self._ev('Smoky Tiki', day=sat, post='PTIKI')
        b1 = self._ev('Golden Hour', day=sun, post='PGOLD')
        self._ev('Smoky Tiki', day=next_sat, post='PTIKI')
        self._ev('Golden Hour', day=next_sun, post='PGOLD')
        self._pair(a1, b1)
        self._pair(
            Event.objects.get(shortcode='PTIKI', start_date__date=next_sat),
            Event.objects.get(shortcode='PGOLD', start_date__date=next_sun))
        data = self._groups()
        self.assertEqual(data['total_groups'], 1)
        self.assertEqual({e['id'] for e in data['groups'][0]['events']}, {a1.id, b1.id})
        self.assertEqual(data['groups'][0]['later_dates'], 1)

    def test_groups_list_soonest_first_and_page_by_offset(self):
        a, b = self._ev('later A', day=self.next_week), self._ev('later B', day=self.next_week)
        c, d = self._ev('soon C'), self._ev('soon D')
        self._pair(a, b); self._pair(c, d)
        first = self._groups(limit=1, offset=0)
        second = self._groups(limit=1, offset=1)
        self.assertEqual(first['total_groups'], 2)
        self.assertEqual({e['name'] for e in first['groups'][0]['events']}, {'soon C', 'soon D'})
        self.assertEqual({e['name'] for e in second['groups'][0]['events']}, {'later A', 'later B'})

    def test_a_pair_with_a_hidden_or_finished_side_is_left_out(self):
        a, b = self._ev('shown'), self._ev('hidden', suppressed=True)
        self._pair(a, b)
        c = self._ev('old A', day=timezone.localdate() - timedelta(days=5))
        d = self._ev('old B', day=timezone.localdate() - timedelta(days=5))
        self._pair(c, d)
        keep = self._pair(self._ev('live A'), self._ev('live B'))
        data = self._groups()
        self.assertEqual(data['total_groups'], 1)
        self.assertEqual({p['match_id'] for p in data['groups'][0]['pairs']}, {keep.id})


class GroupVerdictTests(GroupFixtureMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.a, self.b, self.c = self._ev('A'), self._ev('B'), self._ev('C')
        self.p1, self.p2 = self._pair(self.a, self.b), self._pair(self.b, self.c)
        self.ids = [self.p1.id, self.p2.id]

    def _fresh(self, e):
        return Event.objects.get(id=e.id)

    def test_keep_one_hides_the_others_and_confirms_every_pair(self):
        r = self._resolve_group(self.ids, 'keep', keep_id=self.c.id)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(self._fresh(self.c).suppressed)
        for loser in (self.a, self.b):
            fresh = self._fresh(loser)
            self.assertTrue(fresh.suppressed and fresh.is_duplicate)
            self.assertEqual(fresh.canonical_id, self.c.id)
        self.assertEqual(set(EventMatch.objects.filter(id__in=self.ids)
                             .values_list('status', flat=True)), {'confirmed'})

    def test_keep_all_rejects_every_pair_and_hides_nothing(self):
        r = self._resolve_group(self.ids, 'keep_all')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)
        self.assertEqual(set(EventMatch.objects.filter(id__in=self.ids)
                             .values_list('status', flat=True)), {'rejected'})

    def test_delete_all_removes_the_events_and_blacklists_their_posts(self):
        r = self._resolve_group(self.ids, 'delete_all')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Event.objects.filter(id__in=[self.a.id, self.b.id, self.c.id]).exists())
        self.assertEqual(BlacklistedLink.objects.count(), 3)
        self.assertFalse(EventMatch.objects.filter(id__in=self.ids).exists())

    def test_delete_all_with_match_ids_from_two_groups_clears_both(self):
        # Owner 2026-12-06: Select all loaded → Delete all must remove every
        # selected group. One resolve with all selected match_ids (what the
        # FE bulk bar now sends) deletes every member, not only the first card.
        a, b = self._ev('group1 A'), self._ev('group1 B')
        c, d = self._ev('group2 A'), self._ev('group2 B')
        p1, p2 = self._pair(a, b), self._pair(c, d)
        r = self._resolve_group([p1.id, p2.id], 'delete_all')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Event.objects.filter(id__in=[a.id, b.id, c.id, d.id]).exists())
        self.assertEqual(BlacklistedLink.objects.count(), 4)
        self.assertFalse(EventMatch.objects.filter(id__in=[p1.id, p2.id]).exists())

    def test_delete_all_with_shared_event_across_weak_pairs_deletes_every_side(self):
        # Weak pairs stay separate review cards but can share an event. A
        # per-group loop deleted the first card, cascade-dropped the second
        # match, and left the leftover listing on the site.
        a, b, c = self._ev('shared A'), self._ev('B only'), self._ev('C only')
        p1 = self._pair(a, b, score=85.0, match_type='same_place_day')
        p2 = self._pair(a, c, score=85.0, match_type='same_place_day')
        r = self._resolve_group([p1.id, p2.id], 'delete_all')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Event.objects.filter(id__in=[a.id, b.id, c.id]).exists())
        self.assertEqual(BlacklistedLink.objects.count(), 3)

    def test_keep_needs_a_member_of_the_group(self):
        stranger = self._ev('stranger')
        r = self._resolve_group(self.ids, 'keep', keep_id=stranger.id)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_keep_two_of_three_leaves_both_on_the_site(self):
        # Owner 2026-11-14: a group of three is not always one event. Two
        # rooms that night should stay; the third listing is the extra.
        r = self._resolve_group(self.ids, 'keep',
                                keep_ids=[self.a.id, self.c.id])
        self.assertEqual(r.status_code, 200)
        self.assertFalse(self._fresh(self.a).suppressed)
        self.assertFalse(self._fresh(self.c).suppressed)
        hidden = self._fresh(self.b)
        self.assertTrue(hidden.suppressed and hidden.is_duplicate)
        self.assertIn(hidden.canonical_id, {self.a.id, self.c.id})

    def test_keep_two_rejects_the_pair_between_them(self):
        # A and B are both real; hiding B behind A would be the old
        # keep-one path. The pair between two keepers is "not duplicates".
        self._resolve_group(self.ids, 'keep', keep_ids=[self.a.id, self.b.id])
        self.assertEqual(EventMatch.objects.get(id=self.p1.id).status, 'rejected')
        self.assertEqual(EventMatch.objects.get(id=self.p2.id).status, 'confirmed')
        self.assertFalse(self._fresh(self.a).suppressed)
        self.assertFalse(self._fresh(self.b).suppressed)
        self.assertTrue(self._fresh(self.c).suppressed)
        # Loser hides behind the most complete kept listing; A and B tie,
        # so the oldest (A) is the canonical.
        self.assertEqual(self._fresh(self.c).canonical_id, self.a.id)

    def test_keep_ids_must_all_be_members(self):
        stranger = self._ev('stranger')
        r = self._resolve_group(self.ids, 'keep',
                                keep_ids=[self.a.id, stranger.id])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_keep_ids_empty_is_rejected(self):
        r = self._resolve_group(self.ids, 'keep', keep_ids=[])
        self.assertEqual(r.status_code, 400)

    def test_an_already_decided_pair_is_not_redone(self):
        self.p2.status = 'rejected'; self.p2.save()
        self._resolve_group(self.ids, 'keep', keep_id=self.a.id)
        self.assertEqual(EventMatch.objects.get(id=self.p2.id).status, 'rejected')


class SeriesVerdictPropagationTests(GroupFixtureMixin, TestCase):
    """The Essex Club Thursday: five accounts, one party, expanded weekly.
    Judging it once must cover every week."""

    def setUp(self):
        super().setUp()
        self.a1 = self._ev('Thu Thu', post='PA')
        self.b1 = self._ev('Essex Thursday', post='PB')
        self.a2 = self._ev('Thu Thu', day=self.next_week, post='PA')
        self.b2 = self._ev('Essex Thursday', day=self.next_week, post='PB')
        self.this_week = self._pair(self.a1, self.b1)
        self.next_pair = self._pair(self.a2, self.b2)

    def test_keeping_one_side_carries_to_next_week(self):
        self._resolve_pair(self.this_week, 'keep_a' if self.this_week.event_a_id == self.a1.id else 'keep_b')
        nxt = EventMatch.objects.get(id=self.next_pair.id)
        self.assertEqual(nxt.status, 'confirmed')
        self.assertTrue(Event.objects.get(id=self.b2.id).suppressed)
        self.assertFalse(Event.objects.get(id=self.a2.id).suppressed)
        self.assertEqual(Event.objects.get(id=self.b2.id).canonical_id, self.a2.id)

    def test_not_duplicates_carries_to_next_week(self):
        self._resolve_pair(self.this_week, 'not_duplicate')
        self.assertEqual(EventMatch.objects.get(id=self.next_pair.id).status, 'rejected')
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)

    def test_a_group_verdict_carries_too(self):
        self._resolve_group([self.this_week.id], 'keep', keep_id=self.b1.id)
        self.assertTrue(Event.objects.get(id=self.a2.id).suppressed)
        self.assertEqual(Event.objects.get(id=self.a2.id).canonical_id, self.b2.id)

    def test_an_unrelated_pair_next_week_is_untouched(self):
        c2 = self._ev('Other Party', day=self.next_week, post='PC')
        other = self._pair(self.a2, c2)
        self._resolve_pair(self.this_week, 'not_duplicate')
        self.assertEqual(EventMatch.objects.get(id=other.id).status, 'pending')

    def test_deleting_does_not_carry(self):
        # Deletion is irreversible; other dates stay for the owner to judge
        # (or to delete as a series from the events page).
        self._resolve_pair(self.this_week, 'delete_both')
        self.assertTrue(Event.objects.filter(id__in=[self.a2.id, self.b2.id]).count() == 2)
        self.assertEqual(EventMatch.objects.get(id=self.next_pair.id).status, 'pending')


class SameSeriesPairTests(GroupFixtureMixin, TestCase):
    """Both sides of a pair can belong to ONE series: two rows of one post
    with one title (a same-post pair). Carrying a verdict "to the other dates
    of the same two posts" has nothing to carry there, and a naive key lookup
    maps both sides to one event, which would hide that event behind itself.
    """

    def setUp(self):
        super().setUp()
        self.a = self._ev('Klubnacht', post='PSAME')
        self.b = self._ev('Klubnacht', post='PSAME')
        self.c = self._ev('Klubnacht', post='PSAME')
        self.ab = self._pair(self.a, self.b, score=0.0, match_type='exact_link')
        self.ac = self._pair(self.a, self.c, score=0.0, match_type='exact_link')

    def test_keeping_one_never_hides_an_event_behind_itself(self):
        self._resolve_pair(self.ab, 'keep_a' if self.ab.event_a_id == self.a.id else 'keep_b')
        for e in Event.objects.all():
            self.assertNotEqual(e.canonical_id, e.id, f'{e.id} is its own keeper')
        self.assertTrue(Event.objects.get(id=self.b.id).suppressed)
        self.assertFalse(Event.objects.get(id=self.c.id).suppressed)
        self.assertEqual(EventMatch.objects.get(id=self.ac.id).status, 'pending')

    def test_not_duplicates_does_not_spread_inside_one_post(self):
        self._resolve_pair(self.ab, 'not_duplicate')
        self.assertEqual(EventMatch.objects.get(id=self.ac.id).status, 'pending')

    def test_the_nightly_lookup_ignores_a_same_series_pair(self):
        from event.verdicts import decided_sibling_verdict
        self.ab.status = 'rejected'; self.ab.reviewed_at = timezone.now(); self.ab.save()
        self.assertIsNone(decided_sibling_verdict(self.a, self.c))

    def test_keeping_an_extra_row_hides_extras_on_later_dates(self):
        # Same post, two rows per night (a re-scrape twin). A keep on this
        # Friday used to leave next Friday's twin in the queue — the carry
        # skipped same-series pairs so it would not hide an event behind
        # itself. The later night still has two rows; hide the extra behind
        # THAT night's keeper, not behind this Friday.
        a2 = self._ev('Klubnacht', day=self.next_week, post='PSAME')
        b2 = self._ev('Klubnacht', day=self.next_week, post='PSAME')
        later = self._pair(a2, b2, score=0.0, match_type='exact_link')
        self._resolve_pair(self.ab, 'keep_a' if self.ab.event_a_id == self.a.id else 'keep_b')
        later_rows = list(Event.objects.filter(id__in=[a2.id, b2.id]))
        visible = [e for e in later_rows if not e.suppressed]
        hidden = [e for e in later_rows if e.suppressed]
        self.assertEqual(len(visible), 1, 'next Friday must still have one listing')
        self.assertEqual(len(hidden), 1)
        self.assertEqual(hidden[0].canonical_id, visible[0].id)
        self.assertEqual(EventMatch.objects.get(id=later.id).status, 'confirmed')

    def test_not_duplicates_clears_later_dates_of_the_same_extras(self):
        a2 = self._ev('Klubnacht', day=self.next_week, post='PSAME')
        b2 = self._ev('Klubnacht', day=self.next_week, post='PSAME')
        later = self._pair(a2, b2, score=0.0, match_type='exact_link')
        self._resolve_pair(self.ab, 'not_duplicate')
        self.assertEqual(EventMatch.objects.get(id=later.id).status, 'rejected')
        self.assertEqual(EventMatch.objects.get(id=self.ac.id).status, 'pending')
        self.assertEqual(Event.objects.filter(suppressed=True).count(), 0)


class KeeperInheritsHiddenRowsTests(GroupFixtureMixin, TestCase):
    """If the dropped event was itself the keeper of earlier duplicates, they
    must follow it to the new keeper. Otherwise they sit hidden behind a
    hidden row, and "Previously flagged" names a suppressed event as the one
    that was "kept instead" (the chain the nightly merge already prevents)."""

    def test_rows_hidden_behind_the_dropped_event_move_to_the_keeper(self):
        a, b = self._ev('A'), self._ev('B')
        old_twin = self._ev('B re-scrape', suppressed=True, is_duplicate=True, canonical=b)
        pair = self._pair(a, b)
        self._resolve_pair(pair, 'keep_a' if pair.event_a_id == a.id else 'keep_b')
        self.assertEqual(Event.objects.get(id=old_twin.id).canonical_id, a.id)

    def test_the_same_holds_for_a_group_verdict(self):
        a, b, c = self._ev('A'), self._ev('B'), self._ev('C')
        old_twin = self._ev('C re-scrape', suppressed=True, is_duplicate=True, canonical=c)
        p1, p2 = self._pair(a, b), self._pair(b, c)
        self._resolve_group([p1.id, p2.id], 'keep', keep_id=a.id)
        self.assertEqual(Event.objects.get(id=old_twin.id).canonical_id, a.id)


class GroupKeepAcrossWeeksTests(GroupFixtureMixin, TestCase):
    """Review of PR #7 (2026-09-18): "keep one" on a group of three left the
    pair between the two LOSERS confirmed with both sides hidden. The nightly
    inheritance read that as "event_a was kept" and would have brought a
    hidden event back as next week's keeper. And the third member was never
    carried to the other weeks at all, because no pair links it to the
    keeper: it would have stayed on the site as a visible duplicate every
    week. A group verdict is about the whole group, on every date the posts
    share."""

    def setUp(self):
        super().setUp()
        # Three posts, one party, this week and next (all rows already exist:
        # a recurring post is expanded three months ahead at ingestion).
        self.a1, self.b1, self.c1 = (self._ev('Thu Thu', post='PA'),
                                     self._ev('Essex Thursday', post='PB'),
                                     self._ev('Thursday at Essex Club', post='PC'))
        self.a2, self.b2, self.c2 = (self._ev('Thu Thu', day=self.next_week, post='PA'),
                                     self._ev('Essex Thursday', day=self.next_week, post='PB'),
                                     self._ev('Thursday at Essex Club', day=self.next_week, post='PC'))
        self.ab1, self.bc1 = self._pair(self.a1, self.b1), self._pair(self.b1, self.c1)
        self.ab2, self.bc2 = self._pair(self.a2, self.b2), self._pair(self.b2, self.c2)

    def _fresh(self, e):
        return Event.objects.get(id=e.id)

    def test_keeping_two_leaves_both_visible_next_week(self):
        # Owner 2026-11-14: keep two of three. Next week those two posts
        # stay up; the extra hides. The pair between the two keepers must
        # be rejected so inheritance does not hide one behind the other.
        self._resolve_group([self.ab1.id, self.bc1.id], 'keep',
                            keep_ids=[self.a1.id, self.b1.id])
        self.assertFalse(self._fresh(self.a2).suppressed)
        self.assertFalse(self._fresh(self.b2).suppressed)
        self.assertTrue(self._fresh(self.c2).suppressed)
        self.assertEqual(EventMatch.objects.get(id=self.ab2.id).status, 'rejected')

    def test_every_member_is_carried_to_next_week_not_only_the_keepers_pairs(self):
        self._resolve_group([self.ab1.id, self.bc1.id], 'keep', keep_id=self.a1.id)
        self.assertFalse(self._fresh(self.a2).suppressed)
        for loser in (self.b2, self.c2):
            row = self._fresh(loser)
            self.assertTrue(row.suppressed, f'{row.name} next week is still on the site')
            self.assertEqual(row.canonical_id, self.a2.id)
        self.assertEqual(self._groups()['total_groups'], 0)

    def test_a_pair_between_two_losers_is_never_read_as_a_keep(self):
        from event.verdicts import decided_sibling_verdict
        self._resolve_group([self.ab1.id, self.bc1.id], 'keep', keep_id=self.a1.id)
        b3 = self._ev('Essex Thursday', day=self.next_week + timedelta(days=7), post='PB')
        c3 = self._ev('Thursday at Essex Club', day=self.next_week + timedelta(days=7), post='PC')
        self.assertIsNone(decided_sibling_verdict(b3, c3))

    def test_a_restored_pair_is_not_a_verdict_either(self):
        # Owner kept A over B, then restored B: neither side is hidden, so
        # there is no keeper to infer and nothing to inherit.
        from event.verdicts import decided_sibling_verdict
        self._resolve_pair(self.ab1, 'keep_a' if self.ab1.event_a_id == self.a1.id else 'keep_b')
        Event.objects.filter(id__in=[self.b1.id, self.b2.id]).update(
            suppressed=False, is_duplicate=False, canonical=None)
        a3 = self._ev('Thu Thu', day=self.next_week + timedelta(days=7), post='PA')
        b3 = self._ev('Essex Thursday', day=self.next_week + timedelta(days=7), post='PB')
        self.assertIsNone(decided_sibling_verdict(a3, b3))

    def test_a_week_the_keeper_does_not_play_is_left_alone(self):
        # B and C exist in week three, A does not: nothing to hide them behind.
        week3 = self.next_week + timedelta(days=7)
        b3 = self._ev('Essex Thursday', day=week3, post='PB')
        c3 = self._ev('Thursday at Essex Club', day=week3, post='PC')
        bc3 = self._pair(b3, c3)
        self._resolve_group([self.ab1.id, self.bc1.id], 'keep', keep_id=self.a1.id)
        self.assertFalse(self._fresh(b3).suppressed or self._fresh(c3).suppressed)
        self.assertEqual(EventMatch.objects.get(id=bc3.id).status, 'pending')

    def test_a_hidden_occurrence_of_the_keeper_is_not_used_as_a_keeper(self):
        Event.objects.filter(id=self.a2.id).update(suppressed=True, is_duplicate=True)
        self._resolve_group([self.ab1.id, self.bc1.id], 'keep', keep_id=self.a1.id)
        self.assertFalse(self._fresh(self.b2).suppressed)
        self.assertFalse(self._fresh(self.c2).suppressed)


class CarryRespectsARejectionTests(GroupFixtureMixin, TestCase):
    """Review of PR #8: carrying a keep to the other dates hid an occurrence
    even when the owner had explicitly said "not duplicates" for that very
    date. "An owner verdict is never overridden" (detect_duplicates) holds
    for a carried verdict too: a rejection on one date outranks a keep
    carried over from another."""

    def setUp(self):
        super().setUp()
        self.a1, self.b1 = self._ev('Thu Thu', post='PA'), self._ev('Essex Thursday', post='PB')
        self.a2 = self._ev('Thu Thu', day=self.next_week, post='PA')
        self.b2 = self._ev('Essex Thursday', day=self.next_week, post='PB')
        self.week1 = self._pair(self.a1, self.b1)
        self.week2 = self._pair(self.a2, self.b2)

    def test_a_date_the_owner_called_not_duplicates_is_left_alone(self):
        # Week 1: two different parties that week only. Owner says so.
        self.week1.status = 'rejected'; self.week1.reviewed_at = timezone.now(); self.week1.save()
        # Week 2: same party. Owner keeps A.
        self._resolve_pair(self.week2, 'keep_a' if self.week2.event_a_id == self.a2.id else 'keep_b')
        self.assertTrue(Event.objects.get(id=self.b2.id).suppressed)
        b1 = Event.objects.get(id=self.b1.id)
        self.assertFalse(b1.suppressed, 'a carried keep overrode the owner\'s "not duplicates"')
        self.assertIsNone(b1.canonical_id)
        self.assertEqual(EventMatch.objects.get(id=self.week1.id).status, 'rejected')

    def test_the_same_holds_for_a_group_keep(self):
        self.week1.status = 'rejected'; self.week1.reviewed_at = timezone.now(); self.week1.save()
        self._resolve_group([self.week2.id], 'keep', keep_id=self.a2.id)
        self.assertFalse(Event.objects.get(id=self.b1.id).suppressed)
