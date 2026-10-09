"""One changeable reaction per player and discovery, with batched public counts."""

from django.db import transaction
from django.db.models import Count

from .models import Discovery, DiscoveryReaction, User
from .services import EmailNotVerified, GameError


def reaction_options(events, user):
    ids = [event.pk for event in events]
    if not ids:
        return {}
    counts = {
        (row["discovery_id"], row["kind"]): row["total"]
        for row in DiscoveryReaction.objects.filter(discovery_id__in=ids, user__is_active=True)
        .values("discovery_id", "kind")
        .annotate(total=Count("pk"))
    }
    selected = dict(
        DiscoveryReaction.objects.filter(discovery_id__in=ids, user=user).values_list(
            "discovery_id", "kind"
        )
    )
    return {
        event_id: [
            {
                "kind": kind,
                "label": label,
                "count": counts.get((event_id, kind), 0),
                "selected": selected.get(event_id) == kind,
            }
            for kind, label in DiscoveryReaction.KINDS
        ]
        for event_id in ids
    }


@transaction.atomic
def record_reaction(user, discovery_id, kind, action="set"):
    if kind not in dict(DiscoveryReaction.KINDS) or action not in {"set", "remove"}:
        raise GameError("Choisis une réaction valide.")
    # Serialize requests by player so a retry or two tabs cannot duplicate a reaction.
    account = User.objects.select_for_update().filter(pk=user.pk, is_active=True).first()
    if not account or not account.email_verified:
        raise EmailNotVerified("Vérifie ton email pour réagir aux Échos.")
    event = Discovery.objects.filter(
        pk=discovery_id, source="draw", companion__user__is_active=True
    ).first()
    if not event:
        raise GameError("Cet Écho n’est plus accessible.")
    if event.companion.user_id == account.pk:
        raise GameError("Réagis à la découverte d’un autre joueur.")
    if action == "remove":
        # Removing an old selection must not erase a newer choice from another tab.
        DiscoveryReaction.objects.filter(discovery=event, user=account, kind=kind).delete()
    else:
        DiscoveryReaction.objects.update_or_create(
            discovery=event, user=account, defaults={"kind": kind}
        )
    return event
