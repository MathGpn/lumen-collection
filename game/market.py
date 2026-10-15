"""Virtual-credit purchases and duplicate-only exchanges, all settled atomically."""

import secrets
from datetime import timedelta
from heapq import nsmallest
from itertools import product

from django.db import transaction
from django.db.models import Count, F, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce, Least
from django.utils import timezone

from .catalog import RARITIES
from .models import (
    Auction,
    Creature,
    CreditMovement,
    DailyOffer,
    FixedSale,
    MarketGate,
    OwnedCreature,
    QuickSale,
    ShopPurchase,
    TradeOffer,
    User,
    Wallet,
)
from .notifications import announce_auction, auction_finished, notify, trade_updated
from .services import GameError

SHOP_PRICES = {
    "common": 3,
    "uncommon": 6,
    "rare": 12,
    "epic": 25,
    "legendary": 60,
    "superlegend": 120,
}
MAX_BID = 10000


def lock_market():
    MarketGate.objects.get_or_create(pk=1)
    return MarketGate.objects.select_for_update().get(pk=1)


def lock_accounts(ids, *, require_verified=True):
    ids = set(ids)
    accounts = list(User.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
    if len(accounts) != len(ids):
        raise GameError("Un de ces comptes n'existe plus.")
    if require_verified and any(not u.is_active or not u.email_verified for u in accounts):
        raise GameError("Les participants doivent avoir un compte actif et un email vérifié.")
    return {
        w.user_id: w
        for w in Wallet.objects.select_for_update().filter(user_id__in=ids).order_by("user_id")
    }


def available_duplicates(
    user_id, creature_id, *, exclude_trade=None, exclude_auction=None, exclude_sale=None
):
    owned = OwnedCreature.objects.filter(user_id=user_id, creature_id=creature_id).first()
    if not owned:
        return 0
    trades = TradeOffer.objects.filter(
        creator_id=user_id, offered_id=creature_id, status="pending", expires_at__gt=timezone.now()
    )
    auctions = Auction.objects.filter(seller_id=user_id, creature_id=creature_id, status="active")
    sales = FixedSale.objects.filter(seller_id=user_id, creature_id=creature_id, status="active")
    if exclude_sale:
        sales = sales.exclude(pk=exclude_sale)
    if exclude_trade:
        trades = trades.exclude(pk=exclude_trade)
    if exclude_auction:
        auctions = auctions.exclude(pk=exclude_auction)
    return max(0, owned.count - 1 - trades.count() - auctions.count() - sales.count())


def duplicate_cards(user):
    cards = list(
        user.collection.select_related("creature").filter(count__gte=2).order_by("creature__number")
    )
    trade_counts = dict(
        TradeOffer.objects.filter(creator=user, status="pending", expires_at__gt=timezone.now())
        .values("offered_id")
        .annotate(total=Count("pk"))
        .values_list("offered_id", "total")
    )
    auction_counts = dict(
        Auction.objects.filter(seller=user, status="active")
        .values("creature_id")
        .annotate(total=Count("pk"))
        .values_list("creature_id", "total")
    )
    sale_counts = dict(
        FixedSale.objects.filter(seller=user, status="active")
        .values("creature_id")
        .annotate(total=Count("pk"))
        .values_list("creature_id", "total")
    )
    for card in cards:
        card.available = max(
            0,
            card.count
            - 1
            - trade_counts.get(card.creature_id, 0)
            - auction_counts.get(card.creature_id, 0)
            - sale_counts.get(card.creature_id, 0),
        )
    return [card for card in cards if card.available]


def compatible_players(user, limit=6):
    """Find partners with available duplicates missing from both collections in five queries."""
    if not user.is_active or not user.email_verified:
        return []
    offered_ids = [card.creature_id for card in duplicate_cards(user)]
    if not offered_ids:
        return []
    owned_ids = OwnedCreature.objects.filter(user=user).values("creature_id")
    trades = (
        TradeOffer.objects.filter(
            creator_id=OuterRef("user_id"),
            offered_id=OuterRef("creature_id"),
            status="pending",
            expires_at__gt=timezone.now(),
        )
        .order_by()
        .values("creator_id")
        .annotate(total=Count("pk"))
        .values("total")
    )
    auctions = (
        Auction.objects.filter(
            seller_id=OuterRef("user_id"), creature_id=OuterRef("creature_id"), status="active"
        )
        .order_by()
        .values("seller_id")
        .annotate(total=Count("pk"))
        .values("total")
    )
    sales = (
        FixedSale.objects.filter(
            seller_id=OuterRef("user_id"), creature_id=OuterRef("creature_id"), status="active"
        )
        .order_by()
        .values("seller_id")
        .annotate(total=Count("pk"))
        .values("total")
    )
    wanted = (
        OwnedCreature.objects.filter(user_id=OuterRef("pk"), count__gte=2)
        .exclude(creature_id__in=owned_ids)
        .annotate(
            available=F("count")
            - 1
            - Coalesce(Subquery(trades), 0)
            - Coalesce(Subquery(auctions), 0)
            - Coalesce(Subquery(sales), 0)
        )
        .filter(available__gt=0)
        .order_by()
        .values("user_id")
        .annotate(total=Count("pk"))
        .values("total")
    )
    already_owned = (
        OwnedCreature.objects.filter(user_id=OuterRef("pk"), creature_id__in=offered_ids)
        .order_by()
        .values("user_id")
        .annotate(total=Count("pk"))
        .values("total")
    )
    return list(
        User.objects.filter(is_active=True, email_verified=True)
        .exclude(pk=user.pk)
        .annotate(
            receive_count=Coalesce(Subquery(wanted), 0),
            give_count=Value(len(offered_ids)) - Coalesce(Subquery(already_owned), 0),
        )
        .filter(receive_count__gt=0, give_count__gt=0)
        .annotate(
            match_count=Least("receive_count", "give_count"),
            total_matches=F("receive_count") + F("give_count"),
        )
        .order_by("-match_count", "-total_matches", "pk")[:limit]
    )


def suggested_trades(offered, wanted, limit=6):
    """Rank mutually useful pairs by rarity proximity, then catalogue number."""
    rarity_order = {key: index for index, (key, _, _) in enumerate(RARITIES)}
    pairs = nsmallest(
        limit,
        product(offered, wanted),
        key=lambda pair: (
            abs(rarity_order[pair[0].rarity] - rarity_order[pair[1].rarity]),
            pair[0].number,
            pair[1].number,
        ),
    )
    return [{"offered": give, "wanted": receive} for give, receive in pairs]


def credit(wallet, kind, amount, reference):
    if wallet.market_balance + amount < 0:
        raise GameError("Tu n'as pas assez de crédits virtuels.")
    CreditMovement.objects.create(
        wallet=wallet, kind=kind, amount=amount, reference=reference, currency="market"
    )
    wallet.market_balance += amount
    wallet.save(update_fields=["market_balance"])


def add_copy(user_id, creature_id):
    owned, created = OwnedCreature.objects.get_or_create(user_id=user_id, creature_id=creature_id)
    if not created:
        owned.count += 1
        owned.save(update_fields=["count"])
    return owned


def remove_duplicate(user_id, creature_id):
    owned = OwnedCreature.objects.get(user_id=user_id, creature_id=creature_id)
    if owned.count < 2:
        raise GameError("Tu dois conserver au moins un exemplaire de chaque Lumen.")
    owned.count -= 1
    if owned.appearance == "starlight" and owned.count < 4:
        owned.appearance = "glow" if owned.count >= 2 else "natural"
    if owned.appearance == "glow" and owned.count < 2:
        owned.appearance = "natural"
    owned.save(update_fields=["count", "appearance"])


@transaction.atomic
def daily_offers():
    lock_market()
    today = timezone.localdate()
    offers = []
    for rarity, _, _ in RARITIES:
        offer = (
            DailyOffer.objects.select_related("creature").filter(day=today, rarity=rarity).first()
        )
        if not offer:
            candidates = list(Creature.objects.filter(rarity=rarity))
            if not candidates:
                raise GameError("La boutique est temporairement indisponible.")
            offer = DailyOffer.objects.create(
                day=today,
                rarity=rarity,
                creature=secrets.choice(candidates),
                price=SHOP_PRICES[rarity],
            )
        offers.append(offer)
    return offers


@transaction.atomic
def buy_daily_offer(user, offer_id):
    lock_market()
    wallets = lock_accounts([user.pk])
    offer = DailyOffer.objects.filter(pk=offer_id, day=timezone.localdate()).first()
    if not offer:
        raise GameError("Cette offre a expiré. Découvre le Lumen du jour.")
    if ShopPurchase.objects.filter(user=user, offer=offer).exists():
        return False
    credit(wallets[user.pk], "shop", -offer.price, f"shop:{offer.pk}")
    add_copy(user.pk, offer.creature_id)
    ShopPurchase.objects.create(user=user, offer=offer)
    return True


@transaction.atomic
def create_trade(user, recipient_id, offered_id, wanted_id, request_id=None):
    lock_market()
    if request_id and (
        existing := TradeOffer.objects.filter(creator=user, request_id=request_id).first()
    ):
        return existing
    if user.pk == recipient_id or offered_id == wanted_id:
        raise GameError("Choisis un autre joueur et deux Lumens différents.")
    lock_accounts([user.pk, recipient_id])
    if available_duplicates(user.pk, offered_id) < 1:
        raise GameError("Ce Lumen n'a aucun doublon disponible.")
    if available_duplicates(recipient_id, wanted_id) < 1:
        raise GameError("Ce joueur n'a aucun doublon disponible de ce Lumen.")
    data = {"request_id": request_id} if request_id else {}
    trade = TradeOffer.objects.create(
        creator=user,
        recipient_id=recipient_id,
        offered_id=offered_id,
        wanted_id=wanted_id,
        expires_at=timezone.now() + timedelta(hours=48),
        **data,
    )
    notify(
        recipient_id,
        f"trade:{trade.pk}:pending",
        f"{user.display_name} propose un échange : "
        f"{trade.offered.name} contre {trade.wanted.name}.",
        "#echanges",
    )
    return trade


@transaction.atomic
def respond_trade(user, trade_id, action):
    lock_market()
    trade = TradeOffer.objects.filter(pk=trade_id).first()
    if not trade or user.pk not in {trade.creator_id, trade.recipient_id}:
        raise GameError("Cet échange n'est pas accessible.")
    lock_accounts([trade.creator_id, trade.recipient_id], require_verified=action == "accept")
    if action != "accept":
        lock_accounts([user.pk])
    if trade.status != "pending":
        return False
    if trade.expires_at <= timezone.now():
        trade.status = "expired"
        trade.save(update_fields=["status"])
        trade_updated(trade)
        return False
    if action == "accept" and user.pk == trade.recipient_id:
        if available_duplicates(trade.creator_id, trade.offered_id, exclude_trade=trade.pk) < 1:
            raise GameError("Le doublon proposé n'est plus disponible.")
        if available_duplicates(trade.recipient_id, trade.wanted_id) < 1:
            raise GameError("Tu n'as plus de doublon disponible pour cet échange.")
        remove_duplicate(trade.creator_id, trade.offered_id)
        remove_duplicate(trade.recipient_id, trade.wanted_id)
        add_copy(trade.creator_id, trade.wanted_id)
        add_copy(trade.recipient_id, trade.offered_id)
        trade.status = "accepted"
    elif action == "decline" and user.pk == trade.recipient_id:
        trade.status = "declined"
    elif action == "cancel" and user.pk == trade.creator_id:
        trade.status = "cancelled"
    else:
        raise GameError("Cette action n'est pas autorisée.")
    trade.save(update_fields=["status"])
    trade_updated(trade)
    return True


@transaction.atomic
def create_auction(user, creature_id, starting_price, request_id=None, *, buy_now_price=None):
    lock_market()
    lock_accounts([user.pk])
    if request_id and (
        existing := Auction.objects.filter(seller=user, request_id=request_id).first()
    ):
        return existing
    if not 1 <= starting_price <= MAX_BID:
        raise GameError("Le prix de départ doit être compris entre 1 et 10 000 crédits.")
    if buy_now_price is not None and not starting_price <= buy_now_price <= MAX_BID:
        raise GameError(
            "Le prix d'achat immédiat doit être entre le prix de départ et 10 000 crédits."
        )
    if available_duplicates(user.pk, creature_id) < 1:
        raise GameError("Seul un doublon disponible peut être mis aux enchères.")
    data = {"request_id": request_id} if request_id else {}
    auction = Auction.objects.create(
        seller=user,
        creature_id=creature_id,
        starting_price=starting_price,
        buy_now_price=buy_now_price,
        ends_at=timezone.now() + timedelta(hours=24),
        **data,
    )
    announce_auction(auction)
    return auction


def refund_bid(auction, wallets):
    if auction.highest_bidder_id and auction.current_bid:
        credit(
            wallets[auction.highest_bidder_id],
            "refund",
            auction.current_bid,
            f"auction:{auction.pk}:bid:{auction.bid_version}",
        )


def finish_auction(auction, *, bought_now=False):
    ids = [auction.seller_id]
    if auction.highest_bidder_id:
        ids.append(auction.highest_bidder_id)
    wallets = lock_accounts(ids, require_verified=False)
    if not auction.highest_bidder_id:
        auction.status = "expired"
    elif (
        not User.objects.filter(pk__in=ids, is_active=True, email_verified=True).count() == 2
        or available_duplicates(auction.seller_id, auction.creature_id, exclude_auction=auction.pk)
        < 1
    ):
        refund_bid(auction, wallets)
        auction.status = "cancelled"
    else:
        remove_duplicate(auction.seller_id, auction.creature_id)
        add_copy(auction.highest_bidder_id, auction.creature_id)
        credit(wallets[auction.seller_id], "sale", auction.current_bid, f"auction:{auction.pk}")
        auction.status = "sold"
    auction.save(update_fields=["status"])
    auction_finished(auction, bought_now=bought_now)


@transaction.atomic
def bid_on_auction(user, auction_id, amount):
    lock_market()
    auction = Auction.objects.filter(pk=auction_id).first()
    if not auction:
        raise GameError("Cette enchère n'existe plus.")
    if auction.status != "active":
        raise GameError("Cette enchère est terminée.")
    if auction.ends_at <= timezone.now():
        finish_auction(auction)
        return False
    if user.pk == auction.seller_id:
        raise GameError("Tu ne peux pas enchérir sur ton propre Lumen.")
    ids = [user.pk, auction.seller_id]
    if auction.highest_bidder_id:
        ids.append(auction.highest_bidder_id)
    wallets = lock_accounts(ids)
    minimum = auction.current_bid + 1 if auction.current_bid else auction.starting_price
    if not minimum <= amount <= MAX_BID:
        raise GameError(f"L'offre doit être comprise entre {minimum} et 10 000 crédits.")
    if auction.buy_now_price is not None and amount >= auction.buy_now_price:
        raise GameError("Cette offre atteint le prix d'achat immédiat : utilise le bouton Acheter.")
    already_reserved = auction.current_bid if auction.highest_bidder_id == user.pk else 0
    if wallets[user.pk].market_balance + already_reserved < amount:
        raise GameError("Tu n'as pas assez de crédits virtuels pour cette enchère.")
    previous_bidder = auction.highest_bidder_id
    refund_bid(auction, wallets)
    auction.bid_version += 1
    credit(wallets[user.pk], "bid", -amount, f"auction:{auction.pk}:bid:{auction.bid_version}")
    auction.highest_bidder = user
    auction.current_bid = amount
    auction.save(update_fields=["bid_version", "highest_bidder", "current_bid"])
    notify(
        auction.seller_id,
        f"auction:{auction.pk}:bid:{auction.bid_version}",
        f"{user.display_name} offre {amount} crédits pour {auction.creature.name}.",
        "#encheres",
    )
    if previous_bidder and previous_bidder != user.pk:
        notify(
            previous_bidder,
            f"auction:{auction.pk}:outbid:{auction.bid_version}",
            f"Ton offre pour {auction.creature.name} a été dépassée. Tes crédits sont remboursés.",
            "#encheres",
        )
    return True


@transaction.atomic
def buy_now(user, auction_id):
    lock_market()
    auction = Auction.objects.filter(pk=auction_id).first()
    if not auction:
        raise GameError("Cette annonce n'existe plus.")
    if auction.status == "sold" and auction.highest_bidder_id == user.pk:
        return False
    if auction.status != "active" or auction.buy_now_price is None:
        raise GameError("L'achat immédiat n'est plus disponible.")
    if auction.ends_at <= timezone.now():
        finish_auction(auction)
        return False
    if auction.seller_id == user.pk:
        raise GameError("Tu ne peux pas acheter ton propre Lumen.")
    ids = [user.pk, auction.seller_id]
    if auction.highest_bidder_id:
        ids.append(auction.highest_bidder_id)
    wallets = lock_accounts(ids)
    if available_duplicates(auction.seller_id, auction.creature_id, exclude_auction=auction.pk) < 1:
        raise GameError("Ce doublon n'est plus disponible.")
    reserved = auction.current_bid if auction.highest_bidder_id == user.pk else 0
    if wallets[user.pk].market_balance + reserved < auction.buy_now_price:
        raise GameError("Tu n'as pas assez de crédits pour cet achat.")
    previous_bidder = auction.highest_bidder_id
    refund_bid(auction, wallets)
    auction.bid_version += 1
    credit(
        wallets[user.pk],
        "bid",
        -auction.buy_now_price,
        f"auction:{auction.pk}:bid:{auction.bid_version}",
    )
    auction.current_bid = auction.buy_now_price
    auction.highest_bidder = user
    auction.ends_at = timezone.now()
    auction.save(update_fields=["bid_version", "highest_bidder", "current_bid", "ends_at"])
    finish_auction(auction, bought_now=True)
    if previous_bidder and previous_bidder != user.pk:
        notify(
            previous_bidder,
            f"auction:{auction.pk}:buy-now-refund",
            f"{auction.creature.name} a été acheté immédiatement. Tes crédits sont remboursés.",
            "#historique-encheres",
        )
    return True


@transaction.atomic
def cancel_auction(user, auction_id):
    lock_market()
    auction = Auction.objects.filter(pk=auction_id, seller=user).first()
    if not auction:
        raise GameError("Cette enchère n'est pas accessible.")
    lock_accounts([user.pk])
    if auction.status != "active":
        return False
    if auction.ends_at <= timezone.now():
        finish_auction(auction)
        return False
    if auction.highest_bidder_id:
        raise GameError("Une enchère avec une offre ne peut plus être annulée.")
    auction.status = "cancelled"
    auction.save(update_fields=["status"])
    auction_finished(auction)
    return True


@transaction.atomic
def settle_market():
    lock_market()
    now = timezone.now()
    for trade in TradeOffer.objects.filter(status="pending", expires_at__lte=now).select_related(
        "offered", "wanted"
    ):
        trade.status = "expired"
        trade.save(update_fields=["status"])
        trade_updated(trade)
    for auction in Auction.objects.filter(status="active", ends_at__lte=now).order_by("pk"):
        finish_auction(auction)
    for auction in Auction.objects.filter(
        status="active",
        ends_at__gt=now,
        ends_at__lte=now + timedelta(minutes=10),
        ending_notified_at__isnull=True,
        seller__is_active=True,
        seller__email_verified=True,
    ).select_related("creature"):
        announce_auction(auction, ending=True)
        auction.ending_notified_at = now
        auction.save(update_fields=["ending_notified_at"])


@transaction.atomic
def retire_market_user(user_id):
    lock_market()
    FixedSale.objects.filter(seller_id=user_id, status="active").update(status="cancelled")
    for trade in TradeOffer.objects.filter(status="pending").filter(
        Q(creator_id=user_id) | Q(recipient_id=user_id)
    ):
        trade.status = "cancelled"
        trade.save(update_fields=["status"])
        trade_updated(trade)
    for auction in (
        Auction.objects.filter(status="active")
        .filter(Q(seller_id=user_id) | Q(highest_bidder_id=user_id))
        .order_by("pk")
    ):
        ids = [auction.seller_id]
        if auction.highest_bidder_id:
            ids.append(auction.highest_bidder_id)
        wallets = lock_accounts(ids, require_verified=False)
        refund_bid(auction, wallets)
        auction.status = "cancelled"
        auction.save(update_fields=["status"])
        auction_finished(auction)


def create_sale(user, creature_id, price, request_id):
    raise GameError("Les ventes libres ne sont plus disponibles.")


def buy_sale(user, sale_id):
    raise GameError("Les ventes libres ne sont plus disponibles.")


@transaction.atomic
def cancel_sale(user, sale_id):
    lock_market()
    lock_accounts([user.pk])
    sale = FixedSale.objects.filter(pk=sale_id, seller=user).first()
    if not sale:
        raise GameError("Cette vente n'est pas accessible.")
    if sale.status != "active":
        return False
    sale.status = "cancelled"
    sale.save(update_fields=["status"])
    return True


QUICK_SALE_PRICES = {
    "common": 1,
    "uncommon": 3,
    "rare": 6,
    "epic": 12,
    "legendary": 30,
    "superlegend": 60,
}


@transaction.atomic
def quick_sell(user, creature_id, quantity, request_id):
    lock_market()
    wallets = lock_accounts([user.pk])
    existing = QuickSale.objects.filter(user=user, request_id=request_id).first()
    if existing:
        return existing
    if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1:
        raise GameError("Choisis une quantité entière positive.")
    if available_duplicates(user.pk, creature_id) < quantity:
        raise GameError(
            "Tu n’as pas assez de doublons disponibles. "
            "Les exemplaires réservés et ton dernier Lumen sont conservés."
        )
    creature = Creature.objects.get(pk=creature_id)
    sale = QuickSale.objects.create(
        user=user,
        creature=creature,
        quantity=quantity,
        unit_price=QUICK_SALE_PRICES[creature.rarity],
        request_id=request_id,
    )
    owned = OwnedCreature.objects.get(user=user, creature=creature)
    owned.count -= quantity
    if owned.appearance == "starlight" and owned.count < 4:
        owned.appearance = "glow" if owned.count >= 2 else "natural"
    if owned.appearance == "glow" and owned.count < 2:
        owned.appearance = "natural"
    owned.save(update_fields=["count", "appearance"])
    credit(wallets[user.pk], "sale", quantity * sale.unit_price, f"quick-sale:{sale.pk}")
    return sale
