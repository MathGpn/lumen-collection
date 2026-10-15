import re
from unittest.mock import Mock

import pytest
from django.core import mail
from playwright.sync_api import expect

from game.models import CreditMovement, Draw, ObjectiveClaim, OwnedCreature, Refuge, Wallet
from game.tests.helpers import PASSWORD


def open_capsule(page):
    button = page.get_by_role("button", name=re.compile("^Ouvrir une capsule"))
    button.click()
    expect(page.locator("#draw-result")).to_be_visible()
    expect(button).to_be_enabled()


def test_capsules_objective_appearance_and_refuge(page, live_server, login_player, fixed_draw):
    player = login_player
    for _ in range(3):
        open_capsule(page)
    expect(page.locator("[data-balance]").first).to_have_text("7")
    assert Draw.objects.filter(user=player).count() == 3
    assert CreditMovement.objects.filter(wallet__user=player, kind="draw").count() == 3

    nav = page.get_by_role("navigation", name="Navigation principale")
    nav.get_by_role("link", name="Collection", exact=True).click()
    page.get_by_role("navigation", name="Ma collection").get_by_role(
        "link", name="Objectifs", exact=True
    ).click()
    page.get_by_role("button", name="Accueillir Sylve").click()
    expect(page.get_by_role("button", name="Déjà dans ta collection")).to_be_disabled()
    assert ObjectiveClaim.objects.filter(user=player, code="first_steps").count() == 1
    assert Wallet.objects.get(user=player).balance == 7

    nav.get_by_role("link", name="Collection", exact=True).click()
    card = page.locator(".creature-card").filter(
        has=page.get_by_role("heading", name="Mousse", exact=True)
    )
    card.get_by_label("Apparence", exact=True).select_option("glow")
    card.get_by_role("button", name="Enregistrer l'apparence de Mousse").click()
    # The saved portrait changes only after the server response replaces the page.
    expect(card.locator(".creature-portrait")).to_have_class(re.compile(r"\bappearance-glow\b"))
    assert OwnedCreature.objects.get(user=player, creature=fixed_draw).appearance == "glow"

    page.get_by_role("navigation", name="Ma collection").get_by_role(
        "link", name="Mon refuge", exact=True
    ).click()
    page.get_by_label("Nom du refuge", exact=True).fill("Le jardin du navigateur")
    owned = OwnedCreature.objects.get(user=player, creature=fixed_draw)
    page.locator("#id_slot_1").select_option(str(owned.pk))
    page.get_by_role("button", name="Enregistrer mon refuge").click()
    expect(page.get_by_role("heading", name="Le jardin du navigateur.", exact=True)).to_be_visible()
    page.reload()
    expect(page.locator(".seat-1")).to_contain_text("Mousse")
    expect(page.locator(".seat-1 .appearance-glow")).to_be_visible()
    assert Refuge.objects.get(user=player).slots.count() == 1


def test_signup_and_email_confirmation(page, live_server, transactional_db):
    page.goto(f"{live_server.url}/compte/inscription/")
    page.get_by_label("Adresse email", exact=True).fill("new-browser@example.invalid")
    page.locator("#id_password1").fill(PASSWORD)
    page.locator("#id_password2").fill(PASSWORD)
    page.get_by_label("Pseudo", exact=True).fill("NouveauJoueur")
    page.locator("#id_adult").check()
    page.get_by_role("button", name="Commencer l'aventure").click()
    expect(page.get_by_role("button", name=re.compile("^Ouvrir une capsule"))).to_be_disabled()
    assert len(mail.outbox) == 1
    token = re.search(r"/compte/verifier/([^/]+)/", mail.outbox[0].body).group(1)
    page.goto(f"{live_server.url}/compte/verifier/{token}/")
    page.get_by_role("button").filter(has_text=re.compile("confirmer", re.I)).click()
    expect(page.get_by_role("button", name=re.compile("^Ouvrir une capsule"))).to_be_enabled()


@pytest.mark.parametrize("width", [320, 390, 768, 1060, 1280])
def test_navigation_and_layout(page, live_server, login_player, width):
    page.set_viewport_size({"width": width, "height": 850})
    nav = page.get_by_role("navigation", name="Navigation principale")
    for label, path in [
        ("Collection", "collection"),
        ("Marché", "marche"),
        ("Classement", "classement"),
        ("Les Échos", "echos"),
        ("Jouer", "jouer"),
    ]:
        link = nav.get_by_role("link", name=label, exact=True)
        expect(link).to_be_visible()
        link.click()
        expect(page).to_have_url(f"{live_server.url}/{path}/")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_analytics_choice_can_be_granted_and_revoked(
    page, live_server, login_player, settings, monkeypatch
):
    settings.POSTHOG_ENABLED = True
    sdk = Mock()
    monkeypatch.setattr("game.analytics.analytics_client", sdk)
    page.goto(f"{live_server.url}/compte/")
    choice = page.get_by_label("Autoriser les statistiques d'utilisation facultatives", exact=True)
    expect(choice).not_to_be_checked()
    choice.check()
    page.get_by_role("button", name="Enregistrer mon choix", exact=True).click()
    expect(choice).to_be_checked()
    page.goto(f"{live_server.url}/jouer/")
    sdk.return_value.capture.assert_called_once()
    page.goto(f"{live_server.url}/compte/")
    choice.uncheck()
    page.get_by_role("button", name="Enregistrer mon choix", exact=True).click()
    expect(choice).not_to_be_checked()
    page.goto(f"{live_server.url}/jouer/")
    sdk.return_value.capture.assert_called_once()
