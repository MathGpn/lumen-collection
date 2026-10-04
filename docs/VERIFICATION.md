# Vérification de la bêta — 30 septembre 2026

## Logs complets et authentification OTLP — 4 octobre 2026

- Dashboard **Lumen · Logs complets**, UID `lumen-logs`, provisionné et disponible.
  Cinq requêtes de panneaux retournent HTTP 200 avec des données ; filtres par
  service, environnement, niveau, flux, logger et message. Le panneau de logs
  conserve les messages multiligne et ne déduplique pas les entrées.
- Collecte de stdout/stderr du conteneur web dans des fichiers JSONL rotatifs :
  migrations, Gunicorn, Django et sorties console. Messages Python formatés et
  stacktraces complets ; un traceback est une seule entrée. Les identifiants de
  trace restent dans les métadonnées ; le lien Tempo → Loki les filtre explicitement.
  Les logs Python sont exportés par OTLP hors mode fichiers ; les deux transports
  ne sont pas actifs simultanément dans le Compose, pour éviter les doublons.
- **401 lignes historiques** du conteneur précédent sauvegardées avant reconstruction,
  puis importées dans Loki. Les messages déjà réduits et dont la console a disparu
  ne sont pas reconstruits. Les logs complets peuvent reproduire IP, URLs et emails.
- Test sur le vrai Gunicorn/Django : Host synthétique rejeté avec une erreur
  `DisallowedHost`, message original et traceback présents dans Loki ; sorties
  migrations stdout et démarrage Gunicorn stderr reçues également. Les sondes
  précédentes continuent de valider métriques, logs corrélés et traces HTTP/SQL.
- **111 tests Django réussis sur PostgreSQL, aucun ignoré**. Les tests du superviseur
  Linux valident les deux flux, un code de sortie non nul, la transmission de SIGTERM,
  la vidange des derniers logs et le remplacement direct du processus sans collecte.
  Ruff et formatage passent.
- Configuration Bearer optionnelle fournie, sans secret réel ajouté ni activée sur
  la stack courante. Collector testé sur un port temporaire : token absent/incorrect
  → HTTP 401, token correct → HTTP 200. Conteneur de test arrêté et supprimé.
  Documentation de génération aléatoire et configuration des deux côtés complétée.
- Rendu visuel non vérifié faute de navigateur connecté. Aucun déploiement Render.

## Observabilité — 4 octobre 2026

- SDK OpenTelemetry Python 1.45.0 et exporteurs HTTP verrouillés. Initialisation
  dans les processus de service, activation facultative par `OTEL_ENABLED`.
  Traces HTTP et timings SQL sans requêtes ni paramètres SQL, métriques par worker,
  logs HTTP corrélés et résumé des logs Python sans messages libres ni extras.
- Compose optionnel avec Grafana 13.2.3, Collector Contrib 0.161.0, Prometheus 3.15.0,
  Tempo 3.1.0 et Loki 3.7.8 : images téléchargées et services effectivement démarrés.
  Quatre volumes persistants, rétention de 7 jours, ports publiés sur la boucle locale.
- Test de bout en bout : endpoints disponibles, métriques des **deux workers**
  présentes dans Prometheus, log Loki et trace Tempo de la même requête, avec span
  enfant `DB SELECT`. Les paramètres de requête synthétiques ne sont pas exportés.
- **104 tests Django réussis sur PostgreSQL, aucun ignoré**, dont 11 nouveaux tests
  d'observabilité : opt-in, exclusion des sondes/fichiers statiques, routes sans tokens,
  cardinalité des 404/méthodes, corrélation, 500 sans texte d'exception, filtrage des
  logs, spans SQL et erreurs, échantillonnage et initialisation par processus.
- Ruff et formatage passent. Configurations Collector et Prometheus validées par
  leurs outils natifs. Les trois sources Grafana passent leurs healthchecks API ;
  les requêtes des dix panneaux retournent HTTP 200 avec des données.
  Exemplaires Prometheus reçus avec identifiants de trace et lien Loki → Tempo validé.
  Le contrôle `check --deploy --fail-level WARNING` passe avec des variables de test.
- Collecteur arrêté temporairement : trois GET sur `/regles/` répondent HTTP 200
  en 20 à 142 ms ; collecteur remis en service automatiquement après le test.
- Aucun navigateur connecté disponible pour vérifier le rendu visuel. Aucun
  déploiement Render, commit ou push effectué ; production documentée mais inactive.

## Diagnostic de l'envoi PostHog — 3 octobre 2026

- La commande `posthog_test` utilise désormais un client synchrone et attend la
  réponse HTTP. Elle échoue si le SDK retourne un refus d'envoi, au lieu d'afficher
  un identifiant simplement mis en file. Le jeu conserve son envoi asynchrone.
- Les logs de livraison ajoutent type d'erreur et statut HTTP sans réponse du
  prestataire ni clé. Un événement refusé par la file produit également un warning.
- **16 tests PostHog réussis sur PostgreSQL**, dont un refus HTTP 401 simulé dans
  le vrai SDK. Ruff et formatage passent.
- Test réel accepté par l'endpoint `https://eu.i.posthog.com` avec la configuration
  locale : `5184e066-7c55-4e86-8542-eaab0b13fc42`, environnement `development`.
  Son affichage dans Activity et les variables du service Render restent à vérifier.
- Documentation du consentement et des filtres Activity complétée. Sous PowerShell,
  utiliser un espace pour désactiver les variables Sentry/PostHog pendant les tests :
  une chaîne vide peut retirer la variable, laissant alors `.env` la réintroduire.

## Playwright et PostHog — 3 octobre 2026

- SDK PostHog Python 7.62.1 et dépendances verrouillés. Activation facultative par
  clé de projet, endpoint EU par défaut ; le navigateur ne charge aucun SDK tiers.
  La migration additive `0006` ajoute un choix de statistiques désactivé par défaut,
  avec une valeur par défaut en base pour les instances précédentes.
- Événements explicites après commit, propriétés limitées et identifiant HMAC
  pseudonyme ; aucune adresse email, IP de joueur, URL ni nom du refuge envoyé.
  Géolocalisation et profils désactivés. Révocation vérifiée avant envoi ; une
  défaillance du prestataire ne remet pas en cause le tirage ou ses crédits.
- **91 tests Django réussis sur PostgreSQL, aucun ignoré**, dont 14 tests PostHog :
  choix facultatif, révocation, filtrage des données, rollback, rejeu, compte supprimé,
  erreur du SDK et commande synthétique. Aucun événement réel envoyé pendant les tests.
- **5 tests Playwright réussis sur Chromium et PostgreSQL depuis Windows** :
  inscription puis confirmation email, trois capsules et récompense Sylve,
  apparence sauvegardée et refuge conservé après rechargement, navigation à 390 et
  1280 px sans débordement, activation puis retrait du choix des statistiques.
  Absence d'erreur JavaScript contrôlée dans ces parcours. Emails et SDK simulés.
- Playwright ajouté à la CI avec captures et traces en cas d'échec. Serveur et
  configuration de test isolés ; la base `test_lumen_e2e` est distincte de la base
  des tests Django. Les navigateurs et résultats sont exclus de Git et de Docker.
- **6 tests JavaScript réussis**. Ruff, formatage, migrations sans changement en
  attente et contrôle Django de production passent. Image Docker construite ;
  collecte et compression des fichiers statiques réussies avec PostHog configuré
  par une clé de validation, sans appel au prestataire.
- Commande `posthog_test` et instructions Render documentées. La clé du projet réel,
  la réception dans PostHog et le déploiement restent à configurer/vérifier ; aucun
  commit, push ni déploiement réalisé pour cet ajout. Les rapports déjà transmis
  ne sont pas supprimés automatiquement avec le compte : procédure support et
  référence pseudonyme décrites dans l'interface et la documentation.
- Base SQLite locale sauvegardée dans
  `backups/before-analytics-20261003T193559Z.sqlite3` avant application des migrations
  `0005` et `0006`. Aucune migration exécutée sur la base de production.
- Chromium seul a été exécuté. Les autres navigateurs et le rendu sur un vrai
  téléphone restent à vérifier ; le test de largeur ne constitue pas une validation
  visuelle exhaustive de toutes les pages.

## Intégration Sentry — 3 octobre 2026

- SDK Python Sentry 2.71.0 ajouté et verrouillé avec ses dépendances ; image Docker
  construite avec `uv sync --frozen`. Activation uniquement avec `SENTRY_DSN`.
  Environnement configurable et release issue du commit Render par défaut.
- Capture des erreurs Django et logs ERROR ; tracing, profilage, session tracking
  et envoi des logs complets désactivés. Aucun SDK navigateur ajouté.
- Avant envoi : retrait des identités, données de requête, cookies, en-têtes,
  paramètres d'URL, variables locales, données extra et breadcrumbs ; remplacement
  des URLs par les routes sans paramètres ; masquage des emails et URLs dans les
  exceptions, et retrait des détails de lignes PostgreSQL.
- **77 tests Django réussis sur PostgreSQL, aucun ignoré**, dont neuf tests Sentry.
  Une vraie réponse Django 500 est capturée une seule fois dans un transport mémoire,
  avec environnement et release, sans formulaire, cookie ni paramètre d'URL de test.
  Aucun événement n'est envoyé à un compte Sentry pendant les tests.
- Commande `sentry_test` pour une erreur synthétique, sans route publique ni mutation
  du jeu. Configuration absente refusée ; soumission et vidange du SDK vérifiées.
  Mention Sentry dans la confidentialité uniquement lorsque l'intégration est active.
- Ruff, formatage, absence de migration manquante et contrôle de production passent.
  Création du projet Sentry, DSN Render, déploiement, alerte et réception effective
  restent à configurer/vérifier avec les accès de l'exploitant.

## Compatibilité du déploiement et logs — 3 octobre 2026

- L'erreur `game_ownedcreature.appearance` a été reproduite avec le modèle
  historique de la migration `0003` sur le nouveau schéma. La migration additive
  `0005` maintient désormais la valeur par défaut `natural` dans la base, pour les
  anciennes instances encore actives pendant la bascule Render. Le test échoue
  avant le correctif et passe après, y compris sur PostgreSQL.
- **68 tests Django réussis sur PostgreSQL, aucun ignoré**. Ils couvrent aussi
  l'annulation complète d'un tirage lorsque l'écriture comptable échoue.
- Logs Django horodatés, avec niveau et nom du logger ; propagation configurée
  pour éviter un deuxième passage des erreurs Django dans le handler racine.
  Le script Render affiche le commit au démarrage.
- Ruff, formatage, absence de migration manquante, syntaxe Bash du script Render
  et `check --deploy --fail-level WARNING` vérifiés. La configuration de production
  utilise des variables temporaires de validation, sans appel externe.
- Le correctif reste local : aucun commit, push ni déploiement Render effectué.
  L'URL publique et le commit actuellement Live ne sont pas encore disponibles
  pour vérifier l'instance qui sert réellement le jeu.

## Objectifs, apparences et refuge — 3 octobre 2026

- Trois récompenses fixes : Sylve à 3 capsules, Ondine à 12, Hélios à 40. Les tirages
  existants contribuent à la progression. Une réclamation ajoute un seul exemplaire,
  sans modifier le solde ni créer de tirage ; les demandes répétées restent sans effet.
- Halo à 2 exemplaires et constellation à 4, sans consommation des doublons. L'apparence
  choisie persiste dans la collection et le refuge. La base refuse les apparences dont
  le seuil n'est pas atteint.
- Refuge privé : nom, six emplacements, trois ambiances et quatre décorations, avec
  déblocages selon les espèces découvertes. Le serveur refuse les esprits d'un autre
  compte, les emplacements en double et les options verrouillées. Certaines associations
  de compagnons affichent une petite scène narrative.
- Récompenses, apparences et refuge nécessitent un email vérifié et des formulaires
  protégés par CSRF ; les écritures partagent les verrous du compte. Les nouvelles
  données disparaissent avec la suppression du compte.
- **67 tests Django réussis sur PostgreSQL, aucun ignoré**, dont 17 nouveaux tests
  fonctionnels et deux nouveaux tests de concurrence. Les 6 tests JavaScript passent.
  Ruff, formatage et absence de migration en attente vérifiés.
- La migration additive `0004` préserve collection, tirages et crédits ; le test de
  migration vérifie aussi l'apparence naturelle des anciens exemplaires. La base SQLite
  locale a été sauvegardée dans `backups/before-gameplay-20261003T172930Z.sqlite3` avant
  son application. L'image Docker a été reconstruite et sa migration appliquée.
- Accueil, règles, santé et nouvelle feuille de style répondent en HTTP 200 sur le
  port publié. L'audit PostgreSQL des crédits passe. Collecte et compression des fichiers
  statiques vérifiées ; `check --deploy --fail-level WARNING` passe avec une configuration
  temporaire de validation, comprenant une clé longue. Le Compose reste configuré pour
  le développement local.
- Aucun navigateur connecté n'est disponible dans cette session ; la tentative
  d'ouverture du navigateur intégré confirme son indisponibilité. Les réponses et
  parcours Django sont vérifiés, mais le rendu visuel sur ordinateur et mobile reste
  à contrôler. Les styles respectent la préférence de réduction des animations.

## Cohérence de l'interface — 3 octobre 2026

- La progression affiche une case par créature du catalogue complet, y compris
  lorsqu'un filtre de rareté est actif. Le compteur et les attributs d'accessibilité
  suivent le même total ; un filtre invalide revient à « Tous les esprits ».
- Les messages distinguent email non vérifié, bonus disponible et bonus déjà reçu.
  Le dernier crédit dépensé affiche le prochain bonus si celui du jour a déjà été pris.
  Les réponses JSON actualisent aussi le solde et la disponibilité du bonus après
  un refus de tirage, pour corriger une page devenue obsolète.
- Le titre d'un doublon reste identique après rechargement. Une erreur réseau restaure
  le résultat précédent et propose de réessayer le même identifiant. Le rechargement
  permet cette récupération même avec un solde nul, pour un compte vérifié.
- **48 tests Django réussis dans Docker sur PostgreSQL, aucun ignoré**, dont cinq
  nouvelles régressions. **6 tests JavaScript réussis** avec le lanceur Node intégré ;
  ils sont également ajoutés à la CI. Ruff, formatage, syntaxe JavaScript et absence
  de migration en attente vérifiés. L'image corrigée a été reconstruite et les deux
  services Docker sont sains.
- L'audit des crédits Docker passe. L'audit de la base SQLite locale confirme l'écart
  préexistant du portefeuille n° 2 signalé ci-dessous ; aucun solde historique n'a été
  modifié. Le rendu visuel en navigateur reste à vérifier.

## Catalogue de 40 cartes et Docker — 3 octobre 2026

- Les ajouts V2 de gameplay et de paiement ont été retirés. Seuls les 20 nouvelles
  créatures et leurs SVG sont conservés, avec les compteurs et probabilités adaptés.
- Une migration de données ajoute les cartes 21 à 40 sans modifier les comptes, les
  anciens tirages, crédits ou exemplaires. Un test couvre cette conservation.
- **43 tests réussis dans Docker sur PostgreSQL, aucun ignoré**, y compris les trois
  tests de concurrence de la bêta.
- Construction réelle de l'image Python 3.12.14/uv avec dépendances verrouillées ;
  migrations et collecte des fichiers statiques au démarrage ; services web et PostgreSQL
  déclarés sains par leurs healthchecks.
- Accueil et endpoint de santé accessibles depuis Windows via le port publié ; les
  43 fichiers statiques du jeu (40 SVG, CSS, JavaScript et favicon) répondent correctement.
- Après `docker compose down` puis `docker compose up -d --wait`, le compte synthétique,
  son tirage, sa collection et son solde sont conservés. Le compte de test est ensuite
  supprimé et l'audit du journal de crédits passe sur la base Docker.
- L'image tourne sans privilèges administrateur et exclut `.env`, bases SQLite et sauvegardes.
- La base SQLite locale a été sauvegardée avant le retrait des migrations V2. Collection et
  tirages sont conservés ; le crédit d'expédition déjà dépensé n'a pas créé de solde négatif.
  L'écart comptable préexistant du portefeuille local n° 2 reste à rapprocher séparément.
  La base Docker est distincte et n'importe pas automatiquement ces données locales.

Les vérifications ci-dessous concernent la bêta initiale.

Vérifications exécutées localement, avec Python 3.12.14, Django 5.2.17 et PostgreSQL 17.11.

- **42 tests réussis sur PostgreSQL**, aucun test ignoré. Ils couvrent les comptes, emails simulés, suppression, isolation des collections, probabilités déterministes, transactions, bonus à minuit et aux changements d'heure, limites d'abus et contrôle des soldes.
- Concurrence réelle : plusieurs demandes simultanées ne peuvent ni dépenser un même crédit, ni créditer plusieurs fois un bonus. Une demande rejouée conserve son résultat et son débit unique.
- Parcours HTTP complet sur le serveur local : inscription, vérification avec confirmation POST, tirage et reprise, bonus répété, collection, historique et suppression du compte synthétique.
- **23 fichiers statiques servis** sans erreur : les 20 illustrations, la feuille de style, le script et le favicon.
- Construction de production : collecte et compression des fichiers statiques, pages avec `DEBUG=false`, fichiers à noms versionnés servis par WhiteNoise. Le contrôle `check --deploy --fail-level WARNING` ne signale aucun problème.
- Sauvegarde avec `pg_dump`, restauration avec `pg_restore` dans une base séparée : tables de jeu identiques, authentification conservée et solde conforme au journal. Aucune donnée réelle de joueur utilisée.
- Ruff, contrôle de formatage, migrations sans changement en attente et syntaxe JavaScript contrôlés.

## Vérifications restant liées aux accès externes

- Rendu visuel sur navigateur et téléphone : aucun navigateur connecté n'était disponible pendant cette session. Le CSS prévoit des dispositions mobiles, mais le contrôle visuel doit encore être effectué.
- Envoi réel et délivrabilité des emails Resend : nécessitent une clé et un domaine vérifié.
- Publication et contrôle après redéploiement Render/Neon : nécessitent les connexions aux services et la publication du code sur GitHub. La CI est configurée mais n'a pas encore été exécutée sur GitHub.
- Les coordonnées légales et la politique de conservation doivent refléter la configuration choisie par l'exploitant avant l'ouverture publique.
