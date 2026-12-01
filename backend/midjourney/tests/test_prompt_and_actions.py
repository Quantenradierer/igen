import pytest

from midjourney import actions, prompt
from midjourney import events as ev
from midjourney.banned import find_banned
from midjourney.tests.conftest import CHANNEL


def test_build_full_prompt():
    data = prompt.PromptInput(
        text="  a  street samurai ",
        image_urls=["https://img/1"],
        sref_urls=["https://img/2"],
        oref_url="https://img/3",
        params={"version": "7", "ar": "16:9", "stylize": 250, "style_raw": True, "sw": 300, "ow": 100,
                "sref_codes": "123", "personalize": True, "no": "text", "mode": "turbo", "quality": 1},
        suffix="--cyber",
    )
    result = prompt.build(data, presets={"cyber": "--chaos 10"})
    assert result == (
        "https://img/1 a street samurai --v 7 --ar 16:9 --stylize 250 --q 1 --style raw --p --no text "
        "--sref https://img/2 123 --sw 300 --oref https://img/3 --ow 100 --chaos 10 --turbo"
    )


def test_niji_and_unknown_presets_untouched():
    out = prompt.build(prompt.PromptInput(text="cat --foo --ar 1:1", params={"version": "niji 6"}), {"x": "--q 2"})
    assert out == "cat --foo --ar 1:1 --niji 6"


@pytest.mark.parametrize(
    "params",
    [{"stylize": 2000}, {"chaos": -1}, {"ar": "wide"}, {"quality": 3}, {"mode": "slow"}, {"seed": "abc"}],
)
def test_invalid_params(params):
    with pytest.raises(prompt.PromptError):
        prompt.build(prompt.PromptInput(text="x", params=params))


def test_empty_prompt_rejected():
    with pytest.raises(prompt.PromptError):
        prompt.build(prompt.PromptInput(text="  "))


def test_zoom_validation():
    assert prompt.validate_zoom("x --zoom 2") == []
    assert prompt.validate_zoom("x --zoom 2.5")


def test_actions_from_real_components(session1):
    single = next(
        e for d in session1 for e in ev.parse(d, CHANNEL)
        if isinstance(e, ev.JobResult) and e.message_id == "1576639746116026570" and not e.is_update
    )
    acts = actions.actions_for(single.components)
    labels = [a.label for a in acts]
    assert labels == [
        "Größer (Details bleiben)", "Größer (mehr Details)", "Leicht abwandeln", "Stark abwandeln",
        "Bereich neu malen", "Mehr Umgebung (2×)", "Etwas mehr Umgebung (1,5×)", "Umgebung frei wählen", "⬅️", "➡️", "⬆️", "⬇️",
    ]
    assert not actions.is_grid(single.components)
    assert next(a for a in acts if a.label == "Umgebung frei wählen").needs_input
    region = next(a for a in acts if a.label == "Bereich neu malen")
    assert region.available and region.needs_mask and region.remix


def test_grid_actions(session2):
    grid = next(e for d in session2 for e in ev.parse(d, CHANNEL) if isinstance(e, ev.JobResult))
    acts = actions.actions_for(grid.components)
    assert [a.label for a in acts] == ["U1", "U2", "U3", "U4", "Vier neue Bilder", "V1", "V2", "V3", "V4"]
    assert actions.is_grid(grid.components)
    assert actions.pick_index(acts[5].custom_id) == 1


def test_banned_words():
    assert find_banned("a petite elf") == ["petite"]
    assert find_banned("competitive") == []


def test_build_mask_scales_and_binarises():
    import base64
    import io

    from PIL import Image

    from midjourney.inpaint import build_mask, mask_coverage

    src = Image.new("RGBA", (100, 50), (0, 0, 0, 0))
    src.paste((255, 255, 255, 255), (0, 0, 50, 50))  # left half painted
    buf = io.BytesIO()
    src.save(buf, "PNG")
    out = Image.open(io.BytesIO(base64.b64decode(build_mask(buf.getvalue(), (200, 100)))))
    assert out.format == "WEBP" and out.size == (200, 100)
    assert out.getpixel((10, 10))[:3] == (255, 255, 255) and out.getpixel((190, 90))[:3] == (0, 0, 0)
    assert abs(mask_coverage(buf.getvalue()) - 0.5) < 0.01
