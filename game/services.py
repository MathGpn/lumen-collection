import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from .analytics import track
from .catalog import RARITIES
from .models import Creature, CreditMovement, Draw, OwnedCreature, RateBucket, User, Wallet


class GameError(Exception):
    pass


class EmailNotVerified(GameError):
    pass


def game_state(user):
    account = User.objects.select_related("wallet").filter(pk=user.pk).first()
    wallet = getattr(account, "wallet", None)
    balance = wallet.balance if wallet else 0
    verified = bool(account and account.is_active and account.email_verified)
    daily_available = bool(
        wallet
        and not CreditMovement.objects.filter(
            wallet=wallet, kind="daily", grant_date=timezone.localdate()
        ).exists()
    )
    if not verified:
        message = "Vérifie ton adresse email pour ouvrir une capsule."
    elif balance:
        message = "Un tirage = une créature · Les doublons sont conservés"
    elif daily_available:
        message = "Réclame ton bonus quotidien pour continuer à explorer."
    else:
        message = "Prochain bonus à minuit, heure de Paris. Ta collection reste accessible."
    return {
        "balance": balance,
        "email_verified": verified,
        "daily_available": daily_available,
        "draw_message": message,
    }


def choose_creature():
    roll = secrets.randbelow(100)
    threshold = 0
    for rarity, _, weight in RARITIES:
        threshold += weight
        if roll < threshold:
            candidates = list(Creature.objects.filter(rarity=rarity).order_by("number"))
            if not candidates:
                raise GameError("Le catalogue est temporairement indisponible.")
            return secrets.choice(candidates)
    raise GameError("Le catalogue est temporairement indisponible.")


def lock_wallet(user):
    # Lock the user as well to serialize verification/deletion against game mutations.
    try:
        account = User.objects.select_for_update().get(pk=user.pk)
    except User.DoesNotExist as exc:
        raise GameError("Ce compte n'est plus disponible. Recharge la page.") from exc
    if not account.is_active:
        raise GameError("Ce compte est désactivé.")
    if not account.email_verified:
        raise EmailNotVerified("Vérifie ton email pour commencer à jouer.")
    return Wallet.objects.select_for_update().get(user=account)


@transaction.atomic
def perform_draw(user, request_id):
    wallet = lock_wallet(user)
    existing = (
        Draw.objects.select_related("creature").filter(user=user, request_id=request_id).first()
    )
    if existing:
        return existing, wallet.balance
    if wallet.balance < 1:
        raise GameError("Tu n'as plus de crédits. Reviens réclamer ton bonus quotidien.")
    creature = choose_creature()
    owned, created = OwnedCreature.objects.get_or_create(user=user, creature=creature)
    if not created:
        owned.count = F("count") + 1
        owned.save(update_fields=["count"])
    draw = Draw.objects.create(user=user, request_id=request_id, creature=creature, was_new=created)
    wallet.balance -= 1
    wallet.save(update_fields=["balance"])
    CreditMovement.objects.create(wallet=wallet, kind="draw", amount=-1, draw=draw)
    track(
        user.pk,
        "capsule_opened",
        {"rarity": creature.rarity, "new_discovery": created},
        identity=draw.pk,
    )
    return draw, wallet.balance


@transaction.atomic
def claim_daily(user):
    wallet = lock_wallet(user)
    today = timezone.localdate()
    if CreditMovement.objects.filter(wallet=wallet, kind="daily", grant_date=today).exists():
        return False, wallet.balance
    CreditMovement.objects.create(wallet=wallet, kind="daily", amount=3, grant_date=today)
    wallet.balance += 3
    wallet.save(update_fields=["balance"])
    track(user.pk, "daily_bonus_claimed", identity=today.isoformat())
    return True, wallet.balance


def consume_rate(scope, identity, limit, seconds):
    now = timezone.now()
    RateBucket.objects.filter(expires_at__lt=now).delete()
    key = hashlib.sha256(f"{scope}:{identity}".encode()).hexdigest()
    window = int(now.timestamp()) // seconds
    bucket, _ = RateBucket.objects.get_or_create(
        key=key, window=window, defaults={"expires_at": now + timedelta(seconds=seconds * 2)}
    )
    return bool(
        RateBucket.objects.filter(pk=bucket.pk, count__lt=limit).update(count=F("count") + 1)
    )


def send_verification(user):
    token = signing.dumps(
        {"id": user.pk, "email": user.email, "nonce": user.verification_nonce},
        salt="lumen.verify",
        compress=True,
    )
    url = settings.SITE_URL + reverse("verify_email", args=[token])
    send_mail(
        "Bienvenue sur Lumen — vérifie ton email",
        f"Bienvenue sur Lumen !\n\nConfirme ton adresse pour commencer ta collection :\n{url}\n\n"
        "Ce lien est valable 24 heures. Si tu n'as pas créé de compte, ignore cet email.",
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )


@transaction.atomic
def verify_email(token):
    try:
        data = signing.loads(token, salt="lumen.verify", max_age=86400)
        if not isinstance(data, dict) or not isinstance(data.get("id"), int):
            raise ValueError("Malformed verification payload")
        user = User.objects.select_for_update().get(pk=data["id"], email=data["email"])
    except (signing.BadSignature, User.DoesNotExist, KeyError, TypeError, ValueError) as exc:
        raise GameError("Ce lien est invalide ou expiré. Demande un nouvel email.") from exc
    if data.get("nonce") != user.verification_nonce:
        raise GameError("Ce lien a déjà été utilisé. Connecte-toi à ton compte.")
    user.email_verified = True
    user.verification_nonce += 1
    user.save(update_fields=["email_verified", "verification_nonce"])
    track(user.pk, "email_verified", identity=user.pk)
    return user
