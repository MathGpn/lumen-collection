import os

import pytest

from game.models import Creature, User
from game.tests.helpers import PASSWORD, seed_catalog


@pytest.fixture(autouse=True)
def game_catalog(transactional_db):
    seed_catalog()


@pytest.fixture
def player(transactional_db):
    return User.objects.create_user(
        "browser@example.invalid", PASSWORD, email_verified=True, nickname="BrowserPlayer"
    )


@pytest.fixture(autouse=True)
def browser_errors(page):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    yield
    assert not errors, f"Browser JavaScript errors: {errors}"


@pytest.fixture
def login_player(page, live_server, player):
    page.goto(f"{live_server.url}/compte/connexion/")
    page.get_by_label("Adresse email", exact=True).fill(player.email)
    page.get_by_label("Mot de passe", exact=True).fill(PASSWORD)
    page.get_by_role("button", name="Entrer dans l'archipel").click()
    page.wait_for_url(f"{live_server.url}/jouer/")
    return player


@pytest.fixture
def fixed_draw(monkeypatch, transactional_db):
    creature = Creature.objects.get(slug="mousse")
    monkeypatch.setattr("game.services.choose_creature", lambda capsule_type="classic": creature)
    return creature


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args):
    executable = os.environ.get("LUMEN_BROWSER_EXECUTABLE")
    if executable:
        return {**browser_type_launch_args, "executable_path": executable}
    return browser_type_launch_args
