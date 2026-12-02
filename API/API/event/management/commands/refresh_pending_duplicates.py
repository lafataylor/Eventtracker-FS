"""One-shot: clear invalid pending EventMatch pairs and re-score the rest.

Owner ask 2026-12-01 (after same-city gate #119, cluster collapse #115,
atomic chips #114): re-run unresolved duplicates under the new rules without
spending OpenAI/Apify credits and without a permanent admin button.

What this does:
  1. Runs detect_duplicates --exact so same-post clusters collapse / close
     stale exact_link pending pairs whose rows are distinct events today.
  2. Rejects ANY pending pair (fuzzy / phash / exact_link) whose side is
     is_event=False or suppressed — those drop out of the duplicates
     review queue (status=rejected) and are already excluded from Manage
     Events (admin inbox filters is_duplicate / is_event=False).
  3. Rejects pending non-exact_link pairs that fail cities_compatible
     (cross-city, or known×unknown without same place).
  4. Re-scores remaining pending non-exact_link pairs with today's
     candidate_pair_score; rejects any that no longer clear the bar.

What this does NOT do:
  - Touch confirmed / rejected verdicts.
  - Auto-merge anything (no --auto-merge-threshold).
  - Invent new pairs (nightly detect_duplicates --fuzzy still does that).
  - Call OpenAI or Apify.

Dry-run by default. Pass --apply to write.

Usage (on the production server; assumes same-city gate #119 is LIVE,
e.g. tip 1da7448 with #115–#118). Deploy THIS command first, then:

    cd /home/ubuntu/EventTracker-API/API
    OPENAI_API_KEY=x ../venv/bin/python manage.py refresh_pending_duplicates
    OPENAI_API_KEY=x ../venv/bin/python manage.py refresh_pending_duplicates --apply
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from event.dedupe import (candidate_pair_score, cities_compatible,
                          event_signature)
from event.models import EventMatch


class Command(BaseCommand):
    help = ('One-shot: reject invalid pending duplicate pairs (esp. '
            'cross-city) and re-score the rest under current rules.')

    def add_arguments(self, parser):
        parser.add_argument(
            '--apply', action='store_true',
            help='Write; default is a dry run that only reports counts.')

    def handle(self, *args, **opts):
        apply = opts['apply']
        dry = not apply
        if dry:
            self.stdout.write(self.style.WARNING(
                'DRY RUN — no writes. Pass --apply to write.\n'))

        # Exact first: collapses same-post re-scrapes and closes pending
        # exact_link pairs that today's cluster rule says are distinct events
        # (#115-era clustering lives in detect_duplicates.cluster_same_post_rows).
        exact_args = ['detect_duplicates', '--exact']
        if dry:
            exact_args.append('--dry-run')
        call_command(*exact_args)

        closed_city = closed_nonevent = closed_stale = rescored = kept = 0
        now = timezone.now()

        # All pending types: exact_link pairs with a non-event side must leave
        # the queue too (owner 2026-12-01: Manage Events / dupe queue junk).
        pending = (EventMatch.objects
                   .filter(status='pending')
                   .select_related('event_a__venue', 'event_a__poster',
                                   'event_b__venue', 'event_b__poster')
                   .order_by('id'))

        to_reject_ids = []
        to_rescore = []  # (match_id, new_score)

        for match in pending.iterator(chunk_size=500):
            a, b = match.event_a, match.event_b
            # Sides that left the reviewable set. Reject clears status=pending
            # so /admin/duplicates (and reviewable_matches) drop them.
            if (a is None or b is None
                    or a.suppressed or b.suppressed
                    or a.is_event is False or b.is_event is False):
                to_reject_ids.append(match.id)
                if (a is not None and b is not None
                        and (a.is_event is False or b.is_event is False)):
                    closed_nonevent += 1
                else:
                    closed_stale += 1
                continue
            # exact_link pairs only need the non-event / suppressed gate above;
            # scoring and city gates belong to the fuzzy / wide-net path.
            if match.match_type == 'exact_link':
                kept += 1
                continue
            sa = event_signature(a)
            sb = event_signature(b)
            score = candidate_pair_score(sa, sb)
            if score is None:
                to_reject_ids.append(match.id)
                # Cross-city (and other gate failures) all land here; count
                # city failures separately for the owner-facing summary.
                if not cities_compatible(sa, sb):
                    closed_city += 1
                else:
                    closed_stale += 1
                continue
            if abs((match.score or 0) - score) > 0.05:
                to_rescore.append((match.id, score))
                rescored += 1
            else:
                kept += 1

        if apply:
            with transaction.atomic():
                if to_reject_ids:
                    EventMatch.objects.filter(id__in=to_reject_ids).update(
                        status='rejected', reviewed_at=now)
                for match_id, score in to_rescore:
                    EventMatch.objects.filter(id=match_id).update(score=score)

        verb = 'would reject' if dry else 'rejected'
        sverb = 'would re-score' if dry else 're-scored'
        self.stdout.write(self.style.SUCCESS(
            f'[pending] {verb} {closed_city} cross-city + {closed_nonevent} '
            f'non-event-side + {closed_stale} other stale pairs; '
            f'{sverb} {rescored}; left {kept} unchanged'))
