import uuid

from django import forms

from .market import MAX_BID, duplicate_cards
from .models import Creature, User


class PlayerChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"Explorateur #{obj.pk}"


class CreatureChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.name} · {obj.get_rarity_display()}"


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
    offered = CreatureChoiceField(label="Mon doublon", queryset=Creature.objects.none())
    wanted = CreatureChoiceField(label="Son doublon", queryset=Creature.objects.none())
    request_id = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, user, recipient=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["offered"].queryset = duplicate_species(user)
        if recipient:
            self.fields["wanted"].queryset = duplicate_species(recipient)
            self.initial["recipient"] = recipient.pk


class AuctionForm(forms.Form):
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


class BidForm(forms.Form):
    amount = forms.IntegerField(min_value=1, max_value=MAX_BID)
