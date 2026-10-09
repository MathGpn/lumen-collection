class NicknameRequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.user.is_authenticated
            and not request.user.nickname
            and not request.path.startswith(("/compte/", "/admin/", "/static/", "/health/"))
        ):
            from django.shortcuts import redirect

            return redirect("nickname")
        return self.get_response(request)


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "script-src 'self'; font-src 'self'; connect-src 'self'; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
        )
        response["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.user.is_authenticated or request.path.startswith("/compte/"):
            response["Cache-Control"] = "no-store"
        return response


class MarketDailyMiddleware:
    """Also grants on return visits with an existing authenticated session."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and request.user.is_active and request.user.email_verified:
            from django.utils import timezone

            from .models import CreditMovement
            from .services import grant_market_daily

            if not CreditMovement.objects.filter(
                wallet__user=request.user,
                currency="market",
                kind="daily",
                grant_date=timezone.localdate(),
            ).exists():
                grant_market_daily(request.user)
        return self.get_response(request)
