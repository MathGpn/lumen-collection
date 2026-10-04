# Observabilité de Lumen

La stack locale comprend Grafana, OpenTelemetry Collector, Prometheus, Tempo et Loki.
L'application Django utilise le SDK OpenTelemetry Python et les exporteurs OTLP/HTTP.
Les versions Python sont verrouillées dans `uv.lock`, les images Docker ont des tags fixes.

## Démarrer

Depuis `lumen-app`, avec Docker Desktop et les conteneurs Linux :

```powershell
docker compose -f compose.yaml -f compose.observability.yaml up --build -d --wait
docker compose -f compose.yaml -f compose.observability.yaml exec -T web python tools/check_observability.py
```

Ouvrir [Grafana](http://localhost:3000), se connecter avec **admin / lumen-local-only**,
puis ouvrir le dossier **Lumen**, tableau de bord **Lumen · Observabilité**.
Le tableau de bord montre débit, taux de 5xx, latence p95, routes, codes HTTP,
disponibilité des cibles Prometheus, logs et traces. Visiter quelques pages de l'app
pour produire des données ; compter environ 20 secondes pour les premières métriques.
Les courbes de débit et les quantiles nécessitent plusieurs scrapes.

Le dashboard [Lumen · Logs complets](http://localhost:3000/d/lumen-logs) affiche
les messages complets, leurs arguments et leurs stacktraces. Les filtres permettent
de choisir niveau, logger, flux stdout/stderr et texte (expressions régulières).
Il affiche jusqu'à 5 000 entrées par requête ; adapter la période ou les filtres pour
parcourir un volume plus important. Dans Explore → Loki, **Live** permet le suivi continu.

`GRAFANA_ADMIN_USER` et `GRAFANA_ADMIN_PASSWORD` peuvent être définis dans `.env`
avant le premier démarrage. Après création du volume, changer le mot de passe dans
Grafana ; modifier la variable seule ne réinitialise pas un compte existant.

Tous les ports publiés écoutent sur `127.0.0.1` :

| Service | Adresse | Variable pour changer le port local |
| --- | --- | --- |
| App | http://localhost:8000 | `LUMEN_PORT` |
| Grafana | http://localhost:3000 | `GRAFANA_PORT` |
| Prometheus | http://localhost:9090 | `PROMETHEUS_PORT` |
| Tempo | http://localhost:3200 | `TEMPO_PORT` |
| Loki | http://localhost:3100 | `LOKI_PORT` |
| Collecteur OTLP/HTTP | http://localhost:4318 | `OTEL_HTTP_PORT` |

Les ports internes restent fixes : les sources Grafana et les communications entre
conteneurs continuent donc à fonctionner si les ports locaux changent.
Les API Tempo/Loki/Prometheus n'ont pas d'authentification dans cette configuration locale.

## Circuit des données

```mermaid
flowchart LR
    Django["Django / workers Gunicorn"] -->|"OTLP HTTP : métriques, traces"| Collector["OpenTelemetry Collector"]
    Console["stdout / stderr du conteneur web"] -->|"fichiers JSONL complets"| Collector
    Collector -->|"OTLP HTTP"| Tempo
    Collector -->|"OTLP HTTP natif"| Loki
    Prometheus -->|"scrape /metrics"| Collector
    Grafana --> Prometheus
    Grafana --> Tempo
    Grafana --> Loki
```

- **Métriques** : `http_server_requests_total` et
  `http_server_request_duration_seconds_bucket` / `_sum` / `_count` dans Prometheus.
  Les labels HTTP sont la méthode, la route Django et le statut. Chaque worker a
  un `service_instance_id` distinct, y compris après redémarrage. Les requêtes du
  tableau de bord additionnent les workers avant de calculer débit et quantiles.
- **Traces** : un span serveur par requête Django et des spans enfants pour les
  opérations SQL exécutées pendant cette requête. Ils indiquent durée, moteur,
  opération (`SELECT`, `INSERT`, etc.) et type d'erreur, sans SQL ni paramètres.
  Le header de réponse `X-Trace-ID` permet de retrouver la requête dans Tempo.
- **Logs complets** : les deux flux du conteneur web sont copiés dans un volume
  dédié, puis lus par le collecteur. Ils comprennent Django, Gunicorn (accès et
  erreurs), migrations, collectstatic et sorties console, notamment les emails
  locaux. Les logs Python sont structurés avec leur message formaté, traceback
  complet, logger, niveau et identifiants de trace. Un traceback Python est conservé
  dans une seule entrée. Les sorties texte simples restent des entrées par ligne.
  Les logs PostgreSQL, des autres services et des commandes `docker compose exec`
  ne font pas partie du processus web supervisé. Aucun socket Docker n'est monté.
  Sans collecte de fichiers, l'app exporte ses logs Python complets par OTLP.
  En mode fichiers, cet export de logs est désactivé pour éviter les doublons.

La collecte démarre au lancement de cette configuration et conserve les niveaux
émis par les loggers. `LOG_LEVEL=INFO` est le seuil par défaut ; mettre
`LOG_LEVEL=DEBUG` dans `.env` puis recréer `web` pour inclure les logs Python DEBUG.
Des messages historiques déjà réduits dans Loki ne peuvent pas être reconstitués
à partir de Loki. Les logs encore disponibles dans Docker avant cette mise à jour
ont été sauvegardés puis importés avec `stream="history"`.

Les healthchecks `/health/` sont exclus. Les fichiers servis directement par
WhiteNoise ne génèrent pas de trace Django. Les requêtes Django dont la route est
inconnue portent `[unresolved]`, et les méthodes inconnues `_OTHER`.
L'instrumentation est synchrone WSGI, conformément au serveur actuel ; la durée
d'une réponse streaming éventuelle couvre sa création, pas la lecture du flux.

Les **traces et métriques** excluent données de formulaires, identités, IP, cookies,
en-têtes de requête, URLs brutes, tokens et paramètres de requête. Les **logs complets**
reproduisent ce que l'application écrit : ils peuvent donc contenir des IP, URLs,
emails et liens de vérification/réinitialisation, en particulier avec le backend
email console local. Le dashboard reste protégé par la connexion Grafana et les
ports sont locaux. Le filtrage existant de Sentry est indépendant. La propagation publique
`traceparent`/`baggage` n'est pas reprise : les requêtes créent leur propre trace.
Ce suivi opérationnel est indépendant du consentement aux statistiques PostHog.

Dans **Explore → Loki**, utiliser :

```logql
{service_name="lumen-web"}
{service_name="lumen-web"} | http_response_status_code >= 500
{service_name="lumen-web"} | trace_id="IDENTIFIANT_DE_TRACE"
```

Déplier un log et cliquer sur **Voir la trace** à côté de `TraceID` pour ouvrir Tempo.
Depuis un span Tempo, le lien vers les logs retrouve les entrées de cette trace.
Les exemplaires de l'histogramme Prometheus peuvent également ouvrir Tempo.
Dans **Explore → Tempo**, chercher avec :

```traceql
{ resource.service.name = "lumen-web" && kind = server }
```

## Sans Docker pour l'application

Démarrer seulement les services de télémétrie (et leurs dépendances) :

```powershell
docker compose -f compose.yaml -f compose.observability.yaml up -d --wait grafana
```

Puis, dans `.env`, définir `OTEL_ENABLED=true` et
`OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318`, avant de lancer Django normalement.
Si le port OTLP local a changé, adapter cet endpoint.
Les exporteurs utilisent **HTTP/protobuf** ; `OTEL_EXPORTER_OTLP_PROTOCOL` est indiqué
pour cohérence mais changer sa valeur ne sélectionne pas un exporteur gRPC.

## Conservation et arrêt

Prometheus conserve au maximum 7 jours ou 1 Go de blocs ; Loki et Tempo ont une
rétention de 7 jours. Ces durées ne constituent pas une limite disque stricte pour
les logs et traces : surveiller l'espace disponible. Quatre volumes conservent les
backends et Grafana, un volume les fichiers console, un autre les offsets de lecture
du collecteur. Ils sont distincts du volume PostgreSQL. Les fichiers console sont
rotatifs : 10 Mio par fichier, cinq archives (environ 60 Mio en tout). L'import
historique ponctuel est un fichier séparé. Un service d'initialisation attribue les
volumes Loki/Tempo et de collecte à leur utilisateur 10001.

```powershell
# État et diagnostic (attention : les logs web locaux peuvent contenir des emails)
docker compose -f compose.yaml -f compose.observability.yaml ps
docker compose -f compose.yaml -f compose.observability.yaml logs --tail 100 otel-collector tempo loki grafana

# Arrêter toute la stack, en conservant les volumes
docker compose -f compose.yaml -f compose.observability.yaml down
```

Pour revenir à l'app seule, arrêter les cinq services d'observabilité puis recréer
`web` avec le Compose de base :

```powershell
docker compose -f compose.yaml -f compose.observability.yaml stop grafana prometheus otel-collector tempo loki
docker compose up -d --wait web
```

Le collecteur et les SDK utilisent des files mémoire bornées et des envois en
arrière-plan. La collecte console continue dans les fichiers si le collecteur est
arrêté ; celui-ci reprend à ses offsets persistants au redémarrage. Une panne ne
bloque pas les actions de jeu, mais une panne prolongée peut dépasser la rétention
des fichiers et les queues d'export OTLP ne sont pas persistantes. Les fichiers
et la limite de rétention Loki ne constituent pas une garantie d'archivage illimité.

## Production / Render

Ce Compose est destiné au développement local. Il ne déploie pas ces services sur
Render et ne transforme pas son service web gratuit en hébergeur de la stack.
Pour instrumenter la production, héberger un collecteur et les backends avec stockage
persistant, accès contrôlé et TLS, puis définir sur le service Django :

```dotenv
OTEL_ENABLED=true
OTEL_SERVICE_NAME=lumen-web
OTEL_ENVIRONMENT=production
OTEL_EXPORTER_OTLP_ENDPOINT=https://collector.ton-domaine.fr
OTEL_EXPORTER_OTLP_HEADERS=Authorization=Bearer%20TON_SECRET
OTEL_EXPORTER_OTLP_TIMEOUT=3
OTEL_METRIC_EXPORT_INTERVAL=10000
OTEL_TRACES_SAMPLE_RATIO=0.1
```

Les endpoints et headers OTLP spécifiques à chaque signal sont également reconnus
par les exporteurs Python. Utiliser les secrets de l'hébergeur ; aucun identifiant
réel ne doit être versionné. Le taux de traces est entre 0 et 1 ; les métriques et
logs HTTP restent collectés à tous les taux. Mettre à jour le texte de confidentialité
et la rétention selon l'hébergement effectivement choisi.

Le fichier Compose d'observabilité impose son endpoint local et des headers vides,
indépendamment d'un éventuel endpoint cloud défini dans `.env`.

## Générer et configurer le secret Bearer

Dans le Compose local par défaut, **aucun secret OTLP n'est requis** : laisser
`OTEL_EXPORTER_OTLP_HEADERS` vide. `TON_SECRET` dans l'exemple de production désigne
un jeton choisi par l'exploitant et vérifié par le collecteur, ou un jeton fourni
par un prestataire. Ce n'est ni la clé Django ni le mot de passe Grafana. Définir
seulement un header dans l'app n'active pas l'authentification du collecteur.

Pour un collecteur que tu héberges, générer une fois 32 octets aléatoires (64
caractères hexadécimaux) depuis le projet :

```powershell
.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

Copier cette valeur dans `.env` (fichier exclu de Git) :

```dotenv
OTEL_COLLECTOR_TOKEN=LA_VALEUR_GENEREE
```

Puis activer le troisième fichier Compose :

```powershell
docker compose -f compose.yaml -f compose.observability.yaml -f compose.observability-auth.yaml up -d --wait
```

Cet override configure **les deux côtés** : `bearertokenauth` sur les receivers
OTLP du collecteur, et `Authorization=Bearer%20...` pour l'app. Le SDK décode `%20`
en espace dans le header HTTP. Garder le même jeton après redémarrage.
Le jeton protège l'ingestion OTLP, pas les API de lecture Loki/Tempo/Prometheus.

Pour un collecteur de production, la même extension est fournie dans
`observability/otel-auth.yaml` : configurer `OTEL_COLLECTOR_TOKEN` comme secret du
collecteur, charger ce fichier en complément de sa configuration, et mettre
`OTEL_EXPORTER_OTLP_HEADERS=Authorization=Bearer%20LA_VALEUR_GENEREE` dans les secrets
du service Django (Render). Utiliser HTTPS entre Render et le collecteur ; le jeton
ne remplace pas TLS. La config locale n'est pas un déploiement du collecteur public.
Si le collecteur est géré par un prestataire, utiliser ses identifiants et le format
d'authentification qu'il demande au lieu de générer un jeton non reconnu.

## Vérifier

Le script `tools/check_observability.py` vérifie les endpoints de disponibilité,
génère des GET sans modifier le jeu, puis attend les métriques et les logs d'une
requête et récupère sa trace exacte dans Tempo. Il vérifie aussi l'absence des
paramètres synthétiques dans ces données. Le test nécessite un échantillonnage à 1.
`compose up --wait` vérifie les healthchecks disponibles ; le script vérifie en plus
les API du collecteur, de Tempo et de Loki, dont les images n'ont pas de sonde shell.

```powershell
docker compose -f compose.yaml -f compose.observability.yaml exec -T web python tools/check_observability.py
docker compose -f compose.yaml -f compose.observability.yaml exec -T -e OTEL_ENABLED=false web python manage.py test game.tests.test_telemetry
docker compose -f compose.yaml -f compose.observability.yaml exec -T web python -m tools.check_full_logs
```

Références : [SDK Python OpenTelemetry](https://opentelemetry.io/docs/languages/python/instrumentation/),
[configuration des exporteurs OTLP](https://opentelemetry.io/docs/languages/sdk-configuration/otlp-exporter/),
[ingestion OTLP native de Loki](https://grafana.com/docs/loki/latest/send-data/otel/),
[configuration Tempo](https://grafana.com/docs/tempo/latest/configuration/).
Authentification : [extension Bearer OpenTelemetry](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/v0.161.0/extension/bearertokenauthextension).
