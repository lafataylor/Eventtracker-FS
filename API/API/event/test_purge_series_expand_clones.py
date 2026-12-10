"""One-time purge of series-expand clone rows (source_key ordinal N>0).

2026-12-10 owner decision: stop weekly/monthly expand; delete existing clones
minted as {shortcode}__{slide}__N with N>0. Keep positional seeds (__…__0)
when the start is today or future (America/Los_Angeles). Dry-run by default.
"""
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from event.models import Event, EventMatch


class PurgeSeriesExpandClonesTests(TestCase):
    def setUp(self):
        self.now = timezone.localtime(timezone.now())
        self.today = timezone.localdate()

    def _ev(self, *, source_key, days_from_today=0, name='Night', **kw):
        start = self.now + timedelta(days=days_from_today)
        base = dict(
            name=name,
            source_key=source_key,
            shortcode=source_key.split('__', 1)[0] if source_key else None,
            start_date=start,
            is_event=True,
            is_duplicate=False,
            suppressed=False,
        )
        base.update(kw)
        return Event.objects.create(**base)

    def _run(self, apply=False, **kw):
        out = StringIO()
        args = ['purge_series_expand_clones']
        if apply:
            args.append('--apply')
        call_command(*args, stdout=out, **kw)
        return out.getvalue()

    def test_dry_run_default_deletes_nothing(self):
        seed = self._ev(source_key='ABC123__0__0', days_from_today=7)
        clone = self._ev(source_key='ABC123__0__1', days_from_today=14)
        text = self._run()
        self.assertIn('DRY RUN', text)
        self.assertTrue(Event.objects.filter(id=seed.id).exists())
        self.assertTrue(Event.objects.filter(id=clone.id).exists())

    def test_apply_deletes_ordinal_gt_zero_keeps_future_seed(self):
        seed = self._ev(source_key='WEEKLY1__0__0', days_from_today=3)
        clone1 = self._ev(source_key='WEEKLY1__0__1', days_from_today=10)
        clone2 = self._ev(source_key='WEEKLY1__0__11', days_from_today=80)
        text = self._run(apply=True)
        self.assertNotIn('DRY RUN', text)
        self.assertTrue(Event.objects.filter(id=seed.id).exists())
        self.assertFalse(Event.objects.filter(id=clone1.id).exists())
        self.assertFalse(Event.objects.filter(id=clone2.id).exists())

    def test_content_keyed_rows_are_not_treated_as_clones(self):
        # Roundup / multi-event keys look like shortcode__e{hash}, not
        # shortcode__slide__N. Must never purge them as expand clones.
        content = self._ev(source_key='ROUND__eabcdef012345', days_from_today=5)
        self._run(apply=True)
        self.assertTrue(Event.objects.filter(id=content.id).exists())

    def test_past_seed_is_left_alone(self):
        # This command only deletes N>0 clones. Past seeds stay until the
        # regular purge_past_events retention job.
        past_seed = self._ev(source_key='OLDSEED__0__0', days_from_today=-5)
        self._run(apply=True)
        self.assertTrue(Event.objects.filter(id=past_seed.id).exists())

    def test_single_survivor_clone_is_deleted(self):
        # Classic ghost: seed already purged; only a late ordinal remains.
        ghost = self._ev(source_key='GHOST__0__11', days_from_today=0)
        self._run(apply=True)
        self.assertFalse(Event.objects.filter(id=ghost.id).exists())

    def test_suppressed_twin_of_a_clone_is_deleted_first(self):
        clone = self._ev(source_key='TWIN__0__3', days_from_today=21)
        twin = self._ev(
            source_key='OTHER__0__0', days_from_today=21,
            suppressed=True, is_duplicate=True, canonical=clone)
        self._run(apply=True)
        self.assertFalse(Event.objects.filter(id=clone.id).exists())
        self.assertFalse(Event.objects.filter(id=twin.id).exists())

    def test_eventmatch_rows_cascade_with_deleted_clone(self):
        a = self._ev(source_key='MATCHA__0__2', days_from_today=14)
        b = self._ev(source_key='MATCHB__0__0', days_from_today=14)
        lo, hi = (a, b) if a.id < b.id else (b, a)
        EventMatch.objects.create(event_a=lo, event_b=hi, score=80,
                                  match_type='fuzzy', status='pending')
        self._run(apply=True)
        self.assertFalse(Event.objects.filter(id=a.id).exists())
        self.assertTrue(Event.objects.filter(id=b.id).exists())
        self.assertEqual(EventMatch.objects.count(), 0)

    def test_carousel_slide_clones_are_deleted(self):
        seed = self._ev(source_key='CAR__5__0', days_from_today=2)
        clone = self._ev(source_key='CAR__5__4', days_from_today=30)
        self._run(apply=True)
        self.assertTrue(Event.objects.filter(id=seed.id).exists())
        self.assertFalse(Event.objects.filter(id=clone.id).exists())
