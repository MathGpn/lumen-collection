import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import market
from .market_forms import AuctionForm, BidForm, PartnerForm, TradeForm
from .models import Auction, DailyReward, OwnedCreature, ShopPurchase, TradeOffer, User
from .services import GameError, buy_capsule, claim_market_mission
from .social import record_social
from .views import limited, too_many


def active_partner(user, value):
    try:
        pk = int(value)
    except (ValueError, TypeError):
        return None
    return (
        User.objects.filter(pk=pk, is_active=True, email_verified=True).exclude(pk=user.pk).first()
    )


def auction_context(request, *, auction_form=None):
    auction_query = Auction.objects.filter(status="active", seller__is_active=True).select_related(
        "creature", "seller", "highest_bidder"
    )
    rarity = request.GET.get("rarete", "")
    if rarity in market.SHOP_PRICES:
        auction_query = auction_query.filter(creature__rarity=rarity)
    page = Paginator(auction_query, 20).get_page(request.GET.get("page"))
    owned = set(request.user.collection.values_list("creature_id", flat=True))
    for auction in page:
        auction.missing = auction.creature_id not in owned
        auction.minimum = auction.current_bid + 1 if auction.current_bid else auction.starting_price
        auction.bid_maximum = (
            min(market.MAX_BID, auction.buy_now_price - 1)
            if auction.buy_now_price
            else market.MAX_BID
        )
        auction.at_limit = auction.minimum > auction.bid_maximum
    return {
        "server_time": timezone.now().isoformat(),
        "auction_form": auction_form or AuctionForm(request.user),
        "auction_page": page,
        "selected_rarity": rarity,
        "auction_history": Paginator(
            Auction.objects.exclude(status="active")
            .select_related("creature", "seller", "highest_bidder")
            .order_by("-ends_at", "-pk"),
            20,
        ).get_page(request.GET.get("history_page")),
    }


def trade_context(request, *, trade_form=None, partner=None):
    partner = partner or active_partner(request.user, request.GET.get("player"))
    partner_form = PartnerForm(request.user, initial={"player": partner.pk if partner else None})
    if trade_form is None:
        trade_form = TradeForm(
            request.user,
            partner,
            initial={"offered": request.GET.get("offered"), "wanted": request.GET.get("wanted")},
        )
    query = TradeOffer.objects.filter(
        Q(creator=request.user) | Q(recipient=request.user)
    ).select_related("creator", "recipient", "offered", "wanted")
    return {
        "partner": partner,
        "partner_form": partner_form,
        "trade_form": trade_form,
        "trade_suggestions": trade_form.suggestions,
        "duplicates": market.duplicate_cards(request.user),
        "compatible_players": market.compatible_players(request.user),
        "trades": Paginator(query.filter(status="pending"), 20).get_page(
            request.GET.get("trade_page")
        ),
        "trade_history": Paginator(query.exclude(status="pending"), 20).get_page(
            request.GET.get("history_page")
        ),
    }


@login_required
def marketplace(request):
    market.settle_market()
    try:
        offers = market.daily_offers()
    except GameError as exc:
        offers = []
        messages.error(request, str(exc))
    purchased = set(
        ShopPurchase.objects.filter(user=request.user, offer__in=offers).values_list(
            "offer_id", flat=True
        )
    )
    owned = set(
        OwnedCreature.objects.filter(user=request.user, count__gt=0).values_list(
            "creature_id", flat=True
        )
    )
    for offer in offers:
        offer.missing = offer.creature_id not in owned
        offer.purchased = offer.pk in purchased
        offer.can_buy = request.user.wallet.market_balance >= offer.price
    return render(
        request, "game/marketplace.html", {"offers": offers, "capsule_request_id": uuid.uuid4()}
    )


@login_required
def auctions(request):
    market.settle_market()
    return render(request, "game/auctions.html", auction_context(request))


@login_required
def trades(request):
    market.settle_market()
    return render(request, "game/trades.html", trade_context(request))


@login_required
@require_POST
def capsule_buy(request, capsule_type):
    if limited(request, "capsule-shop", 15, 60, request.user.pk):
        return too_many()
    try:
        request_id = uuid.UUID(request.POST.get("request_id", ""))
        _, created = buy_capsule(request.user, capsule_type, request_id)
        messages.success(
            request,
            "Ta capsule est disponible dans Explorer !"
            if created
            else "Cet achat est déjà enregistré.",
        )
    except (ValueError, TypeError, AttributeError):
        messages.error(request, "Identifiant d'achat invalide. Recharge la page.")
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect("marketplace")


@login_required
@require_POST
def daily_reward_reveal(request, reward_id):
    changed = DailyReward.objects.filter(
        pk=reward_id, user=request.user, revealed_at__isnull=True
    ).update(revealed_at=timezone.now())
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"revealed": bool(changed)})
    return redirect("play")


@login_required
@require_POST
def shop_buy(request, offer_id):
    if limited(request, "shop", 15, 60, request.user.pk):
        return too_many()
    try:
        bought = market.buy_daily_offer(request.user, offer_id)
        messages.success(
            request,
            "Le Lumen du jour rejoint ta collection !"
            if bought
            else "Tu as déjà acheté le Lumen du jour.",
        )
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect("marketplace")


@login_required
@require_POST
def trade_create(request):
    if limited(request, "trade", 15, 60, request.user.pk):
        return too_many()
    partner = active_partner(request.user, request.POST.get("recipient"))
    form = TradeForm(request.user, partner, request.POST)
    if form.is_valid() and partner:
        try:
            market.create_trade(
                request.user,
                partner.pk,
                form.cleaned_data["offered"].pk,
                form.cleaned_data["wanted"].pk,
                form.cleaned_data["request_id"],
            )
            messages.success(
                request, "Ta proposition d'échange est envoyée. Le doublon est réservé."
            )
            return redirect("trades")
        except GameError as exc:
            form.add_error(None, str(exc))
    return render(
        request, "game/trades.html", trade_context(request, trade_form=form, partner=partner)
    )


@login_required
@require_POST
def trade_respond(request, trade_id, action):
    if limited(request, "trade", 20, 60, request.user.pk):
        return too_many()
    try:
        changed = market.respond_trade(request.user, trade_id, action)
        messages.success(
            request, "Échange mis à jour." if changed else "Cet échange est déjà terminé."
        )
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect("trades")


@login_required
@require_POST
def auction_create(request):
    if limited(request, "auction", 15, 60, request.user.pk):
        return too_many()
    form = AuctionForm(request.user, request.POST)
    if form.is_valid():
        try:
            market.create_auction(
                request.user,
                form.cleaned_data["creature"].pk,
                form.cleaned_data["price"],
                form.cleaned_data["request_id"],
                buy_now_price=form.cleaned_data["buy_now_price"],
            )
            messages.success(request, "Ton enchère est ouverte pour 24 heures.")
            return redirect("auctions")
        except GameError as exc:
            form.add_error(None, str(exc))
    return render(request, "game/auctions.html", auction_context(request, auction_form=form))


@login_required
@require_POST
def auction_bid(request, auction_id):
    if limited(request, "bid", 30, 60, request.user.pk):
        return too_many()
    form = BidForm(request.POST)
    if form.is_valid():
        try:
            changed = market.bid_on_auction(request.user, auction_id, form.cleaned_data["amount"])
            messages.success(
                request,
                "Ton offre est enregistrée et tes crédits sont réservés."
                if changed
                else "Cette enchère vient de se terminer.",
            )
        except GameError as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "Indique une offre entre 1 et 10 000 crédits.")
    return redirect("auctions")


@login_required
@require_POST
def auction_cancel(request, auction_id):
    if limited(request, "auction", 15, 60, request.user.pk):
        return too_many()
    try:
        market.cancel_auction(request.user, auction_id)
        messages.success(request, "L'enchère est terminée ou annulée.")
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect("auctions")


@login_required
@require_POST
def auction_buy_now(request, auction_id):
    if limited(request, "buy-now", 15, 60, request.user.pk):
        return too_many()
    try:
        changed = market.buy_now(request.user, auction_id)
        messages.success(
            request,
            "Le Lumen rejoint ta collection !" if changed else "Cette annonce est déjà terminée.",
        )
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect("auctions")


@login_required
@require_POST
def social_action(request, player_id, kind):
    if limited(request, "social", 40, 60, request.user.pk):
        return too_many()
    try:
        created = record_social(request.user, player_id, kind, request.POST.get("message", ""))
    except GameError as exc:
        if request.headers.get("Accept") == "application/json":
            return JsonResponse({"error": str(exc)}, status=409)
        messages.error(request, str(exc))
    else:
        if request.headers.get("Accept") == "application/json":
            return JsonResponse({"recorded": True})
        messages.success(
            request,
            (
                "Ton encouragement est envoyé !"
                if kind == "encourage"
                else "Ta visite est enregistrée."
            )
            if created
            else "Cette action est déjà enregistrée aujourd'hui.",
        )
    return redirect("player_refuge", player_id=player_id)


@login_required
@require_POST
def market_mission_reward(request):
    if limited(request, "market-mission", 10, 60, request.user.pk):
        return too_many()
    try:
        granted = claim_market_mission(request.user)
        messages.success(
            request,
            "Mission accomplie : 5 crédits reçus !"
            if granted
            else "Mission déjà récompensée aujourd'hui.",
        )
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect("marketplace")
