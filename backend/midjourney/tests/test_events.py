"""Parse real gateway captures (docs/protocol/discord-mj.md) into domain events."""

from midjourney import events as ev
from midjourney.tests.conftest import CHANNEL, load_session


def parse_all(dispatches):
    out = []
    for d in dispatches:
        out.extend(ev.parse(d, CHANNEL))
    return out


def by_type(events, cls):
    return [e for e in events if isinstance(e, cls)]


def test_interaction_success_maps_nonce_to_interaction(session2):
    accepted = by_type(parse_all(session2), ev.InteractionAccepted)
    assert ev.InteractionAccepted("1576642540025677312", "1576642540889841716") in accepted


def test_imagine_flow_progress_then_result(session2):
    events = parse_all(session2)
    interaction_id = "1576642540889841716"  # /imagine with image prompt + sref
    progress = [e for e in by_type(events, ev.JobProgress) if e.interaction_id == interaction_id]
    assert progress, "waiting/progress messages carry interaction_metadata"
    assert progress[0].percent == 0
    assert "street samurai in neon rain" in progress[0].prompt

    result = next(e for e in by_type(events, ev.JobResult) if e.mj_job_id == "bc197c7c-3854-4be6-941a-cf1981f29b13")
    assert result.message_id == "1576642623026761811"
    assert not result.is_update
    assert result.image_url.startswith("https://cdn.discordapp.com/")
    assert result.prompt.startswith("https://s.mj.run/")


def test_action_progress_carries_mj_job_id(session1):
    events = parse_all(session1)
    zoom = [e for e in by_type(events, ev.JobProgress) if e.message_id == "1576640064388079778"]
    assert zoom and all(e.interaction_id == "1576640062039400508" for e in zoom)
    with_preview = [e for e in by_type(events, ev.JobProgress) if e.preview_url]
    assert with_preview and "grid_0" in with_preview[0].preview_url
    remix = [e for e in by_type(events, ev.JobProgress) if e.message_id == "1576640006129451098"]
    assert remix[0].mj_job_id == "e7c2addc-def6-424d-8eb3-67ce2eef9032"


def test_output_filter_stop_is_failure(session1):
    failed = by_type(parse_all(session1), ev.JobFailed)
    stopped = next(e for e in failed if e.message_id == "1576640064388079778")
    assert stopped.title == "Request cancelled due to output filters"
    assert stopped.interaction_id == "1576640062039400508"


def test_invalid_parameter_and_queue_embeds(session1):
    events = parse_all(session1)
    invalid = next(e for e in by_type(events, ev.JobFailed) if e.title == "Invalid parameter")
    assert "--zoom" in invalid.description
    assert invalid.interaction_id == "1576640115986665512"
    queued = by_type(events, ev.JobQueued)
    assert {q.interaction_id for q in queued} >= {"1576640062039400508"}


def test_button_style_updates_are_result_updates(session1):
    updates = [e for e in by_type(parse_all(session1), ev.JobResult) if e.is_update]
    assert any(e.message_id == "1576639746116026570" for e in updates)


def test_modal_opened(session2):
    modals = by_type(parse_all(session2), ev.ModalOpened)
    remix, zoom = modals
    assert remix.nonce == "1576642672825729177"
    assert remix.custom_id.startswith("MJ::RemixModal::")
    assert remix.inputs[0].custom_id == "MJ::RemixModal::new_prompt"
    assert "street samurai" in remix.inputs[0].value
    assert zoom.inputs[0].value.endswith("--zoom 2")


def test_text_results(session2):
    texts = by_type(parse_all(session2), ev.TextResult)
    kinds = {t.kind for t in texts}
    assert {"describe", "shorten", "info"} <= kinds
    info = next(t for t in texts if t.kind == "info")
    assert "Fast Time Remaining" in info.description


def test_deleted_progress_message(session1):
    deleted = by_type(parse_all(session1), ev.MessageDeleted)
    assert ev.MessageDeleted("1576640064388079778") not in deleted  # stopped jobs stay
    assert ev.MessageDeleted("1576639742525706461") in deleted


def test_other_channels_ignored(session1):
    other = [dict(d, d={**d["d"], "channel_id": "1"}) for d in session1 if d["t"].startswith("MESSAGE")]
    assert parse_all(other) == []


def test_job_id_from_preview_filename_for_slash_and_queued_jobs(session1, session2):
    events = parse_all(session1 + session2)
    imagine = [e for e in by_type(events, ev.JobProgress) if e.interaction_id == "1576642540889841716" and e.preview_url]
    assert imagine and imagine[0].mj_job_id == "bc197c7c-3854-4be6-941a-cf1981f29b13"
    queued_zoom = [e for e in by_type(events, ev.JobProgress) if e.message_id == "1576640064388079778" and e.preview_url]
    assert queued_zoom[0].mj_job_id == "ed98f74e-9cf4-44d3-b744-05cb99e91b60"


def _events(session, cls):
    return [e for d in session for e in ev.parse(d, CHANNEL) if isinstance(e, cls)]


def test_text_options_describe_and_shorten(session2):
    texts = {e.kind: e for e in _events(session2, ev.TextResult)}
    describe = ev.text_options("describe", texts["describe"].description)
    assert len(describe) == 4 and describe[0].startswith("a digital painting of a young woman")
    assert not any("️⃣" in option for option in describe)
    shorten = ev.text_options("shorten", texts["shorten"].description)
    assert shorten == [
        "lonely cyberpunk, samurai standing, neon rain, reflections, asphalt, mm film photography",
        "lonely cyberpunk, samurai standing, neon rain, reflections, mm film",
        "lonely cyberpunk, samurai standing, neon, reflections, mm",
        "lonely cyberpunk, samurai standing, neon",
        "lonely cyberpunk, samurai",
    ]
    assert ev.text_options("info", "1️⃣ x") == []


def test_personalize_codes_plain_text_reply():
    session = load_session("session3")
    (result,) = _events(session, ev.TextResult)  # the "thinking…" placeholder is skipped
    assert result.kind == "personalize" and result.description == "No codes found."
    assert result.interaction_id == "1576652904289406996"


def test_show_result_is_a_job_result_without_interaction():
    session = load_session("session3")
    results = [e for e in _events(session, ev.JobResult) if not e.is_update]
    show = results[-1]
    assert show.mj_job_id == "e3d769a6-4e39-49c8-a388-45967928885b" and show.interaction_id is None


def test_vary_region_iframe_opened():
    session = load_session("session4")
    (opened,) = _events(session, ev.IframeOpened)
    assert opened.nonce == "1576655086799555097" and opened.code == "TESTCODE_redacted"
    assert opened.path == "/.proxy/inpaint/index.html"
