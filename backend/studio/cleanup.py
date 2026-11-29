"""Housekeeping: empty the trash after the retention period."""

from __future__ import annotations

import logging
import os
from datetime import timedelta

from constance import config
from django.utils import timezone

from .models import Image, Job

log = logging.getLogger(__name__)


def delete_image_files(image: Image) -> None:
    storage = image.file.storage
    names = [image.file.name, image.thumbnail.name, *image.quadrants]
    for name in filter(None, names):
        try:
            storage.delete(name)
        except OSError:
            log.warning("could not delete %s", name, exc_info=True)
    if image.file.name and hasattr(storage, "path"):
        folder = os.path.dirname(storage.path(image.file.name))
        try:
            os.rmdir(folder)  # only succeeds when empty
        except OSError:
            pass


def purge_trash(days: int | None = None) -> int:
    """Permanently delete images trashed more than `days` (default: TRASH_RETENTION_DAYS) ago."""
    cutoff = timezone.now() - timedelta(days=config.TRASH_RETENTION_DAYS if days is None else days)
    count = 0
    for image in Image.objects.filter(deleted_at__lt=cutoff):
        delete_image_files(image)
        image.delete()
        count += 1
    # Progress previews of jobs that never completed are useless after the same period.
    for job in Job.objects.filter(finished_at__lt=cutoff).exclude(preview=""):
        if job.preview:
            job.preview.delete(save=True)
    return count
