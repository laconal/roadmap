# Reverse proxy: Nginx, Traefik, Caddy

Перед почти любым production backend-сервисом стоит reverse proxy. Если понимать, что он делает с запросом по пути к приложению, можно самостоятельно поправить его конфигурацию, а по коду ошибки (502, 504, 499, 413) — сразу увидеть, где искать причину. Связанные темы: [[networking/networking|networking]] (TCP, TLS, балансировка, keep-alive), [[devops/devops|devops]] (Docker, Kubernetes, мониторинг), [[fastapi]] (Uvicorn, ASGI). Каждый термин поясняется в скобках при первом использовании.

## Что такое reverse proxy

**Reverse proxy (обратный прокси)** — сервер, который принимает запросы клиентов **от имени** backend-серверов и пересылает их им. Клиент видит только прокси и не знает, сколько серверов за ним и где они находятся.

- **Forward proxy (прямой прокси)** действует от имени **клиентов**: корпоративный прокси, через который сотрудники выходят в интернет. Сервер видит прокси, а не клиента.
- **Reverse proxy** действует от имени **серверов**: Nginx перед вашим приложением. Клиент видит прокси, а не сервер.

```
Клиенты ──> [ Reverse proxy ] ──> app-1:8000
                      │ ──────> app-2:8000
                      └───────> app-3:8000
```

Похожие понятия, которые часто путают:
- **Балансировщик нагрузки (load balancer)** — одна из функций reverse proxy: распределять запросы между несколькими серверами. Облачный балансировщик (AWS ALB, см. [[devops/cloud|cloud]]) — по сути managed reverse proxy.
- **API Gateway** (см. [[architecture/architecture|architecture]]) — reverse proxy с упором на API: аутентификация, квоты, маршрутизация между микросервисами.
- **Ingress controller** в Kubernetes (см. [[devops/devops|devops]]) — reverse proxy, конфигурация которого строится автоматически из объектов Kubernetes.

## Зачем он нужен перед Python-приложением

Uvicorn умеет сам принимать HTTP-запросы. Но обычно перед ним всё равно ставят reverse proxy, потому что он берёт на себя:

1. **Терминацию TLS (TLS termination)** — расшифровку HTTPS. Сертификаты, протоколы и шифры настраиваются в одном месте, приложение принимает обычный HTTP по внутренней сети.
2. **Маршрутизацию** — `/api/` в один сервис, `/admin/` в другой, `static.example.com` в хранилище файлов; несколько доменов на одном IP-адресе.
3. **Балансировку нагрузки** между экземплярами приложения и исключение упавших.
4. **Буферизацию медленных клиентов** — пожалуй, самая недооценённая функция (разобрана ниже в разделе про буферизацию).
5. **Отдачу статики** — файлы отдаются напрямую с диска, без участия Python.
6. **Кэширование ответов, сжатие** (gzip, brotli, zstd).
7. **Защиту**: ограничение частоты запросов, размера тела запроса, медленных атак, скрытие внутренней структуры сети.
8. **Единое место для сквозных задач**: заголовки безопасности (см. [[security/security|security]]), логи доступа, request ID.

---

## Nginx

Самый распространённый веб-сервер и reverse proxy, написан на C. Классический выбор по умолчанию: максимальная производительность, огромная экосистема, документация и опыт сообщества.

### Архитектура: почему Nginx держит десятки тысяч соединений

```
master process (root: читает конфиг, открывает порты 80/443, управляет worker'ами)
 ├── worker process ──> event loop на epoll: тысячи соединений в одном потоке
 ├── worker process
 └── worker process     (обычно по одному на ядро CPU: worker_processes auto)
```

- **Master process** читает конфигурацию, открывает порты и управляет worker'ами; запросы сам не обрабатывает.
- **Worker processes** обрабатывают соединения. Каждый worker — однопоточный **event loop** на `epoll` (см. [[python]] про event loop, [[nodejs]] про libuv — та же идея). Worker не создаёт поток на соединение, а обслуживает тысячи соединений, переключаясь между теми, у которых готовы данные. Поэтому Nginx тратит на соединение килобайты памяти, а не мегабайты, как модели "поток на соединение".
- `worker_connections` — сколько соединений может держать один worker (с учётом того, что проксирование занимает **два** соединения: от клиента и к upstream).

```nginx
worker_processes auto;          # по числу ядер CPU

events {
    worker_connections 4096;
}
```

### Структура конфигурации

```nginx
# main-контекст: настройки процесса
user nginx;
worker_processes auto;

events { ... }                  # параметры обработки соединений

http {                          # всё про HTTP
    upstream app { ... }        # группа backend-серверов

    server {                    # виртуальный сервер: порт + домен
        listen 443 ssl;
        server_name api.example.com;

        location /api/ { ... }  # правила для путей URL
        location /static/ { ... }
    }
}
```

**Наследование директив** — частый источник ошибок: директивы наследуются из внешнего блока во вложенный, **только если** во вложенном блоке нет ни одной директивы с тем же именем. Особенно коварно для `add_header` и `proxy_set_header`:

```nginx
server {
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options nosniff always;

    location /api/ {
        add_header X-Api-Version 2;   # ВСЕ заголовки из server здесь ПРОПАЛИ — остался только этот
    }
}
```

Блок, добавивший один свой `add_header`, теряет все унаследованные. Решение — повторять нужные заголовки или вынести общий набор в файл и подключать через `include` в каждом блоке.

Ещё одна деталь: без флага `always` директива `add_header` добавляет заголовок только к успешным ответам (2xx, 3xx), но не к ошибкам 4xx/5xx. Для заголовков безопасности нужен `always`.

### Выбор server-блока

Nginx выбирает `server` по паре "адрес:порт из `listen`" + "заголовок `Host` из `server_name`". Если ни один `server_name` не подошёл — используется сервер по умолчанию (`default_server`) для этого порта. Хорошая практика — явный default-сервер, который отклоняет запросы с неизвестным `Host` (сканеры и боты ходят по IP-адресу):

```nginx
server {
    listen 443 ssl default_server;
    ssl_reject_handshake on;   # для HTTPS: не отдавать сертификат на неизвестные имена
}
server {
    listen 80 default_server;
    return 444;                # специальный код Nginx: закрыть соединение без ответа
}
```

### Порядок выбора location

Правила сопоставления пути запроса с `location` неочевидны, и их спрашивают на собеседованиях:

| Синтаксис | Тип | Приоритет |
|---|---|---|
| `location = /health` | точное совпадение | 1 — если совпало, поиск сразу заканчивается |
| `location ^~ /static/` | префикс, отключающий регулярные выражения | 2 — если это самый длинный совпавший префикс, регулярки не проверяются |
| `location ~ \.php$` / `~*` | регулярное выражение (`~*` — без учёта регистра) | 3 — проверяются **в порядке записи в конфиге**, побеждает первое совпавшее |
| `location /api/` | обычный префикс | 4 — используется самый длинный совпавший префикс, если не сработала ни одна регулярка |

Алгоритм: Nginx находит самый длинный совпавший префикс и запоминает его. Если это `=` — готово. Если у него `^~` — готово. Иначе проверяет регулярные выражения по порядку. Первое совпавшее побеждает, а если ни одно не совпало — используется запомненный префикс.

```nginx
location = /health      { return 200 "ok"; }          # только ровно /health
location ^~ /static/    { root /var/www; }            # статика: регулярки ниже не перехватят .js-файлы отсюда
location ~* \.(js|css)$ { expires 30d; }              # любые .js/.css вне /static/
location /api/          { proxy_pass http://app; }    # всё, что начинается с /api/
location /              { proxy_pass http://frontend; }
```

### proxy_pass и слэш в конце

Ещё одна классическая ловушка: наличие пути (хотя бы `/`) в `proxy_pass` меняет то, какой путь получит приложение.

```nginx
location /api/ {
    proxy_pass http://app;     # без пути: приложение получит путь КАК ЕСТЬ — /api/users
}

location /api/ {
    proxy_pass http://app/;    # с путём "/": совпавшая часть /api/ ЗАМЕНЯЕТСЯ на / — приложение получит /users
}
```

Если приложение обслуживается под префиксом (`/api`), а прокси этот префикс отрезает, FastAPI нужно об этом сказать: `FastAPI(root_path="/api")` или `uvicorn --root-path /api`. Иначе документация `/docs` будет ссылаться на неверные адреса OpenAPI-схемы.

### Полный production-пример

```nginx
upstream app {
    least_conn;                                  # отправлять туда, где меньше активных соединений
    server 10.0.11.10:8000 max_fails=3 fail_timeout=30s;
    server 10.0.11.11:8000 max_fails=3 fail_timeout=30s;
    keepalive 32;                                # держать до 32 простаивающих соединений к upstream открытыми
}

# HTTP → HTTPS
server {
    listen 80;
    server_name api.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    http2 on;
    server_name api.example.com;

    # --- TLS ---
    ssl_certificate     /etc/letsencrypt/live/api.example.com/fullchain.pem;  # fullchain: с промежуточными сертификатами, см. [[networking]]
    ssl_certificate_key /etc/letsencrypt/live/api.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:SSL:10m;            # кэш TLS-сессий: повторные подключения без полного рукопожатия

    # --- безопасность (см. [[security]]) ---
    server_tokens off;                           # не раскрывать версию Nginx в заголовках и страницах ошибок
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Content-Type-Options nosniff always;
    location ~ /\. { deny all; }                 # никогда не отдавать .git, .env и прочие dot-файлы

    # --- лимиты ---
    client_max_body_size 10m;                    # больше — ответ 413
    client_body_timeout 10s;                     # защита от медленной отправки тела (slowloris-подобные атаки)

    # --- сжатие ---
    gzip on;
    gzip_types application/json text/css application/javascript;
    gzip_min_length 1024;

    location /api/ {
        proxy_pass http://app;

        proxy_http_version 1.1;                  # keepalive к upstream работает только с HTTP/1.1...
        proxy_set_header Connection "";          # ...и без заголовка "Connection: close"

        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Request-ID      $request_id;   # уникальный ID запроса от Nginx — в логи приложения, см. [[fastapi]]

        proxy_connect_timeout 3s;
        proxy_read_timeout    30s;               # дольше — ответ 504
        proxy_send_timeout    30s;
    }

    location /static/ {
        alias /var/www/static/;                  # статику отдаёт сам Nginx, без Python
        expires 30d;
        access_log off;
    }
}
```

Почему важны `keepalive` в upstream и `proxy_http_version 1.1` с `Connection ""`: без них Nginx открывает **новое TCP-соединение к приложению на каждый запрос**. Это лишние задержки и тысячи соединений в TIME_WAIT (см. [[networking/networking|networking]]). При этом keep-alive таймаут приложения должен быть больше, чем время, на которое Nginx держит простаивающее соединение (`keepalive_timeout` в upstream-блоке, по умолчанию 60 секунд). Иначе возникают случайные 502 из-за гонки при закрытии соединения (см. [[networking/networking|networking]]).

### Балансировка нагрузки

```nginx
upstream app {
    # алгоритм (по умолчанию — round robin, см. [[networking]])
    # least_conn;                 # к серверу с наименьшим числом активных соединений
    # ip_hash;                    # клиент привязан к серверу по IP
    # hash $request_uri consistent;  # консистентное хэширование по ключу, см. [[distributed-systems]]

    server 10.0.11.10:8000 weight=3;                       # получает в 3 раза больше запросов
    server 10.0.11.11:8000;
    server 10.0.11.12:8000 backup;                         # только если остальные недоступны
    server 10.0.11.13:8000 max_fails=3 fail_timeout=30s;   # 3 ошибки за 30 с — исключить на 30 с
}
```

- **Пассивные health checks** (`max_fails`/`fail_timeout`) — сервер исключается только после того, как на нём **уже упали реальные запросы** клиентов. Активные проверки (периодический запрос к `/health`) в бесплатной версии Nginx отсутствуют — они есть в коммерческой Nginx Plus, в Traefik, Caddy, HAProxy и облачных балансировщиках.
- **Повтор на другом сервере** (`proxy_next_upstream`): по умолчанию при ошибке соединения или таймауте Nginx повторяет запрос на следующем сервере. **Неидемпотентные** запросы (`POST`, `PATCH`) по умолчанию не повторяются (с версии 1.9.13): если первый сервер успел обработать запрос, но не ответил, повтор создал бы второй заказ (см. [[api]] про идемпотентность). Явно включать повтор для них (`non_idempotent`) опасно.

```nginx
proxy_next_upstream error timeout http_502 http_503;
proxy_next_upstream_tries 2;       # не больше 2 попыток — иначе повторы умножают нагрузку при общей аварии
```

### Буферизация: защита приложения от медленных клиентов

По умолчанию (`proxy_buffering on`) Nginx быстро забирает **весь** ответ приложения в свои буферы (а если ответ большой — во временный файл) и сразу освобождает соединение с upstream. Медленному клиенту (мобильный интернет) ответ отдаёт уже сам Nginx, сколько бы времени это ни заняло. Так же буферизуется и тело входящего запроса (`proxy_request_buffering on`): приложение получает запрос только когда он пришёл целиком.

Почему это важно для Python: у приложения ограниченное число воркеров, соединений к БД и потоков (см. [[fastapi]]). Без буферизации медленный клиент держал бы ресурс приложения всё время, пока по мегабиту в секунду выкачивает ответ. Сотня таких клиентов — и сервис занят "раздачей", а не работой. Медленная отправка запроса — основа атаки **slowloris** (держать множество соединений открытыми, присылая данные по байту).

Буферизацию нужно **отключать** для потоковых ответов — SSE, стриминга (см. [[api]], [[fastapi]] про StreamingResponse), иначе клиент получит данные только в самом конце, одним куском:

```nginx
location /api/events {
    proxy_pass http://app;
    proxy_buffering off;               # отдавать клиенту данные сразу по мере поступления
    proxy_read_timeout 1h;             # соединение долгоживущее
}
```

Приложение может отключить буферизацию для отдельного ответа само, заголовком `X-Accel-Buffering: no`, без изменения конфига Nginx.

### WebSocket

WebSocket начинается как обычный HTTP-запрос с заголовками `Upgrade: websocket` и `Connection: Upgrade` (см. [[api]]). Это так называемые hop-by-hop заголовки: прокси по умолчанию не передаёт их дальше, поэтому их нужно передать явно:

```nginx
map $http_upgrade $connection_upgrade {    # map: вычислить переменную по значению другой
    default upgrade;
    ''      close;
}

location /ws/ {
    proxy_pass http://app;
    proxy_http_version 1.1;
    proxy_set_header Upgrade    $http_upgrade;
    proxy_set_header Connection $connection_upgrade;
    proxy_read_timeout 1h;                 # иначе простаивающее соединение закроется через 60 с по умолчанию
}
```

### Кэширование ответов

```nginx
proxy_cache_path /var/cache/nginx levels=1:2 keys_zone=api_cache:10m max_size=1g inactive=10m;

location /api/catalog/ {
    proxy_pass http://app;
    proxy_cache api_cache;
    proxy_cache_key "$scheme$host$request_uri";
    proxy_cache_valid 200 5m;                         # кэшировать успешные ответы 5 минут
    proxy_cache_use_stale error timeout updating http_500 http_502 http_503;  # приложение упало — отдать устаревшую копию
    proxy_cache_lock on;                              # при промахе в приложение идёт ОДИН запрос, остальные ждут его результата
    add_header X-Cache-Status $upstream_cache_status always;  # HIT/MISS/STALE — видно при отладке
}
```

- `proxy_cache_lock` — защита от **cache stampede** (см. [[architecture/architecture|architecture]] про кэширование): когда популярная запись истекает, сотни одновременных запросов не уходят в приложение все разом.
- `proxy_cache_use_stale` — устаревшие данные лучше, чем ошибка: каталог товаров продолжит открываться во время сбоя приложения.
- Никогда не кэшировать персональные ответы в общем кэше: ключ кэша выше не содержит пользователя, и чужой профиль отдастся всем. Nginx по умолчанию не кэширует ответы с `Set-Cookie` и учитывает `Cache-Control: private`/`no-store` — приложение должно правильно ставить эти заголовки (см. [[api]]).

### Rate limiting

```nginx
limit_req_zone $binary_remote_addr zone=api_limit:10m rate=10r/s;   # 10 запросов в секунду на IP; 10 МБ памяти под счётчики
limit_req_zone $binary_remote_addr zone=login_limit:10m rate=5r/m;  # для логина — 5 в минуту (защита от перебора паролей)

location /api/ {
    limit_req zone=api_limit burst=20 nodelay;   # разрешить всплеск до 20 сверх лимита без задержки
    limit_req_status 429;                        # по умолчанию Nginx отвечает 503 — 429 правильнее (см. [[api]])
    proxy_pass http://app;
}

location = /api/auth/login {
    limit_req zone=login_limit burst=5;
    limit_req_status 429;
    proxy_pass http://app;
}
```

- Алгоритм — **leaky bucket** ("дырявое ведро": запросы вытекают с постоянной скоростью). `burst` — размер ведра, то есть сколько запросов может накопиться сверх лимита. `nodelay` — обрабатывать запросы из `burst` сразу, а не растягивать их во времени.
- `limit_conn` — ограничение числа **одновременных соединений** с одного адреса.
- Лимиты Nginx считаются отдельно на каждом сервере с Nginx. Для глобального лимита на весь кластер или по API-ключу/пользователю нужен Redis на уровне приложения или шлюза (см. [[architecture/system-design|system-design]] про распределённый rate limiter).

### Реальный IP клиента за балансировщиком

Если перед Nginx стоит ещё и облачный балансировщик, `$remote_addr` — это адрес балансировщика. Модуль `realip` восстанавливает адрес клиента, но доверяет заголовку **только от известных прокси**:

```nginx
set_real_ip_from 10.0.0.0/16;          # адреса балансировщиков, которым доверяем
real_ip_header X-Forwarded-For;
real_ip_recursive on;                  # пропустить все доверенные адреса в цепочке, взять первый недоверенный
```

Доверять `X-Forwarded-For` от любого источника нельзя: клиент сам может прислать `X-Forwarded-For: 1.2.3.4` и обойти лимиты по IP (см. [[devops/devops|devops]]). То же правило действует в приложении: `uvicorn --proxy-headers --forwarded-allow-ips=<адрес Nginx>`.

### X-Accel-Redirect: приложение проверяет права, Nginx отдаёт файл

Задача: отдавать приватные файлы (счета, документы) только тем, у кого есть права. Отдавать большой файл через Python медленно и занимает воркер. Решение — приложение проверяет права и отвечает **пустым** ответом со специальным заголовком, а сам файл отдаёт Nginx:

```nginx
location /protected/ {
    internal;                          # снаружи эта location недоступна — только через X-Accel-Redirect
    alias /var/files/;
}
```

```python
@app.get("/invoices/{invoice_id}/download")
def download_invoice(invoice_id: int, user: CurrentUser, db: DbSession):
    invoice = db.get(Invoice, invoice_id)
    if invoice is None or invoice.user_id != user.id:      # проверка прав — в приложении (см. [[security]] про IDOR)
        raise HTTPException(404)
    return Response(headers={"X-Accel-Redirect": f"/protected/invoices/{invoice.file_name}"})
```

Для файлов в S3 аналог — presigned URL (см. [[devops/cloud|cloud]]).

### Логи: где тратится время

```nginx
log_format json_log escape=json '{'
    '"time":"$time_iso8601",'
    '"request_id":"$request_id",'
    '"remote_addr":"$remote_addr",'
    '"request":"$request",'
    '"status":$status,'
    '"bytes":$body_bytes_sent,'
    '"request_time":$request_time,'                 # полное время: от первого байта клиента до последнего байта ответа
    '"upstream_addr":"$upstream_addr",'
    '"upstream_status":"$upstream_status",'
    '"upstream_response_time":"$upstream_response_time"'  # сколько ответ формировало приложение
'}';
access_log /var/log/nginx/access.log json_log;
```

Сравнение двух времён сразу показывает, где проблема:
- большое `upstream_response_time` — медленное приложение (дальше смотреть его метрики, БД — см. [[databases/database|database]]);
- большое `request_time` при маленьком `upstream_response_time` — медленный клиент или сеть, приложение ни при чём;
- `upstream_addr` с несколькими адресами — запрос повторялся на другом сервере (`proxy_next_upstream`).

### Коды ошибок прокси: что они означают

| Код | Значение | Типичные причины |
|---|---|---|
| **502 Bad Gateway** | upstream ответил некорректно или закрыл соединение | приложение не запущено или упало, неверный адрес/порт в `proxy_pass`, приложение слушает `127.0.0.1` в контейнере, гонка keep-alive таймаутов (см. [[networking/networking\|networking]]), процесс убит OOM killer |
| **503 Service Unavailable** | нет доступных upstream или сработал лимит | все серверы исключены по `max_fails`, `limit_req` без `limit_req_status 429` |
| **504 Gateway Timeout** | upstream не ответил вовремя | медленный запрос дольше `proxy_read_timeout` (60 с по умолчанию): тяжёлый SQL, зависший внешний вызов без таймаута (см. [[architecture/distributed-systems\|distributed-systems]]) |
| **499** (нестандартный код Nginx) | клиент закрыл соединение, не дождавшись ответа | клиент или вышестоящий балансировщик устал ждать — часто симптом медленного приложения; таймаут клиента меньше, чем время ответа |
| **413 Content Too Large** | тело запроса больше `client_max_body_size` (по умолчанию 1 МБ) | загрузка файлов — увеличить лимит для нужной location |
| **400 Request Header Or Cookie Too Large** | слишком большие заголовки | разросшиеся cookie, огромный JWT (см. [[api]]) — `large_client_header_buffers` |

### Цепочка таймаутов

Запрос проходит через несколько слоёв, и у каждого свой таймаут: клиент → балансировщик → Nginx → приложение → БД/внешний API. Правило: **таймаут внутреннего слоя должен быть меньше внешнего**. Тогда первым срабатывает самый близкий к причине слой и возвращает осмысленную ошибку (например, приложение отвечает "внешний сервис недоступен"), а не внешний слой молча обрывает запрос с 504. Обратная ситуация — Nginx ждёт 60 секунд, а балансировщик перед ним 30 секунд — даёт ответы, которые уже никто не ждёт, и путаницу в логах (см. [[architecture/distributed-systems|distributed-systems]] про deadline propagation).

### Эксплуатация

```bash
nginx -t                  # проверить синтаксис конфигурации — ВСЕГДА перед перезагрузкой
nginx -s reload           # применить новую конфигурацию без простоя
nginx -T                  # вывести итоговую конфигурацию со всеми include — удобно для отладки
```

`reload` выполняется плавно: master проверяет новый конфиг и запускает новые worker'ы с ним, а старые worker'ы перестают принимать новые соединения и завершаются, когда закончат текущие запросы. Если новый конфиг невалиден, Nginx продолжает работать со старым.

В Docker-образах конфигурацию часто параметризуют переменными окружения через шаблоны: официальный образ `nginx` при старте обрабатывает файлы `/etc/nginx/templates/*.template` через `envsubst`.

---

## Traefik

Reverse proxy на Go, спроектированный для **динамических** окружений: Docker, Kubernetes, контейнеры, которые постоянно появляются и исчезают. Главная идея: конфигурация маршрутов не пишется вручную, а **обнаруживается автоматически** (service discovery — автоматическое обнаружение сервисов) из меток (labels) контейнеров или объектов Kubernetes. Запустили контейнер с метками — Traefik сразу начал направлять на него трафик, без перезагрузки и правки конфигов.

### Основные понятия

```
Запрос → EntryPoint (порт :443) → Router (правило: Host + Path) → Middlewares (цепочка обработки) → Service (балансировка) → контейнеры
```

- **EntryPoint (точка входа)** — порт, на котором Traefik принимает трафик (`web` — `:80`, `websecure` — `:443`).
- **Router (маршрутизатор)** — правило сопоставления запроса: `Host(\`api.example.com\`) && PathPrefix(\`/v1\`)`. Определяет, какие middleware применить и в какой сервис отправить запрос.
- **Middleware** — обработка запроса по пути: редирект на HTTPS, отрезание префикса, rate limiting, заголовки, аутентификация, повторы, circuit breaker.
- **Service (сервис)** — группа backend-адресов и способ балансировки между ними.
- **Provider (провайдер)** — источник конфигурации: Docker, Kubernetes, файлы, Consul и другие.

Конфигурация делится на две части:
- **Статическая** (static) — задаётся при запуске и требует перезапуска: точки входа, провайдеры, выпуск сертификатов.
- **Динамическая** (dynamic) — маршрутизаторы, сервисы, middleware. Меняется на лету: приходит от провайдеров.

### Пример: Docker Compose с автоматическим HTTPS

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
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro   # чтобы видеть контейнеры (см. раздел о безопасности ниже)
      - letsencrypt:/letsencrypt                        # сертификаты должны переживать перезапуск

  api:
    image: registry.example.com/orders-api:1.4.2
    deploy:
      replicas: 3                                       # Traefik сам балансирует между всеми репликами
    labels:
      - traefik.enable=true
      - traefik.http.routers.api.rule=Host(`api.example.com`)
      - traefik.http.routers.api.entrypoints=websecure
      - traefik.http.routers.api.tls.certresolver=le    # сертификат Let's Encrypt выпустится и будет продлеваться автоматически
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

Вся конфигурация маршрута живёт **рядом с сервисом**, в его метках. Добавить новый сервис — значит добавить контейнер с метками, а не править общий конфиг прокси.

### Полезные middleware

- `stripPrefix` — отрезать префикс пути (аналог слэша в `proxy_pass` у Nginx; не забыть `root_path` в FastAPI).
- `redirectScheme` — редирект на HTTPS.
- `headers` — заголовки безопасности, CORS.
- `rateLimit`, `inFlightReq` — ограничение частоты запросов и числа одновременных запросов.
- `retry` — повтор при ошибке соединения (с теми же оговорками про идемпотентность, что у Nginx).
- `circuitBreaker` — circuit breaker (см. [[architecture/distributed-systems|distributed-systems]]) на уровне прокси: например, при доле сетевых ошибок больше 30% перестать слать трафик в сервис.
- `forwardAuth` — перед проксированием отправить запрос во **внешний сервис аутентификации**. Если тот ответил 2xx — пропустить запрос (с добавленными заголовками о пользователе), иначе вернуть его ответ. Позволяет вынести проверку токенов из каждого сервиса в одно место (см. [[architecture/architecture|architecture]] про API Gateway).
- `basicAuth`, `ipAllowList` — простая защита служебных интерфейсов.

### Traefik в Kubernetes

Traefik работает как ingress controller: читает стандартные объекты `Ingress` или собственные CRD (Custom Resource Definition — пользовательские типы объектов Kubernetes), которые выразительнее:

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

### Подводные камни Traefik

- **Доступ к Docker socket**: доступ к `/var/run/docker.sock` фактически равен root-доступу к хосту (через API Docker можно запустить привилегированный контейнер). Если Traefik скомпрометирован, скомпрометирован и хост. Метка `:ro` от этого не защищает: она ограничивает запись в сам файл сокета, но не вызовы API через него. Безопаснее — **docker socket proxy**: промежуточный контейнер, разрешающий Traefik только чтение списка контейнеров.
- **Dashboard** (веб-интерфейс Traefik) нельзя публиковать без аутентификации: `--api.insecure=true` годится только для локальной разработки.
- **Метки разрастаются**: у сложного сервиса десятки строк меток, опечатка в имени middleware молча ломает маршрут. Смотреть ошибки — в логах Traefik и на dashboard.
- **Различия версий**: синтаксис и имена middleware менялись между v1, v2 и v3 (например, `ipWhiteList` → `ipAllowList` в v3). Примеры из интернета нужно сверять с версией.

---

## Caddy

Веб-сервер и reverse proxy на Go, главная идея которого — **безопасность и простота по умолчанию**. Знаменит **автоматическим HTTPS**: достаточно указать доменное имя, и Caddy сам выпустит сертификат (Let's Encrypt / ZeroSSL), будет продлевать его, настроит редирект с HTTP на HTTPS и включит современные протоколы, включая HTTP/3.

### Caddyfile: минимальный пример

```caddyfile
api.example.com {
    reverse_proxy app:8000
}
```

Эти три строки дают: HTTPS с автоматически выпускаемым и продлеваемым сертификатом, редирект с HTTP, HTTP/2 и HTTP/3, проксирование с правильными заголовками `X-Forwarded-For` / `X-Forwarded-Proto` / `X-Forwarded-Host`. Аналогичная конфигурация Nginx займёт десятки строк плюс отдельную настройку certbot для сертификатов.

### Более полный пример

```caddyfile
{
    email admin@example.com          # глобальные опции: контакт для уведомлений от центра сертификации
}

api.example.com {
    encode zstd gzip                 # сжатие ответов

    header {
        Strict-Transport-Security "max-age=31536000; includeSubDomains"
        X-Content-Type-Options nosniff
        -Server                      # удалить заголовок Server
    }

    handle_path /static/* {          # handle_path отрезает префикс /static
        root * /var/www/static
        file_server
    }

    handle /api/* {
        reverse_proxy app-1:8000 app-2:8000 app-3:8000 {
            lb_policy least_conn             # алгоритм балансировки
            health_uri /health/ready         # активные проверки здоровья
            health_interval 10s
            lb_try_duration 5s               # при недоступности сервера пробовать другие в течение 5 с
            transport http {
                dial_timeout 3s
                response_header_timeout 30s
            }
        }
    }

    handle {
        respond "Not found" 404
    }

    log {
        output file /var/log/caddy/api.log
        format json
    }
}
```

- `handle` — взаимоисключающие блоки: выполняется первый подходящий по более конкретному пути, как блоки `location` у Nginx, но с более предсказуемыми правилами.
- Для SSE и стриминга Caddy сам сразу отправляет данные клиенту, если ответ имеет тип `text/event-stream`. Для других случаев есть `flush_interval -1` внутри `reverse_proxy`.

### On-demand TLS: свои домены клиентов в SaaS

Сильная сторона Caddy для мультиарендных продуктов (см. [[architecture/architecture|architecture]] про multi-tenancy): клиенты подключают **собственные домены** (`shop.client-company.com` → ваш сервис), а сертификат для каждого выпускается **автоматически при первом обращении**:

```caddyfile
{
    on_demand_tls {
        ask http://app:8000/internal/domain-allowed   # прежде чем выпустить сертификат — спросить приложение
    }
}

https:// {
    tls {
        on_demand
    }
    reverse_proxy app:8000
}
```

Эндпоинт `ask` обязателен по смыслу: приложение отвечает 200, только если домен действительно зарегистрирован клиентом в вашей системе. Без этой проверки кто угодно может направить на ваш сервер произвольные домены и заставить Caddy выпускать для них сертификаты, упираясь в лимиты центра сертификации.

### Конфигурация через API

Внутри Caddy вся конфигурация — это JSON. Caddyfile лишь удобный формат, который преобразуется в этот JSON. На `localhost:2019` работает **admin API**, через который конфигурацию можно менять на лету без перезапуска. Это позволяет управлять маршрутами программно, например из вашего приложения.

### Подводные камни Caddy

- **Хранение сертификатов**: Caddy хранит сертификаты и ключи в своей директории данных (в Docker-образе — `/data`). Если её не вынести в volume, при каждом пересоздании контейнера сертификаты выпускаются заново, и можно упереться в лимиты Let's Encrypt на число выпусков. При нескольких экземплярах Caddy нужно общее хранилище сертификатов.
- **Плагины требуют пересборки**: часть функций (например, rate limiting) — не встроенные, а плагины. Caddy собирается с ними в один бинарный файл через утилиту `xcaddy`, то есть нужен свой образ.
- Экосистема и количество готовых рецептов меньше, чем у Nginx; для очень тонкой настройки (сложное кэширование, хитрые правила) возможностей может не хватить.

---

## Сравнение и выбор

| | Nginx | Traefik | Caddy |
|---|---|---|---|
| Язык | C | Go | Go |
| Модель конфигурации | статические файлы, `reload` | автообнаружение (Docker, Kubernetes) + файлы | Caddyfile / JSON + admin API |
| Изменение маршрутов | правка файла + `nginx -s reload` | на лету, из меток контейнеров | на лету через API или reload |
| Автоматический HTTPS | нет (certbot, cert-manager) | да (ACME) | да, по умолчанию |
| Активные health checks | только в Nginx Plus | да | да |
| Кэширование ответов | мощное, встроенное | нет (только плагины) | через плагины |
| Rate limiting | встроенный | встроенный middleware | плагин |
| Производительность | эталонная | высокая | высокая |
| Экосистема и документация | огромная | большая | средняя |
| Сильная сторона | контроль, производительность, статика, кэш | динамические контейнерные окружения | простота, автоматический HTTPS, on-demand TLS |

**Как выбрать:**
- **Nginx** — надёжный выбор по умолчанию, когда нужен полный контроль: тонкая настройка, кэширование, отдача статики, высокая нагрузка. Обязателен к пониманию в любом случае: он встречается почти везде.
- **Traefik** — когда сервисов много и они часто меняются в Docker/Kubernetes, и хочется, чтобы маршрутизация настраивалась автоматически вместе с деплоем сервиса.
- **Caddy** — небольшие проекты, pet-проекты, один сервер, где важна простота и "HTTPS из коробки". А также SaaS, где клиенты подключают свои домены.

**Другие варианты, о которых стоит знать:**
- **HAProxy** — специализированный высокопроизводительный балансировщик (L4 и L7) с очень развитыми health checks. Часто стоит перед базами данных и в высоконагруженных системах.
- **Envoy** — прокси от Lyft, основа service mesh (Istio) и многих API Gateway. Конфигурируется по API, имеет развитые встроенные механизмы retry, circuit breaking и трассировки (см. [[architecture/distributed-systems|distributed-systems]]).
- **Облачные балансировщики** (AWS ALB, GCP Load Balancer, Yandex ALB — см. [[devops/cloud|cloud]]) — managed reverse proxy. В облаке часто достаточно их одних, без собственного Nginx.
- **Kubernetes**: популярный ingress controller **ingress-nginx** (на базе Nginx) в ноябре 2025 года объявлен проектом, поддержка которого прекращается. Новые кластеры всё чаще используют **Gateway API** — более выразительную стандартную замену объекта `Ingress`, которую поддерживают Traefik, Envoy Gateway, Istio, NGINX Gateway Fabric и другие.

---

## Проверочный список: reverse proxy перед Python-приложением

- [ ] TLS: только TLS 1.2+, сертификат с полной цепочкой, автоматическое продление, мониторинг срока действия (см. [[networking/networking|networking]]).
- [ ] Редирект HTTP → HTTPS, заголовок HSTS (см. [[security/security|security]]).
- [ ] Передаются `Host`, `X-Forwarded-For`, `X-Forwarded-Proto`, `X-Request-ID`; приложение доверяет им **только** от прокси (`--proxy-headers --forwarded-allow-ips`).
- [ ] Keep-alive к upstream включён, keep-alive таймаут приложения больше, чем у прокси (см. [[networking/networking|networking]]).
- [ ] Таймауты выставлены осознанно и согласованы по цепочке.
- [ ] `client_max_body_size` (или аналог) соответствует реальным загрузкам.
- [ ] Буферизация включена для обычных ответов и отключена для SSE/стриминга; для WebSocket передаются `Upgrade`/`Connection`.
- [ ] Rate limiting хотя бы на чувствительных эндпоинтах (логин, сброс пароля).
- [ ] Не отдаются dot-файлы, скрыта версия сервера, служебные интерфейсы (dashboard, `/metrics`, admin) закрыты от интернета.
- [ ] Логи в JSON со временем upstream и request ID.
- [ ] Health checks настроены, неисправные экземпляры исключаются из балансировки.
- [ ] Конфигурация проверяется перед применением (`nginx -t`) и хранится в git (см. [[devops/git|git]]), а не правится вручную на сервере.
