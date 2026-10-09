from django.conf import settings

from .catalog import RARITIES
from .models import Creature, Discovery
from .services import game_state


def game_context(request):
    context = {
        "rarities": RARITIES,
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
        context["discovery_cursor"] = (
            Discovery.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
        )
    return context
