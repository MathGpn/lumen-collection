from pathlib import Path

import pytest
from playwright.sync_api import expect

from game.models import Creature, OwnedCreature
from game.tests.helpers import make_user


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_dynamic_refuge_and_global_visits(page, live_server, login_player, width):
    player = login_player
    page.set_viewport_size({"width": width, "height": 850})
    owned = [
        OwnedCreature.objects.create(user=player, creature=Creature.objects.get(slug=slug))
        for slug in ("mousse", "eternite", "eclipse")
    ]
    other = make_user("other-browser@example.invalid")
    OwnedCreature.objects.create(user=other, creature=owned[1].creature, count=10)
    page.goto(f"{live_server.url}/refuge/")
    first, second = page.locator("#id_slot_1"), page.locator("#id_slot_2")
    first.select_option(str(owned[0].pk))
    expect(second.locator(f'option[value="{owned[0].pk}"]')).to_have_count(0)
    second.select_option(str(owned[1].pk))
    expect(first.locator(f'option[value="{owned[1].pk}"]')).to_have_count(0)
    first.select_option("")
    expect(second.locator(f'option[value="{owned[0].pk}"]')).to_have_count(1)
    first.select_option(str(owned[2].pk))
    page.get_by_role("button", name="Enregistrer mon refuge").click()
    expect(page.locator(".messages")).to_contain_text("Ton refuge est prêt")
    page.reload()
    expect(page.locator(".seat-1")).to_contain_text("Éclipse")
    expect(page.locator(".seat-2")).to_contain_text("Éternité")
    expect(second.locator(f'option[value="{owned[2].pk}"]')).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.goto(f"{live_server.url}/collection/")
    expect(page.locator(".creature-card")).to_have_count(100)
    page.get_by_role("link", name="Super légendaire", exact=True).click()
    expect(page.locator(".creature-card")).to_have_count(5)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.goto(f"{live_server.url}/classement/")
    expect(page.locator(".leaderboard-row").first).to_contain_text(f"{player.display_name}")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    destination = Path(".tools") / f"leaderboard-{width}.png"
    page.screenshot(path=str(destination), full_page=True)
    row = page.locator(".leaderboard-row").filter(has_text=f"{other.display_name}")
    row.get_by_role("link", name="Collection").click()
    expect(page.get_by_role("heading", name="Éternité", exact=True)).to_be_visible()
    expect(page.locator(".appearance-form")).to_have_count(0)
    page.get_by_role("link", name="Visiter son refuge").click()
    expect(page.locator(".refuge-scene")).to_be_visible()
    expect(page.locator("#refuge-editor")).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
