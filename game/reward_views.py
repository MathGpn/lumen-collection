import uuid
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from . import market
from .gameplay import objective_cards
from .models import Auction
from .rewards import open_weekly, reveal_weekly, week_start
from .services import GameError, game_state
from .views import limited, too_many


def serialize_draw(draw):
    creature = draw.creature
    return {
        "id": draw.pk,
        "name": creature.name,
        "rarity": creature.rarity,
        "rarity_label": creature.get_rarity_display(),
        "description": creature.description,
        "image": static(creature.image_path),
        "new": draw.was_new,
    }


def serialize_weekly(opening):
    return {
        "week": opening.week.isoformat(),
        "revealed_count": opening.revealed_count,
        "reveal_url": reverse("weekly_reveal", args=[opening.pk]),
        "results": [serialize_draw(draw) for draw in opening.ordered_draws]
        if opening.revealed_count < 5
        else [],
    }


@login_required
@require_POST
def weekly_reveal(request, opening_id):
    try:
        position = int(request.POST.get("position", ""))
        if not 1 <= position <= 5:
            raise ValueError
        opening = reveal_weekly(request.user, opening_id, position)
    except (ValueError, TypeError):
        return JsonResponse({"error": "Position invalide."}, status=400)
    except GameError as exc:
        return JsonResponse({"error": str(exc)}, status=409)
    return JsonResponse({"revealed_count": opening.revealed_count})


@login_required
@require_POST
def weekly_open(request):
    if limited(request, "weekly", 10, 60, request.user.pk):
        return too_many()
    try:
        opening = open_weekly(request.user, uuid.UUID(request.POST.get("request_id", "")))
    except (ValueError, TypeError, AttributeError):
        error = "Identifiant invalide. Recharge la page."
    except GameError as exc:
        error = str(exc)
    else:
        if request.headers.get("Accept") == "application/json":
            return JsonResponse(
                {
                    **serialize_weekly(opening),
                    "current_week": week_start().isoformat(),
                    "next_request_id": str(uuid.uuid4()),
                    **game_state(request.user),
                    "discovered": request.user.collection.count(),
                    "total_draws": request.user.draws.count(),
                    "objectives_ready": sum(i["ready"] for i in objective_cards(request.user)),
                }
            )
        # Without JavaScript the collection is the reveal; do not resume animations later.
        reveal_weekly(request.user, opening.pk, 5, complete=True)
        messages.success(request, "Les cinq Lumens de la semaine ont rejoint ta collection !")
        return redirect("play")
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"error": error}, status=409)
    messages.error(request, error)
    return redirect("play")


@login_required
@require_POST
def quick_sale(request, creature_id):
    if limited(request, "quick-sale", 20, 60, request.user.pk):
        return too_many()
    try:
        sale = market.quick_sell(
            request.user,
            creature_id,
            int(request.POST.get("quantity", "")),
            uuid.UUID(request.POST.get("request_id", "")),
        )
        messages.success(
            request,
            f"{sale.quantity} doublon(s) vendu(s) : +{sale.quantity * sale.unit_price} crédits.",
        )
    except (ValueError, TypeError, AttributeError):
        messages.error(request, "Choisis une quantité valide et recharge la page si nécessaire.")
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect(
        "/collection/?"
        + urlencode(
            {"q": request.POST.get("q", "")[:60], "rarete": request.POST.get("rarete", "")[:12]}
        )
    )


@login_required
@require_GET
def auction_updates(request):
    try:
        ids = [int(i) for i in request.GET.get("ids", "").split(",") if i]
        if len(ids) > 20 or any(i < 1 or i > 9223372036854775807 for i in ids):
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "Identifiants invalides."}, status=400)
    market.settle_market()
    auctions = Auction.objects.filter(pk__in=ids, seller__is_active=True).select_related(
        "highest_bidder"
    )
    return JsonResponse(
        {
            "server_time": timezone.now().isoformat(),
            "auctions": [
                {
                    "id": a.pk,
                    "status": a.status,
                    "label": a.get_status_display(),
                    "ends_at": a.ends_at.isoformat(),
                    "price": a.current_bid or a.starting_price,
                    "minimum": a.current_bid + 1 if a.current_bid else a.starting_price,
                    "bid_maximum": min(market.MAX_BID, a.buy_now_price - 1)
                    if a.buy_now_price
                    else market.MAX_BID,
                    "bidder": a.highest_bidder.display_name if a.highest_bidder_id else "",
                    "leading": a.highest_bidder_id == request.user.pk,
                }
                for a in auctions
            ],
            "market_balance": request.user.wallet.market_balance,
        }
    )
