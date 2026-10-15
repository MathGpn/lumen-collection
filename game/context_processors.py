from django.conf import settings
from django.utils import timezone

from .capsules import capsule_cards, weekly_probabilities
from .catalog import RARITIES
from .models import Creature, DailyReward, Discovery
from .services import game_state


def game_context(request):
    context = {
        "rarities": RARITIES,
        "weekly_probabilities": weekly_probabilities(),
        "rarity_count": len(RARITIES),
        "capsule_cards": capsule_cards(),
        "total_creatures": Creature.objects.count(),
        "support_email": settings.SUPPORT_EMAIL,
        "operator_name": settings.OPERATOR_NAME,
        "operator_address": settings.OPERATOR_ADDRESS,
        "sentry_enabled": settings.SENTRY_ENABLED,
        "posthog_enabled": settings.POSTHOG_ENABLED,
    }
    if request.user.is_authenticated:
        context["unread_notifications"] = request.user.notifications.filter(
            read_at__isnull=True
        ).count()
        context.update(game_state(request.user))
        context["credit_balance"] = context["balance"]
        quantities = {"classic": context["balance"], **context["capsule_inventory"]}
        context["capsule_cards"] = capsule_cards(quantities, context["market_balance"])
        context["capsules_available"] = sum(quantities.values())
        import uuid

        from .models import WeeklyOpening
        from .rewards import week_start

        context["weekly_opening"] = WeeklyOpening.objects.filter(
            user=request.user, week=week_start()
        ).first()
        context["weekly_request_id"] = uuid.uuid4()
        context["weekly_week"] = week_start().isoformat()
        context["pending_daily_reward"] = (
            DailyReward.objects.filter(
                user=request.user, day=timezone.localdate(), revealed_at__isnull=True
            )
            .order_by("-day")
            .first()
        )
        context["discovery_cursor"] = (
            Discovery.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
        )
    return context
