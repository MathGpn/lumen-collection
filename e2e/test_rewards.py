from datetime import timedelta
from pathlib import Path

import pytest
from django.utils import timezone
from playwright.sync_api import expect

from game import market
from game.models import ClassicPity, Creature, Draw, OwnedCreature, Wallet, WeeklyOpening


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_weekly_manual_open_skip_replay_and_collection_sale(page, live_server, login_player, width):
    page.set_viewport_size({"width": width, "height": 850})
    page.goto(f"{live_server.url}/jouer/")
    page.locator("#weekly-form button").click()
    expect(page.locator("#weekly-next")).to_have_text("Ouvrir la capsule 1 / 5")
    expect(page.locator("#opening-skip")).to_be_hidden()
    expect(page.locator(".weekly-result")).to_have_count(0)
    for position in range(1, 6):
        page.locator("#weekly-next").click()
        expect(page.locator("#opening-skip")).to_be_visible()
        page.locator("#opening-skip").click()
        expect(page.locator(".weekly-result")).to_have_count(position)
    expect(page.locator("#weekly-results")).to_be_visible()
    assert Draw.objects.filter(user=login_player).count() == 5
    assert WeeklyOpening.objects.filter(user=login_player).count() == 1
    assert Wallet.objects.get(user=login_player).balance == 10
    expect(page.locator("#weekly-form button")).to_be_enabled()
    names = page.locator(".weekly-result h3").all_text_contents()
    page.reload()
    assert page.locator(".weekly-result h3").all_text_contents() == names
    page.emulate_media(reduced_motion="reduce")
    page.locator("#weekly-form button").click()
    expect(page.locator("#weekly-next")).to_be_visible()
    for position in range(5):
        page.locator("#weekly-next").click()
        if position < 4:
            expect(page.locator("#weekly-next")).to_be_enabled()
        else:
            expect(page.locator("#weekly-next")).to_be_hidden()
    expect(page.locator("#weekly-results")).to_be_visible()
    assert Draw.objects.filter(user=login_player).count() == 5
    expect(page.locator("#weekly-form button")).to_be_enabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=str(Path(".tools") / f"weekly-{width}.png"), full_page=True)
    creature = Creature.objects.get(slug="mousse")
    OwnedCreature.objects.update_or_create(
        user=login_player, creature=creature, defaults={"count": 4, "appearance": "starlight"}
    )
    page.goto(f"{live_server.url}/collection/?q=Mousse&rarete=common")
    sale = page.locator(".quick-sale")
    sale.locator("summary").click()
    sale.get_by_label("Quantité à vendre").fill("3")
    expect(sale.locator(".sale-total")).to_contain_text("3 crédits · 1 exemplaire")
    sale.get_by_role("button", name="Confirmer la vente").click()
    expect(page.locator("[data-market-balance]")).to_have_text("13")
    assert "rarete=common" in page.url
    owned = OwnedCreature.objects.get(user=login_player, creature=creature)
    assert (owned.count, owned.appearance) == (1, "natural")
    expect(page.locator(".quick-sale")).to_have_count(0)


def test_classic_pity_animation_and_counter(page, live_server, login_player):
    ClassicPity.objects.create(user=login_player, misses=29)
    page.goto(f"{live_server.url}/jouer/")
    expect(page.locator("#pity-remaining")).to_have_text("1")
    page.locator("#draw-button").click()
    expect(page.locator("#opening-skip")).to_be_visible()
    page.locator("#opening-skip").click()
    expect(page.locator("#draw-button")).to_be_enabled()
    expect(page.locator("#pity-remaining")).to_have_text("30")
    assert Draw.objects.get(user=login_player).creature.rarity in {
        "epic",
        "legendary",
        "superlegend",
    }


def test_auction_countdown_ticks_and_settles_without_navigation(page, live_server, login_player):
    # SQLite's live-server test connection is shared across threads. Keep unrelated
    # notification polling out of the deadline transaction exercised here.
    page.route(
        "**/notifications/actualites/",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body='{"unread":0}'
        ),
    )
    page.route(
        "**/echos/actualites/**",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body='{"cursor":0,"events":[]}'
        ),
    )
    creature = Creature.objects.get(slug="mousse")
    OwnedCreature.objects.create(user=login_player, creature=creature, count=2)
    auction = market.create_auction(login_player, creature.pk, 2)
    market.Auction.objects.filter(pk=auction.pk).update(
        ends_at=timezone.now() + timedelta(seconds=50)
    )
    page.add_init_script("Date.now = () => new Date().getTime() + 36000000")
    page.goto(f"{live_server.url}/encheres/")
    page.wait_for_load_state("networkidle")
    counter = page.locator(".auction-countdown")
    expect(counter).to_be_visible()
    expect(counter).to_have_class("auction-countdown ending-soon")
    first = counter.inner_text()
    page.wait_for_function(
        "before => document.querySelector('.auction-countdown').textContent !== before", arg=first
    )
    assert counter.inner_text().startswith("00:00:")
    market.Auction.objects.filter(pk=auction.pk).update(
        ends_at=timezone.now() - timedelta(seconds=1)
    )
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(counter).to_have_text("Sans enchère")
    expect(page.locator(".auction-card form button")).to_be_disabled()


def test_weekly_no_javascript_fallback(page, browser, live_server, login_player):
    context = browser.new_context(
        java_script_enabled=False, storage_state=page.context.storage_state()
    )
    fallback = context.new_page()
    fallback.goto(f"{live_server.url}/jouer/")
    fallback.locator("#weekly-form button").click()
    fallback.get_by_role("link", name="collection", exact=True).click()
    assert login_player.collection.count() >= 3
    assert Draw.objects.filter(user=login_player).count() == 5
    context.close()


def test_weekly_lost_response_recovers_same_five_results(page, live_server, login_player):
    page.emulate_media(reduced_motion="reduce")

    def lose_response(route):
        route.fetch()
        route.abort("failed")

    page.route("**/capsules/hebdomadaire/ouvrir/", lose_response)
    page.locator("#weekly-form button").click()
    expect(page.locator("#draw-error")).to_be_visible()
    assert Draw.objects.filter(user=login_player).count() == 5
    ids = list(Draw.objects.filter(user=login_player).values_list("pk", flat=True))
    page.unroute("**/capsules/hebdomadaire/ouvrir/", lose_response)
    page.reload()
    expect(page.locator("#weekly-next")).to_be_enabled()
    expect(page.locator(".weekly-result")).to_have_count(0)
    assert list(Draw.objects.filter(user=login_player).values_list("pk", flat=True)) == ids
    assert Wallet.objects.get(user=login_player).balance == 10


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
def test_weekly_five_manual_reveals_and_resume(page, live_server, login_player, motion):
    page.emulate_media(reduced_motion=motion)
    page.locator("#weekly-form button").click()
    expect(page.locator("#weekly-next")).to_have_text("Ouvrir la capsule 1 / 5")
    expect(page.locator(".weekly-result")).to_have_count(0)
    for position in range(1, 6):
        expect(page.locator("#weekly-next")).to_have_text(f"Ouvrir la capsule {position} / 5")
        page.locator("#weekly-next").click()
        expect(page.locator(".weekly-result")).to_have_count(position, timeout=6000)
        if position < 5:
            expect(page.locator("#weekly-next")).to_be_enabled()
        if position == 2:
            page.get_by_role("navigation", name="Navigation principale").get_by_role(
                "link", name="Collection", exact=True
            ).click()
            page.wait_for_url("**/collection/")
            page.get_by_role("navigation", name="Navigation principale").get_by_role(
                "link", name="Jouer", exact=True
            ).click()
            expect(page.locator("#weekly-next")).to_have_text("Ouvrir la capsule 3 / 5")
            expect(page.locator(".weekly-result")).to_have_count(2)
            page.reload()
            expect(page.locator("#weekly-next")).to_have_text("Ouvrir la capsule 3 / 5")
    expect(page.locator("#weekly-results")).to_be_visible(timeout=6000)
    expect(page.locator("#weekly-form button")).to_be_enabled()
    expect(page.locator("#draw-button")).to_be_enabled()
    expect(page.locator("#opening-skip")).to_be_hidden()
    draws = list(WeeklyOpening.objects.get(user=login_player).ordered_draws)
    expect(page.locator("#result-name")).to_have_text(draws[-1].creature.name)
    expect(page.locator(".weekly-result")).to_have_count(5)
