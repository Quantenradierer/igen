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


class FakeLlm(list):
    """Records the histories sent to llm.chat and returns ``answer`` (a proposal without "create" by default)."""

    def __init__(self):
        super().__init__()
        self.answer = {"reply": "Gern!", "create": False, "proposal": PROPOSAL, "ideas": ["Bei Nacht"]}

    def __call__(self, history):
        self.append(history)
        proposal = self.answer["proposal"]
        return {**self.answer, "proposal": dict(proposal) if proposal else None}


@pytest.fixture
def fake_llm(monkeypatch):
    fake = FakeLlm()
    monkeypatch.setattr(llm, "chat", fake)
    return fake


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


def test_image_wish_starts_job_right_away(client, fake_llm, anna):  # noqa: F811
    fake_llm.answer = {"reply": "Ich erstelle dir ein Café im Regen.", "create": True, "proposal": PROPOSAL, "ideas": []}
    chat = post(client, "/api/chats").json()
    messages = post(client, f"/api/chats/{chat['id']}/messages", {"text": "Zeig mir ein Café im Regen"}).json()
    reply = messages[1]
    assert reply["text"] == "Ich erstelle dir ein Café im Regen."
    job = Job.objects.get(pk=reply["job"]["id"])
    assert job.kind == Job.Kind.IMAGINE and job.user == anna and job.status == Job.Status.QUEUED
    assert job.prompt_text == "A cozy cafe in the rain" and job.params["ar"] == "16:9"

    # Reloading the chat shows the job on the message.
    detail = client.get(f"/api/chats/{chat['id']}").json()
    assert detail["messages"][1]["job"]["id"] == job.pk

    # The proposal was already used: the button endpoint refuses a second job.
    assert post(client, f"/api/chats/{chat['id']}/messages/{reply['id']}/create").status_code == 409

    # A follow-up ("mach es nachts") creates a new image from the revised proposal; the LLM sees the old one.
    fake_llm.answer = {**fake_llm.answer, "proposal": {**PROPOSAL, "prompt": "A cozy cafe in the rain at night"}}
    follow = post(client, f"/api/chats/{chat['id']}/messages", {"text": "nochmal, aber nachts"}).json()[1]
    assert Job.objects.get(pk=follow["job"]["id"]).prompt_text == "A cozy cafe in the rain at night"
    assert Job.objects.count() == 2
    assert "A cozy cafe in the rain" in fake_llm[-1][1]["content"] and "image was created" in fake_llm[-1][1]["content"]


def test_question_starts_no_job(client, fake_llm):
    fake_llm.answer = {"reply": "16:9 ist ein Querformat.", "create": False, "proposal": None, "ideas": []}
    chat = post(client, "/api/chats").json()
    reply = post(client, f"/api/chats/{chat['id']}/messages", {"text": "Was heißt 16:9?"}).json()[1]
    assert reply["job"] is None and reply["proposal"] is None
    assert Job.objects.count() == 0


def test_create_respects_permissions(client, fake_llm, anna):  # noqa: F811
    """Auto-create goes through the normal checks: no turbo without permission, message kept with a retry option."""
    from accounts.models import UserSettings

    settings = UserSettings.for_user(anna)
    settings.defaults = {"mode": "turbo"}
    settings.save()
    fake_llm.answer = {"reply": "Ich erstelle dir ein Café.", "create": True, "proposal": PROPOSAL, "ideas": []}
    chat = post(client, "/api/chats").json()
    res = post(client, f"/api/chats/{chat['id']}/messages", {"text": "Mach mir ein Café"})
    assert res.status_code == 200
    reply = res.json()[1]
    assert reply["job"] is None and reply["proposal"]
    assert "Turbo ist für dich nicht freigeschaltet" in reply["text"]
    assert Job.objects.count() == 0
    assert ChatMessage.objects.count() == 2


def test_llm_chat_parses_create(monkeypatch):
    answer = {"reply": " Ich erstelle es. ", "create": True, "proposal": PROPOSAL, "ideas": [" a ", ""]}
    monkeypatch.setattr(llm, "_create", lambda messages, **extra: json.dumps(answer))
    result = llm.chat([{"role": "user", "content": "zeig mir ein Café"}])
    assert result["create"] is True and result["reply"] == "Ich erstelle es." and result["ideas"] == ["a"]
    assert result["proposal"]["prompt"] == "A cozy cafe in the rain"

    # "create" without a usable proposal is ignored.
    answer.update(proposal={**PROPOSAL, "prompt": " "})
    assert llm.chat([])["create"] is False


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
