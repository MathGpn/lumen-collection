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


# Each weekly slot has its own distribution: guarantees do not inflate top rarities.
WEEKLY_SLOTS = (
    ("common", (60, 24, 10, 4, 1.5, 0.5)),
    ("uncommon", (0, 64, 28, 6, 1.5, 0.5)),
    ("rare", (0, 0, 90, 8, 1.5, 0.5)),
    ("rare", (0, 0, 90, 8, 1.5, 0.5)),
    ("epic", (0, 0, 0, 98, 1.5, 0.5)),
)


def weekly_probabilities():
    return [
        {
            "position": i,
            "minimum": dict((r, label) for r, label, _ in RARITIES)[minimum],
            "probabilities": [
                (rarity, label, weight)
                for (rarity, label, _), weight in zip(RARITIES, weights, strict=True)
            ],
        }
        for i, (minimum, weights) in enumerate(WEEKLY_SLOTS, 1)
    ]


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
