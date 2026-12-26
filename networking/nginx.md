# Nginx: конфигурация, балансировка, кэш, подводные камни

Nginx — самый распространённый веб-сервер и reverse proxy, написан на C. Выбор по умолчанию: максимальная производительность, огромная экосистема и документация. Общие понятия reverse proxy (зачем он нужен, коды 502/504/499, цепочка таймаутов) — в [[networking/reverse-proxy|reverse-proxy]]; сравнение с Traefik и Caddy — там же. Этот файл — про сам Nginx вглубь. Связанные темы: [[networking/networking|networking]] (TCP, TLS, keep-alive), [[backend/fastapi|fastapi]] (Uvicorn, ASGI). Каждый термин поясняется в скобках при первом использовании.

---

## 1. Архитектура: почему Nginx держит десятки тысяч соединений

```
master process (root: читает конфиг, открывает порты 80/443, управляет worker'ами)
 ├── worker process ──> event loop на epoll: тысячи соединений в одном потоке
 ├── worker process
 └── worker process     (обычно по одному на ядро CPU: worker_processes auto)
```

- **Master process** читает конфигурацию, открывает порты и управляет worker'ами; запросы сам не обрабатывает.
- **Worker processes** обрабатывают соединения. Каждый worker — однопоточный **event loop** на `epoll` (см. [[backend/python|python]] про event loop, [[backend/nodejs|nodejs]] про libuv — та же идея). Worker не создаёт поток на соединение, а обслуживает тысячи соединений, переключаясь между теми, у которых готовы данные. Поэтому Nginx тратит на соединение килобайты памяти, а не мегабайты, как модели «поток на соединение».
- `worker_connections` — сколько соединений держит один worker (проксирование занимает **два**: от клиента и к upstream).

```nginx
worker_processes auto;          # по числу ядер CPU
worker_rlimit_nofile 65536;     # лимит файловых дескрипторов процесса (соединения — это дескрипторы, см. [[linux-basics]])

events {
    worker_connections 4096;
}
```

---

## 2. Структура конфигурации и наследование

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
    }
}
```

**Наследование директив** — частый источник ошибок: директивы наследуются из внешнего блока во вложенный, **только если** во вложенном нет ни одной директивы с тем же именем. Особенно коварно для `add_header`:

```nginx
server {
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options nosniff always;
    location /api/ {
        add_header X-Api-Version 2;   # ВСЕ заголовки из server здесь ПРОПАЛИ — остался только этот
    }
}
```

Блок, добавивший один свой `add_header`, теряет все унаследованные. Решение — повторять нужные заголовки или вынести их в файл и подключать `include` в каждом блоке. Без флага `always` `add_header` добавляет заголовок только к 2xx/3xx, но не к ошибкам 4xx/5xx — для заголовков безопасности нужен `always`.

---

## 3. Выбор server-блока

Nginx выбирает `server` по паре «адрес:порт из `listen`» + «заголовок `Host` из `server_name`». Если ни один `server_name` не подошёл — используется `default_server` для этого порта. Хорошая практика — явный default, отклоняющий запросы с неизвестным `Host` (сканеры и боты ходят по IP):

```nginx
server {
    listen 443 ssl default_server;
    ssl_reject_handshake on;   # для HTTPS: не отдавать сертификат на неизвестные имена
}
server {
    listen 80 default_server;
    return 444;                # код Nginx: закрыть соединение без ответа
}
```

---

## 4. Порядок выбора location

Правила сопоставления пути с `location` неочевидны и их спрашивают на собеседованиях:

| Синтаксис | Тип | Приоритет |
|---|---|---|
| `location = /health` | точное совпадение | 1 — совпало, поиск закончен |
| `location ^~ /static/` | префикс, отключающий регулярки | 2 — если это самый длинный префикс, регулярки не проверяются |
| `location ~ \.php$` / `~*` | регулярное выражение (`~*` — без учёта регистра) | 3 — проверяются **в порядке записи**, побеждает первое |
| `location /api/` | обычный префикс | 4 — самый длинный, если регулярки не сработали |

Алгоритм: Nginx находит самый длинный совпавший префикс и запоминает. Если это `=` — готово. Если `^~` — готово. Иначе проверяет регулярки по порядку; первая совпавшая побеждает, иначе берётся запомненный префикс.

```nginx
location = /health      { return 200 "ok"; }          # только ровно /health
location ^~ /static/    { root /var/www; }            # статика: регулярки ниже не перехватят .js отсюда
location ~* \.(js|css)$ { expires 30d; }              # любые .js/.css вне /static/
location /api/          { proxy_pass http://app; }    # всё, что начинается с /api/
location /              { proxy_pass http://frontend; }
```

---

## 5. proxy_pass и слэш в конце

Классическая ловушка: наличие пути (хотя бы `/`) в `proxy_pass` меняет путь, который получит приложение.

```nginx
location /api/ { proxy_pass http://app;  }   # без пути: приложение получит /api/users (как есть)
location /api/ { proxy_pass http://app/; }   # с "/": /api/ ЗАМЕНЯЕТСЯ на / — приложение получит /users
```

Если приложение живёт под префиксом (`/api`), а прокси его отрезает, FastAPI нужно сказать об этом: `FastAPI(root_path="/api")` или `uvicorn --root-path /api`, иначе `/docs` сошлётся на неверные адреса OpenAPI.

---

## 6. Полный production-пример

```nginx
upstream app {
    least_conn;                                  # туда, где меньше активных соединений
    server 10.0.11.10:8000 max_fails=3 fail_timeout=30s;
    server 10.0.11.11:8000 max_fails=3 fail_timeout=30s;
    keepalive 32;                                # держать до 32 простаивающих соединений к upstream
}

server { listen 80; server_name api.example.com; return 301 https://$host$request_uri; }

server {
    listen 443 ssl;
    http2 on;
    server_name api.example.com;

    ssl_certificate     /etc/letsencrypt/live/api.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/api.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:SSL:10m;

    server_tokens off;                           # не раскрывать версию Nginx
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Content-Type-Options nosniff always;
    location ~ /\. { deny all; }                 # не отдавать .git, .env и прочие dot-файлы

    client_max_body_size 10m;                    # больше — ответ 413
    client_body_timeout 10s;                     # защита от медленной отправки тела (slowloris)

    gzip on;
    gzip_types application/json text/css application/javascript;
    gzip_min_length 1024;

    location /api/ {
        proxy_pass http://app;
        proxy_http_version 1.1;                  # keepalive к upstream — только с HTTP/1.1...
        proxy_set_header Connection "";          # ...и без "Connection: close"
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Request-ID      $request_id;   # уникальный ID — в логи приложения, см. [[backend/fastapi|fastapi]]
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

Про `keepalive` в upstream и `proxy_http_version 1.1` с `Connection ""`: без них Nginx открывает **новое TCP-соединение к приложению на каждый запрос** — лишние задержки и тысячи соединений в TIME_WAIT (см. [[networking/networking|networking]]). При этом keep-alive таймаут приложения должен быть **больше**, чем `keepalive_timeout` у Nginx, иначе случайные 502 из-за гонки при закрытии соединения.

---

## 7. Балансировка нагрузки

```nginx
upstream app {
    # по умолчанию round robin; альтернативы:
    # least_conn;                     # к серверу с наименьшим числом активных соединений
    # ip_hash;                        # клиент привязан к серверу по IP
    # hash $request_uri consistent;   # консистентное хэширование, см. [[architecture/distributed-systems|distributed-systems]]
    server 10.0.11.10:8000 weight=3;                       # в 3 раза больше запросов
    server 10.0.11.11:8000;
    server 10.0.11.12:8000 backup;                         # только если остальные недоступны
    server 10.0.11.13:8000 max_fails=3 fail_timeout=30s;   # 3 ошибки за 30 с — исключить на 30 с
}
```

- **Пассивные health checks** (`max_fails`/`fail_timeout`) — сервер исключается только после того, как на нём **уже упали реальные запросы** клиентов. Активные проверки (периодический запрос к `/health`) в бесплатном Nginx отсутствуют — они есть в Nginx Plus, Traefik ([[networking/traefik|traefik]]), Caddy ([[networking/caddy|caddy]]), HAProxy, облачных балансировщиках.
- **Повтор на другом сервере** (`proxy_next_upstream`): по умолчанию при ошибке соединения или таймауте Nginx повторяет запрос на следующем сервере. **Неидемпотентные** `POST`/`PATCH` по умолчанию не повторяются (с 1.9.13): если первый сервер обработал запрос, но не ответил, повтор создал бы второй заказ (см. [[backend/api|api]]).

```nginx
proxy_next_upstream error timeout http_502 http_503;
proxy_next_upstream_tries 2;       # иначе повторы умножают нагрузку при общей аварии
```

---

## 8. Буферизация: защита приложения от медленных клиентов

По умолчанию (`proxy_buffering on`) Nginx быстро забирает **весь** ответ приложения в свои буферы (большой — во временный файл) и освобождает соединение с upstream. Медленному клиенту ответ отдаёт уже сам Nginx. Так же буферизуется тело входящего запроса (`proxy_request_buffering on`): приложение получает запрос целиком.

Почему это критично для Python: у приложения мало воркеров, соединений к БД и потоков (см. [[backend/fastapi|fastapi]]). Без буферизации медленный клиент держал бы воркер всё время закачки. Сотня таких — и сервис занят раздачей, а не работой. Медленная отправка запроса — основа атаки **slowloris**.

Буферизацию **отключают** для потоковых ответов (SSE, стриминг, см. [[backend/api|api]]), иначе клиент получит всё одним куском в конце:

```nginx
location /api/events {
    proxy_pass http://app;
    proxy_buffering off;               # отдавать клиенту сразу по мере поступления
    proxy_read_timeout 1h;             # соединение долгоживущее
}
```

Приложение может отключить буферизацию для одного ответа заголовком `X-Accel-Buffering: no`, без правки конфига.

---

## 9. WebSocket

WebSocket начинается как HTTP-запрос с заголовками `Upgrade: websocket` и `Connection: Upgrade` (см. [[backend/api|api]]). Это hop-by-hop заголовки: прокси по умолчанию не передаёт их дальше, поэтому передают явно:

```nginx
map $http_upgrade $connection_upgrade {    # вычислить переменную по значению другой
    default upgrade;
    ''      close;
}

location /ws/ {
    proxy_pass http://app;
    proxy_http_version 1.1;
    proxy_set_header Upgrade    $http_upgrade;
    proxy_set_header Connection $connection_upgrade;
    proxy_read_timeout 1h;                 # иначе простой закроется через 60 с по умолчанию
}
```

---

## 10. Кэширование ответов

```nginx
proxy_cache_path /var/cache/nginx levels=1:2 keys_zone=api_cache:10m max_size=1g inactive=10m;

location /api/catalog/ {
    proxy_pass http://app;
    proxy_cache api_cache;
    proxy_cache_key "$scheme$host$request_uri";
    proxy_cache_valid 200 5m;
    proxy_cache_use_stale error timeout updating http_500 http_502 http_503;  # приложение упало — отдать устаревшую копию
    proxy_cache_lock on;                              # при промахе в приложение идёт ОДИН запрос, остальные ждут
    add_header X-Cache-Status $upstream_cache_status always;  # HIT/MISS/STALE — при отладке
}
```

- `proxy_cache_lock` — защита от **cache stampede** (см. [[backend/performance#4. Кэширование быстро, но с ловушками|performance]]): популярная запись истекла — сотни запросов не идут в приложение разом.
- `proxy_cache_use_stale` — устаревшее лучше ошибки: каталог откроется во время сбоя приложения.
- **Никогда** не кэшировать персональные ответы в общем кэше: ключ выше не содержит пользователя, и чужой профиль отдастся всем. Nginx по умолчанию не кэширует ответы с `Set-Cookie` и учитывает `Cache-Control: private`/`no-store` — приложение должно их правильно ставить (см. [[backend/api|api]]).

---

## 11. Rate limiting

```nginx
limit_req_zone $binary_remote_addr zone=api_limit:10m rate=10r/s;   # 10 запросов/с на IP
limit_req_zone $binary_remote_addr zone=login_limit:10m rate=5r/m;  # логин — 5 в минуту (защита от перебора)

location /api/ {
    limit_req zone=api_limit burst=20 nodelay;   # всплеск до 20 сверх лимита без задержки
    limit_req_status 429;                        # по умолчанию 503 — 429 правильнее (см. [[backend/api|api]])
    proxy_pass http://app;
}
location = /api/auth/login {
    limit_req zone=login_limit burst=5;
    limit_req_status 429;
    proxy_pass http://app;
}
```

- Алгоритм — **leaky bucket**. `burst` — размер ведра (сколько накопить сверх лимита), `nodelay` — обрабатывать всплеск сразу.
- `limit_conn` — лимит **одновременных соединений** с адреса.
- Лимиты считаются **на каждом** сервере с Nginx отдельно. Для глобального лимита на кластер или по API-ключу нужен Redis на уровне приложения/шлюза (см. [[architecture/system-design|system-design]]).

---

## 12. Реальный IP клиента за балансировщиком

Если перед Nginx стоит облачный балансировщик, `$remote_addr` — адрес балансировщика. Модуль `realip` восстанавливает адрес клиента, но доверяет заголовку **только от известных прокси**:

```nginx
set_real_ip_from 10.0.0.0/16;          # адреса балансировщиков, которым доверяем
real_ip_header X-Forwarded-For;
real_ip_recursive on;                  # пропустить доверенные в цепочке, взять первый недоверенный
```

Доверять `X-Forwarded-For` от любого источника нельзя: клиент сам пришлёт `X-Forwarded-For: 1.2.3.4` и обойдёт лимиты по IP (см. [[devops/devops|devops]]). То же в приложении: `uvicorn --proxy-headers --forwarded-allow-ips=<адрес Nginx>`.

---

## 13. X-Accel-Redirect: приложение проверяет права, Nginx отдаёт файл

Отдавать большой приватный файл через Python медленно и занимает воркер. Решение — приложение проверяет права и отвечает **пустым** ответом со специальным заголовком, а файл отдаёт Nginx:

```nginx
location /protected/ {
    internal;                          # снаружи недоступно — только через X-Accel-Redirect
    alias /var/files/;
}
```

```python
@app.get("/invoices/{invoice_id}/download")
def download_invoice(invoice_id: int, user: CurrentUser, db: DbSession):
    invoice = db.get(Invoice, invoice_id)
    if invoice is None or invoice.user_id != user.id:      # проверка прав — в приложении (см. [[security/security|security]] про IDOR)
        raise HTTPException(404)
    return Response(headers={"X-Accel-Redirect": f"/protected/invoices/{invoice.file_name}"})
```

Для файлов в S3 аналог — presigned URL (см. [[devops/cloud|cloud]]).

---

## 14. Логи: где тратится время

```nginx
log_format json_log escape=json '{'
    '"time":"$time_iso8601","request_id":"$request_id","remote_addr":"$remote_addr",'
    '"request":"$request","status":$status,"bytes":$body_bytes_sent,'
    '"request_time":$request_time,'                       # полное время: от первого байта клиента до последнего байта ответа
    '"upstream_addr":"$upstream_addr","upstream_status":"$upstream_status",'
    '"upstream_response_time":"$upstream_response_time"'  # сколько ответ формировало приложение
'}';
access_log /var/log/nginx/access.log json_log;
```

Сравнение двух времён сразу показывает, где проблема:
- большое `upstream_response_time` — медленное приложение (его метрики, БД — см. [[databases/database|database]]);
- большое `request_time` при маленьком `upstream_response_time` — медленный клиент или сеть, приложение ни при чём;
- несколько адресов в `upstream_addr` — запрос повторялся (`proxy_next_upstream`).

JSON-логи удобно отправлять в централизованное хранилище (см. [[devops/logging|logging]]).

---

## 15. Эксплуатация

```bash
nginx -t                  # проверить синтаксис — ВСЕГДА перед перезагрузкой
nginx -s reload           # применить новую конфигурацию без простоя
nginx -T                  # вывести итоговый конфиг со всеми include — для отладки
```

`reload` плавный: master проверяет новый конфиг и запускает новые worker'ы, старые доживают текущие запросы. Невалидный конфиг — Nginx продолжает со старым. В Docker-образе конфиг часто параметризуют: официальный образ обрабатывает `/etc/nginx/templates/*.template` через `envsubst` при старте.

---

## 16. Подводные камни Nginx

Собрано отдельно — на этом спотыкаются чаще всего:

- **`add_header` затирает унаследованные** (раздел 2). Один `add_header` в `location` убирает все из `server`.
- **Слэш в `proxy_pass`** (раздел 5) молча меняет путь к приложению.
- **Гонка keep-alive** → случайные 502: таймаут простоя у приложения должен быть больше, чем у Nginx (раздел 6).
- **Доверие `X-Forwarded-For` без `set_real_ip_from`** (раздел 12) — обход rate limit и подмена IP в логах.
- **Кэширование персональных ответов** в общем кэше (раздел 10) — утечка чужих данных.
- **DNS кэшируется при старте.** Если `proxy_pass http://app;` указывает на имя (Docker/Kubernetes), Nginx резолвит его **один раз** при загрузке конфига. Контейнер пересоздался с новым IP — Nginx шлёт на старый и даёт 502. Лечится `resolver` + передачей адреса через переменную, чтобы Nginx перечитывал DNS:
  ```nginx
  resolver 127.0.0.11 valid=10s;          # DNS Docker; в Kubernetes — kube-dns
  set $upstream http://app:8000;
  location /api/ { proxy_pass $upstream; }  # переменная заставляет резолвить в рантайме
  ```
- **`$host` против `$http_host` против `$server_name`.** `$host` безопаснее: это имя из строки запроса или из `Host`, в нижнем регистре; на нём строят редиректы.
- **Регулярный `location` перехватывает раньше префиксного.** Файл `.js` в `/static/` уедет в `location ~* \.js$`, если не защитить `/static/` через `^~` (раздел 4).
- **Забытый `try_files` для SPA.** Фронтенд с клиентской маршрутизацией требует `try_files $uri $uri/ /index.html;`, иначе прямой заход на `/orders/42` даёт 404.
- **`client_max_body_size` по умолчанию 1 МБ** → 413 на первой же загрузке файла.
- **`if` — зло.** Внутри `location` директива `if` ведёт себя неожиданно (официальная вики: «if is evil»); почти всегда её заменяют на `try_files`, `map` или отдельный `location`.
- **Перезагрузка без `nginx -t`** на проде — если конфиг битый, узнаете из упавшего `reload`. Всегда сначала `-t`, в идеале в CI.

---

## Что читать дальше

- Общие понятия и сравнение — [[networking/reverse-proxy|reverse-proxy]]; альтернативы — [[networking/traefik|traefik]], [[networking/caddy|caddy]].
- Сеть под Nginx — [[networking/networking|networking]], [[network-internals]].
- Приложение за ним — [[backend/fastapi|fastapi]], производительность и кэш — [[backend/performance|performance]].
- Порядок изучения — [[roadmap-networking]].

Документация Nginx — одна из подробных среди open source; книга «Nginx HTTP Server» и официальная вики.

---

## Практические задания

1. Поставить Nginx перед своим сервисом, настроить TLS, получить по очереди 502, 504, 499 и 413 и объяснить каждый.
2. Воспроизвести пропажу заголовков из-за `add_header` в `location` и починить.
3. Показать разницу `proxy_pass http://app` и `http://app/` на одном эндпоинте.
4. В Docker пересоздать контейнер приложения и поймать 502 из-за закэшированного DNS; исправить через `resolver` + переменную.
5. Включить кэш с `proxy_cache_lock`, обстрелять популярный URL и увидеть по `X-Cache-Status`, что в приложение ушёл один запрос.
6. Настроить JSON-лог и по нему отличить медленное приложение от медленного клиента.

## Вопросы для самопроверки

1. Почему один worker Nginx держит тысячи соединений?
2. Почему `add_header` в `location` может убрать заголовки безопасности?
3. Как слэш в `proxy_pass` меняет путь к приложению?
4. Почему без `keepalive` в upstream растёт число соединений в TIME_WAIT?
5. Почему нельзя доверять `X-Forwarded-For` без `set_real_ip_from`?
6. Почему `proxy_pass` на имя контейнера даёт 502 после его пересоздания и как это чинят?
