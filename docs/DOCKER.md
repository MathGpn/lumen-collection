# Lancer Lumen avec Docker Compose

Docker Desktop doit être démarré, avec les conteneurs Linux et Docker Compose v2.
Depuis le dossier `lumen-app`, aucune installation Python ni copie de `.env` n'est requise :

```powershell
docker compose up --build -d --wait
```

Ouvrir [http://localhost:8000](http://localhost:8000). Le premier démarrage construit
l'image, attend PostgreSQL, applique les migrations (dont les 40 cartes), collecte les
fichiers statiques et lance Django avec Gunicorn. L'application tourne avec un utilisateur
non privilégié. Le Compose est destiné au **développement local**, avec `DEBUG=true` et
des identifiants de base locaux ; il ne constitue pas une configuration de production.

La base PostgreSQL reste dans un volume nommé. `docker compose down` arrête les services
sans effacer les comptes et collections. Les données de l'ancienne base SQLite sur
l'ordinateur ne sont pas importées automatiquement ; Docker utilise une base séparée.
Les fichiers `.env`, sauvegardes et bases locales sont exclus de l'image.

## Ajouter l'observabilité

```powershell
docker compose -f compose.yaml -f compose.observability.yaml up --build -d --wait
docker compose -f compose.yaml -f compose.observability.yaml exec -T web python tools/check_observability.py
```

Grafana est disponible sur `http://localhost:3000` avec `admin / lumen-local-only`.
Le [guide d'observabilité](OBSERVABILITY.md) détaille métriques, traces, logs,
sources préconfigurées, stockage et dépannage.

## Créer et vérifier son compte

Les emails sont affichés dans les logs, sans compte Resend ni boîte mail externe :

```powershell
docker compose logs -f web
```

Après une inscription, copier le lien de vérification affiché, l'ouvrir et cliquer sur
le bouton de confirmation. Les liens de réinitialisation de mot de passe apparaissent
aussi dans ces logs. Un compte administrateur est optionnel :

```powershell
docker compose exec web python manage.py createsuperuser
```

L'administration est disponible sur `/admin/`, les statistiques staff sur `/suivi/`.

## Commandes utiles

### Connexion avec DBeaver

Choisir PostgreSQL : hôte `127.0.0.1`, port `5432`, base `lumen`, utilisateur `lumen`,
mot de passe `lumen-local-only`, SSL désactivé. Le port de la base est publié uniquement
sur la boucle locale de l'ordinateur. Si le port 5432 est déjà occupé, modifier le premier
port dans `127.0.0.1:5432:5432` et utiliser le même nouveau port dans DBeaver.

### Gestion des services

```powershell
# État et disponibilité de l'application et de la base
docker compose ps

# Tests, y compris les cinq tests de concurrence PostgreSQL
docker compose exec web python manage.py test --verbosity 2

# Vérification des soldes et du journal
docker compose exec web python manage.py audit_credits

# Arrêter sans supprimer les données
docker compose down

# Reprendre sans reconstruire l'image
docker compose up -d --wait

# Reconstruire après une modification du code
docker compose up --build -d --wait
```

Le code est copié dans l'image ; il n'y a pas de montage de la source ni de rechargement
automatique. Pour effacer volontairement **toutes les données Docker locales**, utiliser
`docker compose down -v`. Cette option supprime le volume et ses comptes/collections.

## Utiliser un autre port

Si le port 8000 est déjà occupé, définir `LUMEN_PORT` avant le lancement :

```powershell
$env:LUMEN_PORT = "8080"
docker compose up --build -d --wait
```

Ouvrir alors `http://localhost:8080`. En bash :
`LUMEN_PORT=8080 docker compose up --build -d --wait`.
Les liens d'email utilisent automatiquement ce port.

## Dépannage

- Si Docker indique qu'il ne peut pas joindre le moteur, démarrer Docker Desktop et
  attendre qu'il soit prêt avant de relancer la commande.
- Si un service est indisponible : `docker compose logs --tail 100 web db`.
- Le premier lancement télécharge Python, uv, PostgreSQL et les dépendances ; une connexion
  Internet est nécessaire. Les lancements suivants réutilisent les images et le volume.

Références : [ordre de démarrage et healthchecks Docker](https://docs.docker.com/compose/how-tos/startup-order/),
[installation uv dans Docker](https://docs.astral.sh/uv/guides/integration/docker/).
