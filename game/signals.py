from django.contrib.auth.signals import user_logged_in
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from .models import User


@receiver(pre_delete, sender=User)
def release_market_reservations(sender, instance, **kwargs):
    from .market import retire_market_user

    retire_market_user(instance.pk)


@receiver(user_logged_in)
def grant_login_credits(sender, user, **kwargs):
    if user.is_active and user.email_verified:
        from .services import grant_market_daily

        grant_market_daily(user)
