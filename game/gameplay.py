from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .analytics import track
from .models import Creature, ObjectiveClaim, OwnedCreature, Refuge, RefugeSlot, SocialAction
from .progression import (
    APPEARANCES,
    OBJECTIVES,
    REFUGE_CAPACITY,
    REFUGE_DECORATIONS,
    REFUGE_THEMES,
)
from .services import GameError, lock_wallet


def objective_cards(user, total_draws=None):
    if total_draws is None:
        total_draws = user.draws.count()
    claimed = set(user.objective_claims.values_list("code", flat=True))
    rewards = {
        creature.slug: creature
        for creature in Creature.objects.filter(slug__in=[o["slug"] for o in OBJECTIVES])
    }
    return [
        {
            **objective,
            "creature": rewards.get(objective["slug"]),
            "current": min(total_draws, objective["target"]),
            "remaining": max(0, objective["target"] - total_draws),
            "claimed": objective["code"] in claimed,
            "ready": total_draws >= objective["target"] and objective["code"] not in claimed,
        }
        for objective in OBJECTIVES
    ]


@transaction.atomic
def claim_objective(user, code):
    lock_wallet(user)
    objective = next((item for item in OBJECTIVES if item["code"] == code), None)
    if objective is None:
        raise GameError("Cet objectif n'existe pas.")
    existing = (
        ObjectiveClaim.objects.select_related("creature").filter(user=user, code=code).first()
    )
    if existing:
        return existing, False
    if user.draws.count() < objective["target"]:
        raise GameError("Continue ton exploration pour terminer cet objectif.")
    try:
        creature = Creature.objects.get(slug=objective["slug"])
    except Creature.DoesNotExist as exc:
        raise GameError("Cette récompense est temporairement indisponible.") from exc
    owned, created = OwnedCreature.objects.get_or_create(user=user, creature=creature)
    if not created:
        owned.count = F("count") + 1
        owned.save(update_fields=["count"])
    claim = ObjectiveClaim.objects.create(user=user, code=code, creature=creature)
    track(user.pk, "objective_claimed", {"objective": code}, identity=claim.pk)
    return claim, True


@transaction.atomic
def set_appearance(user, creature_id, appearance):
    lock_wallet(user)
    try:
        owned = OwnedCreature.objects.get(user=user, creature_id=creature_id)
    except OwnedCreature.DoesNotExist as exc:
        raise GameError("Tu dois découvrir cet esprit avant de le personnaliser.") from exc
    required = next((n for value, _, n in APPEARANCES if value == appearance), None)
    if required is None or owned.count < required:
        raise GameError("Cette apparence n'est pas encore débloquée.")
    owned.appearance = appearance
    owned.save(update_fields=["appearance"])
    track(user.pk, "appearance_selected", {"appearance": appearance})
    return owned


@transaction.atomic
def save_refuge(user, name, theme, decoration, companion_ids):
    lock_wallet(user)
    name = name.strip()
    if not name or len(name) > 60:
        raise GameError("Choisis un nom de refuge entre 1 et 60 caractères.")
    collection = {item.pk: item for item in user.collection.all()}
    discovered = len(collection)
    for value, definitions in [(theme, REFUGE_THEMES), (decoration, REFUGE_DECORATIONS)]:
        required = next((n for key, _, n in definitions if key == value), None)
        if required is None or discovered < required:
            raise GameError("Cette ambiance ou décoration n'est pas encore débloquée.")
    if len(companion_ids) != REFUGE_CAPACITY:
        raise GameError("Le refuge possède six emplacements.")
    selected = [pk for pk in companion_ids if pk is not None]
    if any(pk not in collection for pk in selected):
        raise GameError("Seuls les esprits de ta collection peuvent rejoindre ton refuge.")
    if len(selected) != len(set(selected)):
        raise GameError("Choisis un emplacement différent pour chaque esprit.")
    refuge, _ = Refuge.objects.get_or_create(user=user)
    refuge.name, refuge.theme, refuge.decoration = name, theme, decoration
    refuge.save(update_fields=["name", "theme", "decoration"])
    refuge.slots.all().delete()
    RefugeSlot.objects.bulk_create(
        RefugeSlot(refuge=refuge, position=position, companion=collection[pk])
        for position, pk in enumerate(companion_ids, 1)
        if pk is not None
    )
    SocialAction.objects.get_or_create(
        user=user, target=None, kind="refuge", day=timezone.localdate()
    )
    track(
        user.pk,
        "refuge_saved",
        {
            "theme": theme,
            "decoration": decoration,
            "companions_count": len(selected),
        },
    )
    return refuge
