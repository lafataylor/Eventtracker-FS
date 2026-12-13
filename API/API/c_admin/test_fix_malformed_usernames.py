"""fix_malformed_account_usernames must not treat a status as a handle.

A production dry run on 2026-12-13 printed malformed=39 rename=2 merge=35
unparsed=2. Nine of the deepest dumps would have become @Tracking because
the extractor kept the last quoted word. The real handles are
koti.wellness (account 350), alakazam.mx (354 and 355) and origenoax
(368, 369, 371-374).

The strings below are built the way those rows were stored: str() of a
dict whose user value is str() of another dict. Inner quotes are
escaped, and the last quoted word that still looks like a handle is
Tracking.
"""
import ast
import re
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from c_admin.instagram_handle import extract_innermost_handle
from c_admin.models import Account


def _nested(inner, *outers):
    """Nest str(dict) inside str(dict), with status after user.

    That order is what the production rows look like: the last quoted
    word that still matches a handle is the status, Tracking.
    """
    node = inner
    for outer in outers:
        node = {
            'id': outer.get('id'),
            'user': str(node),
            'forLocation': outer.get('forLocation'),
            'status': outer.get('status', 'Tracking'),
        }
    return str(node)


def _last_quoted_word(text):
    words = re.findall(r"""(?<!\\)['"]([A-Za-z0-9._]{1,30})['"]""", text)
    return words[-1] if words else None


# Innermost record carries the real field. Status is Tracking and is the
# last quoted handle-shaped word on the outside of the dump.
KOTI = _nested(
    {
        'id': 90,
        'username': 'koti.wellness',
        'status': 'Tracking',
        'forLocation': 'Bali',
        'externalUrl': 'https://www.instagram.com/koti.wellness/',
    },
    {'id': 200, 'status': 'Tracking', 'forLocation': 'Los Angeles'},
    {'id': 350, 'status': 'Tracking'},
)
ALAKAZAM = _nested(
    {
        'id': 91,
        'handle': 'alakazam.mx',
        'status': 'Tracking',
        'forLocation': 'Mexico City',
    },
    {'id': 210, 'status': 'Tracking', 'forLocation': 'Mexico City'},
    {'id': 354, 'status': 'Active'},
    {'id': 355, 'status': 'Tracking'},
)
# No username key. The profile URL is the only confident handle.
ORIGENOAX = _nested(
    {
        'id': 92,
        'status': 'Tracking',
        'forLocation': 'Berlin',
        'externalUrl': 'https://www.instagram.com/origenoax/',
    },
    {'id': 220, 'status': 'Paused', 'forLocation': 'Berlin'},
    {'id': 368, 'status': 'Tracking'},
    {'id': 374, 'status': 'Tracking'},
)
STATUS_ONLY = _nested(
    {
        'id': 93,
        'status': 'Tracking',
        'forLocation': 'Berlin',
    },
    {'id': 399, 'status': 'Tracking'},
)


class InnermostHandleTests(TestCase):
    def test_deep_dumps_do_not_use_the_status_word(self):
        self.assertEqual(_last_quoted_word(KOTI), 'Tracking')
        self.assertEqual(_last_quoted_word(ALAKAZAM), 'Tracking')
        self.assertEqual(_last_quoted_word(ORIGENOAX), 'Tracking')

        self.assertEqual(extract_innermost_handle(KOTI), 'koti.wellness')
        self.assertEqual(extract_innermost_handle(ALAKAZAM), 'alakazam.mx')
        self.assertEqual(extract_innermost_handle(ORIGENOAX), 'origenoax')

    def test_a_status_or_city_alone_is_left_unparsed(self):
        self.assertIsNone(extract_innermost_handle(STATUS_ONLY))
        self.assertIsNone(extract_innermost_handle(
            "{'username': 'Tracking', 'status': 'Active', 'forLocation': 'Bali'}"
        ))
        self.assertIsNone(extract_innermost_handle(
            "{'username': 'Berlin', 'status': 'Retired'}"
        ))
        self.assertIsNone(extract_innermost_handle(
            "{'user': 'True', 'status': 'None'}"
        ))

    def test_truncated_dump_still_reads_the_username_key(self):
        # Cut off before the closing braces, the way a 255-character column
        # can store a partial repr. The username key is still in the text.
        truncated = KOTI[:KOTI.index('koti.wellness') + len('koti.wellness') + 2]
        with self.assertRaises((ValueError, SyntaxError)):
            ast.literal_eval(truncated)
        self.assertEqual(extract_innermost_handle(truncated), 'koti.wellness')

    def test_plain_instagram_prefix_is_not_a_handle_to_write(self):
        self.assertIsNone(extract_innermost_handle('instagram_hardlystrictlybluegrass'))
        self.assertIsNone(extract_innermost_handle('instagram_printedmatter_artbookfairs'))

    def test_post_url_is_not_a_profile_handle(self):
        text = "{'status': 'Tracking', 'link': 'https://www.instagram.com/p/ABC123xyz/'}"
        self.assertIsNone(extract_innermost_handle(text))


class FixMalformedCommandTests(TestCase):
    def test_apply_renames_the_real_handle_and_skips_instagram_prefix(self):
        koti = Account.objects.create(user='temp_koti')
        Account.objects.filter(pk=koti.pk).update(user=KOTI)
        plain = Account.objects.create(user='temp_plain')
        Account.objects.filter(pk=plain.pk).update(
            user='instagram_hardlystrictlybluegrass',
        )
        other = Account.objects.create(user='temp_other')
        Account.objects.filter(pk=other.pk).update(
            user='instagram_printedmatter_artbookfairs',
        )
        mystery = Account.objects.create(user='temp_mystery')
        Account.objects.filter(pk=mystery.pk).update(user=STATUS_ONLY)

        dry = StringIO()
        call_command('fix_malformed_account_usernames', stdout=dry)
        report = dry.getvalue()
        self.assertIn('@koti.wellness', report)
        self.assertNotIn('@Tracking', report)
        self.assertIn('SKIP_PREFIX', report)
        self.assertIn('instagram_hardlystrictlybluegrass', report)
        self.assertIn('UNPARSED', report)
        koti.refresh_from_db()
        self.assertEqual(koti.user, KOTI)

        call_command('fix_malformed_account_usernames', '--apply', stdout=StringIO())
        koti.refresh_from_db()
        plain.refresh_from_db()
        other.refresh_from_db()
        mystery.refresh_from_db()
        self.assertEqual(koti.user, 'koti.wellness')
        self.assertEqual(plain.user, 'instagram_hardlystrictlybluegrass')
        self.assertEqual(other.user, 'instagram_printedmatter_artbookfairs')
        self.assertEqual(mystery.user, STATUS_ONLY)

    def test_merge_uses_the_extracted_handle_not_the_status(self):
        bad = Account.objects.create(user='temp_bad')
        Account.objects.filter(pk=bad.pk).update(user=ALAKAZAM)
        good = Account.objects.create(user='alakazam.mx')
        from event.models import Event
        event = Event.objects.create(poster=bad, name='Keep', is_event=True)
        buf = StringIO()
        call_command('fix_malformed_account_usernames', '--apply', stdout=buf)
        event.refresh_from_db()
        bad.refresh_from_db()
        self.assertEqual(event.poster_id, good.id)
        self.assertEqual(bad.status, 'Retired')
        self.assertIn('@alakazam.mx', buf.getvalue())
        self.assertNotIn('@Tracking', buf.getvalue())
