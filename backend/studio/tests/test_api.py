import io
import json

import pytest
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.test import Client
from PIL import Image as PILImage

from accounts.models import Preset, UserSettings
from studio.models import Image, Job

GRID_COMPONENTS = [{"type": 1, "components": [
    {"type": 2, "style": 2, "label": "U1", "custom_id": "MJ::JOB::upsample::1::abc"},
    {"type": 2, "style": 2, "label": "V1", "custom_id": "MJ::JOB::variation::1::abc"},
    {"type": 2, "style": 2, "custom_id": "MJ::Inpaint::1::abc::SOLO"},
    {"type": 2, "style": 2, "custom_id": "MJ::CustomZoom::abc"},
]}]


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def png() -> bytes:
    buf = io.BytesIO()
    PILImage.new("RGB", (32, 32), "blue").save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def anna(db):
    return User.objects.create_user("anna", password="pw-anna")


@pytest.fixture
def ben(db):
    return User.objects.create_user("ben", password="pw-ben")


def logged_in(user, csrf=False) -> Client:
    client = Client(enforce_csrf_checks=csrf)
    client.force_login(user)
    return client


def post(client, url, data):
    return client.post(url, json.dumps(data), content_type="application/json")


def make_image(user, components=GRID_COMPONENTS) -> Image:
    job = Job.objects.create(user=user, kind=Job.Kind.IMAGINE, status=Job.Status.COMPLETED, prompt_final="cat --v 7")
    image = Image(user=user, job=job, kind="grid", width=32, height=32, mj_job_id="abc",
                  discord_message_id="m1", components=components, prompt_final="cat --v 7")
    image.file.save("original.webp", ContentFile(png()), save=False)
    image.thumbnail.save("thumb.webp", ContentFile(png()), save=False)
    image.save()
    return image


def test_login_logout_flow(anna):
    client = Client()
    assert client.get("/api/auth/me").status_code == 401
    assert post(client, "/api/auth/login", {"username": "anna", "password": "wrong"}).status_code == 401
    res = post(client, "/api/auth/login", {"username": "anna", "password": "pw-anna"})
    assert res.status_code == 200 and res.json()["username"] == "anna"
    assert client.get("/api/auth/me").status_code == 200


def test_csrf_enforced_for_session_auth(anna):
    client = logged_in(anna, csrf=True)
    assert post(client, "/api/jobs/shorten", {"text": "x"}).status_code == 403
    token = client.get("/api/auth/csrf").json()["csrftoken"]
    res = client.post("/api/jobs/shorten", json.dumps({"text": "x"}), content_type="application/json",
                      HTTP_X_CSRFTOKEN=token)
    assert res.status_code == 200


def test_imagine_applies_defaults_presets_and_suffix(anna):
    s = UserSettings.for_user(anna)
    s.defaults, s.suffix = {"version": "7", "ar": "3:2", "stylize": 0}, "--cyber"
    s.save()
    Preset.objects.create(user=anna, name="cyber", params="--chaos 20")
    client = logged_in(anna)

    preview = post(client, "/api/prompt/preview", {"text": "a petite cat", "params": {"ar": "16:9"}}).json()
    assert preview["prompt"] == "a petite cat --v 7 --ar 16:9 --stylize 0 --chaos 20"
    assert preview["warnings"]

    res = post(client, "/api/jobs/imagine", {"text": "a cat", "params": {"mode": "fast"}})
    assert res.status_code == 200, res.content
    job = Job.objects.get(pk=res.json()["id"])
    assert job.status == Job.Status.QUEUED
    assert job.params == {"version": "7", "ar": "3:2", "stylize": 0, "mode": "fast"}


def test_imagine_rejects_invalid_and_turbo(anna):
    client = logged_in(anna)
    assert post(client, "/api/jobs/imagine", {"text": "x", "params": {"stylize": 5000}}).status_code == 422
    assert post(client, "/api/jobs/imagine", {"text": "x", "params": {"mode": "turbo"}}).status_code == 403


def test_assets_and_image_prompts_are_user_scoped(anna, ben):
    a, b = logged_in(anna), logged_in(ben)
    asset = a.post("/api/assets", {"file": ContentFile(png(), name="x.png")}).json()
    assert asset["url"].startswith(f"/media/u{anna.pk}/assets/")
    assert post(b, "/api/jobs/imagine", {"text": "x", "image_asset_ids": [asset["id"]]}).status_code == 404
    res = post(a, "/api/jobs/imagine", {"text": "x", "image_asset_ids": [asset["id"]], "sref_asset_ids": [asset["id"]]})
    assert "<image1> x" in res.json()["prompt_final"] and "--sref <sref1>" in res.json()["prompt_final"]
    assert a.get(asset["url"]).status_code == 200
    assert b.get(asset["url"]).status_code == 404


def test_images_only_visible_to_owner(anna, ben):
    image = make_image(anna)
    assert logged_in(ben).get(f"/api/images/{image.pk}").status_code == 404
    assert logged_in(ben).get("/api/images").json()["count"] == 0
    detail = logged_in(anna).get(f"/api/images/{image.pk}").json()
    assert [a["label"] for a in detail["actions"]] == ["U1", "V1", "Bereich neu malen", "Umgebung frei wählen"]


def test_actions(anna):
    image = make_image(anna)
    client = logged_in(anna)
    url = f"/api/images/{image.pk}/actions"
    assert post(client, url, {"custom_id": "MJ::JOB::upsample::2::abc"}).status_code == 422  # not on message
    assert post(client, url, {"custom_id": "MJ::Inpaint::1::abc::SOLO"}).status_code == 422  # mask missing
    assert post(client, url, {"custom_id": "MJ::CustomZoom::abc"}).status_code == 422  # needs prompt
    assert post(client, url, {"custom_id": "MJ::CustomZoom::abc", "remix_prompt": "cat --zoom 3"}).status_code == 422
    res = post(client, url, {"custom_id": "MJ::JOB::variation::1::abc", "remix_prompt": "  "})
    job = Job.objects.get(pk=res.json()["id"])
    assert job.parent == image and job.remix_prompt is None and job.action_label == "V1"
    assert job.prompt_final == "cat --v 7"


def test_trash_and_restore(anna):
    image = make_image(anna)
    client = logged_in(anna)
    client.delete(f"/api/images/{image.pk}")
    assert client.get("/api/images").json()["count"] == 0
    assert client.get("/api/images?trash=true").json()["count"] == 1
    post(client, f"/api/images/{image.pk}/restore", {})
    assert client.get("/api/images?search=cat").json()["count"] == 1


def test_cancel_only_queued(anna):
    client = logged_in(anna)
    job = post(client, "/api/jobs/shorten", {"text": "x"}).json()
    assert post(client, f"/api/jobs/{job['id']}/cancel", {}).json()["status"] == "cancelled"
    assert post(client, f"/api/jobs/{job['id']}/cancel", {}).status_code == 409
    assert post(client, f"/api/jobs/{job['id']}/retry", {}).json()["status"] == "queued"


def test_failed_jobs_stay_in_tray_until_dismissed_or_retried(anna, ben):
    from datetime import timedelta
    from django.utils import timezone

    client = logged_in(anna)
    active = lambda: [j["id"] for j in client.get("/api/jobs?active=true").json()]  # noqa: E731
    first, second, done = (Job.objects.get(pk=post(client, "/api/jobs/shorten", {"text": t}).json()["id"]) for t in "abc")
    an_hour_ago = timezone.now() - timedelta(hours=1)
    for job in (first, second):
        job.fail("Kaputt")
        job.finished_at = an_hour_ago
        job.save()
    Job.objects.filter(pk=done.pk).update(status=Job.Status.COMPLETED, finished_at=an_hour_ago)

    assert set(active()) == {first.id, second.id}  # old successes drop out, failures stay

    assert post(logged_in(ben), f"/api/jobs/{first.id}/dismiss", {}).status_code == 404
    assert post(client, f"/api/jobs/{first.id}/dismiss", {}).status_code == 200
    retried = post(client, f"/api/jobs/{second.id}/retry", {}).json()
    assert set(active()) == {retried["id"]}  # dismissed failure gone, retried one replaced by its new job

    assert post(client, f"/api/jobs/{retried['id']}/dismiss", {}).status_code == 409  # still open

    Job.objects.filter(pk=first.pk).update(dismissed_at=None, finished_at=timezone.now() - timedelta(days=8))
    assert first.id not in active()  # very old failures expire on their own


def test_info_refresh_creates_single_job(anna):
    client = logged_in(anna)
    post(client, "/api/info/refresh", {})
    post(client, "/api/info/refresh", {})
    assert Job.objects.filter(kind="info").count() == 1


def test_show_job_validation_and_ownership(anna, ben):
    image = make_image(anna)
    client = logged_in(anna)
    assert post(client, "/api/jobs/show", {"mj_job_id": "kein job"}).status_code == 422
    uuid = "e3d769a6-4e39-49c8-a388-45967928885b"
    res = post(client, "/api/jobs/show", {"mj_job_id": f"https://www.midjourney.com/jobs/{uuid}?index=0"})
    assert res.json()["kind"] == "show" and Job.objects.get(pk=res.json()["id"]).mj_job_id == uuid
    assert post(client, "/api/jobs/show", {"mj_job_id": uuid}).status_code == 409  # already loading
    assert post(client, "/api/jobs/show", {"image_id": image.pk}).status_code == 200
    Image.objects.filter(pk=image.pk).update(mj_job_id="0d0f8a8c-0000-4000-8000-000000000000")
    assert post(logged_in(ben), "/api/jobs/show", {"mj_job_id": "0d0f8a8c-0000-4000-8000-000000000000"}).status_code == 403
    assert post(logged_in(ben), "/api/jobs/show", {"image_id": image.pk}).status_code == 404


def test_blend_only_allows_mj_dimensions(anna):
    client = logged_in(anna)
    ids = [client.post("/api/assets", {"file": ContentFile(png(), name=f"{i}.png")}).json()["id"] for i in range(2)]
    assert post(client, "/api/jobs/blend", {"asset_ids": ids, "ar": "16:9"}).status_code == 422
    assert post(client, "/api/jobs/blend", {"asset_ids": ids[:1]}).status_code == 422
    assert post(client, "/api/jobs/blend", {"asset_ids": ids, "ar": "3:2"}).json()["kind"] == "blend"


def test_permanent_delete_and_purge(anna, ben, tmp_path):
    from datetime import timedelta

    from django.utils import timezone

    from studio.cleanup import purge_trash
    keep, old, fresh = make_image(anna), make_image(anna), make_image(anna)
    client = logged_in(anna)
    assert client.delete(f"/api/images/{keep.pk}/permanent").status_code == 404  # only from the trash
    Image.objects.filter(pk=old.pk).update(deleted_at=timezone.now() - timedelta(days=31))
    Image.objects.filter(pk=fresh.pk).update(deleted_at=timezone.now())
    old_file = tmp_path / old.file.name
    assert old_file.exists()
    assert purge_trash() == 1
    assert not old_file.exists() and not Image.objects.filter(pk=old.pk).exists()
    assert logged_in(ben).post("/api/trash/empty").json() == {"deleted": 0}
    assert client.post("/api/trash/empty").json() == {"deleted": 1}
    assert list(Image.objects.values_list("pk", flat=True)) == [keep.pk]


def test_personalize_refresh(anna):
    client = logged_in(anna)
    data = post(client, "/api/info/personalize", {}).json()
    assert data["personalize_refreshing"] is True and data["personalize_text"] is None
    post(client, "/api/info/personalize", {})
    assert Job.objects.filter(kind="personalize").count() == 1


def _mask_data_url(box=None, size=(32, 32)) -> str:
    import base64
    img = PILImage.new("L", size, 0)
    if box:
        img.paste(255, box)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def test_vary_region_needs_a_sensible_mask(anna):
    image = make_image(anna)
    client = logged_in(anna)
    url = f"/api/images/{image.pk}/actions"
    cid = "MJ::Inpaint::1::abc::SOLO"
    assert post(client, url, {"custom_id": cid, "mask": "data:image/png;base64,nonsense"}).status_code == 422
    assert post(client, url, {"custom_id": cid, "mask": _mask_data_url()}).status_code == 422  # nothing marked
    assert post(client, url, {"custom_id": cid, "mask": _mask_data_url((0, 0, 32, 32))}).status_code == 422  # all
    res = post(client, url, {"custom_id": cid, "mask": _mask_data_url((4, 4, 16, 16)), "remix_prompt": "cat with a hat"})
    job = Job.objects.get(pk=res.json()["id"])
    assert job.mask.name.startswith(f"u{anna.pk}/masks/") and job.remix_prompt == "cat with a hat"
    retried = post(client, f"/api/jobs/{job.pk}/cancel", {}) and post(client, f"/api/jobs/{job.pk}/retry", {}).json()
    assert Job.objects.get(pk=retried["id"]).mask.name == job.mask.name


def test_uploaded_asset_reports_dimensions(anna):
    client = logged_in(anna)
    asset = client.post("/api/assets", {"file": ContentFile(png(), name="a.png")}).json()
    assert (asset["width"], asset["height"]) == (32, 32)
