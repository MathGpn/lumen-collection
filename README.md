# Lumen · Un monde à collectionner

Jeu web gratuit en français : 100 créatures originales, six raretés, collection persistante et classement global. Django 5.2 LTS, Python 3.12, PostgreSQL, templates et JavaScript léger. Les achats ne sont pas activés.

## Lancer en local

Avec Docker Desktop démarré, depuis ce dossier :

```powershell
docker compose up --build
```

Ouvrir `http://localhost:8000`. Django et PostgreSQL sont configurés automatiquement,
les données persistent dans un volume et les emails de vérification apparaissent dans
`docker compose logs -f web`. Aucune copie de `.env` n'est nécessaire.
Voir le [guide Docker](docs/DOCKER.md) pour les commandes d'administration, les tests et le port.

### Sans Docker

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
$env:SENTRY_DSN = " "  # espace : désactive aussi le DSN chargé depuis .env sous Windows
$env:POSTHOG_PROJECT_API_KEY = " "
uv run python manage.py test --verbosity 2
Remove-Item Env:SENTRY_DSN, Env:POSTHOG_PROJECT_API_KEY  # relire .env aux prochains lancements
uv run ruff check .
uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
node --test game/tests/test_app.cjs game/tests/test_audio.cjs
```

Les cinq tests de concurrence sont exécutés avec PostgreSQL et ignorés avec SQLite. La CI les exécute avec PostgreSQL 17. Administration : `/admin/` ; statistiques staff : `/suivi/`.

Les tests JavaScript utilisent Node.js et son lanceur intégré, sans dépendance npm.

### Effets sonores avec Howler.js

Le bouton **Son coupé / Son activé**, sous la navigation, active les effets des
capsules : ouverture, révélation selon la rareté et erreur. Le volume et l'activation
sont mémorisés dans ce navigateur ; le son est activé à la première visite.
Les onglets masqués restent silencieux. Aucun son ne démarre au chargement d'une page.

[Howler.js 2.2.4](https://github.com/goldfire/howler.js/tree/v2.2.4) est fourni avec sa
licence MIT dans `static/vendor/howler/`, sans CDN ni installation npm en production.
Les huit effets originaux sont inclus dans un sprite WAV et peuvent être régénérés
avec `uv run python tools/generate_audio.py`. Un problème audio laisse le jeu utilisable.

Sentry est disponible pour le suivi des erreurs Django : renseigner `SENTRY_DSN`
dans Render et `SENTRY_ENVIRONMENT=production`. Le commit déployé est associé aux
erreurs automatiquement. Sans DSN, aucun événement n'est envoyé. La commande
`uv run python manage.py sentry_test` permet une vérification sans interrompre le jeu.
Voir le [guide de déploiement](docs/DEPLOYMENT.md#activer-sentry).

### Tests navigateur avec Playwright

Installer Chromium une fois, puis lancer les parcours depuis PowerShell :

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path (Get-Location) '.tools\playwright'
uv run playwright install chromium
uv run pytest e2e --browser chromium
```

Conserver la même variable lors des exécutions suivantes. Sous Linux, utiliser
`uv run playwright install --with-deps chromium`. Les tests démarrent leur propre
serveur Django : inscription et confirmation email, capsules, récompense, apparence,
refuge, navigation à 390/1280 px et choix des statistiques. Les emails sont simulés
et les intégrations Sentry/PostHog désactivées ou remplacées par un client de test.
Avec un `DATABASE_URL` PostgreSQL **local**, une base séparée `test_lumen_e2e` est
créée puis supprimée ; utiliser un compte local autorisé à créer des bases.

La CI exécute également ces parcours sur Chromium. Les traces et captures d'un échec
sont conservées dans `test-results/` et téléchargeables dans les artefacts GitHub
pendant 7 jours. Lire une trace avec `uv run playwright show-trace chemin/trace.zip`.

### Statistiques facultatives avec PostHog

Renseigner `POSTHOG_PROJECT_API_KEY`, `POSTHOG_HOST` (UE par défaut) et
`POSTHOG_ENVIRONMENT`. Sans clé, l'intégration reste désactivée. Chaque joueur doit
ensuite autoriser les statistiques à l'inscription ou dans **Mon compte** ; le choix
est désactivé par défaut, y compris pour les comptes existants, et reste révocable.

Les événements sont envoyés par Django avec un identifiant pseudonyme et des
propriétés limitées. Aucun script, cookie analytique ni enregistrement de session
n'est ajouté au navigateur. Un problème PostHog n'annule pas une action de jeu.
Pour envoyer un événement synthétique : `uv run python manage.py posthog_test`.
Voir les variables Render, les événements et la suppression des rapports dans le
[guide PostHog](docs/DEPLOYMENT.md#activer-posthog).

## Règles

- 10 crédits à la création du compte, puis 3 crédits réclamables une fois par jour civil à Paris, sans rattrapage.
- Un tirage coûte 1 crédit. Commun 65 %, peu commun 25 %, rare 9 %, légendaire 1 %.
- Une créature choisie uniformément dans la rareté obtenue. Doublons conservés ; aucun échange, revente ou recyclage. Les capsules restent indépendantes et aléatoires.
- Objectifs permanents : Sylve après 3 capsules, Ondine après 12, Hélios après 40. Récompenses garanties à réclamer sur `/objectifs/`, une fois par compte, sans crédit ni tirage supplémentaire. Les anciens tirages comptent aussi.
- Apparences cosmétiques : halo à 2 exemplaires, constellation à 4 ; sélectionner l'apparence dans la collection. Tous les exemplaires sont conservés.
- Refuge personnel sur `/refuge/` : nom, six compagnons différents, ambiance et décoration sauvegardés. Bord de mer à 8 espèces, nuit étoilée à 20 ; fleurs à 3, pierres à 8 et lanternes à 15. Les récompenses d'objectifs contribuent à la collection.
- Solde, attribution et mouvement de crédit dans une transaction. Identifiant UUID propre à chaque demande, rejouable sans nouveau débit ; verrous PostgreSQL sur le compte et le portefeuille.
- Limites d'abus stockées en base, partagées entre processus. Les en-têtes réseau fournis par le client ne sont pas utilisés comme preuve d'identité. Un proxy mutualisé peut donc partager une limite réseau ; les limites par compte/email restent séparées.

Les réclamations et personnalisations utilisent les mêmes verrous de compte que les
tirages. Les récompenses ne créent aucun débit et ont une contrainte d'unicité en base.
Le refuge accepte uniquement les créatures du joueur ; la suppression du compte efface
aussi ses récompenses, ses apparences et son refuge. La migration `0004` ajoute ces
données sans modifier les tirages, exemplaires et crédits existants.

Les 100 illustrations sont des SVG originaux intégrés. Pour les régénérer : `uv run python tools/generate_art.py`. Le catalogue est figé dans les migrations ; modifier seulement `game/catalog.py` ne modifie pas les données déjà déployées. La migration `0007` ajoute 60 espèces sans changer les identifiants, les numéros ou les raretés des cartes existantes.

Les probabilités par capsule sont : commun 60 %, peu commun 24 %, rare 10 %, épique 4 %, légendaire 1,5 %, super légendaire 0,5 %. Le serveur tire un entier parmi 1 000 valeurs équiprobables puis choisit uniformément une créature dans la rareté obtenue. La collection est affichée par rareté croissante, puis par numéro, avec un filtre pour chacune des six raretés.

Le classement `/classement/` compte les espèces différentes, y compris les récompenses d'objectifs. Les doublons n'ajoutent pas de points, les égalités partagent un rang et les comptes inactifs sont exclus. Tous les joueurs connectés peuvent consulter les collections et refuges via les liens du classement. Les profils affichent un numéro d'explorateur, jamais une adresse email. Les visites ne permettent pas de modifier le refuge ou les apparences d'un autre joueur.

## Publication

Le Blueprint Render, les scripts et le guide [de déploiement et de restauration](docs/DEPLOYMENT.md) sont fournis. Il faut connecter Render au dépôt GitHub, créer Neon, vérifier le domaine Resend et renseigner les variables privées. Aucune clé de paiement ni aucun compte cloud ne sont inclus.

Les dépendances sont verrouillées dans `uv.lock`. Mettre régulièrement à jour les correctifs Django et les dépendances, puis exécuter la CI avant de redéployer.

Vérifications déjà effectuées et limites actuelles : [rapport de validation](docs/VERIFICATION.md).
