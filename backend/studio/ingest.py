"""Apply Midjourney events to Jobs and Images. Synchronous ORM code, run from the worker thread pool.

Returns follow-up commands for the async side (e.g. submit a modal) instead of doing network I/O
for Discord itself; only plain CDN downloads happen here, via the injected `fetch`.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

from django.core.files.base import ContentFile
from django.db.models import Q
from django.utils import timezone

from midjourney import actions
from midjourney import events as ev

from . import media
from .models import Image, Job, MjInfo

log = logging.getLogger(__name__)

Fetch = Callable[[str], bytes]

ERROR_TITLES_DE = {
    "Request cancelled due to output filters": "Von Midjourney gefiltert",
    "Invalid parameter": "Ungültiger Parameter",
    "Stopped": "Von Midjourney abgebrochen",
    "Banned prompt detected": "Verbotener Begriff im Prompt",
    "Action needed to continue": "Aktion in Discord nötig",
    "Pending mod message": "Moderationshinweis von Midjourney",
}


@dataclass(frozen=True)
class SubmitModal:
    job_id: int
    nonce: str
    modal_id: str
    custom_id: str
    values: dict


FollowUp = SubmitModal


def handle(event: ev.Event, fetch: Fetch) -> list[FollowUp]:
    handler = _HANDLERS.get(type(event))
    return handler(event, fetch) or [] if handler else []


# --- lookup --------------------------------------------------------------------


def _job_for(interaction_id: str | None, mj_job_id: str | None) -> Job | None:
    query = Q()
    if interaction_id:
        query |= Q(interaction_id=interaction_id)
    if mj_job_id:
        query |= Q(mj_job_id=mj_job_id)
    if not query:
        return None
    return Job.objects.filter(query).order_by("-created_at").first()


def _strip_urls(text: str) -> str:
    return " ".join(re.sub(r"https?://\S+", "", text).split())


def _fallback_job_for_result(result: ev.JobResult) -> Job | None:
    """A result whose MJ job id we never saw: accept only an unambiguous prompt (+ parent) match."""
    candidates = Job.objects.filter(status__in=Job.ACTIVE, mj_job_id="").order_by("submitted_at")
    if result.reference_message_id:
        candidates = candidates.filter(parent__discord_message_id=result.reference_message_id)
    wanted = _strip_urls(result.prompt)
    matches = [j for j in candidates if wanted and _strip_urls(j.prompt_final) == wanted]
    return matches[0] if len(matches) == 1 else None


# --- handlers ------------------------------------------------------------------


def _accepted(event: ev.InteractionAccepted, fetch):
    job = Job.objects.filter(nonce=event.nonce).first()
    if not job:
        return
    job.interaction_id = event.interaction_id
    if job.status == Job.Status.SUBMITTING:
        job.status = Job.Status.SUBMITTED
    job.save(update_fields=["interaction_id", "status"])


def _failed_interaction(event: ev.InteractionFailed, fetch):
    job = Job.objects.filter(nonce=event.nonce).first()
    if job and job.status in Job.OPEN:
        job.fail("Discord hat die Aktion abgelehnt", "Die Interaktion wurde von Discord nicht angenommen.")
        job.save()


def _modal(event: ev.ModalOpened, fetch):
    job = Job.objects.filter(nonce=event.nonce).first()
    if not job or not event.inputs:
        return
    first = event.inputs[0]
    value = (job.remix_prompt or "").strip() or first.value
    values = {first.custom_id: value, **{i.custom_id: i.value for i in event.inputs[1:]}}
    return [SubmitModal(job.pk, "", event.modal_id, event.custom_id, values)]


def _progress(event: ev.JobProgress, fetch):
    job = _job_for(event.interaction_id, event.mj_job_id)
    if not job or job.status not in Job.OPEN:
        return
    fields = ["status", "progress", "progress_message_id"]
    job.status = Job.Status.RUNNING
    job.progress_message_id = event.message_id
    if event.mj_job_id and not job.mj_job_id:
        job.mj_job_id = event.mj_job_id
        fields.append("mj_job_id")
    if event.percent > 0:
        job.mj_queued = False
        fields.append("mj_queued")
    if event.preview_url and (event.percent > job.progress or not job.preview):
        try:
            job.preview.save(f"{job.pk}.webp", ContentFile(media.to_preview(fetch(event.preview_url))), save=False)
            fields.append("preview")
        except Exception:
            log.warning("could not fetch preview for job %s", job.pk, exc_info=True)
    job.progress = max(job.progress, event.percent)
    job.save(update_fields=fields)


def _queued(event: ev.JobQueued, fetch):
    job = _job_for(event.interaction_id, event.mj_job_id)
    if job and job.status in Job.OPEN:
        job.mj_queued = True
        job.status = Job.Status.SUBMITTED
        job.save(update_fields=["mj_queued", "status"])


def _failed(event: ev.JobFailed, fetch):
    job = _job_for(event.interaction_id, event.mj_job_id)
    if not job or job.status not in Job.OPEN:
        return
    title = ERROR_TITLES_DE.get(event.title, f"Midjourney: {event.title}")
    job.fail(title, event.description)
    job.save()


def _result(event: ev.JobResult, fetch):
    known = Image.objects.filter(discord_message_id=event.message_id)
    if known.exists():
        if event.is_update:  # MJ restyles pressed buttons
            known.update(components=event.components)
        return
    job = Job.objects.filter(mj_job_id=event.mj_job_id).first() or _fallback_job_for_result(event)
    if not job or job.status in (Job.Status.CANCELLED,):
        return  # not ours (SINner, manual use) or cancelled

    grid = actions.is_grid(event.components)
    processed = media.process_result(fetch(event.image_url), is_grid=grid)
    image = Image(
        user_id=job.user_id,
        job=job,
        kind=Image.Kind.GRID if grid else Image.Kind.SINGLE,
        width=processed.width,
        height=processed.height,
        mj_job_id=event.mj_job_id,
        discord_message_id=event.message_id,
        components=event.components,
        prompt_final=event.prompt or job.prompt_final,
    )
    image.file.save("original.webp", ContentFile(processed.original), save=False)
    image.thumbnail.save("thumb.webp", ContentFile(processed.thumbnail), save=False)
    storage = image.file.storage
    base = image.file.name.rsplit("/", 1)[0]
    image.quadrants = [
        storage.save(f"{base}/q{i}.webp", ContentFile(data)) for i, data in enumerate(processed.quadrants, 1)
    ]
    image.save()

    job.mj_job_id = event.mj_job_id
    job.status = Job.Status.COMPLETED
    job.progress = 100
    job.finished_at = timezone.now()
    if job.preview:
        job.preview.delete(save=False)
    job.save()


def _text(event: ev.TextResult, fetch):
    job = Job.objects.filter(interaction_id=event.interaction_id).first() if event.interaction_id else None
    if event.kind == "info":
        info = MjInfo.objects.first() or MjInfo()
        info.text = event.description
        info.save()
    if not job:
        return
    job.text_result = {
        "kind": event.kind,
        "title": event.title,
        "description": event.description,
        "message_id": event.message_id,
        "components": event.components,
    }
    job.status = Job.Status.COMPLETED
    job.progress = 100
    job.finished_at = timezone.now()
    job.save()


_HANDLERS = {
    ev.InteractionAccepted: _accepted,
    ev.InteractionFailed: _failed_interaction,
    ev.ModalOpened: _modal,
    ev.JobProgress: _progress,
    ev.JobQueued: _queued,
    ev.JobFailed: _failed,
    ev.JobResult: _result,
    ev.TextResult: _text,
}
