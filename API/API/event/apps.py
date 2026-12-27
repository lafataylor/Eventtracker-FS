from django.apps import AppConfig


class EventConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "event"

    def ready(self):
        # Scrape process + gunicorn workers share one SQLite file.
        # Configure every connection: WAL, busy wait, BEGIN IMMEDIATE.
        # 2026-12-27, after locked event saves at SCRAPE_CONCURRENCY=4.
        from event.sqlite_concurrency import install_sqlite_concurrency
        install_sqlite_concurrency()
