from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_POST

from .reactions import reaction_options, record_reaction
from .services import EmailNotVerified, GameError
from .views import limited, too_many, visible_discoveries


@login_required
@require_POST
def discovery_react(request, discovery_id):
    if limited(request, "echo-reaction", 40, 60, request.user.pk):
        return too_many()
    get_object_or_404(visible_discoveries(), pk=discovery_id)
    wants_json = request.headers.get("Accept") == "application/json"
    try:
        event = record_reaction(
            request.user,
            discovery_id,
            request.POST.get("kind"),
            request.POST.get("action", "set"),
        )
    except GameError as exc:
        if wants_json:
            return JsonResponse(
                {"error": str(exc)}, status=403 if isinstance(exc, EmailNotVerified) else 400
            )
        messages.error(request, str(exc))
    else:
        if wants_json:
            return JsonResponse({"reactions": reaction_options([event], request.user)[event.pk]})
        messages.success(
            request,
            "Ta réaction a été retirée."
            if request.POST.get("action") == "remove"
            else "Ta réaction est enregistrée !",
        )
    page = request.POST.get("page", "1")
    if not page.isdecimal() or len(page) > 9 or int(page) < 1:
        page = "1"
    return HttpResponseRedirect(f"{reverse('echoes')}?page={int(page)}#echo-{discovery_id}")
