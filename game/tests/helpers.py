from game.catalog import CATALOG
from game.models import Creature, User

PASSWORD = "Jardin!Lumineux2026"


def make_user(email="explorateur@example.com", verified=True):
    return User.objects.create_user(email, PASSWORD, email_verified=verified)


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
