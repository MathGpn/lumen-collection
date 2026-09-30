import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, PasswordResetView
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST

from .catalog import RARITIES
from .forms import DeleteAccountForm, EmailAuthenticationForm, SignupForm
from .models import Creature, CreditMovement, Draw, User
from .services import (
    EmailNotVerified,
    GameError,
    claim_daily,
    consume_rate,
    perform_draw,
    send_verification,
    verify_email,
)

logger = logging.getLogger(__name__)


def limited(request, scope, limit=15, seconds=60, identity=None):
    # Never trust client-supplied forwarding headers for access control.
    identity = identity if identity is not None else request.META.get("REMOTE_ADDR", "unknown")
    return not consume_rate(scope, identity, limit, seconds)


def too_many():
    response = HttpResponse("Trop de tentatives. Patiente un peu avant de réessayer.", status=429)
    response["Retry-After"] = "60"
    return response


def home(request):
    return render(
        request,
        "game/home.html",
        {"featured": Creature.objects.filter(slug__in=["mousse", "astral", "aurora"])},
    )


def deliver_verification(request, user):
    try:
        send_verification(user)
        messages.success(
            request, "Un lien de vérification vient de t'être envoyé. Vérifie aussi tes spams."
        )
    except RuntimeError:
        logger.warning("Verification email delivery unavailable")
        messages.warning(
            request,
            "Ton compte est créé, mais l'email n'a pas pu être envoyé. Réessaie depuis ton compte.",
        )


def signup(request):
    if request.user.is_authenticated:
        return redirect("play")
    form = SignupForm(request.POST or None)
    if request.method == "POST":
        if limited(request, "signup", limit=10, seconds=3600):
            return too_many()
        if form.is_valid():
            try:
                user = form.save()
            except IntegrityError:
                form.add_error("email", "Cette adresse est déjà utilisée.")
            else:
                login(request, user)
                deliver_verification(request, user)
                return redirect("play")
    return render(request, "game/auth.html", {"form": form, "mode": "signup"})


class EmailLoginView(LoginView):
    authentication_form = EmailAuthenticationForm
    template_name = "game/auth.html"
    extra_context = {"mode": "login"}
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        identity = request.POST.get("username", "").strip().lower()[:254]
        if limited(request, "login-email", 10, 600, identity) or limited(
            request, "login-ip", 100, 600
        ):
            return too_many()
        return super().post(request, *args, **kwargs)


class SafePasswordResetView(PasswordResetView):
    template_name = "registration/password_reset_form.html"
    email_template_name = "registration/password_reset_email.txt"
    subject_template_name = "registration/password_reset_subject.txt"
    success_url = reverse_lazy("password_reset_done")

    def post(self, request, *args, **kwargs):
        identity = request.POST.get("email", "").strip().lower()[:254]
        if limited(request, "reset-email", 3, 3600, identity) or limited(
            request, "reset-ip", 30, 3600
        ):
            return too_many()
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        try:
            form.save(
                use_https=settings.SITE_URL.startswith("https://"),
                domain_override=settings.SITE_URL.split("://", 1)[-1],
                email_template_name=self.email_template_name,
                subject_template_name=self.subject_template_name,
                from_email=settings.DEFAULT_FROM_EMAIL,
                request=self.request,
            )
        except RuntimeError:
            logger.warning("Password reset email delivery unavailable")
        return redirect(self.success_url)


def verify_email_view(request, token):
    # GET only displays confirmation: mail scanners must not consume the link.
    if request.method == "POST":
        try:
            verify_email(token)
        except GameError as exc:
            messages.error(request, str(exc))
            return redirect("play" if request.user.is_authenticated else "login")
        messages.success(request, "Adresse vérifiée ! Ta collection peut commencer.")
        return redirect("play" if request.user.is_authenticated else "login")
    return render(request, "game/verify.html")


@login_required
@require_POST
def resend_verification(request):
    if request.user.email_verified:
        return redirect("play")
    if limited(request, "verify", 3, 3600, request.user.pk):
        return too_many()
    deliver_verification(request, request.user)
    return redirect("play")


@login_required
def play(request):
    latest = request.user.draws.select_related("creature").first()
    return render(
        request,
        "game/play.html",
        {
            "latest": latest,
            "request_id": uuid.uuid4(),
            "discovered": request.user.collection.count(),
            "total_draws": request.user.draws.count(),
            "preview": Creature.objects.filter(slug__in=["sylve", "astral", "aurora"]),
        },
    )


@login_required
@require_POST
def draw(request):
    wants_json = request.headers.get("Accept") == "application/json"
    try:
        request_id = uuid.UUID(request.POST.get("request_id", ""))
    except (ValueError, TypeError, AttributeError):
        if wants_json:
            return JsonResponse({"error": "Identifiant de tirage invalide."}, status=400)
        messages.error(request, "Identifiant de tirage invalide. Recharge la page.")
        return redirect("play")
    if limited(request, "draw", 30, 60, request.user.pk):
        if wants_json:
            response = JsonResponse(
                {"error": "Patiente quelques instants avant de tirer à nouveau."}, status=429
            )
            response["Retry-After"] = "60"
            return response
        return too_many()
    try:
        result, balance = perform_draw(request.user, request_id)
    except GameError as exc:
        if wants_json:
            return JsonResponse(
                {"error": str(exc)}, status=403 if isinstance(exc, EmailNotVerified) else 409
            )
        messages.error(request, str(exc))
        return redirect("play")
    if wants_json:
        from django.templatetags.static import static

        return JsonResponse(
            {
                "id": result.pk,
                "name": result.creature.name,
                "description": result.creature.description,
                "rarity": result.creature.rarity,
                "rarity_label": result.creature.get_rarity_display(),
                "number": result.creature.number,
                "image": static(result.creature.image_path),
                "new": result.was_new,
                "balance": balance,
                "discovered": request.user.collection.count(),
                "total_draws": request.user.draws.count(),
                "next_request_id": str(uuid.uuid4()),
            }
        )
    messages.success(
        request,
        f"Tu as découvert {result.creature.name} !"
        if result.was_new
        else f"Un nouvel exemplaire de {result.creature.name} !",
    )
    return redirect("play")


@login_required
@require_POST
def daily(request):
    if limited(request, "daily", 10, 60, request.user.pk):
        return too_many()
    try:
        granted, _ = claim_daily(request.user)
        messages.success(
            request,
            "+3 crédits ! Bonne exploration."
            if granted
            else "Tu as déjà reçu ton bonus aujourd'hui.",
        )
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect("play")


@login_required
def collection(request):
    rarity = request.GET.get("rarete", "")
    owned = {item.creature_id: item.count for item in request.user.collection.all()}
    creatures = list(Creature.objects.all())
    for creature in creatures:
        creature.owned_count = owned.get(creature.pk, 0)
    if rarity in dict((r, label) for r, label, _ in RARITIES):
        creatures = [c for c in creatures if c.rarity == rarity]
    return render(
        request,
        "game/collection.html",
        {
            "creatures": creatures,
            "selected_rarity": rarity,
            "discovered": len(owned),
            "copies": sum(owned.values()),
            "progress_steps": range(len(owned)),
        },
    )


@login_required
def history(request):
    page = Paginator(request.user.draws.select_related("creature"), 20).get_page(
        request.GET.get("page")
    )
    return render(request, "game/history.html", {"page": page})


@login_required
def account(request):
    form = DeleteAccountForm(request.user, request.POST or None)
    if request.method == "POST":
        if limited(request, "delete", 5, 600, request.user.pk):
            return too_many()
        if form.is_valid():
            with transaction.atomic():
                user = User.objects.select_for_update().get(pk=request.user.pk)
                # Recheck inside the lock in case a concurrent reset changed the password.
                if not user.check_password(form.cleaned_data["password"]):
                    form.add_error("password", "Mot de passe incorrect.")
                else:
                    logout(request)
                    user.delete()
                    messages.success(
                        request,
                        "Ton compte et toutes les données de ta collection ont été supprimés.",
                    )
                    return redirect("home")
    return render(request, "game/account.html", {"form": form})


def rules(request):
    return render(request, "game/rules.html")


def privacy(request):
    return render(request, "game/privacy.html")


def health(request):
    # A readiness check: an app with an unavailable database must not look healthy.
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})


@login_required
def metrics(request):
    if not request.user.is_staff:
        return HttpResponse(status=403)
    today = timezone.localdate()
    yesterday = today - timedelta(days=1)
    prior = set(Draw.objects.filter(created_at__date=yesterday).values_list("user_id", flat=True))
    current = set(Draw.objects.filter(created_at__date=today).values_list("user_id", flat=True))
    return render(
        request,
        "game/metrics.html",
        {
            "accounts": User.objects.count(),
            "verified": User.objects.filter(email_verified=True).count(),
            "active": len(current),
            "returning": len(current & prior),
            "prior": len(prior),
            "draw_count": Draw.objects.count(),
            "daily_count": CreditMovement.objects.filter(kind="daily", grant_date=today).count(),
            "rarity_counts": Draw.objects.values("creature__rarity").annotate(total=Count("id")),
        },
    )
