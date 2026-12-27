# Мониторинг на практике: Prometheus, Grafana, Alertmanager

Мониторинг отвечает на два вопроса: "всё ли хорошо у пользователей?" и "если нет, то где смотреть?". Здесь — как поднять стек, инструментировать приложение, писать запросы и алерты. Введение — в [[devops/devops#Monitoring (мониторинг)|devops]], модель данных Prometheus, SLO и трейсы — в [[devops/devops-sre#6. Наблюдаемость глубже|devops-sre]], логи — в [[logging]]. Каждый термин поясняется в скобках при первом использовании.

---

## 1. Общая картина

```
orders-api /metrics ◄─┐
node_exporter       ◄─┤ опрос каждые 15 с   ┌──► Grafana (графики)
postgres_exporter   ◄─┴──── Prometheus ─────┤
                            хранит ряды,    └──► Alertmanager ──► чат, телефон
                            считает правила
```

Обратите внимание на направление стрелок. Приложение ничего никуда не отправляет, оно лишь показывает страницу с текущими числами, а Prometheus сам приходит и списывает показания, как контролёр со счётчика. Отсюда приятное следствие: если показания снять не удалось, это тоже сигнал. Для каждой цели появляется метрика `up`, и ноль в ней означает «не отвечает».

| Сигнал | Отвечает на вопрос | Стоимость |
|---|---|---|
| метрики | **что** происходит и насколько плохо | низкая, не зависит от числа запросов |
| логи | **что именно** случилось с этим запросом | растёт вместе с нагрузкой |
| трейсы | **где** запрос провёл время | высокая, поэтому сохраняют часть |

Почему метрики дёшевы, а логи нет? Счётчик занимает одно и то же место, прибавили к нему единицу или миллион. Запись в логе появляется на каждый запрос. Поэтому наблюдают по метрикам постоянно и за всем, а в логи идут с готовым вопросом.

Обычный путь расследования: алерт по метрике → график сужает время и сервис → трейс показывает медленное звено → логи объясняют причину.

**Exporter** — программа, которая переводит показатели чужой системы в формат Prometheus: node_exporter для Linux, postgres_exporter для базы, blackbox_exporter проверяет доступность снаружи.

---

## 2. Стек для лаборатории

```yaml
# compose.yaml
name: monitoring

services:
  prometheus:
    image: prom/prometheus:v3.17.0
    command:
      - --config.file=/etc/prometheus/prometheus.yml
      - --storage.tsdb.retention.time=15d
    volumes:
      - ./prometheus:/etc/prometheus:ro
      - prometheus:/prometheus
    ports: ["127.0.0.1:9090:9090"]
    extra_hosts: ["host.docker.internal:host-gateway"]

  alertmanager:
    image: prom/alertmanager:v0.35.1
    command: ["--config.file=/etc/alertmanager/alertmanager.yml"]
    volumes: ["./alertmanager:/etc/alertmanager:ro"]
    ports: ["127.0.0.1:9093:9093"]

  node:
    image: prom/node-exporter:v1.13.1
    command: ["--path.rootfs=/host"]
    pid: host
    volumes: ["/:/host:ro,rslave"]

  grafana:
    image: grafana/grafana:13.4.1
    environment:
      GF_SECURITY_ADMIN_PASSWORD: ${GRAFANA_PASSWORD:?задайте пароль}
    volumes:
      - ./grafana/datasources.yml:/etc/grafana/provisioning/datasources/datasources.yml:ro
      - grafana:/var/lib/grafana
    ports: ["127.0.0.1:3000:3000"]

volumes:
  prometheus:
  grafana:
```

Четыре контейнера — четыре роли. **Prometheus** собирает и хранит. **node** рассказывает о самом сервере: для этого ему показали корневую файловую систему, но только на чтение. **Alertmanager** решает, кому и когда сообщить. **Grafana** рисует и сама данных не хранит, поэтому потерять её не страшно. Объявление `${GRAFANA_PASSWORD:?…}` не даст запустить стенд с паролем по умолчанию: без переменной Compose остановится с вашей подсказкой.

```yaml
# prometheus/prometheus.yml
global:
  scrape_interval: 15s
  evaluation_interval: 15s

rule_files: [rules.yml]

alerting:
  alertmanagers:
    - static_configs:
        - targets: ["alertmanager:9093"]

scrape_configs:
  - job_name: node
    static_configs:
      - targets: ["node:9100"]

  - job_name: orders-api
    metrics_path: /metrics/
    static_configs:
      - targets: ["host.docker.internal:8000"]
        labels: { env: dev }
```

Главное здесь — `scrape_configs`: список того, к кому ходить. Каждое задание (`job`) станет меткой на всех собранных метриках, и по ней вы потом отличите приложение от сервера. Приложение в примере работает на самой машине, вне Compose, поэтому его адрес — `host.docker.internal`. Из контейнера `localhost` указывал бы на сам контейнер, и это частая причина цели в состоянии `DOWN`.

```yaml
# grafana/datasources.yml
apiVersion: 1
datasources:
  - name: Prometheus
    type: prometheus
    url: http://prometheus:9090
    isDefault: true
```

Источник данных описан файлом, а не создан в интерфейсе. С дашбордами так же: иначе после переезда их придётся рисовать заново.

У Prometheus, Alertmanager и node_exporter по умолчанию **нет аутентификации**, а метрики рассказывают о системе много лишнего. Поэтому порты открыты только на `127.0.0.1`.

---

## 3. Метрики в приложении

```python
import time

from fastapi import FastAPI, Request
from prometheus_client import Counter, Gauge, Histogram, make_asgi_app

LATENCY = Histogram(
    "http_request_duration_seconds",
    "Время обработки HTTP-запроса",
    ["method", "route", "status"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1, 2.5, 5, 10),
)
IN_PROGRESS = Gauge("http_requests_in_progress", "Запросы в обработке")
ORDERS = Counter("orders_created_total", "Созданные заказы", ["payment_method"])

app = FastAPI()
app.mount("/metrics", make_asgi_app())


@app.middleware("http")
async def observe(request: Request, call_next):
    start = time.perf_counter()
    status = "500"
    with IN_PROGRESS.track_inprogress():
        try:
            response = await call_next(request)
            status = str(response.status_code)
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            LATENCY.labels(request.method, route, status).observe(time.perf_counter() - start)
```

В коде три вида метрик, и различать их просто. **Counter** только растёт, как пробег автомобиля: само число не интересно, важно, насколько быстро оно меняется. **Gauge** ходит вверх и вниз, как спидометр. **Histogram** раскладывает измерения по корзинам: сколько запросов уложилось в 10 мс, сколько в 25, и так далее. Хранить каждое измерение не нужно, а перцентили по корзинам посчитать можно, хоть и приблизительно.

Проследим один запрос. Засекли время, увеличили число обрабатываемых, вызвали обработчик. Что бы ни случилось дальше, `finally` запишет длительность в корзину с тремя метками. Начальное `status = "500"` не случайно: если обработчик бросит исключение, до строки с настоящим кодом дело не дойдёт, и запрос будет честно учтён как ошибка.

- **Метка `route` — это шаблон** `/orders/{order_id}`, а не настоящий адрес. С настоящим каждый заказ создал бы новый временной ряд, и Prometheus не хватило бы памяти. По той же причине неизвестные адреса сведены в `unmatched`.
- **`finally`** учитывает и запросы, закончившиеся исключением, иначе самые важные ошибки не попадут в статистику.
- **Отдельный счётчик запросов не нужен**: у гистограммы уже есть `_count`.
- **Границы корзин** ставят вокруг цели. Если цель "быстрее 300 мс", среди границ должно быть `0.3`, иначе посчитать её точно не получится.
- **Бизнес-метрики** (`orders_created_total`) часто замечают проблему раньше технических: ошибок нет, а заказов тоже нет.
- **Несколько воркеров**: у каждого процесса свои счётчики, и Prometheus видит случайный из них. Нужен multiprocess-режим `prometheus_client` или один воркер на контейнер.

**Имена**: базовые единицы (`seconds`, `bytes`), у счётчиков — окончание `_total`.

Число временных рядов — произведение всех значений меток. Пять методов, тридцать маршрутов, десять кодов, двенадцать корзин — уже восемнадцать тысяч рядов с **одного** экземпляра. Добавьте номер пользователя, и это число умножится на миллион. Поэтому перед каждой новой меткой спрашивают: «сколько разных значений у неё бывает?»

---

## 4. PromQL: запросы на каждый день

```promql
# запросов в секунду по маршрутам
sum by (route) (rate(http_request_duration_seconds_count[5m]))

# доля ошибок 5xx
sum(rate(http_request_duration_seconds_count{status=~"5.."}[5m]))
  / sum(rate(http_request_duration_seconds_count[5m]))

# p95 по маршрутам
histogram_quantile(0.95, sum by (le, route) (rate(http_request_duration_seconds_bucket[5m])))

# доля запросов быстрее 300 мс
sum(rate(http_request_duration_seconds_bucket{le="0.3"}[5m]))
  / sum(rate(http_request_duration_seconds_count[5m]))

# занято CPU, %
100 * (1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])))

# доступно памяти, %
100 * node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes

# заполнится ли диск за 24 часа при нынешнем темпе
predict_linear(node_filesystem_avail_bytes{fstype!~"tmpfs|overlay"}[6h], 24 * 3600) < 0
```

Прочитаем второй запрос изнутри наружу. `http_…_count` — счётчик, который растёт с запуска. `{status=~"5.."}` оставляет ошибки. `[5m]` берёт его показания за пять минут. `rate` превращает их в скорость, «штук в секунду», и сам учитывает, что при перезапуске счётчик обнулился. `sum` складывает по всем экземплярам. Делим ошибки на все запросы — получаем долю.

Третий запрос сложнее, но устроен так же: скорости считаются для каждой корзины, складываются с сохранением границы (`le`), и уже по сумме находится значение, ниже которого лежат 95% запросов.

Последний заслуживает отдельной похвалы. Порог «диск занят на 90%» срабатывает и там, где диск не меняется год, и там, где до конца осталось десять минут. `predict_linear` продолжает прямую по последним шести часам и отвечает на то, что действительно важно: **успеем ли**.

Частые ошибки:

- **`rate()` берут до `sum()`**, а не наоборот. Иначе перезапуск одного экземпляра выглядит как провал или всплеск.
- **Окно `rate`** должно быть не меньше четырёх интервалов опроса: при 15 секундах — от минуты.
- **Среднее скрывает проблему**: при среднем 50 мс каждый сотый запрос может ждать 5 секунд. Смотрят на p95 и p99.
- **Перцентили нельзя усреднять**: складывают корзины (`sum by (le)`), а потом считают квантиль.
- **Нет данных — это не ноль.** Если ряда не существует, сравнение ничего не возвращает, и алерт молчит.

---

## 5. Алерты

```yaml
# prometheus/rules.yml
groups:
  - name: orders-api
    rules:
      - record: job:http_errors:ratio_rate5m
        expr: |
          sum by (job) (rate(http_request_duration_seconds_count{status=~"5.."}[5m]))
            / sum by (job) (rate(http_request_duration_seconds_count[5m]))

      - alert: HighErrorRate
        expr: job:http_errors:ratio_rate5m > 0.05
        for: 5m
        labels: { severity: critical }
        annotations:
          summary: "{{ $labels.job }}: {{ $value | humanizePercentage }} запросов с ошибкой"
          runbook_url: https://wiki.example.com/runbooks/high-error-rate

      - alert: TargetDown
        expr: up == 0
        for: 3m
        labels: { severity: critical }
        annotations:
          summary: "{{ $labels.job }} на {{ $labels.instance }} не отвечает"

  - name: host
    rules:
      - alert: DiskWillFillIn24h
        expr: |
          predict_linear(node_filesystem_avail_bytes{fstype!~"tmpfs|overlay"}[6h], 24 * 3600) < 0
            and node_filesystem_avail_bytes / node_filesystem_size_bytes < 0.3
        for: 30m
        labels: { severity: warning }
        annotations:
          summary: "{{ $labels.instance }}: {{ $labels.mountpoint }} заполнится за сутки"
```

Разберём правило `HighErrorRate`. Сначала выражение с долей ошибок записано как `record`: Prometheus считает его заранее и хранит под коротким именем, чтобы не повторять формулу в алерте и на графике. Затем условие: больше 5%. `for: 5m` требует, чтобы так было пять минут подряд. До этого алерт находится в состоянии ожидания и никому не мешает.

В тексте указаны сервис и текущее значение, а ссылка ведёт к инструкции. Человек, разбуженный в три часа ночи, должен понять, что случилось и что делать, не вспоминая.

`DiskWillFillIn24h` соединяет два условия: предсказание **и** осталось меньше 30%. Одного предсказания мало: большая выгрузка на полупустой диск тоже даёт крутую прямую, но заполнить его не успеет.

```yaml
# alertmanager/alertmanager.yml
route:
  receiver: chat
  group_by: [alertname, job]
  group_wait: 30s
  group_interval: 5m
  repeat_interval: 4h
  routes:
    - matchers: ['severity="critical"']
      receiver: oncall

receivers:
  - name: chat
    webhook_configs:
      - url: http://notifier:8080/chat
  - name: oncall
    webhook_configs:
      - url: http://notifier:8080/oncall
```

Prometheus решает, **что** случилось, Alertmanager — **как сообщить**. Представьте, что упала база, и вместе с ней двадцать сервисов. Без группировки придёт двадцать сообщений. `group_by` складывает их в одно, `group_wait` ждёт полминуты, не добавится ли ещё, а `repeat_interval` не напоминает чаще раза в четыре часа. Критичное уходит дежурному, остальное — в чат.

Правила проверяют как код, в том числе тестами:

```yaml
# prometheus/rules_test.yml
rule_files: [rules.yml]
evaluation_interval: 1m
tests:
  - interval: 1m
    input_series:
      - series: 'http_request_duration_seconds_count{job="orders-api", status="200"}'
        values: '0+90x15'
      - series: 'http_request_duration_seconds_count{job="orders-api", status="500"}'
        values: '0+10x15'
    alert_rule_test:
      - eval_time: 12m
        alertname: HighErrorRate
        exp_alerts:
          - exp_labels: { severity: critical, job: orders-api }
            exp_annotations:
              summary: "orders-api: 10% запросов с ошибкой"
              runbook_url: https://wiki.example.com/runbooks/high-error-rate
```

Тест подаёт правилу выдуманные ряды. Запись `0+90x15` означает: начать с нуля и пятнадцать раз прибавить по 90. Получается 90 успешных и 10 неуспешных запросов в минуту, то есть 10% ошибок. На двенадцатой минуте алерт обязан гореть и иметь именно такой текст. Без теста правило с опечаткой в метке просто никогда не сработает, а узнаете вы об этом во время аварии.

```bash
promtool check config prometheus.yml
promtool test rules rules_test.yml
amtool check-config alertmanager.yml
```

### Каким должен быть алерт

- Требует действия **сейчас**. Если можно подождать до утра, это не ночной звонок, а сообщение в чат.
- Говорит о **симптоме**, который видят пользователи. CPU 90% сам по себе не проблема, если ответы быстрые.
- Содержит `for`, чтобы короткий всплеск никого не будил, и ссылку на инструкцию.
- Если на него привыкли не реагировать, его исправляют или удаляют. Шум опаснее отсутствия алерта: из-за него пропускают настоящий.

**Кто следит за мониторингом?** Если Prometheus упал, он об этом не сообщит. Поэтому настраивают постоянно активный алерт (watchdog), а внешний сервис поднимает тревогу, когда тот **перестаёт** приходить.

---

## 6. Дашборды

Полезный дашборд читается сверху вниз: сначала состояние для пользователей, потом причины.

Проверить дашборд легко: покажите его коллеге из соседней команды и спросите, всё ли сейчас хорошо. Если ответ занял больше десяти секунд, на экране слишком много лишнего. Сорок графиков подряд — это склад, а не дашборд.

1. Запросы, ошибки, задержка p50/p95/p99 (метод **RED**).
2. Насыщение: пул соединений, очередь, запросы в обработке.
3. Ресурсы: CPU, память, диск, сеть (метод **USE**).
4. Зависимости: база, Redis, внешние API.

На графики наносят моменты деплоев (annotations): большая часть проблем начинается сразу после изменений. Для стандартных экспортёров готовые дашборды есть в каталоге Grafana, свои хранят в Git.

---

## 7. В Kubernetes

Обычно ставят **kube-prometheus-stack** (см. [[kubernetes#7. Kustomize и Helm|Helm]]): Prometheus Operator, Grafana, Alertmanager и готовые правила. Цели описывают объектом:

```yaml
# k8s/servicemonitor.yaml
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: orders-api
  labels: { release: monitoring }
spec:
  selector:
    matchLabels: { app: orders-api }
  endpoints:
    - port: http
      path: /metrics/
      interval: 15s
```

Если цель не появилась, проверяют три совпадения: метка `release` с настройкой оператора, `selector` с метками **Service** (а не пода) и имя порта.

Отличие от Compose в том, что адресов вы больше не пишете. Поды появляются и исчезают, и оператор сам находит их по меткам. Удобство оплачено тем, что ошибка в метке не вызывает сообщения: цели просто нет.

---

## 8. Когда что-то не видно

| Симптом | Что проверить |
|---|---|
| цель `DOWN` в Status → Targets | текст ошибки там же; `curl` адреса **из контейнера Prometheus** |
| цели нет в списке | конфигурация не перечитана или не совпали метки |
| метрика есть в `/metrics`, но нет в Prometheus | другое имя, опрос ещё не прошёл |
| график с дырами | окно `rate` слишком маленькое или приложение перезапускается |
| Prometheus съедает память | кардинальность: `topk(10, count by (__name__)({__name__=~".+"}))` |
| алерт горит, уведомления нет | `amtool config routes test severity=critical`, silences |

**Долгое хранение и много кластеров** — VictoriaMetrics, Thanos или Grafana Mimir: один Prometheus хранит данные на локальном диске и рассчитан на недели, а не на годы.

---

## Практические задания

1. Поднять стек, подключить своё приложение и увидеть его в Targets.
2. Построить дашборд RED с маршрутами и нагрузить сервис через `k6` или `hey`.
3. Намеренно добавить метку с ID пользователя, посмотреть на рост числа рядов и убрать её.
4. Довести `HighErrorRate` до срабатывания и получить уведомление в чат.
5. Написать тест, который проверяет, что алерт **не** срабатывает при 1% ошибок.
6. Определить SLO для своего сервиса и посчитать остаток бюджета ошибок за неделю.

## Вопросы для самопроверки

1. Почему Prometheus сам опрашивает приложения, и что даёт метрика `up`?
2. Почему нельзя усреднить p99 двух серверов?
3. Чем опасна метка `user_id`?
4. Почему `sum(rate(x))`, а не `rate(sum(x))`?
5. Зачем алерту `for`?
6. Как узнать, что сломался сам мониторинг?
