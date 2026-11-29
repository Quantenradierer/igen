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
                nonce = (next_nonce_for_modal or {}).get(follow_up.modal_id)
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
