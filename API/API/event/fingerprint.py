"""Store a flyer fingerprint when orig_thumb is saved or replaced.

Matching reads the stored image_dhash and never opens the saved flyer.
Ingest used to write the URL only, so rows created after the 2026-11-08
backfill arrived with a NULL hash (Outline Wrap 103560 / 104113,
2026-12-13). Hash on this save path. Rows that are already empty stay
for compute_image_hashes. A failed download must not abort ingest: the
hasher retries later.
"""
from event.imagehash import dhash
from event.management.commands import compute_image_hashes


def flyer_url(value):
    return (value or '').strip() or None


def store_flyer_dhash(event):
    """Download orig_thumb and save image_dhash. True when a digest stuck."""
    url = flyer_url(event.orig_thumb)
    if not url:
        if event.image_dhash:
            event.image_dhash = None
            event.save(update_fields=['image_dhash'])
        return False
    try:
        body = compute_image_hashes.fetch_thumb(url)
        if not body:
            return False
        digest = dhash(body)
    except Exception:
        return False
    event.image_dhash = digest
    event.save(update_fields=['image_dhash'])
    return True


def fingerprint_flyer_change(event, previous_thumb):
    """Hash when the flyer URL was just written or replaced.

    Same URL with an empty hash is left for the hasher (backlog). A
    replaced URL always recomputes. A failed replace clears the old
    digest so matching cannot keep using the previous picture.
    """
    previous = flyer_url(previous_thumb)
    current = flyer_url(event.orig_thumb)
    if current == previous:
        return False
    if not current:
        if event.image_dhash:
            event.image_dhash = None
            event.save(update_fields=['image_dhash'])
        return False
    stored = store_flyer_dhash(event)
    if not stored and previous and event.image_dhash:
        event.image_dhash = None
        event.save(update_fields=['image_dhash'])
    return stored
