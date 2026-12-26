# Traefik: динамический reverse proxy для контейнеров

Traefik — reverse proxy на Go, спроектированный для **динамических** окружений: Docker, Kubernetes, контейнеры, которые постоянно появляются и исчезают. Главная идея: маршруты не пишутся вручную, а **обнаруживаются автоматически** (service discovery — автоматическое обнаружение сервисов) из меток (labels) контейнеров или объектов Kubernetes. Запустили контейнер с метками — Traefik сразу направляет на него трафик, без перезагрузки и правки конфигов. Общие понятия reverse proxy и сравнение — в [[networking/reverse-proxy|reverse-proxy]]; детальный Nginx — в [[networking/nginx|nginx]]. Каждый термин поясняется в скобках при первом использовании.

---

## 1. Основные понятия

```
Запрос → EntryPoint (:443) → Router (правило Host+Path) → Middlewares (цепочка) → Service (балансировка) → контейнеры
```

- **EntryPoint (точка входа)** — порт приёма трафика (`web` — `:80`, `websecure` — `:443`).
- **Router (маршрутизатор)** — правило сопоставления: `Host(\`api.example.com\`) && PathPrefix(\`/v1\`)`. Задаёт, какие middleware применить и в какой сервис отправить.
- **Middleware** — обработка по пути: редирект на HTTPS, отрезание префикса, rate limiting, заголовки, аутентификация, повторы, circuit breaker.
- **Service (сервис)** — группа backend-адресов и способ балансировки.
- **Provider (провайдер)** — источник конфигурации: Docker, Kubernetes, файлы, Consul.

Конфигурация делится надвое:
- **Статическая** (static) — задаётся при запуске, требует перезапуска: точки входа, провайдеры, выпуск сертификатов.
- **Динамическая** (dynamic) — маршрутизаторы, сервисы, middleware. Меняется на лету: приходит от провайдеров.

Понимание этого деления снимает половину вопросов: «почему мой новый middleware не применился без рестарта» (он динамический — применится) против «почему новый entrypoint требует рестарта» (он статический).

---

## 2. Docker Compose с автоматическим HTTPS

```yaml
services:
  traefik:
    image: traefik:v3.2
    command:
      - --providers.docker=true
      - --providers.docker.exposedbydefault=false        # публиковать только контейнеры с traefik.enable=true
      - --entrypoints.web.address=:80
      - --entrypoints.websecure.address=:443
      - --entrypoints.web.http.redirections.entrypoint.to=websecure   # весь HTTP → HTTPS
      - --entrypoints.web.http.redirections.entrypoint.scheme=https
      - --certificatesresolvers.le.acme.email=admin@example.com
      - --certificatesresolvers.le.acme.storage=/letsencrypt/acme.json
      - --certificatesresolvers.le.acme.httpchallenge.entrypoint=web  # подтверждение владения доменом через HTTP
    ports: ["80:80", "443:443"]
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro   # видеть контейнеры (о безопасности — раздел 5)
      - letsencrypt:/letsencrypt                        # сертификаты должны переживать перезапуск

  api:
    image: registry.example.com/orders-api:1.4.2
    deploy:
      replicas: 3                                       # Traefik сам балансирует между репликами
    labels:
      - traefik.enable=true
      - traefik.http.routers.api.rule=Host(`api.example.com`)
      - traefik.http.routers.api.entrypoints=websecure
      - traefik.http.routers.api.tls.certresolver=le    # сертификат выпустится и продлится автоматически
      - traefik.http.routers.api.middlewares=api-ratelimit,api-headers
      - traefik.http.services.api.loadbalancer.server.port=8000
      - traefik.http.services.api.loadbalancer.healthcheck.path=/health/ready   # активные проверки здоровья
      - traefik.http.services.api.loadbalancer.healthcheck.interval=10s
      - traefik.http.middlewares.api-ratelimit.ratelimit.average=100
      - traefik.http.middlewares.api-ratelimit.ratelimit.burst=50
      - traefik.http.middlewares.api-headers.headers.stsSeconds=31536000

volumes:
  letsencrypt:
```

Вся конфигурация маршрута живёт **рядом с сервисом**, в его метках. Добавить сервис — значит добавить контейнер с метками, а не править общий конфиг прокси. В этом сила Traefik и его же слабость (раздел 5: метки разрастаются).

---

## 3. Полезные middleware

- `stripPrefix` — отрезать префикс пути (аналог слэша в `proxy_pass` у [[networking/nginx|nginx]]; не забыть `root_path` в FastAPI).
- `redirectScheme` — редирект на HTTPS.
- `headers` — заголовки безопасности, CORS.
- `rateLimit`, `inFlightReq` — лимит частоты и числа одновременных запросов.
- `retry` — повтор при ошибке соединения (те же оговорки про идемпотентность, что у Nginx, см. [[backend/api|api]]).
- `circuitBreaker` — предохранитель на уровне прокси (см. [[architecture/distributed-systems|distributed-systems]]): например, при доле ошибок больше 30% перестать слать трафик в сервис.
- `forwardAuth` — перед проксированием спросить **внешний сервис аутентификации**: тот ответил 2xx — пропустить (с заголовками о пользователе), иначе вернуть его ответ. Выносит проверку токенов в одно место (см. [[architecture/architecture|architecture]] про API Gateway).
- `basicAuth`, `ipAllowList` — простая защита служебных интерфейсов.

Middleware — именованные и переиспользуемые: один `api-ratelimit` вешается на сколько угодно маршрутов. Порядок в цепочке важен (сначала аутентификация, потом rate limit — или наоборот, по смыслу).

---

## 4. Traefik в Kubernetes

Traefik работает как ingress controller: читает стандартные `Ingress`, собственные CRD (Custom Resource Definition — пользовательские типы объектов) или новый **Gateway API** (см. [[devops/kubernetes|kubernetes]]). CRD выразительнее стандартного Ingress:

```yaml
apiVersion: traefik.io/v1alpha1
kind: IngressRoute
metadata:
  name: orders-api
spec:
  entryPoints: [websecure]
  routes:
    - match: Host(`api.example.com`) && PathPrefix(`/orders`)
      kind: Rule
      middlewares:
        - name: api-ratelimit
      services:
        - name: orders-api          # Service Kubernetes
          port: 8000
  tls:
    certResolver: le
```

Здесь источник конфигурации — не метки Docker, а объекты Kubernetes: тот же принцип автообнаружения, другой провайдер.

---

## 5. Подводные камни Traefik

- **Доступ к Docker socket = root на хосте.** Доступ к `/var/run/docker.sock` фактически равен root-доступу к хосту: через API Docker можно запустить привилегированный контейнер с примонтированным диском. Если Traefik скомпрометирован — скомпрометирован хост. Метка `:ro` **не защищает**: она ограничивает запись в сам файл сокета, но не вызовы API через него. Безопаснее — **docker-socket-proxy**: промежуточный контейнер, разрешающий Traefik только чтение списка контейнеров (см. [[devops/docker#5. Безопасность|docker]]).
- **Dashboard без аутентификации.** Веб-интерфейс Traefik показывает всю топологию; `--api.insecure=true` годится только для локальной разработки. В проде — за `basicAuth` и `ipAllowList`, никогда не в интернет.
- **Метки разрастаются и молча ломаются.** У сложного сервиса — десятки строк меток; опечатка в имени middleware (`api-ratelimt`) не выдаёт ошибку конфига, а просто не применяет правило или роняет маршрут. Проверять — в логах Traefik и на dashboard (какие роутеры/сервисы реально поднялись).
- **Различия версий v1/v2/v3.** Синтаксис и имена менялись: `ipWhiteList` → `ipAllowList` в v3, поменялась структура статической конфигурации. Примеры из интернета обязательно сверять с версией своего Traefik — молчаливый источник «почему не работает».
- **ACME-хранилище и несколько экземпляров.** `acme.json` должен переживать перезапуск (volume) и иметь права `600`. При **нескольких** экземплярах Traefik файловое хранилище ACME не годится — будет гонка за выпуск; нужен распределённый провайдер (или вынести TLS на уровень выше). Без volume — повторный выпуск сертификатов и упор в лимиты Let's Encrypt.
- **HTTP-challenge и порт 80.** Для выпуска сертификата по HTTP-challenge порт 80 должен быть доступен из интернета; за закрытым 80 выпуск молча не проходит. Альтернатива — DNS-challenge (работает без публичного порта, нужен доступ к API DNS-провайдера).
- **`exposedbydefault`.** Если не выставить `--providers.docker.exposedbydefault=false`, Traefik попытается опубликовать **все** контейнеры — включая те, что наружу не предназначены.
- **Приоритет маршрутов.** При пересечении правил Traefik по умолчанию выбирает маршрут с самым длинным правилом; при неожиданной маршрутизации смотрят вычисленный приоритет и задают его явно.

---

## Что читать дальше

- Общие понятия и сравнение с Nginx/Caddy — [[networking/reverse-proxy|reverse-proxy]].
- Детальный Nginx — [[networking/nginx|nginx]], простой Caddy — [[networking/caddy|caddy]].
- Где Traefik живёт — [[devops/docker|docker]], [[devops/kubernetes|kubernetes]]; mTLS и меш рядом — [[devops/platform|platform]].
- Порядок изучения — [[roadmap-networking]].

Документация Traefik подробная, но быстро меняется между версиями — ориентироваться на версию своего бинарника.

---

## Практические задания

1. Поднять Traefik + сервис на 3 реплики по примеру из раздела 2, получить автоматический HTTPS на тестовом домене.
2. Навесить middleware: редирект на HTTPS, rate limit и заголовки безопасности; проверить порядок в цепочке.
3. Специально сделать опечатку в имени middleware и найти, где это видно (логи, dashboard).
4. Заменить прямой доступ к `docker.sock` на docker-socket-proxy и убедиться, что маршрутизация работает.
5. Настроить `forwardAuth` на внешний сервис проверки токена и закрыть им служебный маршрут.

## Вопросы для самопроверки

1. Чем динамическая конфигурация отличается от статической и что из них требует рестарта?
2. Откуда Traefik берёт маршруты в Docker и в Kubernetes?
3. Почему `:ro` на docker.sock не делает его безопасным?
4. Почему опечатку в метке легко не заметить и где её искать?
5. Что должно пережить перезапуск Traefik и почему несколько экземпляров ломают файловый ACME?
