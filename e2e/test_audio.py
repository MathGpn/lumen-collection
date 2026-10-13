import json

import pytest
from playwright.sync_api import expect

from e2e.test_journeys import open_capsule


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_sound_controls_and_real_capsule_playback(
    page, live_server, login_player, fixed_draw, width
):
    page.set_viewport_size({"width": width, "height": 850})
    page.locator(".audio-settings summary").click()
    toggle = page.get_by_role("button", name="Couper les effets sonores", exact=True)
    expect(toggle).to_be_visible()
    expect(toggle).to_have_attribute("aria-pressed", "true")
    assert page.evaluate("window.Howler._howls.filter(h => h._sprite.opening).length") == 0
    page.evaluate(
        """() => {
            window.playedSprites = [];
            const init = window.Howl.prototype.init;
            window.Howl.prototype.init = function (...args) {
                const result = init.apply(this, args);
                this.on('play', id => window.playedSprites.push(this._soundById(id)._sprite));
                return result;
            };
        }"""
    )
    open_capsule(page)
    page.wait_for_function("() => window.playedSprites.includes('reveal-common')")
    assert page.evaluate("window.playedSprites") == ["opening", "reveal-common"]
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    slider = page.get_by_role("slider", name="Volume", exact=True)
    slider.fill("25")
    assert page.evaluate("window.Howler._howls.find(h => h._sprite.opening).volume()") == 0.25
    page.reload()
    page.locator(".audio-settings summary").click()
    expect(page.get_by_role("button", name="Couper les effets sonores")).to_be_visible()
    expect(slider).to_have_value("25")
    assert page.evaluate("window.Howler._howls.filter(h => h._sprite.opening).length") == 0
    page.get_by_role("button", name="Couper les effets sonores").click()
    page.reload()
    page.locator(".audio-settings summary").click()
    expect(page.get_by_role("button", name="Activer les effets sonores")).to_be_visible()
    assert json.loads(page.evaluate("localStorage.getItem('lumen.audio.v1')")) == {
        "enabled": False,
        "volume": 0.25,
    }


def test_unavailable_audio_does_not_block_the_game(page, login_player, fixed_draw):
    page.locator(".audio-settings summary").click()
    page.route("**/static/game/audio/effects*.wav", lambda route: route.abort())
    page.evaluate("window.LumenAudio.play('opening')")
    expect(page.get_by_role("button", name="Effets sonores indisponibles")).to_be_disabled()
    open_capsule(page)
    expect(page.locator("#result-name")).to_have_text("Mousse")
