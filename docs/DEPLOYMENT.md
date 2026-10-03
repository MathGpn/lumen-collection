# Publier Lumen sur Render et Neon

## Préparer les comptes

1. Dans Neon, créer un projet PostgreSQL en région européenne. Copier l'URL de connexion avec `sslmode=require` dans les secrets Render, jamais dans Git. Pour les migrations et les sauvegardes, conserver aussi l'URL directe, sans pooler.
2. Dans Resend, vérifier un domaine d'envoi avec les enregistrements DNS indiqués. Créer une clé limitée à l'envoi. Choisir `DEFAULT_FROM_EMAIL`, par exemple `Lumen <bonjour@ton-domaine.fr>`. L'adresse de démonstration Resend ne permet pas l'envoi public à tous les joueurs.
3. Renseigner les coordonnées réelles de l'exploitant et le contact support. Vérifier les contrats de traitement de Render, Neon et Resend, les éventuels transferts, les durées des sauvegardes et logs. La page de confidentialité doit refléter la configuration réelle avant l'ouverture publique.

## Déployer

1. Pousser le projet sur `https://github.com/MathGpn/mock-app`. La CI utilise un véritable PostgreSQL, y compris pour les tests simultanés.
2. Dans Render, créer un Blueprint depuis ce dépôt. `render.yaml` configure un service gratuit à Francfort et les scripts de construction/démarrage.
3. Remplir les variables demandées : `DATABASE_URL`, `SITE_URL`, `RESEND_API_KEY`, `DEFAULT_FROM_EMAIL`, `SUPPORT_EMAIL`, `OPERATOR_NAME`, `OPERATOR_ADDRESS`. La clé Django est générée par Render ; elle doit rester stable entre déploiements.
4. Pour connaître l'URL avant le premier démarrage, créer le service, récupérer son adresse `https://…onrender.com`, renseigner `SITE_URL`, puis relancer le déploiement. Une erreur de configuration bloque volontairement le démarrage si les paramètres sont incomplets.
5. Le build installe les versions verrouillées, collecte les fichiers statiques et contrôle la sécurité. Le démarrage applique les migrations et le catalogue avant Gunicorn. Aucune base SQLite ni image téléversée n'est stockée sur le disque éphémère.
6. Créer un administrateur depuis un poste de confiance en utilisant la base Neon : `uv run python manage.py createsuperuser`. Ne pas définir de mot de passe administrateur dans le code ni les scripts. Le plan gratuit Render ne fournit pas de shell distant.

Le service gratuit se met en veille après 15 minutes sans activité. Une remise en route peut prendre environ une minute. Il s'agit d'une bêta à une seule instance. Pour une application payante, passer à un service toujours actif et déplacer les migrations dans un pré-déploiement pris en charge par l'offre choisie.

## Vérifier le site publié

- `/health/` renvoie `{"status":"ok"}` et vérifie l'accès à la base.
- Inscription avec une vraie adresse, réception de l'email, confirmation, connexion et récupération du mot de passe.
- Tirage : solde diminué de 1, collection et historique actualisés ; bonus reçu une seule fois dans la journée.
- À 390 px de largeur : navigation, capsule et collection utilisables sans débordement horizontal.
- Après un redéploiement : comptes et collections conservés.
- Suppression d'un compte de test : données actives associées retirées.
- `/suivi/` réservé au staff ; journaux d'erreurs visibles dans Render. Les logs d'accès Gunicorn sont désactivés pour éviter d'y enregistrer des liens contenant des tokens. Configurer également les logs d'accès de l'hébergeur.

## Suivre les erreurs et la version déployée

Dans le service Render, ouvrir **Logs**, puis sélectionner **Live tail** pour suivre
les nouvelles lignes pendant un test. Rechercher `level:error`, `IntegrityError`
ou `Internal Server Error`. Pour cet incident, rechercher `appearance` ; chaque
trace complète contient normalement le chemin et la cause finale de l'erreur.
Élargir la période si l'incident est ancien. Les anciens logs restent visibles
après un correctif : vérifier l'heure et l'instance, puis refaire un tirage.

Les logs Django incluent heure, niveau et nom du logger, avec un seul passage
par le handler console. Le script Render affiche `Starting Lumen commit=<SHA>`.
Dans **Deploys**, vérifier aussi que le commit attendu est **Live** ; une CI verte
ou un build réussi ne prouvent pas que la nouvelle instance reçoit le trafic.
Si nécessaire : **Manual Deploy → Deploy latest commit**. **Restart service**
redémarre le commit déjà déployé.

La migration `0005_ownedcreature_appearance_db_default` conserve `natural` comme
valeur par défaut dans PostgreSQL. Elle permet à une instance antérieure à
l'ajout des apparences de créer une créature pendant la bascule de déploiement.
Les migrations déjà appliquées restent intactes. Ne pas supprimer la colonne,
revenir à une ancienne migration ni désactiver sa contrainte pour dépanner.
Un tirage qui échoue dans `perform_draw` est annulé par sa transaction, sans
débit du portefeuille ni mouvement de crédit persistant.

## Activer Sentry

L'intégration Django du SDK Sentry est installée, mais n'envoie rien tant que
`SENTRY_DSN` est vide. Aucun SDK navigateur ni route publique provoquant une erreur
n'est ajouté. Les logs Render restent disponibles.

1. Dans Sentry, créer un projet **Python → Django**, nommé par exemple `lumen`.
2. Copier le DSN du projet dans **Render → service → Environment**, sous la clé
   `SENTRY_DSN`. Ne pas le mettre dans les fichiers suivis par Git.
3. Ajouter `SENTRY_ENVIRONMENT=production`. `SENTRY_RELEASE` est facultatif : le
   commit `RENDER_GIT_COMMIT` fourni par Render est utilisé automatiquement.
4. Pousser le code, attendre la CI, puis vérifier le nouveau déploiement **Live**.
   Pour un service existant, les nouvelles variables du Blueprint peuvent nécessiter
   un ajout manuel dans Environment.
5. Dans Sentry, configurer une alerte d'erreur pour ce projet et l'environnement
   `production`, avec notification email sur les nouveaux incidents et les régressions.
   Vérifier la réception d'un événement avant de considérer le monitoring opérationnel.

Pour tester le DSN sans interrompre le jeu, configurer les variables Sentry dans
la session d'un poste de confiance (ou dans `.env`, ignoré par Git), puis exécuter :

```powershell
uv run python manage.py sentry_test
```

La commande soumet une erreur synthétique `Lumen Sentry configuration test`, attend
la vidange du SDK et affiche son identifiant. Vérifier cet identifiant dans **Issues**
en sélectionnant le bon environnement ; l'identifiant seul ne prouve pas sa réception.
Le plan gratuit Render ne propose pas de shell distant : ce test peut être lancé
localement avec le DSN du même projet, sans accéder à la base de production.

Les exceptions Django et les logs de niveau ERROR remontent avec leur trace,
environnement et version. La collecte des formulaires, variables locales, cookies,
en-têtes, paramètres d'URL, identité du compte et breadcrumbs est désactivée ou retirée
avant envoi. L'URL devient le modèle de route, sans token de vérification ni
réinitialisation. Les emails et URLs présents dans les messages d'exception sont
masqués ; les détails de lignes PostgreSQL sont retirés. Le tracing, le profilage et
l'envoi des logs complets sont désactivés. La page de confidentialité mentionne Sentry
uniquement lorsqu'il est activé.

Un moniteur externe de `/health/` complète ce suivi pour l'indisponibilité du service
et de la base ; il ne valide pas le fonctionnement d'un tirage. Pour couper l'envoi
Sentry, vider `SENTRY_DSN` puis redéployer.

Documentation : [logs Render](https://render.com/docs/logging),
[déploiements Render](https://render.com/docs/deploys).
SDK : [intégration Django](https://docs.sentry.io/platforms/python/integrations/django/).

## Sauvegarde et restauration

Les offres gratuites ne remplacent pas une sauvegarde indépendante. Installer les outils PostgreSQL 17 ou ultérieurs sur un poste de confiance. Conserver les exports chiffrés, à accès limité, avec une rétention documentée, par exemple 7 jours pour cette bêta.

```powershell
# Variables configurées dans la session, jamais enregistrées dans Git.
pg_dump --dbname=$env:NEON_DIRECT_DATABASE_URL --format=custom --no-owner --no-acl --file=backups/lumen.dump
# Restaurer d'abord dans une base vide séparée, jamais directement sur la production.
pg_restore --dbname=$env:RESTORE_DATABASE_URL --no-owner --no-acl --exit-on-error backups/lumen.dump
```

Vérifier les nombres de comptes, tirages et mouvements, l'accès à un compte de test et exécuter `uv run python manage.py audit_credits` sur la base restaurée. Cette commande vérifie l'égalité entre solde et somme des mouvements sans rien modifier. Tester la restauration avant l'ouverture publique. Les suppressions intervenues après un export doivent être réappliquées si cet export sert un jour à restaurer le service.

Les compteurs d'abus expirés sont supprimés lors des opérations et au démarrage. Nettoyage manuel : `uv run python manage.py cleanup_rates`.

## Budget et suite

Render Free, Neon Free et Resend Free limitent les coûts initiaux mais imposent des quotas. Un domaine d'envoi est nécessaire pour Resend et se paie généralement à l'année. Ne pas activer de dépassement payant automatiquement ; vérifier les consommations dans les tableaux de bord.

Les achats sont absents de cette version. Avant leur intégration : confirmer l'éligibilité du modèle auprès du prestataire de paiement, définir prix et conditions commerciales, gérer notifications signées, idempotence, remboursements et litiges, puis tester en environnement de paiement de test.
