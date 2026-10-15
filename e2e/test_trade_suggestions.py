from pathlib import Path

import pytest
from playwright.sync_api import expect

from game.models import Creature, OwnedCreature, TradeOffer
from game.tests.helpers import make_user


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_suggestion_selection_and_proposal(page, live_server, login_player, width):
    partner = make_user("suggested-browser@example.invalid")
    common = Creature.objects.get(slug="mousse")
    other_common = Creature.objects.filter(rarity="common").exclude(pk=common.pk).first()
    rare = Creature.objects.get(slug="astral")
    OwnedCreature.objects.create(user=login_player, creature=common, count=2)
    for creature in (other_common, rare):
        OwnedCreature.objects.create(user=partner, creature=creature, count=2)
    page.set_viewport_size({"width": width, "height": 850})
    page.goto(f"{live_server.url}/echanges/?player={partner.pk}#echanges")
    duplicate_panel = page.locator("#trade-duplicates")
    expect(duplicate_panel.locator(".duplicate-list")).to_be_hidden()
    duplicate_panel.locator("summary").click()
    expect(duplicate_panel.locator(".duplicate-list")).to_be_visible()
    duplicate_panel.locator("summary").click()
    cards = page.locator(".trade-suggestion")
    expect(cards).to_have_count(2)
    expect(cards.first).to_contain_text(other_common.name)
    expect(cards.first).to_contain_text("Lui manque")
    expect(cards.first).to_contain_text("Te manque")
    expect(page.locator('#trade-form select[name="wanted"]')).to_have_value(str(other_common.pk))
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.locator(".trade-suggestions").screenshot(
        path=str(Path(".tools") / f"trade-suggestions-{width}.png")
    )
    cards.nth(1).get_by_role("link", name="Choisir", exact=False).click()
    expect(page.locator('#trade-form select[name="offered"]')).to_have_value(str(common.pk))
    expect(page.locator('#trade-form select[name="wanted"]')).to_have_value(str(rare.pk))
    assert not TradeOffer.objects.exists()
    page.get_by_role("button", name="Proposer cet échange", exact=True).click()
    expect(page.locator(".trade-card")).to_contain_text("En attente")
    expect(page.locator(".trade-card .rarity")).to_have_text(["Commun", "Rare"])
    page.screenshot(path=str(Path(".tools") / f"trades-compact-{width}.png"), full_page=True)
    trade = TradeOffer.objects.get()
    assert (trade.creator_id, trade.recipient_id) == (login_player.pk, partner.pk)
    assert (trade.offered_id, trade.wanted_id, trade.status) == (common.pk, rare.pk, "pending")
    page.goto(f"{live_server.url}/echanges/?player={partner.pk}#echanges")
    expect(page.locator(".trade-suggestion")).to_have_count(0)
    expect(page.locator(".trade-suggestions")).to_contain_text(
        "Aucun échange de doublons disponibles"
    )
