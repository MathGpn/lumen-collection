# Lumen · Un monde à collectionner

Jeu web gratuit en français : 20 créatures originales, quatre raretés et collection persistante. Django 5.2 LTS, Python 3.12, PostgreSQL, templates et JavaScript léger. Les achats ne sont pas activés.

## Lancer en local

Installer [uv](https://docs.astral.sh/uv/getting-started/installation/), puis depuis le dossier du projet :

```powershell
Copy-Item .env.example .env  # seulement si .env n'existe pas déjà
uv sync --frozen
uv run python manage.py migrate
uv run python manage.py runserver
```

Ouvrir `http://127.0.0.1:8000`. En développement, les emails et leurs liens sont affichés dans le terminal. L'inscription demande une confirmation d'âge ; l'adresse doit être vérifiée pour jouer. L'email de vérification ouvre une page avec un bouton de confirmation afin que les scanners de messagerie ne consomment pas le lien.

SQLite est disponible **uniquement pour le développement**. Pour tester les verrous de crédits, configurer `DATABASE_URL` avec PostgreSQL. La production refuse de démarrer avec SQLite, des secrets manquants ou une configuration email incomplète.

```powershell
uv run python manage.py createsuperuser
uv run python manage.py test --verbosity 2
uv run ruff check .
uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
```

Les trois tests de concurrence sont exécutés avec PostgreSQL et ignorés avec SQLite. La CI les exécute avec PostgreSQL 17. Administration : `/admin/` ; statistiques staff : `/suivi/`.

## Règles

- 10 crédits à la création du compte, puis 3 crédits réclamables une fois par jour civil à Paris, sans rattrapage.
- Un tirage coûte 1 crédit. Commun 65 %, peu commun 25 %, rare 9 %, légendaire 1 %.
- Une créature choisie uniformément dans la rareté obtenue. Doublons conservés ; aucun échange, revente, recyclage ou garantie.
- Solde, attribution et mouvement de crédit dans une transaction. Identifiant UUID propre à chaque demande, rejouable sans nouveau débit ; verrous PostgreSQL sur le compte et le portefeuille.
- Limites d'abus stockées en base, partagées entre processus. Les en-têtes réseau fournis par le client ne sont pas utilisés comme preuve d'identité. Un proxy mutualisé peut donc partager une limite réseau ; les limites par compte/email restent séparées.

Les 20 illustrations sont des SVG originaux intégrés. Pour les régénérer : `uv run python tools/generate_art.py`. Le catalogue initial est figé dans une migration ; modifier seulement `game/catalog.py` ne modifie pas les données déjà déployées.

## Publication

Le Blueprint Render, les scripts et le guide [de déploiement et de restauration](docs/DEPLOYMENT.md) sont fournis. Il faut connecter Render au dépôt GitHub, créer Neon, vérifier le domaine Resend et renseigner les variables privées. Aucune clé de paiement ni aucun compte cloud ne sont inclus.

Les dépendances sont verrouillées dans `uv.lock`. Mettre régulièrement à jour les correctifs Django et les dépendances, puis exécuter la CI avant de redéployer.

Vérifications déjà effectuées et limites actuelles : [rapport de validation](docs/VERIFICATION.md).
