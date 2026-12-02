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

    Strong edges (exact_link or score >= STRONG_GROUP_SCORE) union-find
    transitively, and identical orig_thumb on the same local day still joins
    those strong clusters. Weak review edges never union with other pending
    pairs: each is its own group, unless both ends already sit in the same
    strong component (extra evidence inside that cluster).

    Owner 2026-12-02 (17 Dec 5 CDMX listings @85% with Flyer+Title+Place+
    Time/day lit while venues/titles/flyers differ): #115 collapsed every
    overlapping weak pair again so similar_flyer all-pairs would not flood
    rows; that re-glued unrelated same-day events into one card and the
    header chips became a union of different pairwise reasons. Prefer
    honest pairwise weak cards over transitive blobs (overrides 2026-12-01).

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
    strong_matches = []
    weak_matches = []
    for m in matches:
        events[m.event_a_id] = m.event_a
        events[m.event_b_id] = m.event_b
        if is_strong_group_edge(m.match_type, m.score):
            strong_matches.append(m)
            union(m.event_a_id, m.event_b_id)
        else:
            weak_matches.append(m)

    # Identical flyer URL on the same local day joins STRONG clusters only.
    # Applying it across weak-only rows would re-glue the venue-night clique
    # the strong/weak split is meant to break (owner 2026-11-29 / 2026-12-02).
    strong_ids = set()
    for m in strong_matches:
        strong_ids.add(m.event_a_id)
        strong_ids.add(m.event_b_id)
    by_flyer = {}
    for eid in strong_ids:
        e = events[eid]
        if e.orig_thumb and e.start_date:
            by_flyer.setdefault((e.orig_thumb, _local_day(e)), []).append(eid)
    for ids in by_flyer.values():
        for other in ids[1:]:
            union(ids[0], other)

    groups = {}
    for m in strong_matches:
        root = find(m.event_a_id)
        groups.setdefault(root, {'pairs': [], 'ids': set(), 'strong': True})
        g = groups[root]
        g['pairs'].append(m)
        g['ids'].update((m.event_a_id, m.event_b_id))

    # Thumb join can put two strong roots together; refresh ids from find.
    if groups:
        refreshed = {}
        for g in groups.values():
            root = find(next(iter(g['ids'])))
            slot = refreshed.setdefault(
                root, {'pairs': [], 'ids': set(), 'strong': True})
            slot['pairs'].extend(g['pairs'])
            slot['ids'].update(g['ids'])
        groups = refreshed

    out = list(groups.values())
    for m in weak_matches:
        # find() may register weak-only ids into parent as singletons; that
        # is fine — they only join a strong card when both ends already
        # share a strong-component root.
        ra, rb = find(m.event_a_id), find(m.event_b_id)
        if ra == rb and ra in groups:
            g = groups[ra]
            g['pairs'].append(m)
            g['ids'].update((m.event_a_id, m.event_b_id))
            continue
        out.append({
            'pairs': [m],
            'ids': {m.event_a_id, m.event_b_id},
            'strong': False,
        })
    return events, out


def pending_duplicate_loser_ids():
    """Ids in a pending review group that are not the provisional keeper.

    Same partition as get_event_match_groups: strong edges transitively,
    weak pairs alone. Keeper = completeness, then oldest id — the
    auto-merge sort.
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
