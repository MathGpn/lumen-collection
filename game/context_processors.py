from django.conf import settings
from django.utils import timezone

from .catalog import RARITIES
from .models import CreditMovement, Wallet


def game_context(request):
    context = {
        "rarities": RARITIES,
        "support_email": settings.SUPPORT_EMAIL,
        "operator_name": settings.OPERATOR_NAME,
        "operator_address": settings.OPERATOR_ADDRESS,
    }
    if request.user.is_authenticated:
        wallet = Wallet.objects.filter(user=request.user).first()
        context["credit_balance"] = wallet.balance if wallet else 0
        context["daily_available"] = (
            wallet
            and not CreditMovement.objects.filter(
                wallet=wallet, kind="daily", grant_date=timezone.localdate()
            ).exists()
        )
    return context
