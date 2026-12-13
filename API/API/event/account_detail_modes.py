"""AccountDetail modes for ingest overrides.

Fallback fills only when the AI extracted nothing. Enforce (stored
`enforce`) overwrites, including every row saved before 2026-12-13.
Add keeps flyer list values and appends the account value when it is
not already there. Add is only for genres and offering.
"""

LIST_DETAIL_FIELDS = frozenset({'genres', 'offering'})


def split_list_values(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        parts = [str(item).strip() for item in value]
    else:
        parts = [part.strip() for part in str(value).split(',')]
    return [part for part in parts if part]


def append_list_values(current, extra):
    extra_parts = split_list_values(extra)
    if not extra_parts:
        return current
    current_parts = split_list_values(current)
    if not current_parts:
        if isinstance(extra, str):
            return extra
        return ', '.join(extra_parts)
    seen = {part.lower() for part in current_parts}
    added = False
    merged = list(current_parts)
    for part in extra_parts:
        if part.lower() in seen:
            continue
        merged.append(part)
        seen.add(part.lower())
        added = True
    if not added:
        return current
    return ', '.join(merged)


def apply_detail_override(field_name, mode, account_value, current):
    """Return the override value, or None to keep the flyer/AI value."""
    if mode == 'enforce':
        return account_value
    if mode == 'fallback' and not current:
        return account_value
    if mode == 'add' and field_name in LIST_DETAIL_FIELDS:
        return append_list_values(current, account_value)
    return None
