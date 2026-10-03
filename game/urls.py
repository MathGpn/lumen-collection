from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("jouer/", views.play, name="play"),
    path("collection/", views.collection, name="collection"),
    path("objectifs/", views.objectives, name="objectives"),
    path("objectifs/<slug:code>/recevoir/", views.objective_reward, name="objective_reward"),
    path("collection/<int:creature_id>/apparence/", views.appearance, name="appearance"),
    path("refuge/", views.refuge, name="refuge"),
    path("historique/", views.history, name="history"),
    path("tirage/", views.draw, name="draw"),
    path("bonus/", views.daily, name="daily"),
    path("regles/", views.rules, name="rules"),
    path("confidentialite/", views.privacy, name="privacy"),
    path("compte/", views.account, name="account"),
    path("compte/statistiques/", views.analytics_preferences, name="analytics_preferences"),
    path("compte/inscription/", views.signup, name="signup"),
    path("compte/connexion/", views.EmailLoginView.as_view(), name="login"),
    path("compte/deconnexion/", auth_views.LogoutView.as_view(), name="logout"),
    path("compte/verifier/<str:token>/", views.verify_email_view, name="verify_email"),
    path("compte/renvoyer/", views.resend_verification, name="resend_verification"),
    path("compte/mot-de-passe/", views.SafePasswordResetView.as_view(), name="password_reset"),
    path(
        "compte/mot-de-passe/envoye/",
        auth_views.PasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "compte/reinitialiser/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "compte/reinitialiser/termine/",
        auth_views.PasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    path("suivi/", views.metrics, name="metrics"),
    path("health/", views.health, name="health"),
]
