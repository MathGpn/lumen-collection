# Lumen · Un monde à collectionner

Jeu web gratuit en français : 100 créatures originales, six raretés, collection persistante et classement global. Django 5.2 LTS, Python 3.12, PostgreSQL, templates et JavaScript léger. Aucun achat en argent réel.

## Lancer en local

Avec Docker Desktop démarré, depuis ce dossier :

```powershell
docker compose up --build -d --wait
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
node --test game/tests/test_app.cjs game/tests/test_audio.cjs game/tests/test_navigation.cjs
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

- 10 éclats à la création du compte, puis 5 éclats réclamables une fois par jour civil à Paris, sans rattrapage. Un ancien bonus de 3 éclats déjà réclamé aujourd'hui peut être complété à 5 ; les jours passés restent inchangés.
- Un tirage coûte 1 éclat. Commun 60 %, peu commun 24 %, rare 10 %, épique 4 %, légendaire 1,5 %, super légendaire 0,5 %.
- Défis quotidiens en rotation de quatre jours (ancrage : 6 octobre 2026, heure de Paris) : ouvrir 3 capsules, visiter 2 refuges différents, envoyer 1 encouragement, aménager son refuge. Récompense de 2 éclats, une fois par compte et par date. Les visites sont enregistrées par POST quand le refuge d'un autre joueur est visible, avec un formulaire de secours sans JavaScript. Les encouragements sont uniques par auteur, destinataire et journée.
- Échos de l'archipel sur `/echos/` : une annonce pour chaque première découverte légendaire ou super légendaire, uniquement par ouverture de capsule. Les objectifs, achats, échanges, ventes et doublons ne sont pas annoncés ; les anciennes annonces d'objectifs sont masquées. Les autres joueurs présents dans le jeu reçoivent une notification via un contrôle toutes les 20 secondes ; le fil reste consultable après déconnexion. Les annonces disparaissent avec la suppression du compte et les comptes inactifs sont masqués. Aucun email n'est envoyé.
- Capsule hebdomadaire gratuite : cinq Lumens, une seule attribution par semaine, renouvelée le lundi à minuit à Paris. Chaque révélation est enregistrée sur le compte pour reprendre une ouverture interrompue, y compris sur un autre navigateur. Après les cinq révélations, les résultats ne sont plus reproposés ; les Lumens restent dans la collection.
- Ouverture immersive : portail étoilé, charge lumineuse, séparation de la capsule, révélation aux couleurs de la rareté. La révélation attend la confirmation du serveur ; les erreurs conservent l'identifiant du tirage pour éviter un second débit. La préférence de réduction des mouvements supprime les animations et les temps d'attente décoratifs.
- Une créature choisie uniformément dans la rareté obtenue. Les dernières copies sont conservées ; seuls les doublons peuvent être échangés ou mis aux enchères. Les capsules restent indépendantes et aléatoires.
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

Le marché `/marche/` comprend une offre aléatoire partagée par jour (six raretés équiprobables, achat unique par compte), des échanges de doublons contre doublons (acceptation mutuelle, expiration 48 heures) et des enchères de 24 heures. Prix de boutique : 3 / 6 / 12 / 25 / 60 / 120 crédits. Les offres sont réservées, les crédits d'enchère sont bloqués et remboursés en cas de surenchère. Les transferts et le journal de crédits sont atomiques ; une apparence est ramenée à son seuil disponible après transfert. Un verrou de marché précède les verrous de comptes pris par identifiant croissant. Les suppressions de comptes annulent les enchères actives et remboursent les autres participants.

Les enchères sont annoncées aux autres comptes actifs vérifiés dès leur création. Un rappel unique est envoyé à ces joueurs et au vendeur dans les dix dernières minutes. Les surenchères préviennent le joueur dépassé ; un achat immédiat prévient le vendeur, l’acheteur et le précédent meilleur enchérisseur, avec remboursement de ses crédits. Les rappels et les clôtures sont traités à la consultation du marché ou lors du contrôle des notifications (environ toutes les 20 secondes dans un onglet visible). Pour les traiter indépendamment des visites, exécuter périodiquement `uv run python manage.py settle_market` (par exemple chaque minute avec le planificateur de l'hébergeur). `uv run python manage.py audit_credits` vérifie tous les soldes après opérations. Les tests de concurrence sont exécutés par la CI PostgreSQL et ignorés avec SQLite.


Les deux monnaies sont séparées : `Wallet.balance` et les mouvements `currency=capsule` sont les éclats, `Wallet.market_balance` et `currency=market` sont les crédits du marché. Les éclats ne financent jamais une enchère ou la boutique. Connexion ou retour avec session existante : 10 crédits par jour civil à Paris pour un compte actif vérifié, verrou compte/portefeuille et attribution unique. Mission distincte du défi capsule (rotation décalée d'un jour), tâche manuelle puis réclamation POST de 5 crédits ; aucune récompense pour simplement visiter le marché. Les échanges restent gratuits. L'historique public paginé du marché présente ventes, annonces sans offre et annulations, sous les identifiants d'explorateur.

Migration 0011 : le solde disponible existant reste en éclats ; le nouveau solde du marché commence à zéro. Les anciennes écritures commerciales passent dans le journal du marché avec deux écritures explicites de séparation qui ouvrent ce journal à zéro et préservent le journal des éclats (y compris un éventuel écart préexistant). Les crédits déjà réservés dans une ancienne enchère sont remboursés ou versés en crédits du marché lors de sa résolution. `audit_credits` vérifie séparément les deux monnaies.

### Joueurs compatibles et réactions aux Échos

Le marché suggère jusqu’à six joueurs dont les doublons disponibles peuvent compléter
mutuellement les collections. Le nombre d’espèces utiles dans chaque sens est affiché ;
« Voir nos échanges » ouvre les suggestions entre les deux joueurs. Les réservations
d’échanges, d’enchères et de ventes libres sont prises en compte.

Sur les Échos, les joueurs vérifiés peuvent choisir « Bravo », « Quelle chance ! » ou
« Je le cherche » pour une découverte d’un autre joueur. Une réaction par Écho, modifiable
et retirable, avec compteurs visibles et formulaire de secours sans JavaScript.
Ces réactions n’ouvrent pas d’échange et disparaissent avec le compte ou la découverte.
La migration additive `0013_discovery_reactions` ajoute leur stockage.
