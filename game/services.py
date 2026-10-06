import hashlib
import secrets
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from .analytics import track
from .catalog import RARITIES
from .models import (
    Creature,
    CreditMovement,
    Discovery,
    Draw,
    OwnedCreature,
    RateBucket,
    SocialAction,
    User,
    Wallet,
)

DAILY_CAPSULES = 5
CHALLENGE_REWARD = 2
DAILY_CHALLENGES = (
    {
        "kind": "draw",
        "target": 3,
        "title": "Trois petites rencontres",
        "description": "Ouvre 3 capsules aujourd'hui.",
        "unit": "capsules",
        "route": "play",
    },
    {
        "kind": "visit",
        "target": 2,
        "title": "Une promenade dans l'archipel",
        "description": "Visite les refuges de 2 autres joueurs différents.",
        "unit": "refuges visités",
        "route": "leaderboard",
    },
    {
        "kind": "encourage",
        "target": 1,
        "title": "Un peu de douceur",
        "description": "Envoie un encouragement à un autre joueur depuis son refuge.",
        "unit": "encouragement",
        "route": "leaderboard",
    },
    {
        "kind": "refuge",
        "target": 1,
        "title": "Fais comme chez toi",
        "description": "Aménage ton refuge et enregistre tes choix aujourd'hui.",
        "unit": "refuge aménagé",
        "route": "refuge",
    },
)


def challenge_definition(today):
    return DAILY_CHALLENGES[(today - date(2026, 10, 6)).days % len(DAILY_CHALLENGES)]


def daily_challenge(user, today=None, *, market=False):
    today = today or timezone.localdate()
    definition = challenge_definition(today + timedelta(days=1) if market else today)
    target = definition["target"]
    start = timezone.make_aware(datetime.combine(today, time.min))
    end = timezone.make_aware(datetime.combine(today + timedelta(days=1), time.min))
    if definition["kind"] == "draw":
        count = Draw.objects.filter(user=user, created_at__gte=start, created_at__lt=end).count()
    else:
        actions = SocialAction.objects.filter(user=user, kind=definition["kind"], day=today)
        count = (
            int(actions.exists())
            if definition["kind"] == "refuge"
            else (actions.values("target_id").distinct().count())
        )
    claimed = CreditMovement.objects.filter(
        wallet__user=user,
        kind="challenge",
        grant_date=today,
        currency="market" if market else "capsule",
    ).exists()
    return {
        "date": today.isoformat(),
        **definition,
        "target": target,
        "current": min(count, target),
        "reward": 5 if market else CHALLENGE_REWARD,
        "claimed": claimed,
        "ready": count >= target and not claimed,
        "remaining": max(0, target - count),
        "url": reverse(definition["route"]),
    }


def announce_discovery(owned, source):
    if source == "draw" and owned.creature.rarity in {"legendary", "superlegend"}:
        Discovery.objects.get_or_create(companion=owned, defaults={"source": source})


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
            wallet=wallet,
            kind="daily",
            currency="capsule",
            grant_date=timezone.localdate(),
            amount=DAILY_CAPSULES,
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
        "market_balance": wallet.market_balance if wallet else 0,
        "market_mission": daily_challenge(user, market=True),
        "email_verified": verified,
        "daily_available": daily_available,
        "draw_message": message,
        "challenge": daily_challenge(user),
    }


def choose_creature():
    roll = secrets.randbelow(1000)
    threshold = 0
    for rarity, _, weight in RARITIES:
        threshold += round(weight * 10)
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
        raise GameError("Tu n'as plus d'éclats. Reviens réclamer ton bonus quotidien.")
    creature = choose_creature()
    owned, created = OwnedCreature.objects.get_or_create(user=user, creature=creature)
    if not created:
        owned.count = F("count") + 1
        owned.save(update_fields=["count"])
    draw = Draw.objects.create(user=user, request_id=request_id, creature=creature, was_new=created)
    if created:
        announce_discovery(owned, "draw")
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
    existing = CreditMovement.objects.filter(
        wallet=wallet, kind="daily", grant_date=today, currency="capsule"
    ).first()
    if existing and existing.amount >= DAILY_CAPSULES:
        return False, wallet.balance
    # Complete a legacy three-credit grant for today without granting it twice.
    extra = DAILY_CAPSULES - existing.amount if existing else DAILY_CAPSULES
    if existing:
        existing.amount = DAILY_CAPSULES
        existing.save(update_fields=["amount"])
    else:
        CreditMovement.objects.create(
            wallet=wallet, kind="daily", amount=DAILY_CAPSULES, grant_date=today
        )
    wallet.balance += extra
    wallet.save(update_fields=["balance"])
    track(user.pk, "daily_bonus_claimed", identity=today.isoformat())
    return True, wallet.balance


@transaction.atomic
def claim_daily_challenge(user):
    wallet = lock_wallet(user)
    today = timezone.localdate()
    state = daily_challenge(user, today)
    if state["claimed"]:
        return False, wallet.balance
    if not state["ready"]:
        raise GameError(state["description"] + " Le défi n'est pas encore terminé.")
    CreditMovement.objects.create(
        wallet=wallet, kind="challenge", amount=CHALLENGE_REWARD, grant_date=today
    )
    wallet.balance += CHALLENGE_REWARD
    wallet.save(update_fields=["balance"])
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


@transaction.atomic
def grant_market_daily(user):
    wallet = lock_wallet(user)
    today = timezone.localdate()
    _, created = CreditMovement.objects.get_or_create(
        wallet=wallet,
        currency="market",
        kind="daily",
        grant_date=today,
        defaults={"amount": 10},
    )
    if created:
        wallet.market_balance += 10
        wallet.save(update_fields=["market_balance"])
    return created


@transaction.atomic
def claim_market_mission(user):
    wallet = lock_wallet(user)
    today = timezone.localdate()
    state = daily_challenge(user, today, market=True)
    if state["claimed"]:
        return False
    if not state["ready"]:
        raise GameError(state["description"] + " La mission n'est pas encore terminée.")
    CreditMovement.objects.create(
        wallet=wallet, currency="market", kind="challenge", amount=5, grant_date=today
    )
    wallet.market_balance += 5
    wallet.save(update_fields=["market_balance"])
    return True
