"""Instagram handle checks for tracked accounts.

A nightly scrape (run 575) sent Account rows to Apify whose `user` column
was a stringified record. A production dry run of
fix_malformed_account_usernames on 2026-12-13 then showed the extractor
falling through to the last quoted word. On the deepest dumps that word
is the status ``Tracking``, so accounts 350, 354, 355, 368, 369 and
371-374 would have been renamed or merged onto @Tracking instead of
koti.wellness, alakazam.mx and origenoax.

The handle is the value of the innermost record's username or handle
field, or the handle in an instagram.com/<handle> profile URL. A bare
``user`` key still counts when its value is itself a handle (the older
``pegadospegados`` dumps). The last quoted token is never used.
"""
import ast
import re

# One leading @ is accepted so a pasted "@name" still counts as that handle.
_HANDLE_RE = re.compile(r'^@?(?!.*\.\.)(?!\.)(?!.*\.$)[A-Za-z0-9._]{1,30}$')
# Optional backslashes: str() of a dict nested inside str() of another dict
# escapes the inner quotes as \'.
_KEYED_RE = re.compile(
    r"""\\?['"](username|handle|user)\\?['"]\s*:\s*\\?['"]([A-Za-z0-9._]{1,30})\\?['"]""",
    re.I,
)
# Profile URL only. /p/, /reel/ and /stories/ are posts, not accounts.
_PROFILE_URL_RE = re.compile(
    r"""instagram\.com/(?!p(?:/|$)|reel(?:s)?(?:/|$)|stories(?:/|$)|tv(?:/|$)|explore(?:/|$))"""
    r"""([A-Za-z0-9._]{1,30})(?![A-Za-z0-9._])""",
    re.I,
)
_INSTAGRAM_PREFIX_RE = re.compile(r'^instagram_[A-Za-z0-9._]+$', re.I)

# Lower number wins when two fields on the same record disagree.
_KEY_PRIORITY = {'username': 0, 'handle': 1, 'user': 2}
_URL_PRIORITY = 3

# Status words, booleans, and field names that also match the handle
# pattern. Account.status is a free string; these are the values the
# admin UI and this command actually write. City names come from the
# served-city list (Berlin and Bali are short enough to look like handles).
_NOT_A_HANDLE = frozenset({
    'tracking', 'retired', 'active', 'paused', 'inactive',
    'true', 'false', 'none', 'null',
    'id', 'user', 'username', 'handle', 'status',
    'forlocation', 'created_by', 'enforce', 'fallback', 'add', 'overwrite',
    'personal',
    'berlin', 'bali', 'mexico', 'angeles', 'los', 'city',
    'mexico city', 'los angeles',
})


def is_instagram_handle(value):
    """True when `value` is a single Instagram username, optional leading @."""
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not text or len(text.lstrip('@')) > 30:
        return False
    return _HANDLE_RE.match(text) is not None


def handle_text(value):
    """The handle without a leading @, or None when it is not a handle."""
    if not is_instagram_handle(value):
        return None
    bare = value.strip().lstrip('@')
    if _is_rejected(bare):
        return None
    return bare


def is_plain_instagram_prefix(value):
    """True for a plain ``instagram_<name>`` string, not a dumped record.

    Rows like instagram_hardlystrictlybluegrass were typed in by hand.
    They are longer than an Instagram handle, but they are not a nested
    account dump and must not be renamed automatically.
    """
    return isinstance(value, str) and _INSTAGRAM_PREFIX_RE.match(value.strip()) is not None


def _is_rejected(value):
    text = (value or '').strip().lstrip('@').casefold()
    return (not text) or text in _NOT_A_HANDLE


def _accept(value):
    """A handle we are willing to write, or None."""
    if not is_instagram_handle(value):
        return None
    bare = value.strip().lstrip('@')
    if _is_rejected(bare):
        return None
    return bare


def _parse_literal(text):
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError, MemoryError, TypeError):
        return None


def _better(best, depth, priority, handle):
    """Prefer a deeper record, then a username/handle field over user or a URL."""
    if not handle:
        return best
    if best is None or depth > best[0] or (depth == best[0] and priority < best[1]):
        return (depth, priority, handle)
    return best


def _regex_extract(text):
    """Last username/handle key, else last user key, else last profile URL.

    Rightmost wins because a nested str(dict) places the inner record
    later in the text. Status and city strings are not keys we read.
    """
    keyed = []
    for match in _KEYED_RE.finditer(text):
        key = match.group(1).casefold()
        handle = _accept(match.group(2))
        if handle and key in _KEY_PRIORITY:
            keyed.append((match.start(), _KEY_PRIORITY[key], handle))
    preferred = [item for item in keyed if item[1] <= 1]
    pool = preferred or [item for item in keyed if item[1] == 2]
    if pool:
        pool.sort(key=lambda item: item[0])
        return pool[-1][2]
    urls = []
    for match in _PROFILE_URL_RE.finditer(text):
        handle = _accept(match.group(1))
        if handle:
            urls.append((match.start(), handle))
    if urls:
        return urls[-1][1]
    return None


def _walk(node, depth, best):
    if isinstance(node, dict):
        for key, value in node.items():
            key_l = str(key).strip().casefold()
            if isinstance(value, str):
                stripped = value.strip()
                if stripped[:1] in '{[':
                    nested = _parse_literal(stripped)
                    if isinstance(nested, (dict, list, tuple)):
                        best = _walk(nested, depth + 1, best)
                    else:
                        found = _regex_extract(stripped)
                        best = _better(best, depth + 1, 0, found)
                    continue
                if key_l in _KEY_PRIORITY:
                    best = _better(best, depth, _KEY_PRIORITY[key_l], _accept(stripped))
                best = _better(best, depth, _URL_PRIORITY, _profile_url_handle(stripped))
            elif isinstance(value, dict):
                best = _walk(value, depth + 1, best)
            elif isinstance(value, (list, tuple)):
                best = _walk(value, depth + 1, best)
        return best
    if isinstance(node, (list, tuple)):
        for item in node:
            best = _walk(item, depth, best)
        return best
    if isinstance(node, str):
        stripped = node.strip()
        if stripped[:1] in '{[':
            nested = _parse_literal(stripped)
            if isinstance(nested, (dict, list, tuple)):
                return _walk(nested, depth + 1, best)
            return _better(best, depth + 1, 0, _regex_extract(stripped))
        return _better(best, depth, _URL_PRIORITY, _profile_url_handle(stripped))
    return best


def _profile_url_handle(text):
    if not text or 'instagram.com' not in text.lower():
        return None
    match = _PROFILE_URL_RE.search(text)
    if not match:
        return None
    return _accept(match.group(1))


def extract_innermost_handle(raw):
    """The handle inside a stringified account record, or None.

    None means the row should be left alone. That includes a plain
    ``instagram_...`` name, a dump whose only handle-shaped word is a
    status or a city, and anything we cannot tie to a username, handle,
    or profile URL.
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or is_plain_instagram_prefix(text):
        return None
    parsed = _parse_literal(text)
    if isinstance(parsed, (dict, list, tuple)):
        found = _walk(parsed, 0, None)
        if found:
            return found[2]
    return _regex_extract(text)
