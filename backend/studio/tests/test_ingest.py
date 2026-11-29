"""Replay the recorded Discord sessions through ingest and check job/image state."""

import io

import pytest
from django.contrib.auth.models import User
from PIL import Image as PILImage

from midjourney import events as ev
from midjourney.tests.conftest import CHANNEL, load_session
from studio import ingest
from studio.models import Image, Job


def _png(size=(64, 64)) -> bytes:
    buf = io.BytesIO()
    PILImage.new("RGB", size, (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


def fake_fetch(url: str) -> bytes:
    return _png()


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def user(db):
    return User.objects.create_user("anna", password="x")


def replay(session, next_nonce_for_modal: dict[str, str] | None = None):
    """Feed every dispatch through ingest; emulate the worker's modal submit by swapping nonces."""
    submitted = []
    for dispatch in session:
        for event in ev.parse(dispatch, CHANNEL):
            for follow_up in ingest.handle(event, fake_fetch):
                submitted.append(follow_up)
                nonce = (next_nonce_for_modal or {}).get(getattr(follow_up, "modal_id", None))
                if nonce:
                    Job.objects.filter(pk=follow_up.job_id).update(nonce=nonce)
    return submitted


def test_imagine_with_remix_and_custom_zoom(user):
    imagine = Job.objects.create(user=user, kind=Job.Kind.IMAGINE, status=Job.Status.SUBMITTING,
                                 nonce="1576642540025677312", prompt_text="a street samurai in neon rain")
    old_single = Image.objects.create(user=user, job=imagine, kind=Image.Kind.SINGLE, width=1, height=1,
                                      mj_job_id="ce0ae77e-08e0-418f-9849-e4373eb365ba",
                                      discord_message_id="1576639746116026570")
    zoom = Job.objects.create(user=user, kind=Job.Kind.ACTION, status=Job.Status.SUBMITTING, parent=old_single,
                              nonce="1576642721513212157", action_custom_id="MJ::CustomZoom::ce0ae77e-08e0-418f-9849-e4373eb365ba",
                              remix_prompt="test --v 6.1 --ar 16:9 --zoom 1.3")

    # The V1 job is created when the user presses V1 on the imagine grid; its nonce is the recorded one.
    def make_v1():
        grid = Image.objects.get(mj_job_id="bc197c7c-3854-4be6-941a-cf1981f29b13")
        return Job.objects.create(user=user, kind=Job.Kind.ACTION, status=Job.Status.SUBMITTING, parent=grid,
                                  nonce="1576642672825729177",
                                  action_custom_id="MJ::JOB::variation::1::bc197c7c-3854-4be6-941a-cf1981f29b13",
                                  remix_prompt="")

    session = load_session("session2")
    split = next(i for i, d in enumerate(session) if d["t"] == "INTERACTION_CREATE" and d["d"]["nonce"] == "1576642672825729177")
    replay(session[:split])
    imagine.refresh_from_db()
    assert imagine.status == Job.Status.COMPLETED
    assert imagine.mj_job_id == "bc197c7c-3854-4be6-941a-cf1981f29b13"
    grid = imagine.images.get(kind=Image.Kind.GRID)
    assert len(grid.quadrants) == 4
    assert grid.file.name.endswith("original.webp")

    v1 = make_v1()
    modals = replay(session[split:], {"1576642673777836042": "1576642720171032640", "1576642722931151029": "1576642769521216784"})
    remix_cmd, zoom_cmd = modals
    assert remix_cmd.job_id == v1.pk and "street samurai" in remix_cmd.values["MJ::RemixModal::new_prompt"]
    assert zoom_cmd.values == {"MJ::OutpaintCustomZoomModal::prompt": "test --v 6.1 --ar 16:9 --zoom 1.3"}

    v1.refresh_from_db()
    zoom.refresh_from_db()
    assert v1.status == Job.Status.COMPLETED and v1.mj_job_id == "e6663ac7-6317-4cd8-a06a-8b70605fe37c"
    assert zoom.status == Job.Status.COMPLETED and zoom.images.get().kind == Image.Kind.GRID
    assert v1.images.get().job.parent == grid

    describe, shorten, info = (Job.objects.filter(kind=k).first() for k in ("describe", "shorten", "info"))
    assert describe is shorten is info is None  # not created in this test → ignored, no crash


def test_output_filter_marks_job_failed(user):
    parent = Image.objects.create(user=user, job=Job.objects.create(user=user, kind=Job.Kind.IMAGINE), kind="single",
                                  width=1, height=1, mj_job_id="ce0ae77e-08e0-418f-9849-e4373eb365ba",
                                  discord_message_id="1576639746116026570")
    zoom = Job.objects.create(user=user, kind=Job.Kind.ACTION, status=Job.Status.SUBMITTING, parent=parent,
                              nonce="1576640055445815296", action_custom_id="MJ::Outpaint::50::1::ce0ae77e-08e0-418f-9849-e4373eb365ba::SOLO")
    replay(load_session("session1"))
    zoom.refresh_from_db()
    assert zoom.status == Job.Status.FAILED
    assert zoom.error_title == "Von Midjourney gefiltert"
    assert "No Fast hours" in zoom.error_message


def test_text_results(user):
    jobs = {
        kind: Job.objects.create(user=user, kind=kind, status=Job.Status.SUBMITTING, nonce=nonce)
        for kind, nonce in (("describe", "1576642208587580573"), ("shorten", "1576642245874942575"), ("info", "1576642399642324955"))
    }
    replay(load_session("session2"))
    for kind, job in jobs.items():
        job.refresh_from_db()
        assert job.status == Job.Status.COMPLETED, kind
        assert job.text_result["kind"] == kind
    from studio.models import MjInfo
    assert "Fast Time Remaining" in MjInfo.objects.get().text


def test_foreign_results_are_ignored(user):
    replay(load_session("session1"))
    assert Image.objects.count() == 0


def test_show_refreshes_existing_image_and_imports_unknown(user):
    """session3: imagine → U1 → V1 (remix) → /list_personalize_codes → /show of the U1 job."""
    session = load_session("session3")
    imagine = Job.objects.create(user=user, kind=Job.Kind.IMAGINE, status=Job.Status.SUBMITTING,
                                 nonce="1576652449731578721", prompt_final="a red fox sitting in fresh snow, golden hour, film photo --ar 3:2")
    show_at = next(i for i, d in enumerate(session) if d["t"] == "INTERACTION_CREATE" and d["d"].get("nonce") == "1576653666176206112")
    replay(session[:show_at])
    assert imagine.images.count() == 1  # U1/V1 results are not ours here (no jobs for them)

    upscale = Image.objects.create(user=user, job=imagine, kind=Image.Kind.SINGLE, width=1, height=1,
                                   mj_job_id="e3d769a6-4e39-49c8-a388-45967928885b", discord_message_id="old",
                                   deleted_at="2026-01-01T00:00Z")
    show = Job.objects.create(user=user, kind=Job.Kind.SHOW, status=Job.Status.SUBMITTING,
                              nonce="1576653666176206112", mj_job_id=upscale.mj_job_id)
    replay(session[show_at:])
    show.refresh_from_db(); upscale.refresh_from_db()
    assert show.status == Job.Status.COMPLETED and show.text_result == {"kind": "show", "image_id": upscale.pk}
    assert upscale.discord_message_id != "old" and upscale.deleted_at is None
    assert any(b["custom_id"].startswith("MJ::Outpaint::100::") for r in upscale.components for b in r["components"])

    # Same /show for a job igen never stored: imported as a new image of the show job.
    upscale.delete()
    show.status, show.text_result = Job.Status.SUBMITTING, None
    show.save()
    replay(session[show_at:])
    show.refresh_from_db()
    assert show.images.get().kind == Image.Kind.SINGLE
    assert show.text_result["image_id"] == show.images.get().pk


def test_personalize_reply_is_cached(user):
    from studio.models import MjInfo
    session = load_session("session3")
    job = Job.objects.create(user=user, kind=Job.Kind.PERSONALIZE, status=Job.Status.SUBMITTING, nonce="1576652903257474566")
    replay(session)
    job.refresh_from_db()
    assert job.status == Job.Status.COMPLETED and job.text_result["description"] == "No codes found."
    assert MjInfo.objects.get().personalize_text == "No codes found."


def test_late_result_after_timeout_is_still_stored(user):
    from studio.queue import ERR_TIMEOUT
    session = load_session("session3")
    job = Job.objects.create(user=user, kind=Job.Kind.IMAGINE, status=Job.Status.SUBMITTING, nonce="1576652449731578721",
                             prompt_final="a red fox sitting in fresh snow, golden hour, film photo --ar 3:2")
    first_progress = next(i for i, d in enumerate(session) if d["t"] == "MESSAGE_UPDATE")
    replay(session[:first_progress + 1])
    job.refresh_from_db()
    job.fail(ERR_TIMEOUT)
    job.save()
    replay(session[first_progress + 1:])
    job.refresh_from_db()
    assert job.status == Job.Status.COMPLETED and job.error_title == "" and job.images.count() == 1


def test_vary_region_flow(user):
    """session4: Vary Region pressed → iframe opened → (mask submitted) → progress → grid result."""
    from django.core.files.base import ContentFile
    session = load_session("session4")
    parent = Image.objects.create(user=user, job=Job.objects.create(user=user, kind=Job.Kind.IMAGINE),
                                  kind=Image.Kind.SINGLE, width=1, height=1,
                                  mj_job_id="e3d769a6-4e39-49c8-a388-45967928885b", discord_message_id="1576653682630590740")
    job = Job.objects.create(user=user, kind=Job.Kind.ACTION, status=Job.Status.SUBMITTING, parent=parent,
                             nonce="1576655086799555097", action_custom_id="MJ::Inpaint::1::e3d769a6-4e39-49c8-a388-45967928885b::SOLO",
                             mask=ContentFile(_png(), name="m.png"))
    (follow_up,) = replay(session[:3])
    assert follow_up == ingest.SubmitInpaint(job.pk, "TESTCODE_redacted")

    # the live run's second press is the one that was submitted; continue with its nonce
    Job.objects.filter(pk=job.pk).update(nonce="1576655810325385060")
    replay(session[3:])
    job.refresh_from_db()
    assert job.status == Job.Status.COMPLETED and job.mj_job_id == "3d8c67dd-8320-45f1-8a02-de16accae9cd"
    assert job.images.get().kind == Image.Kind.GRID


def test_iframe_without_mask_fails_the_job(user):
    session = load_session("session4")
    job = Job.objects.create(user=user, kind=Job.Kind.ACTION, status=Job.Status.SUBMITTING, nonce="1576655086799555097")
    assert replay(session[:3]) == []
    job.refresh_from_db()
    assert job.status == Job.Status.FAILED
