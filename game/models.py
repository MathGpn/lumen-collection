import uuid

from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models, transaction
from django.db.models.functions import Lower

from .capsules import CAPSULE_TYPES
from .catalog import RARITIES
from .progression import APPEARANCES, REFUGE_CAPACITY, REFUGE_DECORATIONS, REFUGE_THEMES


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("L'email est obligatoire.")
        with transaction.atomic():
            user = self.model(email=email.strip().lower(), **extra_fields)
            user.set_password(password)
            user.save(using=self._db)
            wallet = Wallet.objects.create(user=user, balance=10)
            CreditMovement.objects.create(wallet=wallet, kind="welcome", amount=10)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("email_verified", True)
        if not extra_fields["is_staff"] or not extra_fields["is_superuser"]:
            raise ValueError("Un administrateur doit être staff et superuser.")
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    username = None
    nickname = models.CharField("pseudo", max_length=24, default="", db_default="", blank=True)
    email = models.EmailField("adresse email", unique=True)
    email_verified = models.BooleanField(default=False)
    verification_nonce = models.PositiveIntegerField(default=0)
    analytics_consent = models.BooleanField(default=False, db_default=False)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="unique_email_lower"),
            models.UniqueConstraint(
                Lower("nickname"), condition=~models.Q(nickname=""), name="unique_nickname_lower"
            ),
        ]

    @property
    def display_name(self):
        return self.nickname or "Pseudo à choisir"


class Wallet(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="wallet")
    balance = models.PositiveIntegerField(default=0)
    market_balance = models.PositiveIntegerField(default=0, db_default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(balance__gte=0), name="balance_nonnegative")
        ]


class Creature(models.Model):
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=60)
    rarity = models.CharField(max_length=12, choices=[(r, label) for r, label, _ in RARITIES])
    description = models.CharField(max_length=200)
    number = models.PositiveSmallIntegerField(unique=True)

    class Meta:
        ordering = ["number"]

    def __str__(self):
        return self.name

    @property
    def image_path(self):
        return f"game/creatures/{self.slug}.svg"


class Draw(models.Model):
    capsule_type = models.CharField(
        max_length=12,
        choices=(*CAPSULE_TYPES, ("weekly", "Hebdomadaire")),
        default="classic",
        db_default="classic",
    )
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="draws")
    request_id = models.UUIDField()
    creature = models.ForeignKey(Creature, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    was_new = models.BooleanField()
    weekly_opening = models.ForeignKey(
        "WeeklyOpening", null=True, blank=True, on_delete=models.CASCADE, related_name="draws"
    )
    weekly_position = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["user", "request_id"], name="draw_request_unique"),
            models.UniqueConstraint(
                fields=["weekly_opening", "weekly_position"], name="weekly_draw_slot"
            ),
            models.CheckConstraint(
                condition=models.Q(weekly_opening__isnull=True, weekly_position__isnull=True)
                | models.Q(
                    weekly_opening__isnull=False,
                    weekly_position__isnull=False,
                    weekly_position__gte=1,
                    weekly_position__lte=5,
                    capsule_type="weekly",
                ),
                name="weekly_draw_valid",
            ),
        ]


class OwnedCreature(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="collection")
    creature = models.ForeignKey(Creature, on_delete=models.PROTECT)
    count = models.PositiveIntegerField(default=1)
    discovered_at = models.DateTimeField(auto_now_add=True)
    appearance = models.CharField(
        max_length=12,
        default="natural",
        # Older instances can still insert rows while Render switches deployments.
        db_default="natural",
        choices=[(value, label) for value, label, _ in APPEARANCES],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "creature"], name="owned_creature_unique"),
            models.CheckConstraint(condition=models.Q(count__gte=1), name="owned_count_positive"),
            models.CheckConstraint(
                condition=(
                    models.Q(appearance="natural")
                    | models.Q(appearance="glow", count__gte=2)
                    | models.Q(appearance="starlight", count__gte=4)
                ),
                name="owned_appearance_unlocked",
            ),
        ]


class ObjectiveClaim(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="objective_claims")
    code = models.CharField(max_length=32)
    creature = models.ForeignKey(Creature, on_delete=models.PROTECT)
    claimed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "code"], name="objective_claim_once")
        ]


class Refuge(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="refuge")
    name = models.CharField(max_length=60, default="Mon petit refuge")
    theme = models.CharField(
        max_length=12, default="meadow", choices=[(v, label) for v, label, _ in REFUGE_THEMES]
    )
    decoration = models.CharField(
        max_length=12, default="none", choices=[(v, label) for v, label, _ in REFUGE_DECORATIONS]
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(theme__in=[v for v, _, _ in REFUGE_THEMES]),
                name="refuge_theme_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(decoration__in=[v for v, _, _ in REFUGE_DECORATIONS]),
                name="refuge_decoration_valid",
            ),
        ]


class Discovery(models.Model):
    companion = models.OneToOneField(
        OwnedCreature, on_delete=models.CASCADE, related_name="discovery"
    )
    source = models.CharField(
        max_length=12, choices=[("draw", "Capsule"), ("objective", "Objectif")]
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class DiscoveryReaction(models.Model):
    KINDS = [("bravo", "Bravo"), ("lucky", "Quelle chance !"), ("wanted", "Je le cherche")]
    discovery = models.ForeignKey(Discovery, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="discovery_reactions")
    kind = models.CharField(max_length=12, choices=KINDS)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["discovery", "user"], name="discovery_reaction_once"),
            models.CheckConstraint(
                condition=models.Q(kind__in=["bravo", "lucky", "wanted"]),
                name="discovery_reaction_kind_valid",
            ),
        ]


class RefugeSlot(models.Model):
    refuge = models.ForeignKey(Refuge, on_delete=models.CASCADE, related_name="slots")
    position = models.PositiveSmallIntegerField()
    companion = models.ForeignKey(
        OwnedCreature, on_delete=models.CASCADE, related_name="refuge_slots"
    )

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["refuge", "position"], name="refuge_position_unique"),
            models.UniqueConstraint(fields=["refuge", "companion"], name="refuge_companion_unique"),
            models.CheckConstraint(
                condition=models.Q(position__gte=1, position__lte=REFUGE_CAPACITY),
                name="refuge_position_valid",
            ),
        ]


class CreditMovement(models.Model):
    wallet = models.ForeignKey(Wallet, on_delete=models.CASCADE, related_name="movements")
    kind = models.CharField(
        max_length=12,
        choices=[
            ("welcome", "Bienvenue"),
            ("daily", "Bonus quotidien"),
            ("challenge", "Défi quotidien"),
            ("draw", "Tirage"),
            ("shop", "Boutique"),
            ("bid", "Enchère réservée"),
            ("refund", "Enchère remboursée"),
            ("sale", "Vente aux enchères"),
            ("transition", "Séparation des monnaies"),
            ("purchase", "Achat Stripe (test)"),
        ],
    )
    currency = models.CharField(
        max_length=8,
        default="capsule",
        db_default="capsule",
        choices=[("capsule", "Éclats"), ("market", "Crédits")],
    )
    amount = models.IntegerField()
    grant_date = models.DateField(null=True, blank=True)
    draw = models.OneToOneField(Draw, on_delete=models.CASCADE, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reference = models.CharField(max_length=80, default="", db_default="")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["wallet"], condition=models.Q(kind="welcome"), name="welcome_once"
            ),
            models.UniqueConstraint(
                fields=["wallet", "currency", "grant_date"],
                condition=models.Q(kind="daily"),
                name="daily_once",
            ),
            models.UniqueConstraint(
                fields=["wallet", "currency", "grant_date"],
                condition=models.Q(kind="challenge"),
                name="challenge_once",
            ),
            models.UniqueConstraint(
                fields=["wallet", "kind", "reference"],
                condition=models.Q(kind__in=["shop", "bid", "refund", "sale"]),
                name="market_movement_once",
            ),
            models.UniqueConstraint(
                fields=["reference"],
                condition=models.Q(kind="purchase"),
                name="stripe_purchase_movement_once",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        (
                            models.Q(
                                kind="welcome",
                                amount=10,
                                grant_date__isnull=True,
                                draw__isnull=True,
                            )
                            | models.Q(
                                kind="daily",
                                amount__in=[3, 5],
                                grant_date__isnull=False,
                                draw__isnull=True,
                            )
                            | models.Q(
                                kind="challenge",
                                amount=2,
                                grant_date__isnull=False,
                                draw__isnull=True,
                            )
                            | models.Q(
                                kind="draw", amount=-1, grant_date__isnull=True, draw__isnull=False
                            )
                            | (
                                models.Q(
                                    kind__in=["shop", "bid"],
                                    amount__lt=0,
                                    grant_date__isnull=True,
                                    draw__isnull=True,
                                )
                                & ~models.Q(reference="")
                            )
                            | (
                                models.Q(
                                    kind__in=["refund", "sale"],
                                    amount__gt=0,
                                    grant_date__isnull=True,
                                    draw__isnull=True,
                                )
                                & ~models.Q(reference="")
                            )
                        )
                        & models.Q(
                            currency="capsule", kind__in=["welcome", "daily", "challenge", "draw"]
                        )
                    )
                    | (
                        models.Q(currency="market")
                        & (
                            models.Q(
                                kind="daily",
                                amount__in=[10, 15, 25, 30, 35],
                                grant_date__isnull=False,
                                draw__isnull=True,
                            )
                            | models.Q(
                                kind="challenge",
                                amount=5,
                                grant_date__isnull=False,
                                draw__isnull=True,
                            )
                            | (
                                models.Q(
                                    kind__in=["shop", "bid"],
                                    amount__lt=0,
                                    grant_date__isnull=True,
                                    draw__isnull=True,
                                )
                                & ~models.Q(reference="")
                            )
                            | (
                                models.Q(
                                    kind__in=["refund", "sale"],
                                    amount__gt=0,
                                    grant_date__isnull=True,
                                    draw__isnull=True,
                                )
                                & ~models.Q(reference="")
                            )
                        )
                    )
                    | (
                        models.Q(
                            currency__in=["capsule", "market"],
                            kind="transition",
                            grant_date__isnull=True,
                            draw__isnull=True,
                            reference="currency-split",
                        )
                        & ~models.Q(amount=0)
                    )
                    | (
                        models.Q(
                            currency="market",
                            kind="purchase",
                            amount__gt=0,
                            grant_date__isnull=True,
                            draw__isnull=True,
                        )
                        & ~models.Q(reference="")
                    )
                ),
                name="movement_valid",
            ),
        ]


class SocialAction(models.Model):
    message = models.CharField(max_length=160, default="", db_default="", blank=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="social_actions")
    target = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, related_name="received_actions"
    )
    kind = models.CharField(max_length=12)
    day = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "target", "kind", "day"], name="social_action_once"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(kind__in=["visit", "encourage"], target__isnull=False)
                    & ~models.Q(user=models.F("target"))
                )
                | models.Q(kind="refuge", target__isnull=True),
                name="social_action_valid",
            ),
        ]


class MarketGate(models.Model):
    """Serializes reservations and settlements before account locks are acquired."""

    pass


class DailyOffer(models.Model):
    day = models.DateField()
    rarity = models.CharField(
        max_length=12, choices=[(r, label) for r, label, _ in RARITIES], default="", db_default=""
    )
    creature = models.ForeignKey(Creature, on_delete=models.PROTECT)
    price = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gte=1), name="daily_offer_positive"),
            models.UniqueConstraint(fields=["day", "rarity"], name="daily_offer_rarity_once"),
        ]

    def save(self, *args, **kwargs):
        if not self.rarity:
            self.rarity = self.creature.rarity
        super().save(*args, **kwargs)


class ShopPurchase(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    offer = models.ForeignKey(DailyOffer, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "offer"], name="daily_purchase_once")
        ]


class TradeOffer(models.Model):
    request_id = models.UUIDField(default=uuid.uuid4)
    creator = models.ForeignKey(User, on_delete=models.CASCADE, related_name="outgoing_trades")
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="incoming_trades")
    offered = models.ForeignKey(Creature, on_delete=models.PROTECT, related_name="offered_trades")
    wanted = models.ForeignKey(Creature, on_delete=models.PROTECT, related_name="wanted_trades")
    status = models.CharField(
        max_length=12,
        default="pending",
        choices=[
            ("pending", "En attente"),
            ("accepted", "Accepté"),
            ("declined", "Refusé"),
            ("cancelled", "Annulé"),
            ("expired", "Expiré"),
        ],
    )
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.UniqueConstraint(fields=["creator", "request_id"], name="trade_request_once"),
            models.CheckConstraint(
                condition=~models.Q(creator=models.F("recipient"))
                & ~models.Q(offered=models.F("wanted")),
                name="trade_distinct",
            ),
        ]


class Auction(models.Model):
    buy_now_price = models.PositiveIntegerField(null=True, blank=True)
    request_id = models.UUIDField(default=uuid.uuid4)
    seller = models.ForeignKey(User, on_delete=models.CASCADE, related_name="auctions")
    creature = models.ForeignKey(Creature, on_delete=models.PROTECT)
    starting_price = models.PositiveIntegerField()
    current_bid = models.PositiveIntegerField(default=0)
    highest_bidder = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name="leading_auctions"
    )
    bid_version = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=12,
        default="active",
        choices=[
            ("active", "En cours"),
            ("sold", "Vendu"),
            ("expired", "Sans enchère"),
            ("cancelled", "Annulé"),
        ],
    )
    ends_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.UniqueConstraint(fields=["seller", "request_id"], name="auction_request_once"),
            models.CheckConstraint(
                condition=models.Q(starting_price__gte=1), name="auction_price_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(buy_now_price__isnull=True)
                | models.Q(buy_now_price__gte=models.F("starting_price"), buy_now_price__lte=10000),
                name="auction_buy_now_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(highest_bidder__isnull=True)
                    & (models.Q(current_bid=0) | ~models.Q(status="active"))
                )
                | (
                    models.Q(
                        highest_bidder__isnull=False, current_bid__gte=models.F("starting_price")
                    )
                    & ~models.Q(seller=models.F("highest_bidder"))
                ),
                name="auction_bid_valid",
            ),
        ]


class FixedSale(models.Model):
    request_id = models.UUIDField(default=uuid.uuid4)
    seller = models.ForeignKey(User, on_delete=models.CASCADE, related_name="fixed_sales")
    buyer = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name="fixed_purchases"
    )
    creature = models.ForeignKey(Creature, on_delete=models.PROTECT)
    price = models.PositiveIntegerField()
    status = models.CharField(
        max_length=12,
        default="active",
        choices=[("active", "En vente"), ("sold", "Vendu"), ("cancelled", "Annulé")],
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["seller", "request_id"], name="fixed_sale_request_once"
            ),
            models.CheckConstraint(
                condition=models.Q(price__gte=1, price__lte=10000), name="fixed_sale_price_valid"
            ),
            models.CheckConstraint(
                condition=models.Q(buyer__isnull=True) | ~models.Q(seller=models.F("buyer")),
                name="fixed_sale_distinct",
            ),
        ]


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    message = models.CharField(max_length=240)
    destination = models.CharField(max_length=120)
    event_key = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.UniqueConstraint(fields=["user", "event_key"], name="notification_event_once")
        ]


class RateBucket(models.Model):
    key = models.CharField(max_length=64)
    window = models.BigIntegerField()
    count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["key", "window"], name="rate_bucket_unique")]


class CapsuleInventory(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="capsule_inventory")
    capsule_type = models.CharField(max_length=12, choices=CAPSULE_TYPES[1:])
    quantity = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "capsule_type"], name="capsule_inventory_once"),
            models.CheckConstraint(
                condition=models.Q(capsule_type__in=["rare", "epic", "legendary"]),
                name="capsule_inventory_type",
            ),
        ]


class CapsulePurchase(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="capsule_purchases")
    request_id = models.UUIDField()
    capsule_type = models.CharField(max_length=12, choices=CAPSULE_TYPES[1:])
    price = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "request_id"], name="capsule_purchase_once"),
            models.CheckConstraint(
                condition=models.Q(price__gte=1), name="capsule_purchase_positive"
            ),
        ]


class DailyReward(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="daily_rewards")
    day = models.DateField()
    kind = models.CharField(
        max_length=12,
        choices=[("credits", "Crédits"), ("rare", "Capsule Rare"), ("epic", "Capsule Épique")],
    )
    cycle_day = models.PositiveSmallIntegerField(default=0, db_default=0)
    amount = models.PositiveIntegerField(default=10, db_default=10)
    revealed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "day"], name="daily_reward_once"),
            models.CheckConstraint(
                condition=models.Q(kind__in=["credits", "rare", "epic"]), name="daily_reward_kind"
            ),
            models.CheckConstraint(condition=models.Q(cycle_day__lte=7), name="daily_cycle_valid"),
        ]


class ClassicPity(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="classic_pity")
    misses = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(misses__lte=29), name="pity_bounded")
        ]


class WeeklyOpening(models.Model):
    @property
    def ordered_draws(self):
        return self.draws.select_related("creature").order_by("weekly_position")

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="weekly_openings")
    week = models.DateField()
    request_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "week"], name="weekly_opening_once"),
            models.UniqueConstraint(fields=["user", "request_id"], name="weekly_request_once"),
        ]


class QuickSale(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="quick_sales")
    creature = models.ForeignKey(Creature, on_delete=models.PROTECT)
    request_id = models.UUIDField()
    quantity = models.PositiveIntegerField()
    unit_price = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "request_id"], name="quick_sale_once"),
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1, unit_price__gte=1), name="quick_sale_positive"
            ),
        ]


class PaymentPurchase(models.Model):
    STATUSES = [
        ("pending", "En attente"),
        ("credited", "Crédits attribués"),
        ("expired", "Session expirée"),
        ("review", "À examiner"),
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="payment_purchases"
    )
    request_id = models.UUIDField()
    offer_code = models.CharField(max_length=32)
    credits = models.PositiveIntegerField()
    amount_cents = models.PositiveIntegerField()
    currency = models.CharField(max_length=3, default="eur")
    status = models.CharField(max_length=12, choices=STATUSES, default="pending")
    stripe_session_id = models.CharField(max_length=255, unique=True, null=True, blank=True)
    stripe_payment_intent_id = models.CharField(max_length=255, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    credited_at = models.DateTimeField(null=True, blank=True)
    refunded_amount_cents = models.PositiveIntegerField(default=0)
    review_reason = models.CharField(max_length=160, blank=True, default="")

    @property
    def price_euros(self):
        from decimal import Decimal

        return Decimal(self.amount_cents) / 100

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "request_id"], name="payment_request_once"),
            models.CheckConstraint(
                condition=models.Q(credits__gt=0, amount_cents__gt=0, currency="eur"),
                name="payment_offer_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["pending", "credited", "expired", "review"]),
                name="payment_status_valid",
            ),
        ]


class StripeWebhookEvent(models.Model):
    event_id = models.CharField(max_length=255, primary_key=True)
    event_type = models.CharField(max_length=80)
    purchase = models.ForeignKey(PaymentPurchase, null=True, blank=True, on_delete=models.SET_NULL)
    processed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-processed_at"]
