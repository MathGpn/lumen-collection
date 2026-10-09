# Vérification de la bêta — 30 septembre 2026

## Joueurs compatibles et réactions aux Échos — 9 octobre 2026

- Jusqu’à six partenaires d’échange sont proposés dans le marché, classés par
  nombre d’échanges pouvant enrichir les deux collections, puis par total d’espèces
  utiles. Les comptes inactifs ou non vérifiés, les dernières copies et les
  réservations d’échanges, d’enchères et de ventes sont exclus. Calcul en cinq
  requêtes, indépendant du nombre de partenaires ; liens vers les suggestions existantes.
- Trois réactions aux découvertes : « Bravo », « Quelle chance ! », « Je le cherche ».
  Une réaction par joueur et par Écho, changeable et retirable. Compteurs publics
  aux joueurs, sélection personnelle, sans ouverture d’échange. Rejeux idempotents,
  contrainte d’unicité et types contrôlés en base, écritures authentifiées et vérifiées,
  CSRF et limite de fréquence. Les réactions disparaissent avec le compte ou l’Écho.
- **206 tests Django exécutés : 190 réussis, 16 ignorés sur SQLite** (concurrence
  PostgreSQL, dont le nouveau test de rejeu des réactions). **8 parcours Chromium
  réussis**, dont les deux nouvelles fonctionnalités à 390 et 1 280 px, le formulaire
  sans script, les suggestions d’échange existantes et les notifications des Échos.
  Captures examinées aux deux largeurs ; aucun débordement. Ruff, formatage, syntaxe
  JavaScript et absence de migration manquante contrôlés.
- Migration additive `0013` créée ; migrations `0012` et `0013` appliquées sur
  SQLite locale après sauvegarde dans
  `backups/before-community-connections-20261009T172928246136Z.sqlite3`.
  Aucun commit, push ou déploiement de production effectué.
- Quatre caches Windows créés sous le dossier littéral `%SystemDrive%` pendant
  les vérifications PowerShell ont été déplacés dans
  `.tools/windows-cache-artifacts-20261009/`, déjà ignoré par Git.


## Suggestions d’échanges — 9 octobre 2026

- Après sélection d’un joueur, jusqu’à six échanges complétant les deux collections :
  chacun donne un doublon disponible d’une espèce absente chez l’autre. Les raretés
  proches passent en premier, puis l’ordre du catalogue départage les propositions.
- Les menus placent les espèces manquantes en tête avec « Lui manque » / « Te manque ».
  Le choix manuel reste possible ; choisir une suggestion préremplit le formulaire
  sans envoyer de proposition. Les exemplaires réservés sont exclus des deux côtés.
- **50 tests Django réussis**, dont huit nouveaux tests de suggestions ; **4 parcours
  Chromium réussis** à 390 et 1 280 px, incluant les échanges et enchères existants.
  Captures des suggestions examinées aux deux largeurs, sans débordement. Ruff et
  formatage ciblés passent ; aucune migration supplémentaire requise.


## Pseudos, marché et notifications — 7 octobre 2026

- Pseudo obligatoire à l'inscription et demandé aux comptes existants avant de jouer.
  Pseudos uniques sans distinction de casse, de 3 à 24 caractères, modifiables depuis
  le compte. Classements, refuges, échanges, enchères et Échos affichent ces pseudos.
- Prix d'achat immédiat facultatif sur les enchères ; vente libre entre joueurs à
  prix fixe choisi par le vendeur. Achats atomiques, remboursement des offres en cours,
  protection du dernier exemplaire et réservations communes aux trois types d'annonces.
- Encouragement avec message facultatif de 160 caractères, échappé à l'affichage.
  Recherche par nom dans les collections, combinable avec le filtre de rareté.
- Notifications privées persistantes pour propositions et résultats d'échanges,
  nouvelles offres, surenchères, résultats d'enchères et ventes libres. Compteur
  actualisé toutes les 20 secondes ; lecture par POST limitée aux notifications
  affichées, sans marquer les événements arrivés entre-temps.
- Migration additive `0012`. Correction de `0011` : traitement des contraintes
  PostgreSQL différées avant création d'index après migration des ventes historiques.
  La correction ne rejoue pas la séparation des monnaies sur une base déjà migrée.
- **179 tests Django réussis sur PostgreSQL, aucun ignoré**, dont les achats
  simultanés et le rejeu, les réservations, les remboursements, les rollbacks,
  l'isolation des notifications et les migrations historiques.
- **27 tests Playwright réussis sur Chromium**, parcours mobile à 390 px et
  ordinateur à 1 280 px ; **16 tests JavaScript réussis**. Ruff, formatage et
  absence de migration manquante contrôlés. Captures des ventes et notifications
  examinées. Tests isolés, sans email externe ni télémétrie réelle.
- Image Docker locale reconstruite, migration `0012` appliquée et serveur sain.
  Les 17 tests des nouvelles fonctionnalités passent également dans cette image.
  Aucun déploiement de production, commit ou push effectué.
- L'audit de la base locale relève un écart historique sur le portefeuille 2 :
  solde capsules de 0 éclat contre un journal de -5 ; les crédits du marché sont
  cohérents (10 au solde et au journal). La migration `0011` était déjà appliquée
  le 6 octobre. `0012` ne modifie aucun solde ni mouvement. Cet écart de données
  locales est conservé, sans correction arbitraire des fonds.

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
