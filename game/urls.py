from django.contrib.auth import views as auth_views
from django.urls import path

from . import market_views, notifications, payment_views, reaction_views, reward_views, views

urlpatterns = [
    path("credits/", payment_views.credit_shop, name="credit_shop"),
    path("paiements/checkout/", payment_views.checkout, name="payment_checkout"),
    path("paiements/stripe/webhook/", payment_views.stripe_webhook, name="stripe_webhook"),
    path("paiements/<uuid:purchase_id>/", payment_views.payment_result, name="payment_result"),
    path(
        "paiements/<uuid:purchase_id>/statut/", payment_views.payment_status, name="payment_status"
    ),
    path("capsules/hebdomadaire/ouvrir/", reward_views.weekly_open, name="weekly_open"),
    path("collection/<int:creature_id>/vendre/", reward_views.quick_sale, name="quick_sale"),
    path("encheres/actualites/", reward_views.auction_updates, name="auction_updates"),
    path("", views.home, name="home"),
    path("jouer/", views.play, name="play"),
    path("collection/", views.collection, name="collection"),
    path("objectifs/", views.objectives, name="objectives"),
    path("objectifs/<slug:code>/recevoir/", views.objective_reward, name="objective_reward"),
    path("collection/<int:creature_id>/apparence/", views.appearance, name="appearance"),
    path("refuge/", views.refuge, name="refuge"),
    path("classement/", views.leaderboard, name="leaderboard"),
    path("joueurs/<int:player_id>/collection/", views.collection, name="player_collection"),
    path("joueurs/<int:player_id>/refuge/", views.refuge, name="player_refuge"),
    path("historique/", views.history, name="history"),
    path("tirage/", views.draw, name="draw"),
    path("bonus/", views.daily, name="daily"),
    path("defi/recevoir/", views.challenge_reward, name="challenge_reward"),
    path("echos/", views.echoes, name="echoes"),
    path("echos/actualites/", views.discovery_updates, name="discovery_updates"),
    path(
        "echos/<int:discovery_id>/reaction/", reaction_views.discovery_react, name="discovery_react"
    ),
    path(
        "marche/mission/recevoir/", market_views.market_mission_reward, name="market_mission_reward"
    ),
    path("marche/", market_views.marketplace, name="marketplace"),
    path("encheres/", market_views.auctions, name="auctions"),
    path("echanges/", market_views.trades, name="trades"),
    path(
        "marche/capsules/<slug:capsule_type>/acheter/", market_views.capsule_buy, name="capsule_buy"
    ),
    path(
        "bonus/quotidien/<int:reward_id>/reveler/",
        market_views.daily_reward_reveal,
        name="daily_reward_reveal",
    ),
    path("nouveautes/", views.release_notes, name="release_notes"),
    path("notifications/", notifications.inbox, name="notifications"),
    path("notifications/actualites/", notifications.updates, name="notification_updates"),
    path("notifications/lire/", notifications.mark_read, name="notifications_read"),
    path(
        "marche/encheres/<int:auction_id>/acheter/",
        market_views.auction_buy_now,
        name="auction_buy_now",
    ),
    path("marche/boutique/<int:offer_id>/acheter/", market_views.shop_buy, name="shop_buy"),
    path("marche/echanges/proposer/", market_views.trade_create, name="trade_create"),
    path(
        "marche/echanges/<int:trade_id>/<slug:action>/",
        market_views.trade_respond,
        name="trade_respond",
    ),
    path("marche/encheres/creer/", market_views.auction_create, name="auction_create"),
    path("marche/encheres/<int:auction_id>/offrir/", market_views.auction_bid, name="auction_bid"),
    path(
        "marche/encheres/<int:auction_id>/annuler/",
        market_views.auction_cancel,
        name="auction_cancel",
    ),
    path("joueurs/<int:player_id>/<slug:kind>/", market_views.social_action, name="social_action"),
    path("regles/", views.rules, name="rules"),
    path("confidentialite/", views.privacy, name="privacy"),
    path("compte/", views.account, name="account"),
    path("compte/pseudo/", views.nickname, name="nickname"),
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
