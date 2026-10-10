import logging
import uuid
from decimal import Decimal

import stripe
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from config.payments import validate_stripe_settings

from . import payments
from .models import PaymentPurchase
from .services import GameError
from .views import limited, too_many

logger = logging.getLogger(__name__)


@login_required
@require_GET
def credit_shop(request):
    if not settings.STRIPE_TEST_PAYMENTS_ENABLED:
        return HttpResponse("Les achats de test ne sont pas activés.", status=404)
    offers = [
        {"code": code, **offer, "price_euros": Decimal(offer["amount_cents"]) / 100}
        for code, offer in payments.OFFERS.items()
    ]
    history = Paginator(request.user.payment_purchases.all(), 10).get_page(request.GET.get("page"))
    return render(
        request,
        "game/credit_shop.html",
        {
            "offers": offers,
            "purchase_request_id": uuid.uuid4(),
            "history": history,
        },
    )


@login_required
@require_POST
def checkout(request):
    if not settings.STRIPE_TEST_PAYMENTS_ENABLED:
        return HttpResponse("Les achats de test ne sont pas activés.", status=404)
    if not request.user.email_verified:
        return HttpResponse("Vérifie ton email avant de recharger tes crédits.", status=403)
    if limited(request, "stripe-checkout", 10, 60, request.user.pk):
        return too_many()
    try:
        request_id = uuid.UUID(request.POST.get("request_id", ""))
    except (ValueError, TypeError, AttributeError):
        return HttpResponse("Identifiant d'achat invalide. Recharge la page.", status=400)
    try:
        purchase, url = payments.open_checkout(
            request.user, request.POST.get("offer_code"), request_id
        )
    except GameError as exc:
        messages.error(request, str(exc))
    except stripe.StripeError:
        logger.warning("Stripe test Checkout unavailable")
        messages.error(request, "Stripe est indisponible. Tu peux réessayer le même achat.")
    else:
        if url:
            response = HttpResponse(status=303)
            response["Location"] = url
            return response
        return redirect("payment_result", purchase_id=purchase.pk)
    purchase = PaymentPurchase.objects.filter(user=request.user, request_id=request_id).first()
    return (
        redirect("payment_result", purchase_id=purchase.pk) if purchase else redirect("credit_shop")
    )


@login_required
@require_GET
def payment_result(request, purchase_id):
    purchase = get_object_or_404(PaymentPurchase, pk=purchase_id, user=request.user)
    if limited(request, "stripe-result", 30, 60, request.user.pk):
        return too_many()
    try:
        purchase = payments.reconcile_purchase(purchase)
    except (payments.PaymentUnavailable, stripe.StripeError):
        messages.info(request, "La confirmation est en attente. Tu peux vérifier à nouveau.")
    return render(
        request,
        "game/payment_result.html",
        {
            "purchase": purchase,
            "cancelled_return": request.GET.get("retour") == "annulation",
        },
    )


@login_required
@require_GET
def payment_status(request, purchase_id):
    purchase = get_object_or_404(PaymentPurchase, pk=purchase_id, user=request.user)
    return JsonResponse(
        {
            "status": purchase.status,
            "credits": purchase.credits,
            "market_balance": request.user.wallet.market_balance,
        }
    )


@csrf_exempt
@require_POST
def stripe_webhook(request):
    if len(request.body) > 256 * 1024:
        return HttpResponse(status=413)
    if not settings.STRIPE_SECRET_KEY or not settings.STRIPE_WEBHOOK_SECRET:
        return HttpResponse(status=503)
    validate_stripe_settings(
        settings.STRIPE_TEST_PAYMENTS_ENABLED,
        settings.STRIPE_SECRET_KEY,
        settings.STRIPE_WEBHOOK_SECRET,
    )
    try:
        event = stripe.Webhook.construct_event(
            request.body,
            request.headers.get("Stripe-Signature", ""),
            settings.STRIPE_WEBHOOK_SECRET,
        )
        payments.process_event(event)
    except (ValueError, KeyError, TypeError, stripe.SignatureVerificationError):
        return HttpResponse(status=400)
    except Exception:
        # No payload, provider response or credentials in application logs.
        logger.error("Stripe test webhook processing unavailable")
        return HttpResponse(status=503)
    return HttpResponse(status=200)
