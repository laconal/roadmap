# Docker и контейнеризация на практике

Контейнер решает простую проблему: приложение работает на ноутбуке и не работает на сервере, потому что там другая версия Python, библиотеки или настройки. Образ упаковывает приложение вместе со всем окружением, и везде запускается одно и то же. Здесь — как собирать, запускать, защищать и отлаживать контейнеры. Краткий обзор есть в [[devops/devops#Docker|devops]], а устройство изнутри (namespaces, cgroups, overlayfs) — в [[devops/devops-sre#1. Контейнеры изнутри|devops-sre]]. Каждый термин поясняется в скобках при первом использовании.

Во всех файлах папки используется один сквозной пример — сервис `orders-api` на FastAPI с PostgreSQL.

---

## 1. Общая картина

```
docker CLI ──► dockerd ──► containerd ──► runc ──► процесс с namespaces и cgroups
                  │
                  └──► registry (Docker Hub, GHCR, GitLab Registry): хранилище образов
```

- **Образ (image)** — неизменяемый набор слоёв и метаданных: какую команду запускать, от какого пользователя, с какими переменными.
- **Контейнер** — запущенный процесс, которому образ служит корневой файловой системой. Из одного образа можно запустить сколько угодно контейнеров.
- **Registry (реестр)** — сервер, откуда образы скачивают и куда публикуют.
- **Тег** — имя, которое можно переставить на другой образ. **Digest** (`@sha256:...`) — хеш содержимого, он всегда указывает на один и тот же образ.

Из этого следует главное правило: **контейнер не чинят, а заменяют**. Изменения внутри работающего контейнера пропадут вместе с ним, поэтому их вносят в Dockerfile и собирают новый образ.

---

## 2. Dockerfile шаг за шагом

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.14-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

FROM python:3.14-slim
RUN useradd --system --uid 10001 --no-create-home app
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY app ./app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health/live', timeout=2)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

Что здесь происходит:

- **Два этапа.** Инструменты сборки остаются в `builder`, в итоговый образ попадает только `.venv` и код.
- **Зависимости копируются раньше кода.** Слой пересобирается, если изменилось что-то до него. Код меняется часто, `uv.lock` — редко, поэтому обычная пересборка занимает секунды.
- **`--mount=type=cache`** хранит скачанные пакеты между сборками, не добавляя их в образ.
- **Базовый образ один и тот же на обоих этапах.** Виртуальное окружение ссылается на конкретный интерпретатор и библиотеки системы, в другом образе оно может не заработать.
- **`PYTHONUNBUFFERED=1`** — логи сразу попадают в stdout, а не застревают в буфере при падении.
- **UID числом.** Kubernetes с `runAsNonRoot` не может проверить пользователя, заданного именем.
- **`EXPOSE`** — только документация. Порт открывает `-p` при запуске.

`.dockerignore` нужен всегда: без него в контекст сборки попадут секреты и лишние мегабайты.

```
.git
.venv
.env*
__pycache__
tests
```

### Что путают чаще всего

| Пара | Разница |
|---|---|
| `CMD` и `ENTRYPOINT` | `ENTRYPOINT` — программа, `CMD` — её аргументы по умолчанию, их заменяет всё, что указано после имени образа в `docker run` |
| `ARG` и `ENV` | `ARG` существует только при сборке, `ENV` — и в контейнере. Для секретов не годится ни то, ни другое: оба видны в `docker history` или `docker inspect` |
| `COPY` и `ADD` | `ADD` ещё умеет распаковывать архивы и скачивать по URL. По умолчанию лучше `COPY`: он предсказуем |
| `slim` и `alpine` | Alpine использует библиотеку musl вместо glibc. Готовые колёса Python есть не для всех пакетов, а сборка из исходников долгая. Для Python обычно проще `slim` |

Секрет при сборке (например, токен приватного репозитория пакетов):

```dockerfile
RUN --mount=type=secret,id=pip_token \
    PIP_TOKEN="$(cat /run/secrets/pip_token)" ./install-private.sh
```

```bash
docker build --secret id=pip_token,src=./token.txt -t orders-api .
```

---

## 3. Запуск

```bash
docker build -t orders-api:dev .
docker run -d --name api -p 127.0.0.1:8000:8000 --env-file .env --memory 512m orders-api:dev
docker logs -f --tail 100 api
docker exec -it api sh
docker inspect api --format '{{.State.ExitCode}} {{.State.OOMKilled}}'
docker stop api && docker rm api
```

- **`-p 8000:8000`** публикует порт на **всех** интерфейсах сервера, причём в обход `ufw` (см. [[network-internals#Глава 12. Docker и межсетевой экран|Docker и межсетевой экран]]). Если снаружи порт не нужен, указывайте `127.0.0.1:`.
- **`--memory`**: без лимита один контейнер может занять всю память сервера.
- **`--restart unless-stopped`** поднимет контейнер после сбоя и перезагрузки сервера.

### Сеть

| Режим | Когда |
|---|---|
| пользовательская bridge-сеть | обычный случай: контейнеры находят друг друга по имени |
| `bridge` по умолчанию | имена **не** работают, только IP-адреса |
| `host` | контейнер использует сеть сервера напрямую: нет изоляции портов |
| `none` | сети нет |

`localhost` внутри контейнера — это сам контейнер. Для доступа к базе из соседнего контейнера нужно её имя (`db:5432`), а к программе на хосте Linux — `--add-host=host.docker.internal:host-gateway`.

### Данные

| Способ | Для чего |
|---|---|
| том (`-v pgdata:/path`) | данные сервисов; Docker сам управляет местом хранения |
| bind mount (`-v ./conf:/etc/app:ro`) | конфигурация и код при разработке |
| `--tmpfs /tmp` | временные файлы в памяти |

При bind mount действуют права хоста, а сравниваются числа UID. Отсюда `Permission denied` при записи и файлы, принадлежащие root, после запуска контейнера от root (см. [[linux-basics#4. Пользователи и права|права]]).

---

## 4. Docker Compose

Compose описывает набор контейнеров одним файлом. Он подходит для разработки, тестов и небольших проектов на одном сервере.

```yaml
# compose.yaml
name: orders

services:
  db:
    image: postgres:18
    environment:
      POSTGRES_USER: orders
      POSTGRES_DB: orders
      POSTGRES_PASSWORD_FILE: /run/secrets/db_password
    secrets: [db_password]
    volumes:
      - pgdata:/var/lib/postgresql
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U orders -d orders"]
      interval: 5s
      timeout: 3s
      retries: 10

  migrate:
    build: .
    command: ["alembic", "upgrade", "head"]
    environment: &app-env
      DB_HOST: db
      DB_PASSWORD_FILE: /run/secrets/db_password
    secrets: [db_password]
    depends_on:
      db: { condition: service_healthy }

  api:
    build: .
    environment: *app-env
    secrets: [db_password]
    ports: ["127.0.0.1:8000:8000"]
    depends_on:
      migrate: { condition: service_completed_successfully }
    restart: unless-stopped
    read_only: true
    tmpfs: [/tmp]
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    mem_limit: 512m

volumes:
  pgdata:

secrets:
  db_password:
    file: ./secrets/db_password.txt
```

- **`depends_on` без условия** ждёт только запуска контейнера, а не готовности базы. Поэтому нужны `healthcheck` и `condition: service_healthy`.
- **Миграции — отдельный сервис**, который завершается до старта приложения. Если запускать их при старте каждого экземпляра, они начнут мешать друг другу.
- **Том PostgreSQL**: начиная с версии 18 официальный образ ожидает его в `/var/lib/postgresql`, а не в `/var/lib/postgresql/data`, как раньше.

```bash
docker compose up -d --build        # собрать и запустить
docker compose ps
docker compose logs -f api
docker compose exec db psql -U orders
docker compose config               # итоговая конфигурация после всех подстановок
docker compose down                 # остановить; данные в томах останутся
docker compose down -v              # остановить и УДАЛИТЬ тома вместе с базой
```

---

## 5. Безопасность

Контейнеры делят ядро с хостом, поэтому это менее надёжная граница, чем виртуальная машина.

- **Не root.** `USER` в образе, а в идеале и rootless-режим самого Docker.
- **Минимум прав.** `read_only`, `cap_drop: [ALL]`, `no-new-privileges`, как в примере выше.
- **`--privileged` снимает почти всю изоляцию.** Нужен он редко, чаще хватает одной capability или одного устройства.
- **`/var/run/docker.sock` внутри контейнера — это root на хосте.** Через него можно запустить контейнер с примонтированным диском сервера. Опция `:ro` не помогает: она защищает файл сокета, а не API за ним.
- **Проверка уязвимостей**: `trivy image orders-api:dev`. Большая часть находок обычно приходит из базового образа, поэтому его регулярно обновляют.
- **Фиксация версий.** `FROM python:3.14-slim@sha256:...` защищает от подмены тега, а обновлять digest автоматически умеют Renovate и Dependabot.

---

## 6. Диагностика

| Симптом | Что проверить |
|---|---|
| контейнер сразу завершается | `docker logs`, код выхода; основной процесс закончился или ушёл в фон |
| код 137 | SIGKILL: `docker inspect` → `OOMKilled`, либо не успел завершиться после `docker stop` |
| код 127 / 126 | команда не найдена / файл не исполняемый |
| `docker stop` ждёт 10 секунд | приложение не получает SIGTERM: shell-форма `CMD` или скрипт без `exec` |
| порт проброшен, но не отвечает | приложение слушает `127.0.0.1` внутри контейнера вместо `0.0.0.0` |
| имя соседа не разрешается | контейнеры в разных сетях или в сети `bridge` по умолчанию |
| `no space left on device` | `docker system df` |

```bash
docker stats                                          # CPU и память в реальном времени
docker history orders-api:dev                         # размер слоёв
docker run --rm -it --network container:api nicolaka/netshoot    # сетевые утилиты в сети чужого контейнера
docker run --rm -it --entrypoint sh orders-api:dev    # зайти в образ, который падает при старте
```

Если контейнер запускает shell-скрипт, последняя команда в нём должна начинаться с `exec`: тогда приложение заменит shell и само получит SIGTERM.

---

## 7. Обслуживание

Образы, остановленные контейнеры и кэш сборки накапливаются, а логи по умолчанию не ограничены.

```bash
docker system df                       # что занимает место
docker image prune -a --filter "until=168h"      # неиспользуемые образы старше недели
docker builder prune --max-used-space 10GB       # кэш сборки: оставить не больше 10 ГБ
```

`docker system prune --volumes` и `docker volume prune` удаляют тома. На сервере с данными сначала проверяют `docker volume ls` и бэкап.

```json
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "3" },
  "live-restore": true
}
```

Это `/etc/docker/daemon.json`. Настройки логов применяются только к **новым** контейнерам. `live-restore` позволяет контейнерам работать, пока перезапускается сам Docker.

---

## 8. Что ещё есть кроме Docker

- **Podman** — совместимые команды, но без постоянно работающего демона, по умолчанию rootless.
- **containerd, CRI-O** — рантаймы, которые использует Kubernetes. Образы у всех общие, по стандарту **OCI**.
- **BuildKit, Buildah** — сборка образов, в том числе внутри CI.

Когда серверов становится несколько и нужны обновления без простоя и автоматическое восстановление, Compose уже не хватает. Следующий шаг — [[kubernetes]].

---

## Практические задания

1. Собрать образ своего сервиса в один этап и в два, сравнить размер через `docker history`.
2. Изменить одну строку кода и измерить время пересборки. Затем поставить `COPY . .` перед установкой зависимостей и сравнить.
3. Запустить пример с Compose, остановить базу и посмотреть, как ведут себя приложение и healthcheck.
4. Написать `CMD` в shell-форме, измерить время `docker stop`, исправить.
5. Ограничить память до 64 МБ, добиться OOM и найти подтверждение в `docker inspect` и `dmesg`.
6. Найти на хосте процесс контейнера, его cgroup и namespaces в `/proc/<PID>/`.
7. Проверить образ через Trivy и уменьшить число уязвимостей сменой базового образа.

## Вопросы для самопроверки

1. Чем контейнер отличается от виртуальной машины?
2. Почему секрет, удалённый следующей инструкцией Dockerfile, всё ещё можно достать?
3. Почему порядок `COPY` влияет на скорость сборки?
4. Что опасного в монтировании `docker.sock`?
5. Почему `depends_on` не гарантирует, что база готова?
6. Чем тег отличается от digest?
