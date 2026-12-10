"""One-time purge of series-expand clone rows (ordinal N>0).

Until 2026-12-10, expand_recurring minted weekly/biweekly/monthly nights as
positional source_keys `{shortcode}__{slide}__{ordinal}` with ordinal 0 = seed
and N>0 = clones. Owner decision: delete those clones; keep `__…__0` seeds
(especially when start is today/future in America/Los_Angeles). New ingest no
longer mints clones.

DRY RUN by default. Pass --apply to delete. Does NOT point at production by
itself — run on the server with the live DATABASE_PATH / manage.py when the
owner asks. Prefer a verified DB backup before --apply on production.

Content-keyed rows (`{shortcode}__e{hash}`) are never treated as expand
clones. Suppressed twins of doomed clones are deleted first (same husk
avoidance as purge_past_events).
"""
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from event.models import Event


def positional_expand_ordinal(source_key):
    """Return ordinal int for `{shortcode}__{slide}__N`, else None.

    Content keys (`shortcode__e{hash}`) and malformed keys return None.
    """
    if not source_key:
        return None
    parts = source_key.rsplit('__', 2)
    if len(parts) != 3:
        return None
    _shortcode, slide, ordinal = parts
    if not slide.isdigit() or not ordinal.isdigit():
        return None
    return int(ordinal)


class Command(BaseCommand):
    help = ('Delete series-expand clone Events (source_key ordinal N>0). '
            'Dry-run by default; pass --apply to delete.')

    def add_arguments(self, parser):
        parser.add_argument(
            '--apply', action='store_true',
            help='Actually delete. Default is a dry run.')
        parser.add_argument(
            '--batch-size', type=int, default=500,
            help='Delete batch size under --apply (default 500).')

    def handle(self, *args, **opts):
        apply = opts['apply']
        if not apply:
            self.stdout.write(self.style.WARNING('DRY RUN — no writes.'))

        today = timezone.localdate()
        clone_ids = []
        future_seed_count = 0
        past_seed_count = 0
        undated_seed_count = 0
        other_key_count = 0

        qs = (Event.objects
              .exclude(source_key__isnull=True)
              .exclude(source_key='')
              .only('id', 'source_key', 'start_date'))
        for row in qs.iterator(chunk_size=2000):
            ordinal = positional_expand_ordinal(row.source_key)
            if ordinal is None:
                other_key_count += 1
                continue
            if ordinal > 0:
                clone_ids.append(row.id)
                continue
            # ordinal == 0 seed
            if row.start_date is None:
                undated_seed_count += 1
            else:
                local_day = timezone.localtime(row.start_date).date()
                if local_day >= today:
                    future_seed_count += 1
                else:
                    past_seed_count += 1

        # Suppressed twins of doomed clones, deepest first (avoid SET_NULL husks).
        twin_ids = self._suppressed_twins(clone_ids)

        self.stdout.write(f'positional seeds today/future (kept): {future_seed_count}')
        self.stdout.write(f'positional seeds past (left alone): {past_seed_count}')
        self.stdout.write(f'positional seeds undated (left alone): {undated_seed_count}')
        self.stdout.write(f'non-positional / content keys (left alone): {other_key_count}')
        self.stdout.write(f'expand clones ordinal N>0: {len(clone_ids)}')
        self.stdout.write(f'suppressed twins of those clones: {len(twin_ids)}')
        self.stdout.write(
            f'TOTAL to delete: {len(clone_ids) + len(twin_ids)} of '
            f'{Event.objects.count()} events')
        if not apply:
            self.stdout.write(
                'Re-run with --apply to delete. Take a verified DB backup first '
                'on production.')
            return

        ordered = twin_ids + clone_ids
        deleted = 0
        size = opts['batch_size']
        for i in range(0, len(ordered), size):
            batch = ordered[i:i + size]
            with transaction.atomic():
                Event.objects.filter(id__in=batch).delete()
            deleted += len(batch)
        self.stdout.write(self.style.SUCCESS(
            f'deleted {deleted} events (+ cascaded match/feedback rows)'))

    def _suppressed_twins(self, doomed_ids):
        """Return suppressed dependent ids of doomed clones, deepest first."""
        if not doomed_ids:
            return []
        doomed = set(doomed_ids)
        by_canonical = {}
        for row_id, canon_id in (Event.objects
                                 .filter(suppressed=True, canonical__isnull=False)
                                 .values_list('id', 'canonical_id')):
            by_canonical.setdefault(canon_id, []).append(row_id)
        levels, seen, frontier = [], set(), set(doomed)
        while frontier:
            found = set()
            for canon_id in frontier:
                for row_id in by_canonical.get(canon_id, ()):
                    if row_id not in doomed and row_id not in seen:
                        found.add(row_id)
            if found:
                levels.append(found)
                seen |= found
            frontier = found
        return [i for level in reversed(levels) for i in sorted(level)]
