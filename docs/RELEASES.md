# Publier les nouveautés de Lumen

Les notes sont dans `game/releases.json`, livrées avec le code. La page
`/nouveautes/` affiche donc les changements de la version effectivement en service.
Un push qui n’est pas déployé ne modifie pas cette page.

Pour chaque nouvelle version, ajouter une entrée avec un identifiant unique,
une date ISO (AAAA-MM-JJ), une liste `new` et une liste `fixes`.
Écrire des phrases courtes destinées aux joueurs. Conserver les anciennes entrées.
L’identifiant doit correspondre au tag Git publié (par exemple `2.2.0`).
Les anciens identifiants internes `0.2.0` et `0.3.0` désignaient les fonctionnalités
regroupées dans le tag `2.0.0` ; leurs notes sont réunies sous cette version.

La CI et le build exécutent `python manage.py check_releases` avant publication.
La CI récupère tous les tags et ajoute `--check-tags` pour refuser une version publiée
sans notes. En local : `python manage.py check_releases --check-tags` après récupération
des tags. Le build reste utilisable depuis une archive sans dépôt Git.
Après déploiement, vérifier la version visible sur la page Nouveautés.

## Première livraison des capsules enrichies

1. Sauvegarder la base PostgreSQL avant le déploiement.
2. Prévoir une courte fenêtre sans trafic joueur : l’ancien code attribue
   systématiquement les crédits quotidiens et suppose une seule offre par jour.
   Éviter de faire servir simultanément les deux versions pendant cette bascule.
3. Le démarrage applique la migration `0014_capsule_rewards_daily_shop`.
   Elle conserve les achats et tirages historiques, ajoute les inventaires et
   récompenses quotidiennes, renseigne la rareté des offres existantes,
   annule les ventes libres actives et actualise les destinations des notifications.
4. Vérifier les six offres, un achat puis une ouverture de capsule,
   la récompense quotidienne, les pages Enchères et Échanges, puis
   `python manage.py audit_credits`.
5. Réouvrir l’accès aux joueurs après vérification du commit actif.

Les récompenses de 10 crédits déjà reçues le jour de la bascule restent acquises.
Elles empêchent un second bonus ce jour-là. Les soldes d’éclats et les anciens
objectifs sont conservés. Les nouvelles capsules sont initialement à zéro.
Ne pas redéployer l’ancien code après création de six offres par jour ; préférer
un correctif compatible avec le nouveau schéma. Les champs ajoutés aux tirages
ont une valeur par défaut en base pour préserver les insertions antérieures.

## Version 2.0.0

La migration 0015 reprend le compteur classique depuis les derniers tirages (maximum 29) et conserve les cadeaux déjà attribués. Le nouveau cycle de connexion démarre au prochain jour éligible. Prévoir une courte fenêtre de maintenance pendant migration et bascule : les anciennes instances ne connaissent pas les récompenses variables ni les garanties. Vérifier `audit_credits` après migration. Ne pas revenir à une ancienne version après utilisation des ouvertures hebdomadaires ou ventes rapides sans restaurer la sauvegarde et traiter les opérations intervenues depuis.
