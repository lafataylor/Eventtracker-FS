from django.apps import AppConfig


class CAdminConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "c_admin"

    def ready(self):
        # The nightly scrape writes from a small worker pool. SQLite's
        # default busy handler gives up immediately; 5s lets the single
        # writer finish. 2026-12-13.
        from django.db.backends.signals import connection_created

        def _busy_timeout(sender, connection, **kwargs):
            if connection.vendor != 'sqlite':
                return
            raw = getattr(connection, 'connection', None)
            if raw is not None:
                raw.execute('PRAGMA busy_timeout = 5000')

        connection_created.connect(
            _busy_timeout, dispatch_uid='c_admin_sqlite_busy_timeout',
        )
