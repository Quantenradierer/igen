import asyncio

from django.core.management.base import BaseCommand

from studio.worker import Worker


class Command(BaseCommand):
    help = "Run the Midjourney/Discord worker (gateway listener + job submitter)."

    def handle(self, *args, **options):
        asyncio.run(Worker().run())
