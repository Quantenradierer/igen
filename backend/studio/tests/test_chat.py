import json

import pytest
from django.contrib.auth.models import User
from django.test import Client

import llm
from studio.models import ChatMessage, Image, Job

from .test_api import GRID_COMPONENTS, anna, ben, media  # noqa: F401 (fixtures)

PROPOSAL = {
    "prompt": "A cozy cafe in the rain --ar 16:9", "summary": "Ein gemütliches Café im Regen",
    "ar": "16:9", "style_raw": True, "stylize": 5000, "chaos": None, "weird": None, "no": "text",
}


@pytest.fixture
def client(anna):  # noqa: F811
    c = Client()
    c.force_login(anna)
    return c


@pytest.fixture
def fake_llm(monkeypatch):
    calls = []

    def fake(history):
        calls.append(history)
        return {"reply": "Gern!", "proposal": dict(PROPOSAL), "ideas": ["Bei Nacht"]}

    monkeypatch.setattr(llm, "chat", fake)
    return calls


def post(c, url, data=None):
    return c.post(url, json.dumps(data or {}), content_type="application/json")


def test_proposal_params_are_clamped_and_mapped():
    assert llm.proposal_params(PROPOSAL) == {"ar": "16:9", "style_raw": True, "stylize": 1000, "no": "text"}
    assert llm.proposal_params({**PROPOSAL, "ar": "1:1", "style_raw": False, "stylize": None, "no": " "}) == {}


def test_strip_params():
    assert llm.strip_params("a cat --ar 16:9 --style raw, sunny --tile") == "a cat, sunny"


def test_chat_flow_send_and_create(client, fake_llm, anna):  # noqa: F811
    chat = post(client, "/api/chats").json()
    messages = post(client, f"/api/chats/{chat['id']}/messages", {"text": "Café im Regen"}).json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["proposal"]["summary"] == "Ein gemütliches Café im Regen"
    assert client.get("/api/chats").json()[0]["title"] == "Café im Regen"

    msg = post(client, f"/api/chats/{chat['id']}/messages/{messages[1]['id']}/create").json()
    job = Job.objects.get(pk=msg["job"]["id"])
    assert job.kind == Job.Kind.IMAGINE and job.user == anna
    assert job.prompt_text == "A cozy cafe in the rain"
    assert job.params["ar"] == "16:9" and job.params["stylize"] == 1000

    # A second tap must not start another paid job.
    again = post(client, f"/api/chats/{chat['id']}/messages/{messages[1]['id']}/create")
    assert again.status_code == 409
    assert Job.objects.count() == 1

    # A failed job produced nothing: the proposal may be tried again.
    job.status = Job.Status.FAILED
    job.save()
    retry = post(client, f"/api/chats/{chat['id']}/messages/{messages[1]['id']}/create")
    assert retry.status_code == 200 and retry.json()["job"]["id"] != job.pk
    assert Job.objects.count() == 2

    # The follow-up sends history including the earlier proposal (text only).
    post(client, f"/api/chats/{chat['id']}/messages", {"text": "heller"})
    history = fake_llm[-1]
    assert history[-1] == {"role": "user", "content": "heller"}
    assert "[proposal:" in history[1]["content"] and "image was created" in history[1]["content"]


def test_llm_failure_stores_nothing(client, monkeypatch):
    def boom(history):
        raise llm.LlmError("down")

    monkeypatch.setattr(llm, "chat", boom)
    chat = post(client, "/api/chats").json()
    res = post(client, f"/api/chats/{chat['id']}/messages", {"text": "Hallo"})
    assert res.status_code == 502
    assert ChatMessage.objects.count() == 0


def test_unexpected_llm_error_is_not_shown(client, monkeypatch):
    def boom(history):
        raise ValueError("internal detail")

    monkeypatch.setattr(llm, "chat", boom)
    chat = post(client, "/api/chats").json()
    res = post(client, f"/api/chats/{chat['id']}/messages", {"text": "Hallo"})
    assert res.status_code == 502
    assert "internal detail" not in res.json()["detail"]


def test_chats_are_private(client, fake_llm, ben):  # noqa: F811
    other = Client()
    other.force_login(ben)
    chat = post(other, "/api/chats").json()
    assert client.get(f"/api/chats/{chat['id']}").status_code == 404
    assert post(client, f"/api/chats/{chat['id']}/messages", {"text": "x"}).status_code == 404
    assert client.delete(f"/api/chats/{chat['id']}").status_code == 404


def test_chat_action_creates_result_message(client, anna):  # noqa: F811
    from django.core.files.base import ContentFile

    parent_job = Job.objects.create(user=anna, kind=Job.Kind.IMAGINE, status=Job.Status.COMPLETED)
    image = Image.objects.create(
        user=anna, job=parent_job, kind="grid", width=32, height=32, mj_job_id="abc",
        discord_message_id="1", components=GRID_COMPONENTS, prompt_final="cats",
        file=ContentFile(b"x", name="a.webp"), thumbnail=ContentFile(b"x", name="t.webp"),
    )
    chat = post(client, "/api/chats").json()
    msg = post(client, f"/api/chats/{chat['id']}/actions", {"image_id": image.pk, "custom_id": "MJ::JOB::upsample::1::abc"}).json()
    assert msg["role"] == "result" and msg["text"] == "U1"
    assert Job.objects.get(pk=msg["job"]["id"]).parent == image
