import uuid

from django import forms
from django.db.models import Exists, OuterRef

from .market import MAX_BID, duplicate_cards, suggested_trades
from .models import Creature, OwnedCreature, User


class PlayerChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.display_name


class CreatureChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.name} · {obj.get_rarity_display()}"


class TradeCreatureChoiceField(CreatureChoiceField):
    def __init__(self, *args, missing_label, **kwargs):
        self.missing_label = missing_label
        super().__init__(*args, **kwargs)

    def label_from_instance(self, obj):
        label = super().label_from_instance(obj)
        return f"{label} · {self.missing_label}" if getattr(obj, "needed", False) else label


def trade_species(user, other):
    owned = OwnedCreature.objects.filter(user=other, creature_id=OuterRef("pk"), count__gt=0)
    return duplicate_species(user).annotate(needed=~Exists(owned)).order_by("-needed", "number")


def duplicate_species(user):
    return Creature.objects.filter(pk__in=[c.creature_id for c in duplicate_cards(user)])


class PartnerForm(forms.Form):
    player = PlayerChoiceField(label="Joueur avec qui échanger", queryset=User.objects.none())

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["player"].queryset = (
            User.objects.filter(is_active=True, email_verified=True)
            .exclude(pk=user.pk)
            .order_by("pk")
        )


class TradeForm(forms.Form):
    recipient = forms.IntegerField(widget=forms.HiddenInput)
    offered = TradeCreatureChoiceField(
        label="Mon doublon", queryset=Creature.objects.none(), missing_label="Lui manque"
    )
    wanted = TradeCreatureChoiceField(
        label="Son doublon", queryset=Creature.objects.none(), missing_label="Te manque"
    )
    request_id = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, user, recipient=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.suggestions = []
        if recipient:
            self.fields["offered"].queryset = trade_species(user, recipient)
            self.fields["wanted"].queryset = trade_species(recipient, user)
            offered = list(self.fields["offered"].queryset)
            wanted = list(self.fields["wanted"].queryset)
            self.suggestions = suggested_trades(
                [creature for creature in offered if creature.needed],
                [creature for creature in wanted if creature.needed],
            )
            self.initial["recipient"] = recipient.pk
            if not self.is_bound:
                for name, choices in (("offered", offered), ("wanted", wanted)):
                    valid_ids = {str(creature.pk) for creature in choices}
                    if str(self.initial.get(name)) not in valid_ids:
                        self.initial.pop(name, None)
                        if self.suggestions:
                            self.initial[name] = self.suggestions[0][name].pk
        else:
            self.fields["offered"].queryset = duplicate_species(user)


class AuctionForm(forms.Form):
    buy_now_price = forms.IntegerField(
        label="Prix d'achat immédiat (crédits, facultatif)",
        min_value=1,
        max_value=MAX_BID,
        required=False,
    )
    creature = CreatureChoiceField(
        label="Doublon à mettre aux enchères", queryset=Creature.objects.none()
    )
    price = forms.IntegerField(
        label="Prix de départ (crédits)", min_value=1, max_value=MAX_BID, initial=3
    )
    request_id = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["creature"].queryset = duplicate_species(user)
        self.order_fields(["creature", "price", "buy_now_price", "request_id"])

    def clean(self):
        data = super().clean()
        if (
            data.get("buy_now_price")
            and data.get("price")
            and data["buy_now_price"] < data["price"]
        ):
            self.add_error(
                "buy_now_price",
                "Le prix d'achat immédiat doit être au moins égal au prix de départ.",
            )
        return data


class BidForm(forms.Form):
    amount = forms.IntegerField(min_value=1, max_value=MAX_BID)


class SaleForm(forms.Form):
    creature = CreatureChoiceField(label="Doublon à vendre", queryset=Creature.objects.none())
    price = forms.IntegerField(label="Prix de vente (crédits)", min_value=1, max_value=MAX_BID)
    request_id = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, user, *args, **kwargs):
        kwargs.setdefault("auto_id", "sale_%s")
        super().__init__(*args, **kwargs)
        self.fields["creature"].queryset = duplicate_species(user)
