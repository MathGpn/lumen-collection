from pathlib import Path

import pytest
from playwright.sync_api import expect
from test_market import switch_player

from game.models import CapsuleInventory, CapsulePurchase, DailyReward, Draw, Wallet


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_buy_and_open_rare_capsule(page, live_server, login_player, fixed_draw, width):
    Wallet.objects.filter(user=login_player).update(market_balance=40)
    page.set_viewport_size({"width": width, "height": 850})
    page.goto(f"{live_server.url}/marche/")
    expect(page.locator("#boutique .auction-card")).to_have_count(6)
    rare = page.locator("#capsules .capsule-card.rare")
    expect(rare).to_contain_text("20 crédits")
    rare.locator("summary").click()
    expect(rare).to_contain_text("29 %")
    rare.get_by_role("button", name="Acheter une capsule").click()
    assert CapsuleInventory.objects.get(user=login_player, capsule_type="rare").quantity == 1
    assert CapsulePurchase.objects.filter(user=login_player).count() == 1
    expect(page.locator("[data-market-balance]")).to_have_text("20")
    page.screenshot(path=str(Path(".tools") / f"capsule-market-{width}.png"), full_page=True)
    page.goto(f"{live_server.url}/jouer/")
    page.get_by_label("Ma capsule", exact=True).select_option("rare")
    expect(page.locator('[data-capsule-odds="rare"]')).to_be_visible()
    page.locator("#draw-button").click()
    expect(page.locator("#draw-result")).to_be_visible()
    expect(page.locator("#draw-button")).to_be_disabled()
    assert Draw.objects.get(user=login_player).capsule_type == "rare"
    assert Wallet.objects.get(user=login_player).balance == 10
    assert CapsuleInventory.objects.get(user=login_player, capsule_type="rare").quantity == 0
    page.get_by_label("Ma capsule", exact=True).select_option("classic")
    expect(page.locator("#draw-button")).to_be_enabled()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path=str(Path(".tools") / f"new-capsules-{width}.png"), full_page=True)


@pytest.mark.parametrize(
    "roll,kind,text",
    [(19, "credits", "Tu as gagné 10 crédits !"), (20, "credits", "Tu as gagné 10 crédits !")],
)
def test_daily_gift_reveals_once(page, live_server, player, monkeypatch, roll, kind, text):
    monkeypatch.setattr("game.services.secrets.randbelow", lambda upper: roll)
    page.emulate_media(reduced_motion="reduce")
    switch_player(page, player, live_server.url)
    page.goto(f"{live_server.url}/collection/")
    gift = page.locator("#daily-reward")
    expect(gift).to_contain_text(text)
    assert DailyReward.objects.get(user=player).kind == kind
    expect(gift).not_to_have_class("daily-reward daily-reward-animated")
    gift.get_by_role("button", name="Merci, continuer").click()
    expect(gift).to_have_count(0)
    page.reload()
    expect(gift).to_have_count(0)
    assert DailyReward.objects.filter(user=player).count() == 1


def test_music_resumes_and_preferences_survive_navigation(page, live_server, login_player):
    page.get_by_role("button", name="Couper la musique d'ambiance", exact=True).click()
    expect(page.get_by_role("button", name="Activer la musique d'ambiance")).to_be_visible()
    page.get_by_role("button", name="Activer la musique d'ambiance").click()
    page.wait_for_function("() => window.Howler._howls.some(h => h._loop && h.playing())")
    page.get_by_role("slider", name="Musique", exact=True).fill("10")
    page.goto(f"{live_server.url}/collection/")
    expect(page.get_by_role("slider", name="Musique", exact=True)).to_have_value("10")
    page.wait_for_function("() => window.Howler._howls.some(h => h._loop && h.playing())")
    page.get_by_role("button", name="Couper la musique d'ambiance", exact=True).click()
    page.goto(f"{live_server.url}/nouveautes/")
    expect(page.get_by_role("button", name="Activer la musique d'ambiance")).to_be_visible()
    expect(page.locator(".release-list")).to_contain_text("0.2.0")
