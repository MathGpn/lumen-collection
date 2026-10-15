"""Persistent notifications written in the same transaction as market events."""

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Notification, User


def notify(user_id, event_key, message, section):
    Notification.objects.get_or_create(
        user_id=user_id,
        event_key=event_key,
        defaults={
            "message": message,
            "destination": reverse("trades" if "echange" in section else "auctions") + section,
        },
    )


def trade_updated(trade):
    message = (
        f"Échange {trade.get_status_display().lower()} : "
        f"{trade.offered.name} contre {trade.wanted.name}."
    )
    for user_id in (trade.creator_id, trade.recipient_id):
        notify(user_id, f"trade:{trade.pk}:{trade.status}", message, "#echanges")


def announce_auction(auction, *, ending=False):
    """Broadcast once per event; the market transaction serializes announcements."""
    users = User.objects.filter(is_active=True, email_verified=True)
    if ending:
        event = "ending"
        message = (
            f"Dernières minutes : l’enchère pour {auction.creature.name} "
            "se termine dans 10 minutes ou moins."
        )
    else:
        users = users.exclude(pk=auction.seller_id)
        event = "created"
        message = (
            f"Nouvelle enchère : {auction.creature.name}, "
            f"à partir de {auction.starting_price} crédits."
        )
    Notification.objects.bulk_create(
        [
            Notification(
                user_id=user_id,
                event_key=f"auction:{auction.pk}:{event}",
                message=message,
                destination=reverse("auctions") + "#encheres",
            )
            for user_id in users.values_list("pk", flat=True).iterator()
        ],
        batch_size=500,
        ignore_conflicts=True,
    )


def auction_finished(auction, *, bought_now=False):
    outcome = {"sold": "terminée", "expired": "sans offre", "cancelled": "annulée"}[auction.status]
    message = (
        f"Achat immédiat : {auction.creature.name}"
        if bought_now and auction.status == "sold"
        else f"Enchère {outcome} : {auction.creature.name}"
    )
    if auction.status == "sold":
        message += f" pour {auction.current_bid} crédits"
    for user_id in {auction.seller_id, auction.highest_bidder_id} - {None}:
        notify(
            user_id, f"auction:{auction.pk}:{auction.status}", message + ".", "#historique-encheres"
        )


@login_required
def inbox(request):
    from .market import settle_market

    settle_market()
    page = Paginator(request.user.notifications.all(), 20).get_page(request.GET.get("page"))
    return render(request, "game/notifications.html", {"page": page})


@login_required
def updates(request):
    from .market import settle_market

    settle_market()
    return JsonResponse({"unread": request.user.notifications.filter(read_at__isnull=True).count()})


@login_required
@require_POST
def mark_read(request):
    # Only IDs present in the rendered page are marked; concurrent events remain unread.
    ids = request.POST.getlist("notification")[:20]
    if any(not value.isdecimal() or len(value) > 18 for value in ids):
        return JsonResponse({"error": "Identifiant invalide."}, status=400)
    request.user.notifications.filter(pk__in=ids, read_at__isnull=True).update(
        read_at=timezone.now()
    )
    return redirect("notifications")
