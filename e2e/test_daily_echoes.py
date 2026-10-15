import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from playwright.sync_api import expect

from e2e.test_journeys import open_capsule
from game.models import Creature, CreditMovement, Wallet
from game.services import DAILY_CHALLENGES, perform_draw
from game.tests.helpers import make_user


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_daily_reward_challenge_and_immersive_opening(
    page, live_server, login_player, fixed_draw, width, monkeypatch
):
    monkeypatch.setattr("game.services.challenge_definition", lambda today: DAILY_CHALLENGES[0])
    player = login_player
    page.set_viewport_size({"width": width, "height": 850})
    page.get_by_role("button", name="Récupérer mes 5 éclats").click()
    expect(page.locator("[data-balance]").first).to_have_text("15")
    page.locator(".extra-rewards summary").click()
    page.get_by_role("button", name="Ouvrir une capsule").click()
    expect(page.locator("#draw-stage")).to_have_class("draw-stage drawing")
    expect(page.locator("#capsule-status")).to_have_text("Une lumière s'éveille…")
    page.screenshot(path=str(Path(".tools") / f"capsule-charging-{width}.png"))
    expect(page.locator("#draw-stage")).to_have_class("draw-stage drawing opening")
    expect(page.locator("#draw-result")).to_be_visible()
    expect(page.locator("#challenge-count")).to_have_text("1")
    expect(page.locator("#challenge-button")).to_be_disabled()
    for _ in range(2):
        open_capsule(page)
    expect(page.locator("#challenge-count")).to_have_text("3")
    expect(page.get_by_role("button", name="Réclamer mes 2 capsules")).to_be_enabled()
    page.get_by_role("button", name="Réclamer mes 2 capsules").click()
    expect(page.locator("[data-balance]").first).to_have_text("14")
    expect(page.get_by_role("button", name="Défi récompensé aujourd'hui")).to_be_disabled()
    assert Wallet.objects.get(user=player).balance == 14
    assert CreditMovement.objects.filter(wallet__user=player, kind="challenge").count() == 1
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path=str(Path(".tools") / f"capsule-revealed-{width}.png"), full_page=True)


def test_other_players_receive_echo_notification(page, live_server, login_player):
    # Avoid sharing SQLite’s test connection with the initial notification polls.
    page.wait_for_load_state("networkidle")
    discoverer = make_user("discoverer-browser@example.invalid")
    creature = Creature.objects.get(slug="eternite")
    with patch("game.services.choose_creature", return_value=creature):
        perform_draw(discoverer, uuid.uuid4())
    # Focus refresh uses the same endpoint as the 20-second polling loop.
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    banner = page.locator("#discovery-notification")
    expect(banner).to_be_visible()
    expect(banner).to_contain_text("Éternité · Super légendaire")
    expect(banner).not_to_contain_text(discoverer.email)
    page.get_by_role("button", name="Fermer la notification").click()
    expect(banner).to_be_hidden()
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(banner).to_be_hidden()
    nav = page.get_by_role("navigation", name="Navigation principale")
    nav.get_by_role("link", name="Les Échos", exact=True).click()
    expect(page.locator(".echo-card")).to_have_count(1)
    expect(page.locator(".echo-card")).to_contain_text("Éternité")
    page.screenshot(path=str(Path(".tools") / "echoes-desktop.png"), full_page=True)
    page.wait_for_load_state("networkidle")
    with patch("game.services.choose_creature", return_value=creature):
        perform_draw(discoverer, uuid.uuid4())
    page.reload()
    expect(page.locator(".echo-card")).to_have_count(1)
    page.get_by_role("link", name=f"{discoverer.display_name}", exact=True).click()
    expect(page.get_by_role("heading", name="Éternité", exact=True)).to_be_visible()


def test_reduced_motion_keeps_opening_short_and_still(page, login_player, fixed_draw):
    page.emulate_media(reduced_motion="reduce")
    open_capsule(page)
    assert (
        page.locator(".draw-result").evaluate("element => getComputedStyle(element).animationName")
        == "none"
    )
    expect(page.locator("#draw-error")).to_be_hidden()
