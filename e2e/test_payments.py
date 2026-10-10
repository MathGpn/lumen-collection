import time
from types import SimpleNamespace

import pytest
from playwright.sync_api import expect

from game.models import CreditMovement, PaymentPurchase, Wallet
from game.tests.test_payments import event_for, signed_event


@pytest.fixture
def stripe_test(settings, monkeypatch, live_server):
    settings.STRIPE_TEST_PAYMENTS_ENABLED = True
    settings.STRIPE_SECRET_KEY = "sk_test_lumen_fake"
    settings.STRIPE_WEBHOOK_SECRET = "whsec_lumen_fake"
    settings.SITE_URL = live_server.url
    sessions = {}
    urls = {}

    def create(params, **kwargs):
        purchase_id = params["metadata"]["purchase_id"]
        session_id = "cs_test_" + purchase_id.replace("-", "")
        sessions[session_id] = {
            "id": session_id,
            "livemode": False,
            "mode": "payment",
            "status": "open",
            "payment_status": "unpaid",
            "payment_intent": None,
            "metadata": params["metadata"],
            "client_reference_id": purchase_id,
            "amount_total": params["line_items"][0]["price_data"]["unit_amount"],
            "currency": "eur",
            "url": "https://checkout.stripe.com/c/pay/" + session_id,
            "expires_at": int(time.time()) + 86400,
        }
        urls[session_id] = (params["success_url"], params["cancel_url"])
        return sessions[session_id]

    sdk = SimpleNamespace(
        v1=SimpleNamespace(
            checkout=SimpleNamespace(
                sessions=SimpleNamespace(
                    create=create,
                    retrieve=lambda session_id: sessions[session_id],
                )
            )
        )
    )
    monkeypatch.setattr("game.payments.stripe_client", lambda: sdk)
    return sessions, urls


def choose_pack(page, live_server):
    page.goto(f"{live_server.url}/credits/")
    expect(page.get_by_role("heading", name="Recharger mes crédits.", exact=True)).to_be_visible()
    expect(page.get_by_text("Paiement de test — aucun débit réel", exact=True)).to_be_visible()

    def simulated_checkout(route):
        # Exercise the real view without following its redirect to the internet.
        response = route.fetch(max_redirects=0)
        assert response.status == 303
        assert response.headers["location"].startswith("https://checkout.stripe.com/")
        route.fulfill(
            status=200,
            content_type="text/html",
            body="<!doctype html><meta charset=utf-8><h1>Paiement Stripe simulé</h1>",
        )

    page.route("**/paiements/checkout/", simulated_checkout)
    page.get_by_role("button", name="Choisir 100 crédits", exact=True).click()
    expect(page.get_by_role("heading", name="Paiement Stripe simulé")).to_be_visible()


@pytest.mark.parametrize("width", [390, 1280], ids=["mobile", "desktop"])
def test_credit_purchase_confirmed_by_webhook(page, live_server, login_player, stripe_test, width):
    page.set_viewport_size({"width": width, "height": 850})
    sessions, urls = stripe_test
    before = Wallet.objects.get(user=login_player).market_balance
    page.goto(f"{live_server.url}/marche/")
    page.get_by_role("link", name="Recharger mes crédits").click()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    expect(page.get_by_role("heading", name="300 crédits", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="700 crédits", exact=True)).to_be_visible()
    choose_pack(page, live_server)
    session_id = next(iter(sessions))
    page.goto(urls[session_id][0])
    expect(page.get_by_role("heading", name="Confirmation en attente.")).to_be_visible()
    assert not CreditMovement.objects.filter(kind="purchase").exists()
    sessions[session_id].update(status="complete", payment_status="paid", payment_intent="pi_e2e")
    body, signature = signed_event(event_for({"id": session_id}))
    for _ in range(2):
        response = page.request.post(
            f"{live_server.url}/paiements/stripe/webhook/",
            data=body,
            headers={"Content-Type": "application/json", "Stripe-Signature": signature},
        )
        assert response.status == 200
    expect(page.locator("#payment-message")).to_contain_text("Les crédits sont disponibles")
    expect(page.locator("#payment-balance")).to_have_text(str(before + 100))
    expect(page.get_by_role("button", name="Reprendre le paiement de test")).to_be_hidden()
    assert CreditMovement.objects.filter(kind="purchase").count() == 1
    assert Wallet.objects.get(user=login_player).balance == 10
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path=f".tools/stripe-result-{width}.png", full_page=True)
    page.get_by_role("link", name="Mes packs et mes achats").click()
    expect(page.get_by_text("Crédits attribués", exact=False)).to_be_visible()
    page.screenshot(path=f".tools/stripe-shop-{width}.png", full_page=True)


def test_cancel_resume_and_expire_without_credits(page, live_server, login_player, stripe_test):
    sessions, urls = stripe_test
    choose_pack(page, live_server)
    session_id = next(iter(sessions))
    page.goto(urls[session_id][1])
    expect(page.get_by_role("heading", name="Tu as quitté le paiement.")).to_be_visible()
    page.get_by_role("button", name="Reprendre le paiement de test").click()
    expect(page.get_by_role("heading", name="Paiement Stripe simulé")).to_be_visible()
    assert PaymentPurchase.objects.count() == 1
    assert len(sessions) == 1
    sessions[session_id]["status"] = "expired"
    page.goto(urls[session_id][0])
    expect(page.get_by_role("heading", name="La session de paiement a expiré.")).to_be_visible()
    assert not CreditMovement.objects.filter(kind="purchase").exists()


def test_unverified_player_cannot_start_checkout(page, live_server, login_player, stripe_test):
    login_player.email_verified = False
    login_player.save(update_fields=["email_verified"])
    page.goto(f"{live_server.url}/credits/")
    for credits in [100, 300, 700]:
        expect(
            page.get_by_role("button", name=f"Choisir {credits} crédits", exact=True)
        ).to_be_disabled()
