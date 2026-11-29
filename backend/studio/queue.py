"""DB-backed job queue: FIFO across users with a global and per-user concurrency cap."""

from __future__ import annotations

from datetime import timedelta

from constance import config
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from .models import Job

ERR_TIMEOUT = "Zeitüberschreitung"


def claim_jobs() -> list[int]:
    """Move as many queued jobs to SUBMITTING as capacity allows; return their ids (oldest first)."""
    with transaction.atomic():
        # Only the single worker process claims, so counting without a lock is fine.
        free = config.MJ_MAX_CONCURRENT - Job.objects.filter(status__in=Job.ACTIVE).count()
        if free <= 0:
            return []
        per_user = dict(
            Job.objects.filter(status__in=Job.ACTIVE).values_list("user_id").annotate(n=Count("id")).values_list("user_id", "n")
        )
        claimed = []
        candidates = Job.objects.select_for_update(skip_locked=True).filter(status=Job.Status.QUEUED).order_by("created_at", "id")
        for job in candidates[:50]:
            if len(claimed) >= free:
                break
            if per_user.get(job.user_id, 0) >= config.MJ_MAX_CONCURRENT_PER_USER:
                continue
            per_user[job.user_id] = per_user.get(job.user_id, 0) + 1
            claimed.append(job.pk)
        Job.objects.filter(pk__in=claimed).update(status=Job.Status.SUBMITTING, submitted_at=timezone.now())
        return claimed


def expire_stale_jobs() -> int:
    cutoff = timezone.now() - timedelta(minutes=config.MJ_JOB_TIMEOUT_MINUTES)
    stale = Job.objects.filter(status__in=Job.ACTIVE, submitted_at__lt=cutoff)
    count = 0
    for job in stale:
        job.fail(ERR_TIMEOUT, "Midjourney hat nicht rechtzeitig geantwortet.")
        job.save()
        count += 1
    return count


def recover_after_restart() -> None:
    """Jobs claimed but never sent (worker died mid-submit) go back to the queue."""
    Job.objects.filter(status=Job.Status.SUBMITTING, nonce="").update(status=Job.Status.QUEUED, submitted_at=None)
