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
    Django["Django / workers Gunicorn"] -->|"OTLP HTTP : métriques, traces, logs"| Collector["OpenTelemetry Collector"]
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
- **Logs** : un événement par requête HTTP avec route, méthode, statut, durée et
  identifiant de trace ; les logs Python INFO et supérieurs exportent niveau,
  logger et type d'exception éventuel. Les messages libres, arguments, extras et
  stacktraces restent dans la console du serveur. Les détails Sentry existants
  conservent leur propre filtrage. Les stdout des emails, les logs Gunicorn et
  PostgreSQL ne sont pas aspirés dans Loki ; aucun socket Docker n'est monté.

Les healthchecks `/health/` sont exclus. Les fichiers servis directement par
WhiteNoise ne génèrent pas de trace Django. Les requêtes Django dont la route est
inconnue portent `[unresolved]`, et les méthodes inconnues `_OTHER`.
L'instrumentation est synchrone WSGI, conformément au serveur actuel ; la durée
d'une réponse streaming éventuelle couvre sa création, pas la lecture du flux.

Les données de formulaires, identités, IP, cookies, en-têtes de requête, URLs brutes,
tokens et paramètres de requête ne sont pas exportés. La propagation publique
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
les logs et traces : surveiller l'espace disponible. Les données et la configuration
Grafana persistent dans quatre volumes nommés, distincts du volume PostgreSQL.
Un service d'initialisation attribue les volumes Loki/Tempo à leur utilisateur 10001.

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
arrière-plan. Une panne de collecteur ne bloque pas les actions de jeu, mais des
données peuvent être perdues en cas de panne prolongée ou redémarrage ; il n'y a
pas de file persistante OTLP dans cette stack locale.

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
```

Références : [SDK Python OpenTelemetry](https://opentelemetry.io/docs/languages/python/instrumentation/),
[configuration des exporteurs OTLP](https://opentelemetry.io/docs/languages/sdk-configuration/otlp-exporter/),
[ingestion OTLP native de Loki](https://grafana.com/docs/loki/latest/send-data/otel/),
[configuration Tempo](https://grafana.com/docs/tempo/latest/configuration/).
