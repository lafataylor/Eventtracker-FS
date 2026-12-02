"""Which events a visitor should see.

Public feeds hide extras sitting in a pending duplicate group (owner
2026-09-22) without setting suppressed, so the review page still lists
them. Favorites and share-by-id do not use this filter.
"""
from django.db.models import Q
from django.utils import timezone

from event.dedupe import is_strong_group_edge
from event.management.commands.detect_duplicates import completeness
from event.models import Event, EventMatch


def reviewable_matches(today):
    """Pairs worth a human decision: neither side hidden (suppressed, the
    older is_duplicate flag, or classified not-an-event; NULL is unclassified
    and stays), and at least one side still upcoming or undated. Shared by
    the pair and the group views so their counts can never disagree."""
    still_relevant = (Q(event_a__start_date__date__gte=today)
                      | Q(event_b__start_date__date__gte=today)
                      | Q(event_a__start_date__isnull=True)
                      | Q(event_b__start_date__isnull=True))
    return (EventMatch.objects
            .exclude(event_a__suppressed=True)
            .exclude(event_b__suppressed=True)
            .exclude(event_a__is_duplicate=True)
            .exclude(event_b__is_duplicate=True)
            .exclude(event_a__is_event=False)
            .exclude(event_b__is_event=False)
            .filter(still_relevant))


def _local_day(event):
    return timezone.localtime(event.start_date).date() if event.start_date else None


def partition_pending_match_groups(matches):
    """Split pending matches into review groups (shared with the groups API).

    Every pending pair is union-find'd through shared events so overlapping
    pairs collapse to one card (owner 2026-12-01: similar_flyer / wide_net
    are all-pairs on a day — isolating each weak edge put the same flyer on
    many rows). Identical orig_thumb on the same local day also joins.

    strong=True only when EVERY pair in the group is a strong edge
    (exact_link or score >= STRONG_GROUP_SCORE). Mixed / weak clusters stay
    strong=False so the UI never claims "one event" for a venue-night clique
    glued onto one fused lookalike (owner 2026-11-29, 36@91% case).

    Returns (events_by_id, groups) where each group is
    {'pairs': [EventMatch...], 'ids': set(event_id), 'strong': bool}.
    """
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    events = {}
    for m in matches:
        events[m.event_a_id] = m.event_a
        events[m.event_b_id] = m.event_b
        union(m.event_a_id, m.event_b_id)

    # Same artwork URL on the same local day joins components even when no
    # scored pair links them (two strong lookalikes that share a Firebase
    # thumb; also weak flyer cousins that only share orig_thumb).
    by_flyer = {}
    for e in events.values():
        if e.orig_thumb and e.start_date:
            by_flyer.setdefault((e.orig_thumb, _local_day(e)), []).append(e.id)
    for ids in by_flyer.values():
        for other in ids[1:]:
            union(ids[0], other)

    groups = {}
    for m in matches:
        root = find(m.event_a_id)
        slot = groups.setdefault(root, {'pairs': [], 'ids': set()})
        slot['pairs'].append(m)
        slot['ids'].update((m.event_a_id, m.event_b_id))

    # Thumb join can merge roots that never shared a pair; refresh from find.
    refreshed = {}
    for g in groups.values():
        root = find(next(iter(g['ids'])))
        slot = refreshed.setdefault(root, {'pairs': [], 'ids': set()})
        slot['pairs'].extend(g['pairs'])
        slot['ids'].update(g['ids'])

    out = []
    for g in refreshed.values():
        g['strong'] = bool(g['pairs']) and all(
            is_strong_group_edge(m.match_type, m.score) for m in g['pairs'])
        out.append(g)
    return events, out


def pending_duplicate_loser_ids():
    """Ids in a pending review group that are not the provisional keeper.

    Same partition as get_event_match_groups: connected pending pairs form
    one group. Keeper = completeness, then oldest id — the auto-merge sort.
    """
    today = timezone.localdate()
    matches = list(reviewable_matches(today).filter(status='pending')
                   .select_related('event_a', 'event_b'))
    if not matches:
        return set()

    events, group_list = partition_pending_match_groups(matches)

    losers = set()
    for g in group_list:
        members = g['ids']
        if len(members) < 2:
            continue
        rows = [events[i] for i in members]
        rows.sort(key=lambda e: (completeness(e), -e.id), reverse=True)
        losers.update(e.id for e in rows[1:])
    return losers



def hide_pending_duplicate_extras(qs):
    """Drop provisional losers from a public queryset. No-op when none."""
    losers = pending_duplicate_loser_ids()
    return qs.exclude(id__in=losers) if losers else qs
