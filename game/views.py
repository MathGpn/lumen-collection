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
from django.db.models import Count, F, Window
from django.db.models.functions import Rank
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST

from .analytics import analytics_id, track
from .catalog import RARITIES, RARITY_ORDER
from .forms import (
    AnalyticsConsentForm,
    DeleteAccountForm,
    EmailAuthenticationForm,
    NicknameForm,
    RefugeForm,
    SignupForm,
)
from .gameplay import claim_objective, objective_cards, save_refuge, set_appearance
from .models import Creature, CreditMovement, Discovery, Draw, Refuge, SocialAction, User
from .progression import (
    APPEARANCES,
    REFUGE_CAPACITY,
    REFUGE_DECORATIONS,
    REFUGE_THEMES,
    refuge_story,
    unlocked_options,
)
from .reactions import reaction_options
from .services import (
    EmailNotVerified,
    GameError,
    claim_daily,
    claim_daily_challenge,
    consume_rate,
    game_state,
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
                form.add_error(None, "Cette adresse email ou ce pseudo est déjà utilisé.")
            else:
                login(request, user)
                track(user.pk, "account_created", identity=user.pk)
                deliver_verification(request, user)
                return redirect("play")
    return render(request, "game/auth.html", {"form": form, "mode": "signup"})


class EmailLoginView(LoginView):
    authentication_form = EmailAuthenticationForm
    template_name = "game/auth.html"
    extra_context = {"mode": "login"}
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        track(self.request.user.pk, "player_logged_in")
        return response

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


def weekly_data(user):
    from .models import WeeklyOpening
    from .reward_views import serialize_draw
    from .rewards import week_start

    opening = WeeklyOpening.objects.filter(user=user, week=week_start()).first()
    if not opening:
        return None
    return {
        "week": opening.week.isoformat(),
        "results": [serialize_draw(draw) for draw in opening.ordered_draws],
    }


@login_required
def play(request):
    track(request.user.pk, "game_viewed")
    latest = request.user.draws.exclude(capsule_type="weekly").select_related("creature").first()
    total_draws = request.user.draws.count()
    objectives = objective_cards(request.user, total_draws)
    return render(
        request,
        "game/play.html",
        {
            "latest": latest,
            "request_id": uuid.uuid4(),
            "discovered": request.user.collection.count(),
            "total_draws": total_draws,
            "objectives_ready": sum(item["ready"] for item in objectives),
            "preview": Creature.objects.filter(slug__in=["sylve", "astral", "aurora"]),
            "weekly_data": weekly_data(request.user),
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
        result, _ = perform_draw(
            request.user, request_id, request.POST.get("capsule_type", "classic")
        )
    except GameError as exc:
        if wants_json:
            return JsonResponse(
                {"error": str(exc), **game_state(request.user)},
                status=403 if isinstance(exc, EmailNotVerified) else 409,
            )
        messages.error(request, str(exc))
        return redirect("play")
    if wants_json:
        from django.templatetags.static import static

        return JsonResponse(
            {
                "id": result.pk,
                "capsule_type": result.capsule_type,
                "name": result.creature.name,
                "description": result.creature.description,
                "rarity": result.creature.rarity,
                "rarity_label": result.creature.get_rarity_display(),
                "number": result.creature.number,
                "image": static(result.creature.image_path),
                "new": result.was_new,
                **game_state(request.user),
                "discovered": request.user.collection.count(),
                "total_draws": request.user.draws.count(),
                "next_request_id": str(uuid.uuid4()),
                "objectives_ready": sum(item["ready"] for item in objective_cards(request.user)),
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
            "Ton bonus du jour est réclamé : 5 capsules au total !"
            if granted
            else "Tu as déjà reçu ton bonus aujourd'hui.",
        )
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect("play")


@login_required
@require_POST
def challenge_reward(request):
    if limited(request, "challenge", 10, 60, request.user.pk):
        return too_many()
    try:
        granted, _ = claim_daily_challenge(request.user)
        messages.success(
            request,
            "+2 capsules ! Défi quotidien terminé."
            if granted
            else "Tu as déjà reçu la récompense du défi aujourd'hui.",
        )
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect("play")


def visible_discoveries():
    return Discovery.objects.filter(source="draw", companion__user__is_active=True).select_related(
        "companion__user", "companion__creature"
    )


@login_required
def echoes(request):
    page = Paginator(visible_discoveries(), 30).get_page(request.GET.get("page"))
    options = reaction_options(list(page), request.user)
    for event in page:
        event.reaction_options = options[event.pk]
    return render(request, "game/echoes.html", {"page": page})


@login_required
def discovery_updates(request):
    try:
        after = int(request.GET.get("after", "0"))
        if not 0 <= after <= 9223372036854775807:
            raise ValueError
    except (ValueError, TypeError):
        return JsonResponse({"error": "Curseur invalide."}, status=400)
    events = list(visible_discoveries().filter(pk__gt=after).order_by("pk")[:50])
    return JsonResponse(
        {
            "cursor": events[-1].pk if events else after,
            "events": [
                {
                    "id": event.pk,
                    "player": event.companion.user_id,
                    "player_name": event.companion.user.display_name,
                    "name": event.companion.creature.name,
                    "rarity": event.companion.creature.get_rarity_display(),
                }
                for event in events
                if event.companion.user_id != request.user.pk
            ],
        }
    )


@login_required
def collection(request, player_id=None):
    owner = get_object_or_404(User, pk=player_id, is_active=True) if player_id else request.user
    read_only = owner.pk != request.user.pk
    if not read_only:
        track(request.user.pk, "collection_viewed")
    rarity = request.GET.get("rarete", "")
    if rarity not in {r for r, _, _ in RARITIES}:
        rarity = ""
    owned = {item.creature_id: item for item in owner.collection.all()}
    from .market import QUICK_SALE_PRICES, duplicate_cards

    available = (
        {card.creature_id: card.available for card in duplicate_cards(owner)}
        if not read_only
        else {}
    )
    creatures = sorted(Creature.objects.all(), key=lambda c: (RARITY_ORDER[c.rarity], c.number))
    progress_steps = [creature.pk in owned for creature in creatures]
    for creature in creatures:
        item = owned.get(creature.pk)
        creature.owned_count = item.count if item else 0
        creature.sell_available = available.get(creature.pk, 0)
        creature.sell_price = QUICK_SALE_PRICES[creature.rarity]
        creature.sell_request_id = uuid.uuid4()
        creature.appearance = item.appearance if item else "natural"
        creature.appearances = unlocked_options(APPEARANCES, creature.owned_count)
    if rarity in dict((r, label) for r, label, _ in RARITIES):
        creatures = [c for c in creatures if c.rarity == rarity]
    search = request.GET.get("q", "").strip()[:60]
    if search:
        creatures = [c for c in creatures if search.casefold() in c.name.casefold()]
    return render(
        request,
        "game/collection.html",
        {
            "creatures": creatures,
            "selected_rarity": rarity,
            "search": search,
            "discovered": len(owned),
            "copies": sum(item.count for item in owned.values()),
            "progress_steps": progress_steps,
            "owner": owner,
            "read_only": read_only,
        },
    )


@login_required
def objectives(request):
    track(request.user.pk, "objectives_viewed")
    return render(request, "game/objectives.html", {"objectives": objective_cards(request.user)})


@login_required
@require_POST
def objective_reward(request, code):
    if limited(request, "objective", 20, 60, request.user.pk):
        return too_many()
    try:
        claim, granted = claim_objective(request.user, code)
        messages.success(
            request,
            f"{claim.creature.name} rejoint ta collection !"
            if granted
            else "Tu as déjà reçu cette récompense.",
        )
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect("objectives")


@login_required
@require_POST
def appearance(request, creature_id):
    if limited(request, "appearance", 30, 60, request.user.pk):
        return too_many()
    try:
        set_appearance(request.user, creature_id, request.POST.get("appearance", ""))
        messages.success(request, "L'apparence de ton esprit est enregistrée.")
    except GameError as exc:
        messages.error(request, str(exc))
    return redirect("collection")


@login_required
def refuge(request, player_id=None):
    owner = get_object_or_404(User, pk=player_id, is_active=True) if player_id else request.user
    read_only = owner.pk != request.user.pk
    if player_id and request.method != "GET":
        return HttpResponse(status=405)
    if request.method == "GET" and not read_only:
        track(request.user.pk, "refuge_viewed")
    home = Refuge.objects.filter(user=owner).first() or Refuge(user=owner)
    slots = (
        {slot.position: slot for slot in home.slots.select_related("companion__creature")}
        if home.pk
        else {}
    )
    initial = {"name": home.name, "theme": home.theme, "decoration": home.decoration}
    initial.update({f"slot_{position}": slot.companion_id for position, slot in slots.items()})
    form = RefugeForm(owner, request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST":
        if limited(request, "refuge", 30, 60, request.user.pk):
            return too_many()
        if form.is_valid():
            try:
                save_refuge(
                    request.user,
                    form.cleaned_data["name"],
                    form.cleaned_data["theme"],
                    form.cleaned_data["decoration"],
                    [
                        companion.pk if (companion := form.cleaned_data[f"slot_{i}"]) else None
                        for i in range(1, REFUGE_CAPACITY + 1)
                    ],
                )
            except GameError as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(request, "Ton refuge est prêt à accueillir tes compagnons.")
                return redirect("refuge")
    discovered = owner.collection.count()
    fields = list(form)
    return render(
        request,
        "game/refuge.html",
        {
            "refuge": home,
            "scene_slots": [{"position": i, "slot": slots.get(i)} for i in range(1, 7)],
            "refuge_story": refuge_story(slot.companion.creature.slug for slot in slots.values()),
            "form": form,
            "setting_fields": fields[:3],
            "slot_fields": fields[3:],
            "themes": unlocked_options(REFUGE_THEMES, discovered),
            "decorations": unlocked_options(REFUGE_DECORATIONS, discovered),
            "discovered": discovered,
            "owner": owner,
            "read_only": read_only,
            "companion_options": [
                {
                    "value": str(item.pk),
                    "label": f"{item.creature.name} · {item.creature.get_rarity_display()}",
                }
                for item in owner.collection.select_related("creature").order_by("creature__number")
            ],
            "encouraged": SocialAction.objects.filter(
                user=request.user, target=owner, kind="encourage", day=timezone.localdate()
            ).exists(),
            "encouragements": SocialAction.objects.filter(target=owner, kind="encourage")
            .select_related("user")
            .order_by("-created_at")[:10],
        },
    )


@login_required
def leaderboard(request):
    players = (
        User.objects.filter(is_active=True)
        .annotate(discovered=Count("collection", distinct=True))
        .order_by("-discovered", "pk")
    )
    ranked = players.annotate(rank=Window(expression=Rank(), order_by=F("discovered").desc()))
    page = Paginator(ranked, 30).get_page(request.GET.get("page"))
    score = request.user.collection.count()
    return render(
        request,
        "game/leaderboard.html",
        {
            "page": page,
            "my_score": score,
            "my_rank": 1 + players.filter(discovered__gt=score).count(),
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
                from .market import lock_market

                lock_market()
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
    return render(
        request,
        "game/account.html",
        {
            "form": form,
            "analytics_form": AnalyticsConsentForm(
                initial={"analytics_consent": request.user.analytics_consent}
            ),
            "analytics_reference": analytics_id(request.user.pk)
            if settings.POSTHOG_ENABLED or request.user.analytics_consent
            else "",
        },
    )


@login_required
@require_POST
def analytics_preferences(request):
    form = AnalyticsConsentForm(request.POST)
    if form.is_valid():
        consent = form.cleaned_data["analytics_consent"]
        if consent and not settings.POSTHOG_ENABLED:
            messages.error(request, "Les statistiques facultatives ne sont pas activées.")
        else:
            User.objects.filter(pk=request.user.pk).update(analytics_consent=consent)
            messages.success(request, "Ton choix concernant les statistiques est enregistré.")
    return redirect("account")


def rules(request):
    return render(request, "game/rules.html")


@login_required
def nickname(request):
    form = NicknameForm(request.POST if request.method == "POST" else None, instance=request.user)
    if request.method == "POST":
        if limited(request, "nickname", 15, 60, request.user.pk):
            return too_many()
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:
                form.add_error("nickname", "Ce pseudo est déjà utilisé.")
            else:
                messages.success(request, "Ton pseudo est enregistré.")
                return redirect("account")
    return render(request, "game/nickname.html", {"form": form})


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
            "daily_count": CreditMovement.objects.filter(
                kind="daily", currency="capsule", grant_date=today
            ).count(),
            "rarity_counts": Draw.objects.values("creature__rarity").annotate(total=Count("id")),
        },
    )


def release_notes(request):
    from .releases import load_releases

    return render(request, "game/releases.html", {"releases": load_releases()})
