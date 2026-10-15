from pathlib import Path

import pytest
from playwright.sync_api import expect
from test_market import switch_player

from game.models import Auction, Creature, OwnedCreature, User, Wallet
from game.tests.helpers import make_user


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_buy_now_with_notifications_and_no_free_sales(page, live_server, login_player, width):
    seller = login_player
    buyer = make_user("community-browser-buyer@example.invalid")
    creature = Creature.objects.get(slug="mousse")
    OwnedCreature.objects.create(user=seller, creature=creature, count=3)
    page.set_viewport_size({"width": width, "height": 850})
    page.goto(f"{live_server.url}/encheres/")
    page.get_by_label("Doublon à mettre aux enchères", exact=True).select_option(str(creature.pk))
    page.get_by_label("Prix de départ (crédits)", exact=True).fill("3")
    page.get_by_label("Prix d'achat immédiat (crédits, facultatif)", exact=True).fill("5")
    page.get_by_role("button", name="Ouvrir mon enchère", exact=True).click()
    expect(page.locator(".auction-card")).to_contain_text("Mousse")
    switch_player(page, buyer, live_server.url)
    page.goto(f"{live_server.url}/encheres/")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    expect(page.locator(".auction-card .missing-badge")).to_have_text("À découvrir")
    page.get_by_role("button", name="Acheter immédiatement · 5 crédits", exact=True).click()
    expect(page.locator("[data-market-balance]").first).to_have_text("5")
    assert Auction.objects.get().status == "sold"
    assert Wallet.objects.get(user=buyer).market_balance == 5
    expect(page.locator("#notifications-count")).to_be_visible()
    expect(page.locator("#notifications-count")).to_have_text("2")
    page.locator("#notifications-link").click()
    expect(page.locator(".notification-list")).to_contain_text("Nouvelle enchère : Mousse")
    expect(page.locator(".notification-list")).to_contain_text(
        "Achat immédiat : Mousse pour 5 crédits"
    )
    read_button = page.get_by_role("button", name="Marquer cette page comme lue")
    assert (
        read_button.bounding_box()["y"]
        < page.locator(".notification-list article").first.bounding_box()["y"]
    )
    page.screenshot(path=str(Path(".tools") / f"notifications-{width}.png"), full_page=True)
    page.get_by_role("button", name="Marquer cette page comme lue").click()
    expect(page.locator("#notifications-count")).to_have_text("0")
    expect(page.locator("#notifications-count")).to_be_hidden()
    page.goto(f"{live_server.url}/marche/")
    expect(page.locator("#ventes-libres")).to_have_count(0)
    expect(page.get_by_label("Doublon à vendre", exact=True)).to_have_count(0)
    assert OwnedCreature.objects.get(user=seller, creature=creature).count == 2


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_search_and_personal_encouragement(page, live_server, login_player, width):
    player = login_player
    other = make_user("community-refuge@example.invalid")
    creature = Creature.objects.get(slug="mousse")
    OwnedCreature.objects.create(user=player, creature=creature)
    page.set_viewport_size({"width": width, "height": 850})
    page.goto(f"{live_server.url}/collection/")
    page.get_by_label("Rechercher un Lumen par son nom").fill("mousse")
    page.get_by_role("button", name="Rechercher", exact=True).click()
    expect(page.locator(".creature-card")).to_have_count(1)
    expect(page.locator(".creature-card")).to_contain_text("Mousse")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.goto(f"{live_server.url}/joueurs/{other.pk}/refuge/")
    page.get_by_label("Petit message (facultatif, 160 caractères)").fill("Un très joli refuge !")
    page.get_by_role("button", name="Envoyer un encouragement").click()
    expect(page.locator(".encouragement-list")).to_contain_text("Un très joli refuge !")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_existing_account_chooses_nickname_before_playing(page, live_server, login_player):
    User.objects.filter(pk=login_player.pk).update(nickname="")
    page.goto(f"{live_server.url}/classement/")
    expect(page.get_by_role("heading", name="Choisis ton pseudo.")).to_be_visible()
    page.get_by_label("Pseudo", exact=True).fill("AncienExplorateur")
    page.get_by_role("button", name="Enregistrer mon pseudo").click()
    page.goto(f"{live_server.url}/classement/")
    expect(page.locator(".leaderboard-row")).to_contain_text("AncienExplorateur")
