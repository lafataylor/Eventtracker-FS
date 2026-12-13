"""Repair Account rows whose username is a dumped record, not a handle.

Dry-run by default. `--apply` writes.

    manage.py fix_malformed_account_usernames
    manage.py fix_malformed_account_usernames --apply

The handle is read from the innermost record's username or handle field,
or from an instagram.com/<handle> profile URL. A status word such as
Tracking is never used. A plain instagram_<name> value is reported and
left unchanged. When a Tracking
row with that handle already exists, events (and non-conflicting account
details) move onto it and the bad row is set to Retired. Deleting it
would cascade through Event.poster. When no good row exists, the username
is replaced with the handle.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from c_admin.instagram_handle import (
    extract_innermost_handle,
    is_instagram_handle,
    is_plain_instagram_prefix,
)
from c_admin.models import Account, AccountDetail, LastRun
from event.models import BlacklistedLink, Event


RETIRED = 'Retired'


def _merge_last_run(bad_name, good_name):
    bad = LastRun.objects.filter(account=bad_name).first()
    if bad is None:
        return
    good = LastRun.objects.filter(account=good_name).first()
    if good is None:
        bad.account = good_name
        bad.save()
        return
    try:
        bad_ts = float(bad.last_run or 0)
        good_ts = float(good.last_run or 0)
    except (TypeError, ValueError):
        bad_ts = 0
        good_ts = 0
    if bad_ts > good_ts:
        good.last_run = bad.last_run
        good.save()
    bad.delete()


def _move_links(bad, keeper):
    moved = Event.objects.filter(poster=bad).update(poster=keeper)
    for detail in AccountDetail.objects.filter(account=bad):
        clash = AccountDetail.objects.filter(
            account=keeper, field_name=detail.field_name,
        ).exists()
        if clash:
            continue
        detail.account = keeper
        detail.save()
    BlacklistedLink.objects.filter(created_by=bad).update(created_by=keeper)
    return moved


class Command(BaseCommand):
    help = (
        'Fix Account usernames that are not Instagram handles. '
        'Dry-run unless --apply is passed.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--apply',
            action='store_true',
            help='Write the repairs. Without this flag, only print the report.',
        )

    def handle(self, *args, **opts):
        apply = bool(opts.get('apply'))
        bad_rows = [
            row for row in Account.objects.order_by('id')
            if row.user and not is_instagram_handle(row.user)
        ]
        if not bad_rows:
            self.stdout.write('No malformed usernames.')
            return

        bad_ids = {row.id for row in bad_rows}
        planned = {}
        renamed = 0
        merged = 0
        unparsed = 0
        prefix = 0

        for row in bad_rows:
            # Typed names such as instagram_hardlystrictlybluegrass are too
            # long to be handles, but they are not dumped records.
            if is_plain_instagram_prefix(row.user):
                prefix += 1
                self.stdout.write(
                    'id=%s SKIP_PREFIX user=%r' % (row.id, row.user)
                )
                continue
            handle = extract_innermost_handle(row.user)
            if not handle:
                unparsed += 1
                self.stdout.write(
                    'id=%s UNPARSED user=%r' % (row.id, row.user)
                )
                continue

            keeper = None
            planned_id = planned.get(handle.casefold())
            if planned_id and planned_id != row.id:
                keeper = Account.objects.filter(pk=planned_id).first()
            if keeper is None:
                keeper = (
                    Account.objects.filter(user__iexact=handle)
                    .exclude(pk__in=bad_ids)
                    .order_by('id')
                    .first()
                )
            if keeper is None:
                already = Account.objects.filter(user__iexact=handle).exclude(pk=row.id).first()
                if already and already.id not in bad_ids:
                    keeper = already

            if keeper is not None:
                event_count = Event.objects.filter(poster=row).count()
                self.stdout.write(
                    'id=%s MERGE into id=%s @%s events=%s%s'
                    % (row.id, keeper.id, handle, event_count,
                       '' if apply else ' (dry-run)')
                )
                if apply:
                    with transaction.atomic():
                        moved = _move_links(row, keeper)
                        _merge_last_run(row.user, keeper.user)
                        row.status = RETIRED
                        row.save()
                    self.stdout.write('  moved %s events' % moved)
                merged += 1
                continue

            self.stdout.write(
                'id=%s RENAME %r -> @%s%s'
                % (row.id, row.user, handle, '' if apply else ' (dry-run)')
            )
            planned[handle.casefold()] = row.id
            if apply:
                with transaction.atomic():
                    old_name = row.user
                    row.user = handle
                    row.save()
                    _merge_last_run(old_name, handle)
            renamed += 1
            bad_ids.discard(row.id)

        self.stdout.write(
            'malformed=%s rename=%s merge=%s unparsed=%s prefix=%s apply=%s'
            % (len(bad_rows), renamed, merged, unparsed, prefix, apply)
        )
