from pathlib import Path

import pytest
from playwright.sync_api import expect

from game.models import Creature, Discovery, DiscoveryReaction, OwnedCreature, TradeOffer
from game.reactions import record_reaction
from game.tests.helpers import make_user


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_compatible_players_lead_to_useful_trade_suggestions(
    page, live_server, login_player, width
):
    partner = make_user("best-matching-browser@example.invalid")
    other = make_user("other-matching-browser@example.invalid")
    common = Creature.objects.get(slug="mousse")
    other_common = Creature.objects.filter(rarity="common").exclude(pk=common.pk).first()
    rare = Creature.objects.get(slug="astral")
    legendary = Creature.objects.get(slug="helios")
    for creature in (common, other_common):
        OwnedCreature.objects.create(user=login_player, creature=creature, count=2)
    for creature in (rare, legendary):
        OwnedCreature.objects.create(user=partner, creature=creature, count=2)
    OwnedCreature.objects.create(user=other, creature=rare, count=2)
    page.set_viewport_size({"width": width, "height": 850})
    page.goto(f"{live_server.url}/echanges/#echanges")
    cards = page.locator(".compatible-card")
    expect(cards).to_have_count(2)
    expect(cards.first).to_contain_text(partner.display_name)
    expect(cards.first).to_contain_text("2 échanges")
    expect(cards.nth(1)).to_contain_text("1 échange")
    expect(page.locator(".compatible-players")).not_to_contain_text(partner.email)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.locator(".compatible-players").screenshot(
        path=str(Path(".tools") / f"compatible-players-{width}.png")
    )
    cards.first.get_by_role("link", name="Voir nos échanges").click()
    expect(page).to_have_url(f"{live_server.url}/echanges/?player={partner.pk}#echanges")
    expect(page.locator(".trade-suggestion")).to_have_count(4)
    expect(page.locator('#trade-form input[name="recipient"]')).to_have_value(str(partner.pk))
    assert not TradeOffer.objects.exists()


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_reactions_change_remove_and_persist_without_trade_links(
    page, live_server, login_player, width
):
    author = make_user("reaction-browser-author@example.invalid")
    third = make_user("reaction-browser-third@example.invalid")
    creature = Creature.objects.get(slug="eternite")
    owned = OwnedCreature.objects.create(user=author, creature=creature)
    event = Discovery.objects.create(companion=owned, source="draw")
    record_reaction(third, event.pk, "bravo")
    page.set_viewport_size({"width": width, "height": 850})
    page.goto(f"{live_server.url}/echos/")
    group = page.locator(".echo-reactions")
    bravo = group.get_by_role("button", name="Bravo", exact=False)
    lucky = group.get_by_role("button", name="Quelle chance !", exact=False)
    wanted = group.get_by_role("button", name="Je le cherche", exact=False)
    expect(bravo).to_have_attribute("aria-pressed", "false")
    expect(bravo.locator(".reaction-count")).to_have_text("1")
    bravo.click()
    expect(bravo).to_have_attribute("aria-pressed", "true")
    expect(bravo.locator(".reaction-count")).to_have_text("2")
    lucky.click()
    expect(lucky).to_have_attribute("aria-pressed", "true")
    expect(bravo).to_have_attribute("aria-pressed", "false")
    expect(bravo.locator(".reaction-count")).to_have_text("1")
    lucky.click()
    expect(lucky).to_have_attribute("aria-pressed", "false")
    expect(lucky.locator(".reaction-count")).to_have_text("0")
    wanted.click()
    expect(wanted).to_have_attribute("aria-pressed", "true")
    expect(page).to_have_url(f"{live_server.url}/echos/")
    page.reload()
    expect(wanted).to_have_attribute("aria-pressed", "true")
    expect(wanted.locator(".reaction-count")).to_have_text("1")
    assert (
        DiscoveryReaction.objects.filter(user=login_player, discovery=event, kind="wanted").count()
        == 1
    )
    expect(group.get_by_role("link")).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.locator(".echo-card").screenshot(path=str(Path(".tools") / f"echo-reactions-{width}.png"))


def test_reactions_work_without_the_enhancement_script(page, live_server, login_player):
    author = make_user("reaction-browser-fallback@example.invalid")
    creature = Creature.objects.get(slug="helios")
    owned = OwnedCreature.objects.create(user=author, creature=creature)
    event = Discovery.objects.create(companion=owned, source="draw")
    page.route("**/static/game/reactions.js", lambda route: route.fulfill(body=""))
    page.goto(f"{live_server.url}/echos/")
    button = page.get_by_role("button", name="Bravo", exact=False)
    button.click()
    expect(page).to_have_url(f"{live_server.url}/echos/?page=1#echo-{event.pk}")
    expect(button).to_have_attribute("aria-pressed", "true")
    button.click()
    expect(button).to_have_attribute("aria-pressed", "false")
    assert not DiscoveryReaction.objects.filter(user=login_player).exists()
