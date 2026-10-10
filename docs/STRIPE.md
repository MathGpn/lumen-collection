# Recharges Stripe en mode test

Lumen 0.3.1 propose 100 crédits à 1,99 €, 300 à 4,99 € et 700 à 9,99 €.
Ces prix sont provisoires. Aucun paiement réel n’est possible : les clés live et
les événements live sont refusés. Les paiements sont ponctuels, par carte,
sur une page hébergée par Stripe. Aucun numéro de carte n’est stocké par Lumen.

## Préparer Stripe

1. Créer un compte sur https://dashboard.stripe.com/register puis ouvrir un
   environnement de test (Sandbox). L’activation des paiements réels est hors de
   cette version.
2. Copier la clé secrète de cet environnement, commençant par sk_test_, dans
   STRIPE_SECRET_KEY. Ne pas la transmettre dans le chat ni la committer.
3. Aucun catalogue à créer dans Stripe : les trois packs sont définis côté
   serveur dans game/payments.py et envoyés à Checkout lors de chaque commande.
4. Les webhooks utilisent des événements **snapshot**, compatibles avec le SDK
   Python verrouillé (15.6.1). Choisir la version API associée au SDK, indiquée
   par `uv run python -c "import stripe; print(stripe.api_version)"`.

## Essais locaux

Installer [Stripe CLI](https://docs.stripe.com/stripe-cli), puis lancer :

```powershell
stripe login
stripe listen --events checkout.session.completed,checkout.session.expired,charge.refunded --forward-to http://127.0.0.1:8000/paiements/stripe/webhook/
```

Vérifier que la CLI utilise le même environnement de test que la clé secrète.
Copier le secret whsec_ affiché par ce listener dans STRIPE_WEBHOOK_SECRET.
Ce secret est distinct de celui d’un endpoint hébergé.

Dans .env, renseigner les deux secrets et :

```dotenv
STRIPE_TEST_PAYMENTS_ENABLED=true
SITE_URL=http://127.0.0.1:8000
```

Exécuter `uv sync --frozen`, `uv run python manage.py migrate`, puis
`uv run python manage.py runserver`. Avec Docker, les trois variables
Stripe sont lues depuis .env ; reconstruire le service après modification.
Ouvrir /credits/ avec un compte dont l’email est vérifié et choisir un pack.

Utiliser uniquement les [cartes de test Stripe](https://docs.stripe.com/testing).
Pour un succès : 4242 4242 4242 4242, date future, CVC fictif.
Tester aussi refus et authentification supplémentaire.

## Déploiement de la branche

1. Sauvegarder la base du déploiement de test. Elle doit être celle que l’on
   souhaite utiliser pour les essais ; les crédits obtenus sont réellement
   utilisables dans le jeu et ne sont pas remis à zéro automatiquement.
2. Déployer feature/stripe-lumen avec les migrations, en laissant
   STRIPE_TEST_PAYMENTS_ENABLED=false.
3. Dans Stripe Workbench, créer une destination snapshot HTTPS pour
   https://DOMAINE-DE-CETTE-BRANCHE/paiements/stripe/webhook/ et les événements
   checkout.session.completed, checkout.session.expired et charge.refunded.
4. Configurer la clé sk_test_ et le secret whsec_ de cet endpoint dans les
   variables Render, puis SITE_URL avec l’origine HTTPS de ce déploiement.
5. Activer STRIPE_TEST_PAYMENTS_ENABLED=true et redémarrer. Vérifier les trois
   prix, un paiement, l’historique et `python manage.py audit_credits`.

Le paramètre d’activation est indépendant de DEBUG. Aucun secret n’est inclus
au dépôt et aucune clé publique Stripe n’est requise pour Checkout hébergé.
Les URLs de retour utilisent SITE_URL ; ne pas changer cette origine pendant
qu’une création de session doit être reprise après une erreur réseau.

## Confirmation, reprise et remboursement

Le webhook signé et le retour joueur vérifié auprès de Stripe utilisent le
même service d’attribution. Une commande ne crédite qu’une fois, y compris
lorsque les confirmations arrivent simultanément. Une visite d’URL de succès
sans paiement ne donne aucun crédit. Une notification manquée peut être
renvoyée depuis Stripe ; le joueur peut aussi ouvrir l’achat dans son historique.

Après une erreur de création, reprendre la même commande depuis sa page de
résultat pour conserver l’identifiant d’idempotence. Ne pas créer un second
achat pour tenter de récupérer le premier. Une création incertaine datant de
plus de 23 heures passe en examen au lieu de recréer une session potentiellement
dupliquée. Un retour d’annulation ne clôture pas une session encore ouverte.

L’administration affiche les commandes, les événements traités et les anomalies,
en lecture seule. Les remboursements effectués dans Stripe sont signalés avec
leur montant cumulé. Ils ne retirent pas automatiquement les crédits attribués.
Un remboursement arrivé avant l’attribution ou un paiement pour un compte
supprimé/désactivé est mis en examen sans attribution.

La suppression du compte retire le lien entre le joueur et les traces techniques
minimales d’achat ; aucun email ni payload complet Stripe n’y est conservé.
Ces identifiants restent corrélables dans Stripe et ne sont pas des données
anonymes chez le prestataire.

Pour suspendre les nouveaux achats, mettre STRIPE_TEST_PAYMENTS_ENABLED=false,
mais conserver les secrets et l’endpoint Stripe pour terminer les achats ouverts.
Ne pas revenir à un code antérieur après création de mouvements purchase :
les anciennes contraintes ne connaissent pas ces écritures.

## Vérifications

Les tests automatiques simulent le SDK et signent les webhooks sans appeler
Stripe. La CI vérifie notamment signatures, prix, doublons, reprises, remboursements,
confidentialité entre joueurs et concurrence PostgreSQL. Les parcours navigateur
couvrent mobile et desktop avec une page Checkout simulée.

Avant activation, tester réellement dans le Sandbox : succès, refus,
authentification supplémentaire, fermeture avant retour, nouvelle livraison du
webhook et remboursement partiel/complet. Vérifier que le solde et son journal
restent cohérents. Ces essais nécessitent le compte Stripe et ses secrets.
