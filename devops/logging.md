# Логи на практике: от print до централизованного хранения

Метрики говорят, что стало плохо, а логи объясняют, что произошло с конкретным запросом. Пока сервер один, хватает `journalctl` и `docker logs`. Когда экземпляров несколько, логи приходится собирать в одном месте. Здесь — что и как писать, как доставлять, хранить и искать. Связанные темы: [[monitoring]], ротация и journald — в [[linux/sysadmin#9. Логи|sysadmin]], Loki и Elasticsearch в сравнении — в [[devops/devops-sre#Логи|devops-sre]]. Каждый термин поясняется в скобках при первом использовании.

---

## 1. Путь записи

```
приложение ─► stdout ─► Docker / systemd ─► сборщик ─► хранилище ─► поиск
 (JSON)                 (файл, journald)    (Alloy,     (Loki,       (Grafana,
                                             Fluent Bit, Elasticsearch, Kibana)
                                             Vector)     ClickHouse)
```

Приложение пишет в **stdout** и ничего не знает о том, куда логи попадут дальше. За доставку отвечает сборщик. Если отправлять логи в хранилище прямо из кода, недоступность хранилища станет проблемой приложения.

---

## 2. Что и как писать

### Структурированные записи

```python
# app/logs.py
import logging
import sys
import uuid

import structlog
from fastapi import FastAPI, Request


def setup_logging(level: str = "INFO") -> None:
    shared = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.format_exc_info,
    ]
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.JSONRenderer(ensure_ascii=False),
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True


def add_request_id(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_id(request: Request, call_next):
        rid = uuid.uuid4().hex
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=rid)
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response
```

```python
log = structlog.get_logger("orders")
log.info("order_created", order_id=42, total="1990.00")
# {"order_id": 42, "total": "1990.00", "event": "order_created", "request_id": "…", "level": "info", …}
```

- **Событие — постоянная строка, данные — отдельные поля.** По `order_created` легко посчитать все заказы. По тексту `f"Создан заказ {id}"` — нет.
- **`request_id` добавляется ко всем записям запроса** через contextvars, в том числе из библиотек. Возвращённый в заголовке, он позволяет найти запрос по обращению пользователя.
- **Логи Uvicorn и библиотек** проходят тот же форматтер, поэтому в потоке нет строк в другом формате.
- **Одна запись — одна строка.** Трассировка исключения внутри JSON остаётся частью записи, а в обычном тексте сборщик разобьёт её на десятки строк.

### Уровни

| Уровень | Когда |
|---|---|
| `DEBUG` | подробности для разработки, в production выключен |
| `INFO` | значимые события: заказ создан, сервис запущен |
| `WARNING` | необычно, но справились: сработал повтор, использован запасной вариант |
| `ERROR` | операция не удалась, кому-то нужно разобраться |

Проверка для `ERROR`: если на него никто не должен реагировать, это `WARNING` или `INFO`. Ошибка пользователя (неверный пароль, 404) — не `ERROR`.

Исключение записывают **один раз**, там, где его обрабатывают. Если каждый слой пишет и пробрасывает дальше, одна ошибка выглядит как пять.

### Чего в логах быть не должно

Паролей, токенов, заголовков `Authorization` и `Cookie`, номеров карт, полных тел запросов, лишних персональных данных. Логи читает больше людей, чем базу, копируются они в несколько мест, и удалить из них что-то трудно. Если секрет попал в лог, его **перевыпускают**, а не только удаляют запись.

Значения от пользователя в текстовом логе могут содержать перевод строки и подделать соседнюю запись (log injection). JSON экранирует его сам.

---

## 3. Логи на одном сервере

```bash
docker logs --since 10m --tail 200 -f api
docker logs api 2>&1 | jq -Rc 'fromjson? | select(.level == "error")'   # строки не в формате JSON пропускаются
journalctl -u orders-api --since "1 hour ago" -o cat | jq -Rc 'fromjson? | select(.request_id == "abc")'
```

| Драйвер Docker | Особенность |
|---|---|
| `json-file` (по умолчанию) | **без ограничения размера**, пока не заданы `max-size` и `max-file` |
| `local` | компактнее, с ротацией по умолчанию |
| `journald` | в общий журнал системы |

Настройка ротации — в [[docker#7. Обслуживание|docker]].

---

## 4. Централизованный сбор: Loki, Alloy, Grafana

**Loki** индексирует только метки, а сам текст хранит сжатыми блоками. **Alloy** — сборщик от Grafana, он пришёл на смену Promtail, поддержка которого закончилась.

```yaml
# compose.yaml
name: logging

services:
  loki:
    image: grafana/loki:3.6.24
    command: ["-config.file=/etc/loki/config.yaml"]
    volumes:
      - ./loki.yaml:/etc/loki/config.yaml:ro
      - loki:/loki

  alloy:
    image: grafana/alloy:v1.23.0
    command: ["run", "--storage.path=/var/lib/alloy/data", "/etc/alloy/config.alloy"]
    volumes:
      - ./config.alloy:/etc/alloy/config.alloy:ro
      - /var/run/docker.sock:/var/run/docker.sock:ro
      - alloy:/var/lib/alloy/data
    depends_on: [loki]

  grafana:
    image: grafana/grafana:13.4.1
    environment:
      GF_SECURITY_ADMIN_PASSWORD: ${GRAFANA_PASSWORD:?задайте пароль}
    volumes:
      - ./datasources.yml:/etc/grafana/provisioning/datasources/datasources.yml:ro
    ports: ["127.0.0.1:3000:3000"]

volumes:
  loki:
  alloy:
```

```yaml
# loki.yaml
auth_enabled: false

server:
  http_listen_port: 3100

common:
  path_prefix: /loki
  replication_factor: 1
  ring:
    kvstore: { store: inmemory }
  storage:
    filesystem:
      chunks_directory: /loki/chunks
      rules_directory: /loki/rules

schema_config:
  configs:
    - from: 2026-01-01
      store: tsdb
      object_store: filesystem
      schema: v13
      index: { prefix: index_, period: 24h }

limits_config:
  retention_period: 336h

compactor:
  working_directory: /loki/compactor
  retention_enabled: true
  delete_request_store: filesystem
```

```alloy
// config.alloy
discovery.docker "containers" {
  host             = "unix:///var/run/docker.sock"
  refresh_interval = "10s"
}

discovery.relabel "containers" {
  targets = discovery.docker.containers.targets

  rule {
    source_labels = ["__meta_docker_container_name"]
    regex         = "/(.*)"
    target_label  = "container"
  }
}

loki.source.docker "containers" {
  host       = "unix:///var/run/docker.sock"
  targets    = discovery.relabel.containers.output
  forward_to = [loki.process.json.receiver]
}

loki.process "json" {
  stage.json {
    expressions = { level = "level" }
  }
  stage.labels {
    values = { level = "" }
  }
  forward_to = [loki.write.default.receiver]
}

loki.write "default" {
  endpoint {
    url = "http://loki:3100/loki/api/v1/push"
  }
}
```

```yaml
# datasources.yml
apiVersion: 1
datasources:
  - name: Loki
    type: loki
    url: http://loki:3100
    isDefault: true
```

- **Срок хранения** (`retention_period`, здесь 14 дней) работает, только если включён `retention_enabled` у compactor. Без этого данные копятся бесконечно.
- **`refresh_interval`** — как часто искать новые контейнеры. По умолчанию раз в минуту, поэтому логи только что запущенного контейнера появляются не сразу.
- **Доступ к `docker.sock`** даёт сборщику власть над всем сервером (см. [[docker#5. Безопасность|docker]]). Для лаборатории это приемлемо, а в production безопаснее читать файлы логов или journald.

### Метки в Loki — не поля

Каждое сочетание меток — отдельный поток. Меток должно быть немного, со стабильными значениями: `container`, `env`, `level`. Если сделать меткой `request_id`, появятся миллионы крошечных потоков, и Loki замедлится. Такие значения оставляют в тексте и ищут при запросе.

---

## 5. LogQL

```logql
{container="api"}                                              # все записи контейнера
{container="api"} |= "timeout"                                 # содержит текст
{container="api"} | json | request_id = "4f1c…"                # по полю JSON
{container="api", level="error"} | json | line_format "{{.event}} {{.order_id}}"

sum by (container) (rate({level="error"}[5m]))                 # ошибок в секунду: метрика из логов
topk(5, sum by (event) (count_over_time({container="api"} | json [1h])))   # самые частые события
```

Запрос начинается с меток, потому что они сужают объём данных. Затем идёт быстрый поиск подстроки `|=`, и только потом разбор `json`: так Loki разбирает меньше строк.

---

## 6. Что выбрать для хранения

| | Loki | Elasticsearch / OpenSearch | ClickHouse |
|---|---|---|---|
| Индекс | только метки | каждое слово | столбцы, сортировка по ключу |
| Поиск по любому тексту | перебор внутри потока | быстрый | перебор, но быстрый |
| Место и память | мало | много | мало |
| Аналитика | простая | хорошая | отличная, обычный SQL |
| Когда подходит | уже есть Grafana, важна цена | сложный поиск, безопасность (SIEM) | очень большие объёмы |

Начинать разумно с Loki или с управляемого сервиса облака.

**OpenTelemetry** объединяет логи, метрики и трейсы общими атрибутами. Если записать в лог `trace_id`, из записи можно сразу перейти к трейсу того же запроса.

---

## 7. Объём и стоимость

10 записей по 500 байт на запрос при 200 запросах в секунду — это 1 МБ в секунду, или около 86 ГБ в сутки. Уменьшают объём так:

- не логировать успешные health check'и;
- оставлять одну итоговую запись на запрос вместо десяти промежуточных;
- сохранять часть однотипных успешных записей (sampling), но **все** ошибки;
- хранить по-разному: отладочные — дни, обычные — недели, аудит — столько, сколько требует закон или договор.

**Журнал аудита** (кто, что и когда изменил) — отдельный поток: его нельзя прореживать и нужно защищать от изменения (см. [[security/cybersecurity|cybersecurity]]).

---

## 8. Когда логов нет

| Симптом | Что проверить |
|---|---|
| пусто в `docker logs` | приложение пишет в файл; буферизация Python (`PYTHONUNBUFFERED=1`) |
| есть в `docker logs`, нет в Loki | логи самого Alloy: `docker compose logs alloy` |
| `entry too far behind` или `timestamp too new` | время на сервере, повторная отправка старых записей |
| `Maximum active stream limit exceeded` | слишком разнообразные метки |
| записи пропали под нагрузкой | лимиты приёма Loki, переполнение буфера сборщика |
| пропали записи перед падением пода | он удалён раньше, чем сборщик прочитал файл; `kubectl logs --previous` |

---

## Практические задания

1. Перевести свой сервис на JSON-логи с `request_id` и найти по нему все записи одного запроса.
2. Поднять стек из раздела 4 и построить график ошибок по логам.
3. Намеренно сделать меткой `request_id`, посмотреть на число потоков, убрать.
4. Посчитать объём логов своего сервиса в сутки и уменьшить вдвое без потери пользы.
5. Проверить логи на секреты: выполнить вход, оплату, запрос с токеном и поискать их значения.
6. Связать логи с трейсами через `trace_id`.

## Вопросы для самопроверки

1. Почему приложение пишет в stdout, а не сразу в хранилище?
2. Чем структурированный лог лучше текстового?
3. Почему `request_id` — поле, а не метка Loki?
4. Когда ошибка пользователя должна попадать в `ERROR`?
5. Что делать, если в лог попал пароль?
