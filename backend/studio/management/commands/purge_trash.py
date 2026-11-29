from django.core.management.base import BaseCommand

from studio.cleanup import purge_trash


class Command(BaseCommand):
    help = "Permanently delete trashed images older than the retention period (the worker also runs this hourly)."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=None, help="Override TRASH_RETENTION_DAYS")

    def handle(self, *args, days=None, **options):
        self.stdout.write(f"{purge_trash(days)} Bilder endgültig gelöscht")
