"""Instagram handle checks for tracked accounts.

A nightly scrape (run 575) sent 37 Account rows to Apify whose `user`
column was a stringified record, for example
`{'id': 339, 'user': "{'id': 177, 'user': 'pegadospegados'...`.
Each one failed 14 times. A real handle is what the profile and post
actors accept: 1–30 characters, letters, digits, periods and underscores,
no leading, trailing, or doubled period.
"""
import re

# One leading @ is accepted so a pasted "@name" still counts as that handle.
_HANDLE_RE = re.compile(r'^@?(?!.*\.\.)(?!\.)(?!.*\.$)[A-Za-z0-9._]{1,30}$')
_USER_VALUE_RE = re.compile(
    r"""['"]user['"]\s*:\s*['"]([A-Za-z0-9._]{1,30})['"]"""
)
_QUOTED_RE = re.compile(r"""['"]([A-Za-z0-9._]{1,30})['"]""")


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
    return value.strip().lstrip('@')


def extract_innermost_handle(raw):
    """Pull the innermost real username out of a stringified account record.

    The bad rows nest the real handle inside one or more dumped dicts.
    The last `'user': 'name'` that is itself a handle wins. A truncated
    dump still matches when the inner handle's closing quote survived.
    """
    text = '' if raw is None else str(raw)
    found = _USER_VALUE_RE.findall(text)
    for candidate in reversed(found):
        if is_instagram_handle(candidate):
            return candidate
    if text[:1] in '{[' or 'user' in text:
        quoted = [
            token for token in _QUOTED_RE.findall(text)
            if is_instagram_handle(token) and token not in ('id', 'user')
        ]
        if quoted:
            return quoted[-1]
    return None
