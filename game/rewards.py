"""Weekly openings and deterministic connection rewards, using account locks."""

import secrets
import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .capsules import CAPSULE_WEIGHTS, WEEKLY_SLOTS
from .catalog import RARITIES
from .models import Creature, DailyReward, Draw, OwnedCreature, WeeklyOpening
from .services import GameError, announce_discovery, lock_wallet

STREAK_REWARDS = (
    ("credits", 10),
    ("credits", 15),
    ("rare", 1),
    ("credits", 25),
    ("credits", 30),
    ("credits", 35),
    ("epic", 1),
)
RARE_PLUS = {"epic", "legendary", "superlegend"}


def week_start(today=None):
    today = today or timezone.localdate()
    return today - timedelta(days=today.weekday())


def history_misses(user):
    misses = 0
    for rarity in (
        Draw.objects.filter(user=user, capsule_type="classic")
        .order_by("-created_at", "-pk")
        .values_list("creature__rarity", flat=True)[:29]
    ):
        if rarity in RARE_PLUS:
            break
        misses += 1
    return misses


def choose_minimum(minimum, distribution=None):
    """Draw from a distribution above a minimum rarity, in exact integer units."""
    keys = [r for r, _, _ in RARITIES]
    start = keys.index(minimum)
    distribution = distribution or CAPSULE_WEIGHTS["classic"]
    weights = [round(w * 10) if i >= start else 0 for i, w in enumerate(distribution)]
    roll = secrets.randbelow(sum(weights))
    for rarity, weight in zip(keys, weights, strict=True):
        if roll < weight:
            candidates = list(Creature.objects.filter(rarity=rarity).order_by("number"))
            if not candidates:
                raise GameError("Le catalogue est temporairement indisponible.")
            return secrets.choice(candidates)
        roll -= weight
    raise GameError("Le catalogue est temporairement indisponible.")


def next_cycle_day(user, today):
    previous = DailyReward.objects.filter(user=user, day=today - timedelta(days=1)).first()
    return previous.cycle_day % 7 + 1 if previous and previous.cycle_day else 1


def reward_label(kind, amount):
    return (
        f"{amount} crédits"
        if kind == "credits"
        else "Capsule " + ("Rare" if kind == "rare" else "Épique")
    )


def reward_state(user):
    today = timezone.localdate()
    reward = DailyReward.objects.filter(user=user, day=today).first()
    day = reward.cycle_day if reward and reward.cycle_day else next_cycle_day(user, today)
    return [
        {
            "day": i,
            "label": reward_label(kind, amount),
            "current": i == day,
            "received": bool(reward and reward.cycle_day and i <= day),
        }
        for i, (kind, amount) in enumerate(STREAK_REWARDS, 1)
    ]


@transaction.atomic
def open_weekly(user, request_id):
    lock_wallet(user)
    existing = WeeklyOpening.objects.filter(user=user, request_id=request_id).first()
    if not existing:
        existing = WeeklyOpening.objects.filter(user=user, week=week_start()).first()
    if existing:
        return existing
    opening = WeeklyOpening.objects.create(user=user, week=week_start(), request_id=request_id)
    keys = [r for r, _, _ in RARITIES]
    creatures = sorted(
        [choose_minimum(minimum, weights) for minimum, weights in WEEKLY_SLOTS],
        key=lambda c: keys.index(c.rarity),
    )
    for position, creature in enumerate(creatures, 1):
        owned, created = OwnedCreature.objects.get_or_create(user=user, creature=creature)
        if not created:
            owned.count += 1
            owned.save(update_fields=["count"])
        Draw.objects.create(
            user=user,
            creature=creature,
            request_id=uuid.uuid5(request_id, str(position)),
            was_new=created,
            capsule_type="weekly",
            weekly_opening=opening,
            weekly_position=position,
        )
        if created:
            announce_discovery(owned, "draw")
    return opening


@transaction.atomic
def reveal_weekly(user, opening_id, position, *, complete=False):
    lock_wallet(user)
    opening = WeeklyOpening.objects.filter(pk=opening_id, user=user).first()
    if not opening:
        raise GameError("Cette capsule hebdomadaire est introuvable.")
    if not complete and position > opening.revealed_count + 1:
        raise GameError("Ouvre les capsules dans l’ordre.")
    if position > opening.revealed_count:
        opening.revealed_count = position
        opening.save(update_fields=["revealed_count"])
    return opening
