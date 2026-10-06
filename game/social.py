from django.db import transaction
from django.utils import timezone

from .market import lock_accounts, lock_market
from .models import SocialAction, User
from .services import GameError, lock_wallet


@transaction.atomic
def record_social(user, target_id, kind):
    if kind not in {"visit", "encourage"} or target_id == user.pk:
        raise GameError("Choisis le refuge d'un autre joueur.")
    lock_market()
    lock_accounts([user.pk, target_id], require_verified=False)
    lock_wallet(user)
    if not User.objects.filter(pk=target_id, is_active=True).exists():
        raise GameError("Ce refuge n'est plus accessible.")
    _, created = SocialAction.objects.get_or_create(
        user=user, target_id=target_id, kind=kind, day=timezone.localdate()
    )
    return created
