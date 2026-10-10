"""Stable gameplay definitions; changing a reward requires a new objective code."""

OBJECTIVES = (
    {"code": "first_steps", "title": "Les premiers pas", "target": 3, "slug": "sylve"},
    {"code": "tidal_friend", "title": "Un air de marée", "target": 12, "slug": "ondine"},
    {"code": "sunrise", "title": "Au bout du voyage", "target": 40, "slug": "helios"},
    {"code": "eclipse_75", "title": "Soleil et lune", "target": 75, "slug": "eclipse"},
    {"code": "artemis_150", "title": "Gardien des forêts", "target": 150, "slug": "artemis"},
    {"code": "eternity_300", "title": "Un voyage éternel", "target": 300, "slug": "eternite"},
)

APPEARANCES = (
    ("natural", "Naturelle", 1),
    ("glow", "Halo doux", 2),
    ("starlight", "Constellation", 4),
)

REFUGE_THEMES = (
    ("meadow", "Clairière", 0),
    ("coast", "Bord de mer", 8),
    ("night", "Nuit étoilée", 20),
)

REFUGE_DECORATIONS = (
    ("none", "Herbes sauvages", 0),
    ("flowers", "Parterre de fleurs", 3),
    ("stones", "Pierres du rivage", 8),
    ("lanterns", "Lanternes lumineuses", 15),
)

REFUGE_CAPACITY = 6


def unlocked_options(definitions, count):
    return [
        {"value": value, "label": label, "required": required, "unlocked": count >= required}
        for value, label, required in definitions
    ]


def refuge_story(slugs):
    companions = set(slugs)
    if {"mousse", "sylve"} <= companions:
        return "Mousse et Sylve écoutent ensemble les secrets des arbres."
    if {"ondine", "goutte"} <= companions:
        return "Ondine fredonne, et Goutte fait danser les reflets de l'eau."
    if {"helios", "aurora"} <= companions:
        return "Hélios et Aurora réunissent leurs lumières pour veiller sur le refuge."
    if companions:
        return "Tes compagnons prennent leurs habitudes ici, à l'abri du vent."
    return "Un coin tranquille attend les premiers habitants de ton refuge."
