# Vérification de la bêta — 30 septembre 2026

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
