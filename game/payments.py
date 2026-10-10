"""Stripe test Checkout and exactly-once market-credit fulfillment."""

import logging
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

import stripe
from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from config.payments import validate_stripe_settings

from .models import CreditMovement, PaymentPurchase, StripeWebhookEvent, User, Wallet
from .services import GameError

logger = logging.getLogger(__name__)
OFFERS = {
    "credits_100": {"credits": 100, "amount_cents": 199},
    "credits_300": {"credits": 300, "amount_cents": 499},
    "credits_700": {"credits": 700, "amount_cents": 999},
}


class PaymentUnavailable(GameError):
    pass


def stripe_client():
    validate_stripe_settings(
        settings.STRIPE_TEST_PAYMENTS_ENABLED,
        settings.STRIPE_SECRET_KEY,
        settings.STRIPE_WEBHOOK_SECRET,
    )
    if not settings.STRIPE_SECRET_KEY:
        raise PaymentUnavailable("Les paiements de test sont momentanément indisponibles.")
    return stripe.StripeClient(
        settings.STRIPE_SECRET_KEY,
        http_client=stripe.RequestsClient(timeout=5),
        max_network_retries=1,
    )


def stripe_data(value):
    return value.to_dict() if isinstance(value, stripe.StripeObject) else value


def checkout_url(session):
    parsed = urlparse(session.get("url") or "")
    if parsed.scheme != "https" or parsed.netloc != "checkout.stripe.com":
        raise PaymentUnavailable("La page de paiement de test est indisponible.")
    return session["url"]


@contextmanager
def locked_purchase(purchase_id):
    # Match game mutations and account deletion: user, wallet, then purchase.
    with transaction.atomic():
        user_id = PaymentPurchase.objects.values_list("user_id", flat=True).get(pk=purchase_id)
        user = User.objects.select_for_update().filter(pk=user_id).first() if user_id else None
        wallet = Wallet.objects.select_for_update().filter(user=user).first() if user else None
        purchase = PaymentPurchase.objects.select_for_update().get(pk=purchase_id)
        yield purchase, user, wallet


def review(purchase, reason):
    purchase.review_reason = reason
    if not purchase.credited_at:
        purchase.status = "review"
    purchase.save(update_fields=["status", "review_reason"])
    logger.warning(
        "Stripe test purchase requires review purchase=%s reason=%s", purchase.pk, reason
    )


def apply_session(purchase_id, session):
    """Only call with a session returned by Stripe, never browser input."""
    session = stripe_data(session)
    with locked_purchase(purchase_id) as (purchase, user, wallet):
        session_id = session.get("id", "")
        valid = (
            session.get("livemode") is False
            and session.get("mode") == "payment"
            and session.get("client_reference_id") == str(purchase.pk)
            and session.get("metadata", {}).get("purchase_id") == str(purchase.pk)
            and session.get("amount_total") == purchase.amount_cents
            and session.get("currency") == purchase.currency
            and isinstance(session_id, str)
            and session_id.startswith("cs_test_")
            and purchase.stripe_session_id in (None, session_id)
        )
        if not valid:
            review(purchase, "Session Stripe incohérente avec la commande.")
            return purchase
        purchase.stripe_session_id = session_id
        intent_id = session.get("payment_intent")
        if intent_id:
            if not isinstance(intent_id, str) or purchase.stripe_payment_intent_id not in (
                None,
                intent_id,
            ):
                review(purchase, "Identifiant de paiement incohérent.")
                return purchase
            purchase.stripe_payment_intent_id = intent_id
        if session.get("expires_at"):
            purchase.expires_at = datetime.fromtimestamp(session["expires_at"], UTC)
        purchase.save(update_fields=["stripe_session_id", "stripe_payment_intent_id", "expires_at"])
        if purchase.credited_at or purchase.status == "review":
            return purchase
        if session.get("payment_status") == "paid":
            if session.get("status") != "complete" or not intent_id:
                review(purchase, "Paiement confirmé sans session complète.")
            elif not user or not user.is_active or not user.email_verified or not wallet:
                review(purchase, "Compte indisponible pour attribuer les crédits.")
            elif purchase.refunded_amount_cents:
                review(purchase, "Paiement remboursé avant attribution.")
            else:
                CreditMovement.objects.create(
                    wallet=wallet,
                    currency="market",
                    kind="purchase",
                    amount=purchase.credits,
                    reference=f"stripe:{purchase.pk}",
                )
                wallet.market_balance += purchase.credits
                wallet.save(update_fields=["market_balance"])
                purchase.status = "credited"
                purchase.credited_at = timezone.now()
                purchase.save(update_fields=["status", "credited_at"])
        elif session.get("status") == "expired":
            purchase.status = "expired"
            purchase.save(update_fields=["status"])
        return purchase


def reconcile_purchase(purchase):
    if not purchase.stripe_session_id or purchase.credited_at or purchase.status == "review":
        return purchase
    session = stripe_client().v1.checkout.sessions.retrieve(purchase.stripe_session_id)
    return apply_session(purchase.pk, session)


def open_checkout(user, offer_code, request_id):
    if not settings.STRIPE_TEST_PAYMENTS_ENABLED:
        raise PaymentUnavailable("Les achats de test ne sont pas activés.")
    offer = OFFERS.get(offer_code)
    if offer is None:
        raise GameError("Ce pack de crédits n'existe pas.")
    with transaction.atomic():
        account = User.objects.select_for_update().filter(pk=user.pk).first()
        if not account or not account.is_active or not account.email_verified:
            raise GameError("Vérifie ton email avant de recharger tes crédits.")
        purchase, _ = PaymentPurchase.objects.get_or_create(
            user=account,
            request_id=request_id,
            defaults={"offer_code": offer_code, **offer},
        )
        if purchase.offer_code != offer_code:
            raise GameError("Cette demande correspond déjà à un autre pack.")
    if purchase.status in {"review", "credited"}:
        return purchase, None
    if purchase.stripe_session_id:
        session = stripe_data(
            stripe_client().v1.checkout.sessions.retrieve(purchase.stripe_session_id)
        )
        purchase = apply_session(purchase.pk, session)
    else:
        # Stripe retains idempotency keys for at least 24 hours. Never recreate
        # an uncertain older session after that protection could have expired.
        if purchase.created_at < timezone.now() - timedelta(hours=23):
            with locked_purchase(purchase.pk) as (purchase, _, __):
                review(purchase, "Création de session ancienne à vérifier dans Stripe.")
            return purchase, None
        result_url = settings.SITE_URL + reverse("payment_result", args=[purchase.pk])
        session = stripe_client().v1.checkout.sessions.create(
            {
                "mode": "payment",
                "locale": "fr",
                "payment_method_types": ["card"],
                "client_reference_id": str(purchase.pk),
                "metadata": {"purchase_id": str(purchase.pk)},
                "payment_intent_data": {"metadata": {"purchase_id": str(purchase.pk)}},
                "line_items": [
                    {
                        "price_data": {
                            "currency": purchase.currency,
                            "unit_amount": purchase.amount_cents,
                            "product_data": {"name": f"Lumen · {purchase.credits} crédits (test)"},
                        },
                        "quantity": 1,
                    }
                ],
                "success_url": result_url + "?retour=succes",
                "cancel_url": result_url + "?retour=annulation",
            },
            options={"idempotency_key": f"lumen-test-purchase:{purchase.pk}"},
        )
        session = stripe_data(session)
        purchase = apply_session(purchase.pk, session)
    url = (
        checkout_url(session)
        if purchase.status == "pending" and session.get("status") == "open"
        else None
    )
    return purchase, url


def purchase_id_from_metadata(obj):
    try:
        return uuid.UUID(obj.get("metadata", {}).get("purchase_id", ""))
    except (TypeError, ValueError, AttributeError):
        return None


def process_event(event):
    event = stripe_data(event)
    if event.get("livemode") is not False:
        raise ValueError("Les événements Stripe réels sont refusés.")
    event_id, event_type = event.get("id"), event.get("type")
    if not isinstance(event_id, str) or not isinstance(event_type, str):
        raise ValueError("Événement Stripe invalide.")
    if StripeWebhookEvent.objects.filter(pk=event_id).exists():
        return
    obj = event.get("data", {}).get("object", {})
    session = charge = None
    purchase_id = None
    if event_type in {"checkout.session.completed", "checkout.session.expired"}:
        session = stripe_data(stripe_client().v1.checkout.sessions.retrieve(obj["id"]))
        purchase_id = purchase_id_from_metadata(session)
    elif event_type == "charge.refunded":
        charge = stripe_data(stripe_client().v1.charges.retrieve(obj["id"]))
        if charge.get("livemode") is not False:
            raise ValueError("Remboursement réel refusé.")
        intent = stripe_data(stripe_client().v1.payment_intents.retrieve(charge["payment_intent"]))
        purchase_id = purchase_id_from_metadata(intent)
    if not purchase_id or not PaymentPurchase.objects.filter(pk=purchase_id).exists():
        StripeWebhookEvent.objects.get_or_create(
            event_id=event_id, defaults={"event_type": event_type}
        )
        return
    # Record delivery only when all changes have committed. Failure is retriable.
    with locked_purchase(purchase_id) as (purchase, _, __):
        if StripeWebhookEvent.objects.filter(pk=event_id).exists():
            return
        if session is not None:
            apply_session(purchase_id, session)
        if charge is not None:
            if (
                charge.get("currency") != purchase.currency
                or charge.get("amount") != purchase.amount_cents
                or purchase.stripe_payment_intent_id not in (None, charge["payment_intent"])
            ):
                review(purchase, "Remboursement incohérent avec la commande.")
            else:
                purchase.stripe_payment_intent_id = charge["payment_intent"]
                # Never regress the cumulative amount on out-of-order deliveries.
                purchase.refunded_amount_cents = max(
                    purchase.refunded_amount_cents, charge["amount_refunded"]
                )
                purchase.save(update_fields=["stripe_payment_intent_id", "refunded_amount_cents"])
                review(purchase, "Remboursement Stripe signalé ; crédits inchangés.")
        StripeWebhookEvent.objects.create(
            event_id=event_id, event_type=event_type, purchase_id=purchase_id
        )
