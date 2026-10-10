import hashlib
import hmac
import json
import time
import uuid
from datetime import timedelta
from unittest.mock import MagicMock, patch

import stripe
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.payments import validate_stripe_settings
from game import payments
from game.models import CreditMovement, PaymentPurchase, StripeWebhookEvent, User, Wallet

from .helpers import grant_market_daily, make_user, seed_catalog

TEST_SETTINGS = {
    "STRIPE_TEST_PAYMENTS_ENABLED": True,
    "STRIPE_SECRET_KEY": "sk_test_lumen_fake",
    "STRIPE_WEBHOOK_SECRET": "whsec_lumen_fake",
}


def session_for(purchase, **overrides):
    return {
        "id": "cs_test_" + purchase.pk.hex,
        "livemode": False,
        "mode": "payment",
        "status": "open",
        "payment_status": "unpaid",
        "client_reference_id": str(purchase.pk),
        "metadata": {"purchase_id": str(purchase.pk)},
        "amount_total": purchase.amount_cents,
        "currency": "eur",
        "payment_intent": None,
        "expires_at": int((timezone.now() + timedelta(hours=24)).timestamp()),
        "url": "https://checkout.stripe.com/c/pay/" + purchase.pk.hex,
        **overrides,
    }


def paid_session(purchase, **overrides):
    return session_for(
        purchase,
        status="complete",
        payment_status="paid",
        payment_intent="pi_" + purchase.pk.hex,
        **overrides,
    )


def event_for(obj, event_type="checkout.session.completed", event_id=None):
    return {
        "id": event_id or "evt_" + uuid.uuid4().hex,
        "object": "event",
        "type": event_type,
        "livemode": False,
        "data": {"object": obj},
    }


def signed_event(event):
    body = json.dumps(event).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(
        TEST_SETTINGS["STRIPE_WEBHOOK_SECRET"].encode(),
        timestamp.encode() + b"." + body,
        hashlib.sha256,
    ).hexdigest()
    return body, f"t={timestamp},v1={signature}"


@override_settings(**TEST_SETTINGS)
class PaymentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_catalog()
        cls.user = make_user()
        grant_market_daily(cls.user)

    def setUp(self):
        self.client.force_login(self.user)
        self.initial_balance = Wallet.objects.get(user=self.user).market_balance
        self.sdk = MagicMock()
        patcher = patch("game.payments.stripe_client", return_value=self.sdk)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sdk.v1.checkout.sessions.create.side_effect = lambda params, **kwargs: session_for(
            PaymentPurchase.objects.get(pk=params["metadata"]["purchase_id"])
        )

    def purchase(self):
        return PaymentPurchase.objects.create(
            user=self.user,
            request_id=uuid.uuid4(),
            offer_code="credits_100",
            credits=100,
            amount_cents=199,
        )

    def post_checkout(self, request_id=None, **kwargs):
        return self.client.post(
            reverse("payment_checkout"),
            {
                "offer_code": "credits_100",
                "request_id": str(request_id or uuid.uuid4()),
                **kwargs,
            },
        )

    def deliver(self, event):
        body, signature = signed_event(event)
        return self.client.post(
            reverse("stripe_webhook"),
            body,
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE=signature,
        )

    def test_hosted_checkout_ignores_browser_prices_and_uses_test_options(self):
        response = self.post_checkout(amount_cents="1", credits="999999", currency="usd")
        self.assertEqual(response.status_code, 303)
        self.assertTrue(response["Location"].startswith("https://checkout.stripe.com/"))
        self.assertIn(
            "form-action 'self' https://checkout.stripe.com", response["Content-Security-Policy"]
        )
        purchase = PaymentPurchase.objects.get()
        params = self.sdk.v1.checkout.sessions.create.call_args.args[0]
        self.assertEqual((purchase.amount_cents, purchase.credits), (199, 100))
        self.assertEqual(params["line_items"][0]["price_data"]["unit_amount"], 199)
        self.assertEqual(params["line_items"][0]["quantity"], 1)
        self.assertEqual(params["payment_method_types"], ["card"])
        self.assertEqual(params["mode"], "payment")
        self.assertEqual(params["metadata"], params["payment_intent_data"]["metadata"])
        self.assertFalse(CreditMovement.objects.filter(kind="purchase").exists())
        shop = self.client.get(reverse("credit_shop"))
        self.assertIn(
            "form-action 'self' https://checkout.stripe.com", shop["Content-Security-Policy"]
        )

    def test_retry_after_network_error_reuses_order_and_idempotency_key(self):
        request_id = uuid.uuid4()
        self.sdk.v1.checkout.sessions.create.side_effect = stripe.APIConnectionError("unavailable")
        first = self.post_checkout(request_id)
        purchase = PaymentPurchase.objects.get()
        self.assertRedirects(
            first, reverse("payment_result", args=[purchase.pk]), fetch_redirect_response=False
        )
        first_options = self.sdk.v1.checkout.sessions.create.call_args.kwargs
        self.sdk.v1.checkout.sessions.create.side_effect = lambda params, **kwargs: session_for(
            purchase
        )
        self.assertEqual(self.post_checkout(request_id).status_code, 303)
        self.assertEqual(self.sdk.v1.checkout.sessions.create.call_args.kwargs, first_options)
        self.assertEqual(PaymentPurchase.objects.count(), 1)
        self.sdk.v1.checkout.sessions.retrieve.return_value = session_for(purchase)
        self.assertEqual(self.post_checkout(request_id).status_code, 303)
        self.assertEqual(self.sdk.v1.checkout.sessions.create.call_count, 2)

    def test_real_sdk_session_objects_are_supported(self):
        self.sdk.v1.checkout.sessions.create.side_effect = lambda params, **kwargs: (
            stripe.checkout.Session.construct_from(
                session_for(PaymentPurchase.objects.get(pk=params["metadata"]["purchase_id"])), None
            )
        )
        self.assertEqual(self.post_checkout().status_code, 303)
        purchase = PaymentPurchase.objects.get()
        sdk_session = stripe.checkout.Session.construct_from(paid_session(purchase), None)
        self.assertEqual(payments.apply_session(purchase.pk, sdk_session).status, "credited")

    def test_request_id_cannot_change_pack(self):
        request_id = uuid.uuid4()
        self.post_checkout(request_id)
        response = self.post_checkout(request_id, offer_code="credits_300")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(PaymentPurchase.objects.get().credits, 100)
        self.assertEqual(self.sdk.v1.checkout.sessions.create.call_count, 1)

    def test_an_old_uncertain_session_is_not_recreated(self):
        purchase = self.purchase()
        PaymentPurchase.objects.filter(pk=purchase.pk).update(
            created_at=timezone.now() - timedelta(days=2)
        )
        self.post_checkout(purchase.request_id)
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, "review")
        self.sdk.v1.checkout.sessions.create.assert_not_called()

    def test_checkout_access_and_csrf(self):
        self.client.logout()
        self.assertEqual(self.post_checkout().status_code, 302)
        self.client.force_login(self.user)
        self.user.email_verified = False
        self.user.save(update_fields=["email_verified"])
        self.assertEqual(self.post_checkout().status_code, 403)
        self.user.email_verified = True
        self.user.save(update_fields=["email_verified"])
        secured = Client(enforce_csrf_checks=True)
        secured.force_login(self.user)
        self.assertEqual(secured.post(reverse("payment_checkout"), {}).status_code, 403)
        self.assertEqual(self.post_checkout(request_id="bad").status_code, 400)
        self.assertEqual(self.post_checkout(offer_code="unknown").status_code, 302)
        self.assertFalse(PaymentPurchase.objects.exists())

    def test_checkout_rate_limit(self):
        for _ in range(10):
            self.assertEqual(self.post_checkout().status_code, 303)
        self.assertEqual(self.post_checkout().status_code, 429)
        self.assertEqual(PaymentPurchase.objects.count(), 10)

    def test_signature_failure_real_event_and_unsupported_event(self):
        self.assertEqual(
            self.client.post(
                reverse("stripe_webhook"), b"{}", content_type="application/json"
            ).status_code,
            400,
        )
        event = event_for({"id": "cs_live_bad"})
        event["livemode"] = True
        self.assertEqual(self.deliver(event).status_code, 400)
        self.assertFalse(StripeWebhookEvent.objects.exists())
        ignored = event_for({}, "unhandled.event")
        self.assertEqual(self.deliver(ignored).status_code, 200)
        self.assertEqual(self.deliver(ignored).status_code, 200)
        self.assertEqual(StripeWebhookEvent.objects.count(), 1)

    def test_duplicate_and_distinct_events_credit_once_and_preserve_ledger(self):
        purchase = self.purchase()
        self.sdk.v1.checkout.sessions.retrieve.return_value = paid_session(purchase)
        event = event_for({"id": "cs_test_" + purchase.pk.hex})
        self.assertEqual(self.deliver(event).status_code, 200)
        self.assertEqual(self.deliver(event).status_code, 200)
        self.assertEqual(self.deliver(event_for(event["data"]["object"])).status_code, 200)
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, "credited")
        self.assertIsNotNone(purchase.credited_at)
        self.assertEqual(
            Wallet.objects.get(user=self.user).market_balance, self.initial_balance + 100
        )
        self.assertEqual(Wallet.objects.get(user=self.user).balance, 10)
        self.assertEqual(CreditMovement.objects.filter(kind="purchase").count(), 1)
        call_command("audit_credits")

    def test_session_validation_rejects_wrong_amount_currency_mode_and_ids(self):
        for changes in [
            {"amount_total": 1},
            {"currency": "usd"},
            {"livemode": True},
            {"metadata": {}},
            {"client_reference_id": str(uuid.uuid4())},
            {"mode": "subscription"},
            {"id": "cs_live_wrong"},
        ]:
            with self.subTest(changes=changes):
                purchase = self.purchase()
                result = payments.apply_session(purchase.pk, paid_session(purchase, **changes))
                self.assertEqual(result.status, "review")
        self.assertFalse(CreditMovement.objects.filter(kind="purchase").exists())

    def test_return_url_is_not_proof_and_paid_return_can_recover_without_webhook(self):
        purchase = self.purchase()
        purchase.stripe_session_id = session_for(purchase)["id"]
        purchase.save(update_fields=["stripe_session_id"])
        self.sdk.v1.checkout.sessions.retrieve.return_value = session_for(purchase)
        response = self.client.get(
            reverse("payment_result", args=[purchase.pk]),
            {"retour": "succes", "session_id": "cs_test_other"},
        )
        self.assertContains(response, "Confirmation en attente")
        self.assertFalse(CreditMovement.objects.filter(kind="purchase").exists())
        self.sdk.v1.checkout.sessions.retrieve.assert_called_with(purchase.stripe_session_id)
        self.sdk.v1.checkout.sessions.retrieve.return_value = paid_session(purchase)
        self.assertContains(
            self.client.get(reverse("payment_result", args=[purchase.pk])),
            "Les crédits sont disponibles",
        )
        self.assertEqual(
            self.deliver(event_for({"id": purchase.stripe_session_id})).status_code, 200
        )
        self.assertEqual(CreditMovement.objects.filter(kind="purchase").count(), 1)

    def test_unpaid_expired_and_cancel_return_never_credit(self):
        purchase = self.purchase()
        result = payments.apply_session(purchase.pk, session_for(purchase))
        self.assertEqual(result.status, "pending")
        self.sdk.v1.checkout.sessions.retrieve.return_value = session_for(purchase)
        response = self.client.get(
            reverse("payment_result", args=[purchase.pk]), {"retour": "annulation"}
        )
        self.assertContains(response, "Tu as quitté le paiement")
        result = payments.apply_session(purchase.pk, session_for(purchase, status="expired"))
        self.assertEqual(result.status, "expired")
        self.assertFalse(CreditMovement.objects.filter(kind="purchase").exists())

    def test_transient_webhook_failure_is_retriable_and_rolls_back(self):
        purchase = self.purchase()
        self.sdk.v1.checkout.sessions.retrieve.return_value = paid_session(purchase)
        event = event_for({"id": session_for(purchase)["id"]})
        with patch("game.payments.CreditMovement.objects.create", side_effect=RuntimeError):
            self.assertEqual(self.deliver(event).status_code, 503)
        self.assertFalse(StripeWebhookEvent.objects.exists())
        purchase.refresh_from_db()
        self.assertIsNone(purchase.stripe_session_id)
        self.assertEqual(Wallet.objects.get(user=self.user).market_balance, self.initial_balance)
        self.assertEqual(self.deliver(event).status_code, 200)

    def test_deleted_and_disabled_accounts_are_reviewed_and_never_recreated(self):
        purchase = self.purchase()
        user_pk = self.user.pk
        self.user.delete()
        result = payments.apply_session(purchase.pk, paid_session(purchase))
        self.assertEqual(result.status, "review")
        self.assertIsNone(result.user_id)
        self.assertFalse(User.objects.filter(pk=user_pk).exists())
        other = make_user("disabled@example.invalid")
        purchase = PaymentPurchase.objects.create(
            user=other,
            request_id=uuid.uuid4(),
            offer_code="credits_100",
            credits=100,
            amount_cents=199,
        )
        User.objects.filter(pk=other.pk).update(is_active=False)
        self.assertEqual(
            payments.apply_session(purchase.pk, paid_session(purchase)).status, "review"
        )
        self.assertFalse(CreditMovement.objects.filter(kind="purchase").exists())

    def test_status_and_history_are_private(self):
        other = make_user("other@example.invalid")
        purchase = PaymentPurchase.objects.create(
            user=other,
            request_id=uuid.uuid4(),
            offer_code="credits_100",
            credits=100,
            amount_cents=199,
        )
        self.assertEqual(
            self.client.get(reverse("payment_result", args=[purchase.pk])).status_code, 404
        )
        self.assertEqual(
            self.client.get(reverse("payment_status", args=[purchase.pk])).status_code, 404
        )
        self.assertNotContains(self.client.get(reverse("credit_shop")), str(purchase.pk))
        self.sdk.v1.checkout.sessions.retrieve.assert_not_called()

    def test_refunds_are_admin_flags_and_out_of_order_amounts_do_not_regress(self):
        purchase = self.purchase()
        payments.apply_session(purchase.pk, paid_session(purchase))
        self.sdk.v1.payment_intents.retrieve.return_value = {
            "metadata": {"purchase_id": str(purchase.pk)}
        }
        for amount in [99, 199, 99]:
            charge = {
                "id": "ch_fake",
                "payment_intent": "pi_" + purchase.pk.hex,
                "livemode": False,
                "amount": 199,
                "currency": "eur",
                "amount_refunded": amount,
            }
            self.sdk.v1.charges.retrieve.return_value = charge
            self.assertEqual(self.deliver(event_for(charge, "charge.refunded")).status_code, 200)
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, "credited")
        self.assertEqual(purchase.refunded_amount_cents, 199)
        self.assertTrue(purchase.review_reason)
        self.assertEqual(
            Wallet.objects.get(user=self.user).market_balance, self.initial_balance + 100
        )
        call_command("audit_credits")

    def test_refund_before_completion_is_reviewed_without_granting(self):
        purchase = self.purchase()
        charge = {
            "id": "ch_fake",
            "payment_intent": "pi_" + purchase.pk.hex,
            "livemode": False,
            "amount": 199,
            "currency": "eur",
            "amount_refunded": 199,
        }
        self.sdk.v1.charges.retrieve.return_value = charge
        self.sdk.v1.payment_intents.retrieve.return_value = {
            "metadata": {"purchase_id": str(purchase.pk)}
        }
        self.deliver(event_for(charge, "charge.refunded"))
        payments.apply_session(purchase.pk, paid_session(purchase))
        self.assertFalse(CreditMovement.objects.filter(kind="purchase").exists())

    def test_disabling_new_purchases_still_allows_fulfillment_and_history_result(self):
        purchase = self.purchase()
        self.sdk.v1.checkout.sessions.retrieve.return_value = paid_session(purchase)
        with override_settings(STRIPE_TEST_PAYMENTS_ENABLED=False):
            self.assertEqual(self.post_checkout().status_code, 404)
            self.assertEqual(self.client.get(reverse("credit_shop")).status_code, 404)
            self.assertNotContains(self.client.get(reverse("marketplace")), "Recharger mes crédits")
            self.assertEqual(
                self.deliver(event_for({"id": session_for(purchase)["id"]})).status_code, 200
            )
            self.assertContains(
                self.client.get(reverse("payment_result", args=[purchase.pk])),
                "Les crédits sont disponibles",
            )

    def test_webhook_bypasses_player_middlewares_and_does_not_grant_daily_reward(self):
        other = make_user("nickname@example.invalid")
        other.nickname = ""
        other.save(update_fields=["nickname"])
        self.client.force_login(other)
        other.daily_rewards.all().delete()
        self.assertEqual(self.deliver(event_for({}, "unhandled.event")).status_code, 200)
        self.assertFalse(other.daily_rewards.exists())

    def test_purchase_ledger_constraint_prevents_duplicates_and_wrong_currency(self):
        wallet = self.user.wallet
        CreditMovement.objects.create(
            wallet=wallet, currency="market", kind="purchase", amount=100, reference="stripe:unique"
        )
        for changes in [
            {},
            {"currency": "capsule", "reference": "different"},
            {"amount": -100, "reference": "negative"},
            {"reference": ""},
        ]:
            with (
                self.subTest(changes=changes),
                self.assertRaises(IntegrityError),
                transaction.atomic(),
            ):
                CreditMovement.objects.create(
                    wallet=wallet,
                    **{
                        "currency": "market",
                        "kind": "purchase",
                        "amount": 100,
                        "reference": "stripe:unique",
                        **changes,
                    },
                )


class StripeConfigurationTests(TestCase):
    def test_only_test_keys_and_valid_webhook_secrets_are_accepted(self):
        validate_stripe_settings(False, "", "")
        validate_stripe_settings(True, "sk_test_fake", "whsec_fake")
        for enabled, key, webhook in [
            (True, "", ""),
            (False, "sk_live_fake", ""),
            (True, "sk_test_fake", "bad"),
        ]:
            with self.subTest(key=key), self.assertRaises(ImproperlyConfigured):
                validate_stripe_settings(enabled, key, webhook)
