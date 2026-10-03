from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models, transaction
from django.db.models.functions import Lower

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
    email = models.EmailField("adresse email", unique=True)
    email_verified = models.BooleanField(default=False)
    verification_nonce = models.PositiveIntegerField(default=0)
    analytics_consent = models.BooleanField(default=False, db_default=False)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()

    class Meta:
        constraints = [models.UniqueConstraint(Lower("email"), name="unique_email_lower")]


class Wallet(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="wallet")
    balance = models.PositiveIntegerField(default=0)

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
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="draws")
    request_id = models.UUIDField()
    creature = models.ForeignKey(Creature, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    was_new = models.BooleanField()

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["user", "request_id"], name="draw_request_unique")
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
            ("draw", "Tirage"),
        ],
    )
    amount = models.IntegerField()
    grant_date = models.DateField(null=True, blank=True)
    draw = models.OneToOneField(Draw, on_delete=models.CASCADE, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["wallet"], condition=models.Q(kind="welcome"), name="welcome_once"
            ),
            models.UniqueConstraint(
                fields=["wallet", "grant_date"], condition=models.Q(kind="daily"), name="daily_once"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(kind="welcome", amount=10, grant_date__isnull=True, draw__isnull=True)
                    | models.Q(kind="daily", amount=3, grant_date__isnull=False, draw__isnull=True)
                    | models.Q(kind="draw", amount=-1, grant_date__isnull=True, draw__isnull=False)
                ),
                name="movement_valid",
            ),
        ]


class RateBucket(models.Model):
    key = models.CharField(max_length=64)
    window = models.BigIntegerField()
    count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["key", "window"], name="rate_bucket_unique")]
