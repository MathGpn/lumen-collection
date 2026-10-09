from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import market
from .catalog import RARITIES
from .market_forms import AuctionForm, BidForm, PartnerForm, SaleForm, TradeForm
from .models import Auction, FixedSale, ShopPurchase, TradeOffer, User
from .services import GameError, claim_market_mission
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


def market_context(request, *, trade_form=None, auction_form=None, sale_form=None, partner=None):
    partner = partner or active_partner(request.user, request.GET.get("player"))
    offer = None
    try:
        offer = market.daily_offer()
    except GameError:
        pass
    partner_form = PartnerForm(request.user, initial={"player": partner.pk if partner else None})
    if trade_form is None:
        trade_form = TradeForm(
            request.user,
            partner,
            initial={"offered": request.GET.get("offered"), "wanted": request.GET.get("wanted")},
        )
    auction_query = Auction.objects.filter(status="active", seller__is_active=True).select_related(
        "creature", "seller", "highest_bidder"
    )
    rarity = request.GET.get("rarete", "")
    if rarity in market.SHOP_PRICES:
        auction_query = auction_query.filter(creature__rarity=rarity)
    page = Paginator(auction_query, 20).get_page(request.GET.get("page"))
    for auction in page:
        auction.minimum = auction.current_bid + 1 if auction.current_bid else auction.starting_price
        auction.bid_maximum = (
            min(market.MAX_BID, auction.buy_now_price - 1)
            if auction.buy_now_price
            else market.MAX_BID
        )
        auction.at_limit = auction.minimum > auction.bid_maximum
    trades = Paginator(
        TradeOffer.objects.filter(
            Q(creator=request.user) | Q(recipient=request.user)
        ).select_related("creator", "recipient", "offered", "wanted"),
        20,
    ).get_page(request.GET.get("trade_page"))
    return {
        "sale_form": sale_form or SaleForm(request.user),
        "sale_page": Paginator(
            FixedSale.objects.filter(status="active", seller__is_active=True).select_related(
                "seller", "creature"
            ),
            20,
        ).get_page(request.GET.get("sale_page")),
        "offer": offer,
        "purchased": bool(
            offer and ShopPurchase.objects.filter(user=request.user, offer=offer).exists()
        ),
        "can_buy": bool(offer and request.user.wallet.market_balance >= offer.price),
        "duplicates": market.duplicate_cards(request.user),
        "compatible_players": market.compatible_players(request.user),
        "partner": partner,
        "partner_form": partner_form,
        "trade_form": trade_form,
        "trade_suggestions": trade_form.suggestions,
        "auction_form": auction_form or AuctionForm(request.user),
        "trades": trades,
        "auction_page": page,
        "auction_history": Paginator(
            Auction.objects.exclude(status="active")
            .select_related("creature", "seller", "highest_bidder")
            .order_by("-ends_at", "-pk"),
            20,
        ).get_page(request.GET.get("history_page")),
        "selected_rarity": rarity,
        "prices": market.SHOP_PRICES,
        "shop_prices": [(key, label, market.SHOP_PRICES[key]) for key, label, _ in RARITIES],
        "now": timezone.now(),
    }


@login_required
def marketplace(request):
    market.settle_market()
    return render(request, "game/marketplace.html", market_context(request))


@login_required
@require_POST
def sale_create(request):
    if limited(request, "sale", 15, 60, request.user.pk):
        return too_many()
    form = SaleForm(request.user, request.POST)
    if form.is_valid():
        try:
            market.create_sale(
                request.user,
                form.cleaned_data["creature"].pk,
                form.cleaned_data["price"],
                form.cleaned_data["request_id"],
            )
        except GameError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, "Ton doublon est en vente au prix choisi.")
            return redirect("marketplace")
    return render(request, "game/marketplace.html", market_context(request, sale_form=form))


@login_required
@require_POST
def sale_action(request, sale_id, action):
    if limited(request, "sale", 15, 60, request.user.pk):
        return too_many()
    try:
        if action == "buy":
            changed = market.buy_sale(request.user, sale_id)
        elif action == "cancel":
            changed = market.cancel_sale(request.user, sale_id)
        else:
            raise GameError("Action inconnue.")
        messages.success(
            request, "Vente mise à jour." if changed else "Cette vente est déjà terminée."
        )
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect("marketplace")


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
            return redirect("marketplace")
        except GameError as exc:
            form.add_error(None, str(exc))
    return render(
        request, "game/marketplace.html", market_context(request, trade_form=form, partner=partner)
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
    return redirect("marketplace")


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
            return redirect("marketplace")
        except GameError as exc:
            form.add_error(None, str(exc))
    return render(request, "game/marketplace.html", market_context(request, auction_form=form))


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
    return redirect("marketplace")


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
    return redirect("marketplace")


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
    return redirect("marketplace")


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
