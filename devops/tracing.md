# Распределённая трассировка: OpenTelemetry, Jaeger, Tempo

Метрики ([[devops/monitoring|monitoring]]) говорят, **что** стало плохо, логи ([[devops/logging|logging]]) — **что именно** случилось, а трассировка отвечает на третий вопрос: **где** в цепочке сервисов запрос провёл время. Когда ответ идёт 2 секунды, а в нём пять сервисов и десять вызовов БД, без трассировки ищут причину по логам каждого сервиса вслепую. Этот файл — третий столп наблюдаемости: как инструментировать сервис и поднять стек. Теория OpenTelemetry кратко — в [[devops/devops#Distributed tracing (распределённая трассировка) и OpenTelemetry|devops]] и [[devops/devops-sre#Трейсы|devops-sre]]. Каждый термин поясняется в скобках при первом использовании.

---

## 1. Трейс, спан, контекст

- **Спан (span)** — одна операция с началом, концом и атрибутами: HTTP-запрос, обращение к БД, вызов внешнего API.
- **Трейс (trace)** — дерево спанов одного запроса, от входа до самых глубоких вызовов. У всех спанов трейса общий `trace_id`, у каждого — свой `span_id` и ссылка на родителя.
- **Распространение контекста (context propagation)** — как `trace_id` переходит из сервиса в сервис: он передаётся в HTTP-заголовке `traceparent` (стандарт W3C Trace Context). Поэтому цепочку видно целиком, а не по кускам.

```
GET /checkout                      trace_id=abc  ← один трейс на весь запрос
├─ span: validate            2 мс
├─ span: POST payment-api   120 мс  ← traceparent уходит в payment-api
│   └─ span: SELECT ...       8 мс     (спаны payment-api, тот же trace_id)
└─ span: INSERT order        15 мс
```

Сразу видно: 120 мс из ответа — это вызов payment-api, остальное шум. Это и есть ценность.

---

## 2. OpenTelemetry — общий стандарт

**OpenTelemetry (OTel)** — вендоронезависимый стандарт и набор библиотек для сбора трейсов, метрик и логов. Ключевая идея: приложение инструментируется **один раз** под OTel, а отправлять данные можно в любой приёмник (Jaeger, Tempo, коммерческий APM) — меняется только адрес экспорта, не код. Протокол передачи — **OTLP** (OpenTelemetry Protocol), обычно по HTTP на порт `4318` или gRPC на `4317`.

Два способа инструментировать:
- **Автоинструментация** — библиотеки OTel сами оборачивают популярные фреймворки (FastAPI, requests, SQLAlchemy, psycopg) и создают спаны без правок кода. С этого начинают.
- **Ручные спаны** — вокруг своей значимой логики, где автоматика не знает границ операции.

---

## 3. Инструментируем FastAPI

```python
# app.py
from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

# service.name — под этим именем сервис виден в Jaeger; задавать обязательно
resource = Resource.create({"service.name": "orders-api"})
provider = TracerProvider(resource=resource)
provider.add_span_processor(
    BatchSpanProcessor(OTLPSpanExporter(endpoint="http://localhost:4318/v1/traces"))
)
trace.set_tracer_provider(provider)
tracer = trace.get_tracer(__name__)

app = FastAPI()
FastAPIInstrumentor.instrument_app(app)      # автоспаны на каждый HTTP-запрос

@app.get("/orders/{oid}")
def order(oid: int):
    with tracer.start_as_current_span("fetch_order") as span:   # ручной спан
        span.set_attribute("order.id", oid)
        order = db_lookup(oid)
    return order
```

Что здесь важно:
- **`BatchSpanProcessor`** копит спаны и шлёт пачками в фоне — не добавляет задержки к запросу. Он флашит не мгновенно, поэтому только что созданный трейс появляется в UI через секунды.
- **`service.name`** — обязательный атрибут: без него сервис в Jaeger называется `unknown_service`.
- **Пакеты:** `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`, `opentelemetry-instrumentation-fastapi`.
- В production экспортёр чаще шлёт не прямо в Jaeger, а в **OTel Collector** (раздел 5), а настройки задают переменными окружения (`OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME`) — тогда код вообще без адресов.

---

## 4. Стек для лаборатории: Jaeger

**Jaeger** — популярный открытый бэкенд трассировки: принимает спаны, хранит, даёт UI и API для поиска. Для начала хватает образа «всё в одном».

```yaml
# compose.yaml
name: tracing
services:
  jaeger:
    image: jaegertracing/all-in-one:1.62.0
    environment:
      COLLECTOR_OTLP_ENABLED: "true"      # принимать OTLP напрямую
    ports:
      - "127.0.0.1:16686:16686"           # UI
      - "127.0.0.1:4318:4318"             # OTLP/HTTP, куда шлёт приложение
```

```bash
docker compose up -d
# после нескольких запросов к своему приложению:
curl -s 127.0.0.1:16686/api/services                       # список сервисов
curl -s '127.0.0.1:16686/api/traces?service=orders-api&limit=3'   # трейсы сервиса
```

Этот стек проверен end-to-end: приложение из раздела 3 после пяти запросов к `/orders/{oid}` дало в Jaeger сервис `orders-api` и трейсы по **4 спана** каждый — автоматические (`GET /orders/{oid}`, два внутренних `http send`) плюс ручной `fetch_order`. В UI (`http://127.0.0.1:16686`) тот же трейс виден как водопад по времени.

> Порты открыты на `127.0.0.1`: у Jaeger по умолчанию нет аутентификации, а трейсы содержат внутренние детали (пути, параметры).

**Tempo** (от Grafana) — альтернатива Jaeger: хранит трейсы дёшево в объектном хранилище (S3) и смотрится через Grafana рядом с метриками и логами. Выбор между ними — вопрос экосистемы: отдельный Jaeger или единый Grafana-стек (Prometheus + Loki + Tempo).

---

## 5. OTel Collector: зачем прослойка

В production приложения обычно шлют не прямо в Jaeger, а в **OpenTelemetry Collector** — промежуточный сервис, который принимает телеметрию, обрабатывает и рассылает дальше.

```
сервисы ──OTLP──► OTel Collector ──► Jaeger / Tempo (трейсы)
                       │           └► Prometheus (метрики)
                   обработка: фильтр, обогащение, сэмплирование
```

Что он даёт:
- **Развязка.** Приложения знают только про Collector; смена бэкенда трассировки — правка одного конфига, а не всех сервисов.
- **Сэмплирование** (раздел 6) в одном месте.
- **Обогащение и фильтрация** — добавить общие атрибуты (кластер, окружение), убрать чувствительные.

---

## 6. Сэмплирование: хранить не всё

Сохранять трейс каждого запроса слишком дорого по объёму. Поэтому хранят часть.

- **Head sampling (в начале).** Решение «сохранять или нет» принимается на входе, например 1% запросов. Просто и дёшево, но **можно потерять именно редкую ошибку**, которая и нужна.
- **Tail sampling (в конце).** Решение принимается после завершения трейса, в Collector: сохранить все ошибочные и медленные трейсы плюс выборку обычных. Умнее, но требует буферизации и Collector.

Практичный компромисс: всегда хранить трейсы с ошибками и превышением задержки, остальное — выборкой.

---

## 7. Три столпа вместе

Сила не в трейсах по отдельности, а в связке метрик, логов и трейсов общим идентификатором.

- **`trace_id` в логах.** Если писать `trace_id` в каждую запись лога (см. [[devops/logging|logging]]), то из трейса можно перейти к логам ровно этого запроса, и наоборот.
- **Exemplars.** Точка-выброс на графике задержки (см. [[devops/monitoring|monitoring]]) может ссылаться на конкретный трейс, который этот выброс дал. Связывает метрику и трейс.
- Типичный путь расследования: алерт по метрике → всплеск на графике p99 → exemplar ведёт в трейс → трейс показывает медленный спан → `trace_id` ведёт в логи этого спана с причиной.

Это замыкает наблюдаемость: [[devops/monitoring|monitoring]] (метрики) + [[devops/logging|logging]] (логи) + трейсы = полная картина одного запроса.

---

## Что читать дальше

- Два других столпа — [[devops/monitoring|monitoring]] и [[devops/logging|logging]].
- Теория и место в эксплуатации — [[devops/devops-sre#6. Наблюдаемость глубже|devops-sre]].
- Зачем вообще request_id и корреляция — [[backend/performance|performance]] (поиск узких мест) и [[architecture/distributed-systems|distributed-systems]].
- Порядок изучения — [[roadmap-devops]].

Документация: OpenTelemetry (opentelemetry.io), Jaeger, Grafana Tempo. Книга: «Distributed Tracing in Practice» (Паркер и др.).

---

## Практические задания

1. Инструментировать своё FastAPI-приложение по разделу 3, поднять Jaeger из раздела 4, найти свои трейсы в UI.
2. Добавить ручной спан вокруг обращения к БД и увидеть его вложенным в водопаде.
3. Поднять второй сервис, который вызывает первый по HTTP, и убедиться, что оба спана попали в **один** трейс (распространение контекста).
4. Намеренно замедлить один вызов и найти его как самый длинный спан.
5. Записывать `trace_id` в логи и по трейсу из Jaeger найти логи того же запроса.
6. Включить сэмплирование и объяснить, почему головное может потерять редкую ошибку.

## Вопросы для самопроверки

1. Чем спан отличается от трейса и что их связывает?
2. Как `trace_id` переходит между сервисами?
3. Зачем нужен `service.name` и что будет без него?
4. Что даёт OTel Collector по сравнению с отправкой прямо в Jaeger?
5. Чем головное сэмплирование опасно и чем лучше хвостовое?
6. Как трейсы связываются с метриками и логами в одно расследование?
