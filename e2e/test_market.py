from pathlib import Path

import pytest
from django.test import Client
from django.utils import timezone
from playwright.sync_api import expect

from game.models import Auction, Creature, DailyOffer, OwnedCreature, TradeOffer, Wallet
from game.services import DAILY_CHALLENGES
from game.tests.helpers import make_user


def switch_player(page, player, base_url):
    # Wait for requests using the previous session before replacing its cookie.
    page.wait_for_load_state("networkidle")
    client = Client()
    client.force_login(player)
    page.context.add_cookies(
        [
            {
                "name": "sessionid",
                "value": client.cookies["sessionid"].value,
                "url": base_url,
            }
        ]
    )


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_daily_shop_and_market_layout(page, live_server, login_player, width):
    player = login_player
    common = Creature.objects.get(slug="mousse")
    DailyOffer.objects.create(day=timezone.localdate(), creature=common, price=3)
    page.set_viewport_size({"width": width, "height": 850})
    page.goto(f"{live_server.url}/marche/")
    expect(page.get_by_role("heading", name="Le marché des Lumens.", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    missing_card = page.locator("#boutique .auction-card").filter(
        has=page.get_by_role("heading", name="Mousse", exact=True)
    )
    expect(missing_card.get_by_text("À découvrir", exact=False)).to_be_visible()
    page.locator("#boutique").screenshot(path=str(Path(".tools") / f"shop-{width}.png"))
    page.locator("#boutique .auction-card").filter(
        has=page.get_by_role("heading", name="Mousse", exact=True)
    ).get_by_role("button", name="Adopter ce Lumen").click()
    expect(page.get_by_role("button", name="Déjà acheté aujourd'hui")).to_be_disabled()
    expect(page.locator("[data-market-balance]").first).to_have_text("7")
    assert OwnedCreature.objects.get(user=player, creature=common).count == 1
    expect(missing_card.locator(".missing-badge")).to_have_count(0)
    page.reload()
    expect(page.get_by_role("button", name="Déjà acheté aujourd'hui")).to_be_disabled()
    assert Wallet.objects.get(user=player).market_balance == 7


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_trade_and_auction_transfers_between_players(page, live_server, login_player, width):
    seller = login_player
    buyer = make_user("market-browser-buyer@example.invalid")
    third = make_user("market-browser-third@example.invalid")
    common, rare = Creature.objects.get(slug="mousse"), Creature.objects.get(slug="astral")
    OwnedCreature.objects.create(user=seller, creature=common, count=3)
    OwnedCreature.objects.create(user=buyer, creature=rare, count=2)
    page.set_viewport_size({"width": width, "height": 850})
    page.goto(f"{live_server.url}/echanges/?player={buyer.pk}")
    page.locator("#trade-form").get_by_label("Mon doublon", exact=True).select_option(
        str(common.pk)
    )
    page.locator("#trade-form").get_by_label("Son doublon", exact=True).select_option(str(rare.pk))
    page.get_by_role("button", name="Proposer cet échange").click()
    expect(page.locator(".trade-card")).to_contain_text("En attente")
    switch_player(page, buyer, live_server.url)
    page.goto(f"{live_server.url}/echanges/")
    page.get_by_role("button", name="Accepter", exact=True).click()
    expect(page.locator(".trade-card")).to_contain_text("Accepté")
    assert TradeOffer.objects.get().status == "accepted"
    assert OwnedCreature.objects.get(user=seller, creature=common).count == 2
    switch_player(page, seller, live_server.url)
    page.goto(f"{live_server.url}/encheres/")
    page.get_by_label("Doublon à mettre aux enchères", exact=True).select_option(str(common.pk))
    page.get_by_label("Prix de départ (crédits)", exact=True).fill("3")
    page.get_by_role("button", name="Ouvrir mon enchère", exact=True).click()
    expect(page.locator(".auction-card")).to_contain_text("Mousse")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.locator(".auction-card").screenshot(path=str(Path(".tools") / f"auction-{width}.png"))
    switch_player(page, buyer, live_server.url)
    page.goto(f"{live_server.url}/encheres/")
    page.locator('.bid-form input[name="amount"]').fill("5")
    page.get_by_role("button", name="Enchérir", exact=True).click()
    expect(page.locator("[data-market-balance]").first).to_have_text("5")
    switch_player(page, third, live_server.url)
    page.goto(f"{live_server.url}/encheres/")
    page.get_by_role("button", name="Enchérir", exact=True).click()
    expect(page.locator("[data-market-balance]").first).to_have_text("4")
    assert Wallet.objects.get(user=buyer).market_balance == 10
    Auction.objects.update(ends_at=timezone.now() - timezone.timedelta(seconds=1))
    page.reload()
    expect(page.locator(".auction-history")).to_contain_text("Vendu")
    assert OwnedCreature.objects.get(user=third, creature=common).count == 1
    assert OwnedCreature.objects.get(user=seller, creature=common).count == 1
    assert Wallet.objects.get(user=seller).market_balance == 16


def test_social_visit_challenge_records_two_refuges(page, live_server, login_player, monkeypatch):
    monkeypatch.setattr("game.services.challenge_definition", lambda today: DAILY_CHALLENGES[1])
    others = [make_user(f"visit-{i}@example.invalid") for i in range(2)]
    for other in others:
        page.goto(f"{live_server.url}/joueurs/{other.pk}/refuge/")
        expect(page.locator("#visit-status")).to_contain_text("Visite enregistrée")
    page.goto(f"{live_server.url}/jouer/")
    expect(page.locator("#challenge-title")).to_have_text("Une promenade dans l'archipel.")
    expect(page.locator("#challenge-count")).to_have_text("2")
    page.get_by_role("button", name="Réclamer mes 2 capsules").click()
    expect(page.locator("[data-balance]").first).to_have_text("12")


def test_encouragement_challenge_and_received_message(page, live_server, login_player, monkeypatch):
    sender = login_player
    monkeypatch.setattr("game.services.challenge_definition", lambda today: DAILY_CHALLENGES[2])
    other = make_user("encouraged-browser@example.invalid")
    page.goto(f"{live_server.url}/joueurs/{other.pk}/refuge/")
    page.get_by_role("button", name="Envoyer un encouragement").click()
    expect(page.get_by_role("button", name="Encouragement envoyé aujourd'hui")).to_be_disabled()
    page.goto(f"{live_server.url}/jouer/")
    page.get_by_role("button", name="Réclamer mes 2 capsules").click()
    expect(page.locator("[data-balance]").first).to_have_text("12")
    switch_player(page, other, live_server.url)
    page.goto(f"{live_server.url}/refuge/")
    expect(page.get_by_role("link", name=f"{sender.display_name} ·", exact=False)).to_be_visible()


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_manual_market_mission_and_global_history(
    page, live_server, login_player, monkeypatch, width
):
    monkeypatch.setattr("game.services.challenge_definition", lambda today: DAILY_CHALLENGES[2])
    other = make_user("market-mission-browser@example.invalid")
    creature = Creature.objects.get(slug="mousse")
    Auction.objects.create(
        seller=other,
        highest_bidder=login_player,
        creature=creature,
        starting_price=3,
        current_bid=7,
        status="sold",
        ends_at=timezone.now(),
    )
    page.set_viewport_size({"width": width, "height": 850})
    page.goto(f"{live_server.url}/marche/")
    expect(page.locator("[data-balance]").first).to_have_text("10")
    expect(page.locator("[data-market-balance]").first).to_have_text("10")
    expect(page.locator("#market-mission button")).to_be_disabled()
    page.goto(f"{live_server.url}/joueurs/{other.pk}/refuge/")
    page.get_by_role("button", name="Envoyer un encouragement").click()
    expect(page.get_by_role("button", name="Encouragement envoyé aujourd'hui")).to_be_disabled()
    page.goto(f"{live_server.url}/marche/")
    expect(page.locator("[data-market-balance]").first).to_have_text("10")
    page.get_by_role("button", name="Réclamer mes 5 crédits").click()
    expect(page.locator("[data-market-balance]").first).to_have_text("15")
    expect(page.locator("[data-balance]").first).to_have_text("10")
    expect(page.get_by_role("button", name="Mission récompensée aujourd'hui")).to_be_disabled()
    page.goto(f"{live_server.url}/encheres/")
    expect(page.locator(".auction-history")).to_contain_text("7 crédits")
    expect(page.locator(".auction-history")).to_contain_text("Vendu")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path=str(Path(".tools") / f"market-currencies-{width}.png"))
    page.locator("#historique-encheres").screenshot(
        path=str(Path(".tools") / f"market-history-{width}.png")
    )
