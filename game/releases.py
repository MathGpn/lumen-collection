"""Player-facing notes shipped with the running application version."""

import json
from datetime import date
from pathlib import Path


def load_releases():
    releases = json.loads(Path(__file__).with_name("releases.json").read_text(encoding="utf-8"))
    seen = set()
    if not isinstance(releases, list) or not releases:
        raise ValueError("Au moins une version est requise.")
    for release in releases:
        version = release["version"]
        if not isinstance(version, str) or not version.strip() or version in seen:
            raise ValueError("Chaque version doit avoir un identifiant unique.")
        seen.add(version)
        date.fromisoformat(release["date"])
        for key in ("new", "fixes"):
            if not isinstance(release[key], list) or any(
                not isinstance(item, str) or not item.strip() for item in release[key]
            ):
                raise ValueError("Les nouveautés et corrections doivent être des listes de textes.")
        if not release["new"] and not release["fixes"]:
            raise ValueError("Une version doit décrire ses changements.")
    return sorted(releases, key=lambda release: release["date"], reverse=True)
