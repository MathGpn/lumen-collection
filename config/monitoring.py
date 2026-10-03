"""Sentry error reporting with minimal request data."""

import logging
import re
from urllib.parse import urlsplit

import sentry_sdk
from django.conf import settings
from django.urls import Resolver404, resolve
from sentry_sdk.integrations.django import DjangoIntegration
from sentry_sdk.integrations.logging import LoggingIntegration


def scrub_event(event, hint):
    # These can contain SQL parameters, email links, session data or account details.
    for key in ("user", "extra", "breadcrumbs"):
        event.pop(key, None)
    request = event.get("request")
    if request:
        clean_request = {"method": request.get("method")}
        try:
            route = resolve(urlsplit(request.get("url", "")).path).route
        except (Resolver404, ValueError):
            route = "[unresolved]"
        clean_request["url"] = f"{settings.SITE_URL}/{route}"
        event["request"] = clean_request

    # PostgreSQL DETAIL can reproduce an entire row, including account data.
    for exception in event.get("exception", {}).get("values", []):
        value = exception.get("value", "")
        value = re.sub(r"(?ms)^DETAIL:.*", "[database details removed]", value)
        value = re.sub(r"https?://\S+", "[url removed]", value)
        exception["value"] = re.sub(r"[\w.+-]+@[\w.-]+\.[\w-]+", "[email removed]", value)
        for frame in exception.get("stacktrace", {}).get("frames", []):
            frame.pop("vars", None)
    # Error log text can include arbitrary formatting arguments supplied by callers.
    if "logentry" in event:
        event["logentry"] = {"message": "Application error (see Render logs)"}
    return event


def configure_sentry(dsn, environment, release):
    if not dsn:
        return
    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=release,
        integrations=[
            DjangoIntegration(transaction_style="function_name"),
            LoggingIntegration(level=None, event_level=logging.ERROR),
        ],
        auto_enabling_integrations=False,
        send_default_pii=False,
        include_local_variables=False,
        max_request_body_size="never",
        max_breadcrumbs=0,
        traces_sample_rate=0.0,
        profiles_sample_rate=0.0,
        trace_propagation_targets=[],
        auto_session_tracking=False,
        enable_logs=False,
        before_send=scrub_event,
    )
