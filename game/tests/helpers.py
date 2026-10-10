from hashlib import sha256

from game.catalog import CATALOG
from game.models import Creature, User

PASSWORD = "Jardin!Lumineux2026"


def make_user(email="explorateur@example.com", verified=True):
    return User.objects.create_user(
        email,
        PASSWORD,
        email_verified=verified,
        nickname="Joueur_" + sha256(email.encode()).hexdigest()[:10],
    )


def seed_catalog():
    for number, (slug, name, rarity, description, *_rest) in enumerate(CATALOG, 1):
        Creature.objects.get_or_create(
            slug=slug,
            defaults={
                "name": name,
                "rarity": rarity,
                "description": description,
                "number": number,
            },
        )


def grant_market_daily(user):
    from game.services import grant_market_daily as grant

    return grant(user)
