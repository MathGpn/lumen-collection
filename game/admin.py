from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (
    Creature,
    CreditMovement,
    Draw,
    ObjectiveClaim,
    OwnedCreature,
    PaymentPurchase,
    Refuge,
    RefugeSlot,
    StripeWebhookEvent,
    User,
    Wallet,
)

admin.site.site_header = "Lumen · Administration"
admin.site.site_title = "Lumen"
admin.site.index_title = "Comptes et activité — suivi : /suivi/"


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(User)
class AccountAdmin(UserAdmin):
    ordering = ("-date_joined",)
    list_display = ("email", "nickname", "email_verified", "date_joined", "last_login", "is_active")
    search_fields = ("email", "nickname")
    fieldsets = (
        (None, {"fields": ("email", "nickname", "email_verified", "is_active")}),
        ("Permissions", {"fields": ("is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    readonly_fields = ("email", "nickname", "email_verified", "last_login", "date_joined")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Creature)
class CreatureAdmin(ReadOnlyAdmin):
    list_display = ("number", "name", "rarity")
    list_filter = ("rarity",)


@admin.register(Wallet)
class WalletAdmin(ReadOnlyAdmin):
    list_display = ("user", "balance", "market_balance")
    search_fields = ("user__email",)


@admin.register(Draw)
class DrawAdmin(ReadOnlyAdmin):
    list_display = ("user", "creature", "created_at", "was_new")
    list_filter = ("creature__rarity", "created_at")
    search_fields = ("user__email", "creature__name")


@admin.register(CreditMovement)
class MovementAdmin(ReadOnlyAdmin):
    list_display = ("wallet", "currency", "kind", "amount", "created_at")
    list_filter = ("currency", "kind")


@admin.register(OwnedCreature)
class CollectionAdmin(ReadOnlyAdmin):
    list_display = ("user", "creature", "count", "appearance", "discovered_at")


@admin.register(ObjectiveClaim)
class ObjectiveAdmin(ReadOnlyAdmin):
    list_display = ("user", "code", "creature", "claimed_at")


@admin.register(Refuge)
class RefugeAdmin(ReadOnlyAdmin):
    list_display = ("user", "name", "theme", "decoration")


@admin.register(RefugeSlot)
class RefugeSlotAdmin(ReadOnlyAdmin):
    list_display = ("refuge", "position", "companion")


@admin.register(PaymentPurchase)
class PaymentPurchaseAdmin(ReadOnlyAdmin):
    list_display = (
        "id",
        "user",
        "credits",
        "price_euros",
        "status",
        "refunded_amount_cents",
        "created_at",
    )
    list_filter = ("status", "created_at")
    search_fields = ("id", "stripe_session_id", "stripe_payment_intent_id", "user__email")


@admin.register(StripeWebhookEvent)
class StripeWebhookEventAdmin(ReadOnlyAdmin):
    list_display = ("event_id", "event_type", "purchase", "processed_at")
    list_filter = ("event_type", "processed_at")
    search_fields = ("event_id",)
