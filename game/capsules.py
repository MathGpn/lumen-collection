"""Capsule definitions shared by purchase, draw and probability displays."""

from .catalog import RARITIES

CAPSULE_TYPES = (
    ("classic", "Classique"),
    ("rare", "Rare"),
    ("epic", "Épique"),
    ("legendary", "Légendaire"),
)
CAPSULE_PRICES = {"rare": 20, "epic": 60, "legendary": 150}
CAPSULE_WEIGHTS = {
    "classic": (60, 24, 10, 4, 1.5, 0.5),
    "rare": (29, 30, 25, 10, 4, 2),
    "epic": (10, 18, 35, 25, 8, 4),
    "legendary": (0, 0, 37, 40, 17, 6),
}


def capsule_cards(quantities=None, balance=0):
    quantities = quantities or {}
    return [
        {
            "type": kind,
            "label": label,
            "price": CAPSULE_PRICES.get(kind),
            "count": quantities.get(kind, 0),
            "can_buy": balance >= CAPSULE_PRICES.get(kind, 0),
            "probabilities": [
                (rarity, name, weight)
                for (rarity, name, _), weight in zip(RARITIES, CAPSULE_WEIGHTS[kind], strict=True)
            ],
        }
        for kind, label in CAPSULE_TYPES
    ]
