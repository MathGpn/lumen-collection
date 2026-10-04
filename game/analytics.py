"""Optional, consent-based product events; never part of game transactions."""

import logging
import os
from functools import lru_cache
from uuid import NAMESPACE_URL, uuid5

from django.conf import settings
from django.db import transaction
from django.utils.crypto import salted_hmac
from posthog import Posthog

logger = logging.getLogger(__name__)

EVENT_PROPERTIES = {
    "account_created": set(),
    "email_verified": set(),
    "player_logged_in": set(),
    "game_viewed": set(),
    "collection_viewed": set(),
    "objectives_viewed": set(),
    "refuge_viewed": set(),
    "capsule_opened": {"rarity", "new_discovery"},
    "daily_bonus_claimed": set(),
    "objective_claimed": {"objective"},
    "appearance_selected": {"appearance"},
    "refuge_saved": {"theme", "decoration", "companions_count"},
}


def analytics_id(user_id):
    return salted_hmac("lumen.posthog", str(user_id), algorithm="sha256").hexdigest()


def delivery_failed(error, items):
    # Do not log the payload, keys or provider response.
    status = getattr(error, "status", None)
    logger.warning(
        "PostHog delivery unavailable error_type=%s http_status=%s",
        type(error).__name__,
        status if isinstance(status, int) else "unknown",
    )


@lru_cache(maxsize=4)
def analytics_client(key, host, process_id):
    # Lazy, per-process client: safe with Gunicorn's preload/fork behavior.
    return create_analytics_client(key, host)


def create_analytics_client(key, host, *, sync_mode=False):
    return Posthog(
        key,
        host=host,
        disable_geoip=True,
        enable_exception_autocapture=False,
        enable_local_evaluation=False,
        capture_trace_context=False,
        max_queue_size=200,
        flush_at=10,
        flush_interval=5,
        timeout=3,
        max_retries=1,
        on_error=delivery_failed,
        sync_mode=sync_mode,
    )


def track(user_id, event, properties=None, identity=None):
    if not settings.POSTHOG_ENABLED or event not in EVENT_PROPERTIES:
        return
    properties = {
        key: value
        for key, value in (properties or {}).items()
        if key in EVENT_PROPERTIES[event] and isinstance(value, (str, bool, int))
    }

    def send():
        try:
            from .models import User

            # Recheck after commit: revoked consent and deleted accounts are skipped.
            if not User.objects.filter(pk=user_id, analytics_consent=True, is_active=True).exists():
                return
            distinct_id = analytics_id(user_id)
            client = analytics_client(
                settings.POSTHOG_PROJECT_API_KEY, settings.POSTHOG_HOST, os.getpid()
            )
            event_id = client.capture(
                event,
                distinct_id=distinct_id,
                properties={
                    **properties,
                    "$process_person_profile": False,
                    "environment": settings.POSTHOG_ENVIRONMENT,
                },
                uuid=str(uuid5(NAMESPACE_URL, f"{distinct_id}:{event}:{identity}"))
                if identity is not None
                else None,
            )
            if not event_id:
                logger.warning("PostHog event not queued")
        except Exception:
            # Analytics failures must not turn a committed draw into an HTTP error.
            logger.warning("PostHog event unavailable")

    transaction.on_commit(send, robust=True)
