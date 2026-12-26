# Практическая проверка: от задачи к системе

Этот файл связывает все остальные: как знания из остальных материалов складываются в решение реальной задачи. Начинается с таблицы практических задач роадмапа со ссылками на разделы, где разобрана каждая тема, затем — сквозной пример ("система подписок") и сравнение двух масштабов работы: компонента и системы.

## Практические задачи и где о них читать

| Задача | Ожидаемый результат | Где разобрано |
|---|---|---|
| Спроектировать REST API | Продуманная структура endpoints и schemas | [[api]], [[fastapi]] |
| Спроектировать БД | Нормализованная схема с constraints и indexes | [[databases/database\|database]] |
| Реализовать Authentication | Безопасная JWT/session аутентификация | [[fastapi]], [[api]] (OAuth2/OIDC, сессии vs JWT), [[security/security\|security]] |
| Реализовать RBAC | Гибкая система permissions | [[security/security\|security]] (RBAC в БД), [[fastapi]] (RBAC vs ABAC) |
| Реализовать Multi-tenancy | Изоляция данных между tenants | [[architecture/architecture\|architecture]] (модели, RLS) |
| Оптимизировать SQL | Устранение N+1 и медленных запросов | [[databases/database\|database]] (EXPLAIN, индексы, N+1), [[django]] |
| Реализовать Background Jobs | Retry, idempotency, failure handling | [[architecture/distributed-systems\|distributed-systems]] (Celery, DLQ, Outbox) |
| Настроить Docker | Воспроизводимое окружение | [[devops/devops\|devops]] |
| Настроить CI/CD | Автоматизированное тестирование и deployment | [[devops/devops\|devops]], [[devops/git\|git]] |
| Написать тесты | Unit + Integration | [[testing]] |
| Разобраться с production bug | Найти root cause и устранить причину | [[soft-skills]], [[devops/devops\|devops]] (диагностика) |

---

## Сквозной пример: система подписок

Задача из роадмапа: *"Разработать систему подписок с оплатой, продлением, уведомлениями и обработкой неудачных платежей"*. Ниже — один из путей от вопросов до production. Это не единственно верное решение, а демонстрация того, **какие вопросы нужно задать и какие решения принять**.

### Шаг 1. Уточнить требования (до кода)

Вопросы, которые стоит задать заказчику/продакту (см. [[soft-skills]] про декомпозицию и выявление проблем заранее):
- Какие планы и периоды (месяц/год)? Есть ли пробный период (trial)?
- Можно ли менять план посреди периода? Нужен ли перерасчёт (proration — пропорциональный пересчёт стоимости за неполный период)? → *Допустим: в первой версии — нет, смена плана со следующего периода.*
- Что происходит при неудачном платеже: сколько попыток, через какие интервалы, когда доступ закрывается?
- Отмена — сразу или в конце оплаченного периода?
- Какой платёжный провайдер? Он сам ведёт подписки (Stripe Billing) или только списывает деньги по нашему запросу? → *Это решение радикально меняет объём работы. Допустим: провайдер умеет только списывать по сохранённой карте, подписками управляем сами.*
- Какие уведомления (email за 3 дня до продления, при неудачном платеже, при отмене)?

Записать ответы и non-goals в короткий design doc (см. [[soft-skills]]).

### Шаг 2. Доменная модель и состояния

Подписка — классическая **машина состояний** (state machine — сущность, которая находится в одном из конечного набора состояний и переходит между ними только по разрешённым правилам):

```
                 оплата успешна
  trialing ─────────────────────────> active <──────────────┐
     │                                  │                    │ повторная оплата успешна
     │ trial закончился, оплата         │ продление:         │
     │ не прошла                        │ оплата не прошла   │
     ▼                                  ▼                    │
  past_due <──────────────────────── past_due ───────────────┘
     │
     │ все попытки исчерпаны
     ▼
  canceled            (отмена пользователем: active → canceled в конце периода)
```

```python
class SubscriptionStatus(StrEnum):
    TRIALING = "trialing"
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELED = "canceled"

ALLOWED_TRANSITIONS: dict[SubscriptionStatus, set[SubscriptionStatus]] = {
    SubscriptionStatus.TRIALING: {SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE, SubscriptionStatus.CANCELED},
    SubscriptionStatus.ACTIVE: {SubscriptionStatus.PAST_DUE, SubscriptionStatus.CANCELED},
    SubscriptionStatus.PAST_DUE: {SubscriptionStatus.ACTIVE, SubscriptionStatus.CANCELED},
    SubscriptionStatus.CANCELED: set(),
}

class Subscription:  # Aggregate Root (см. [[architecture]] про DDD)
    def transition_to(self, new_status: SubscriptionStatus) -> None:
        if new_status not in ALLOWED_TRANSITIONS[self.status]:
            raise InvalidTransitionError(self.status, new_status)  # доменная ошибка, см. [[python]] про иерархию исключений
        self.status = new_status
```

Правила переходов живут в домене, а не размазаны по обработчикам — их легко покрыть unit-тестами (см. [[testing]]).

### Шаг 3. Схема БД

```sql
CREATE TABLE plans (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code VARCHAR(50) NOT NULL UNIQUE,
    price_minor BIGINT NOT NULL CHECK (price_minor >= 0),   -- цена в минимальных единицах (копейках/центах), см. [[python]] про деньги
    currency CHAR(3) NOT NULL,
    period VARCHAR(10) NOT NULL CHECK (period IN ('month', 'year'))
);

CREATE TABLE subscriptions (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    plan_id BIGINT NOT NULL REFERENCES plans(id),
    status VARCHAR(20) NOT NULL,
    current_period_start TIMESTAMPTZ NOT NULL,
    current_period_end TIMESTAMPTZ NOT NULL,
    cancel_at_period_end BOOLEAN NOT NULL DEFAULT false,
    version INT NOT NULL DEFAULT 1                          -- оптимистичная блокировка, см. [[database]]
);
-- не больше одной "живой" подписки у пользователя — гарантия на уровне БД, а не только в коде
CREATE UNIQUE INDEX uq_subscriptions_user_live ON subscriptions (user_id) WHERE status <> 'canceled';
-- быстрый поиск подписок, которые пора продлевать
CREATE INDEX idx_subscriptions_renewal ON subscriptions (current_period_end) WHERE status IN ('active', 'trialing');

CREATE TABLE invoices (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subscription_id BIGINT NOT NULL REFERENCES subscriptions(id),
    period_start TIMESTAMPTZ NOT NULL,
    amount_minor BIGINT NOT NULL,
    status VARCHAR(20) NOT NULL,                            -- open / paid / failed / void
    attempt_count INT NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ,
    UNIQUE (subscription_id, period_start)                  -- ОДИН счёт за период: повторный запуск продления не создаст дубль
);
CREATE INDEX idx_subscription_invoices ON invoices (subscription_id);  -- FK без индекса — см. [[database]]

CREATE TABLE payment_events (                               -- входящие вебхуки провайдера
    provider_event_id VARCHAR(100) PRIMARY KEY,             -- уникальность = идемпотентность обработки
    payload JSONB NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

Обратите внимание, сколько гарантий корректности обеспечивает сама БД (уникальные индексы, CHECK, FK), а не только код приложения: код может содержать ошибку или выполниться дважды, ограничения — нет.

### Шаг 4. API

```
GET    /plans                              — список планов
POST   /subscriptions                      — оформить подписку (Idempotency-Key, см. [[api]])
GET    /subscriptions/me                   — текущая подписка
POST   /subscriptions/me/cancel            — отменить в конце периода (действие, не сводимое к CRUD, см. [[api]])
GET    /subscriptions/me/invoices          — история счетов (cursor-пагинация, см. [[api]])
POST   /webhooks/payments                  — вебхуки провайдера (проверка подписи)
```

### Шаг 5. Продление (renewal)

Периодическая задача (единственный планировщик, см. [[architecture/distributed-systems|distributed-systems]] про cron в распределённой системе) каждые несколько минут:

```python
async def renew_due_subscriptions():
    async with session.begin():
        due = await session.scalars(
            select(Subscription)
            .where(Subscription.status.in_(["active", "trialing"]),
                   Subscription.current_period_end <= func.now())
            .limit(100)
            .with_for_update(skip_locked=True)    # параллельные воркеры берут разные подписки, см. [[database]]
        )
        for sub in due:
            if sub.cancel_at_period_end:
                sub.transition_to(SubscriptionStatus.CANCELED)
                continue
            invoice = create_invoice_for_next_period(sub)  # UNIQUE(subscription_id, period_start) защищает от дублей
            session.add(OutboxMessage(topic="invoices.created", payload={"invoice_id": invoice.id}))  # см. Outbox
    # списание денег — отдельная задача по событию, вне этой транзакции
```

```python
@celery_app.task(bind=True, acks_late=True, max_retries=3)
def charge_invoice(self, invoice_id: int):
    invoice = repo.get_invoice(invoice_id)
    if invoice.status != "open":
        return                                         # идемпотентность: уже оплачен или закрыт
    result = payment_client.charge(
        amount=invoice.amount_minor,
        idempotency_key=f"invoice-{invoice.id}-attempt-{invoice.attempt_count}",  # провайдер не спишет дважды
        timeout=10,                                    # таймаут обязателен, см. [[distributed-systems]]
    )
    ...
```

Ключевые решения:
- **Не вызывать платёжный API внутри транзакции БД** — сетевой вызов может длиться секунды, транзакция держала бы блокировки (см. [[databases/database|database]] про долгие транзакции).
- **Idempotency-Key на каждое списание**: если задача упала после списания, но до записи результата, повтор не спишет деньги второй раз.
- **Даты**: продление "через месяц" от 31 января — это 28/29 февраля, а не 3 марта. Использовать проверенную логику (например, `dateutil.relativedelta`), хранить время в UTC (см. [[python]] про datetime).

### Шаг 6. Неудачные платежи (dunning — процесс повторных попыток взыскания)

- При неудаче: подписка → `past_due`, счёт получает `next_attempt_at` по расписанию (например, через 1, 3 и 7 дней — это "бизнесовый" retry, в отличие от технического retry с секундными интервалами, см. [[architecture/distributed-systems|distributed-systems]]).
- Различать **ошибки**: `card_declined` / `insufficient_funds` — бизнес-отказ, повторять по расписанию dunning; таймаут / 5xx провайдера — техническая ошибка, повторять скоро с backoff (и через тот же Idempotency-Key — возможно, списание на самом деле прошло); `card_expired` — повтор бессмысленен, просить пользователя обновить карту.
- Решить, сохраняется ли доступ в `past_due` (grace period — льготный период) — это продуктовое решение из шага 1.
- После исчерпания попыток → `canceled`, уведомление пользователю.

### Шаг 7. Вебхуки провайдера

```python
@router.post("/webhooks/payments")
async def payment_webhook(request: Request):
    body = await request.body()
    if not verify_signature(body, request.headers.get("X-Signature"), settings.webhook_secret):  # hmac.compare_digest, см. [[security]]
        raise HTTPException(401)
    event = PaymentEvent.model_validate_json(body)
    try:
        await repo.insert_payment_event(event.id, body)   # PRIMARY KEY provider_event_id: повтор вебхука → IntegrityError
    except IntegrityError:
        return {"status": "duplicate"}                     # уже обработан — отвечаем 200, чтобы провайдер перестал повторять
    process_payment_event.delay(event.id)                  # тяжёлая обработка — в фоне (см. [[api]] про вебхуки)
    return {"status": "ok"}
```

Учесть, что вебхуки могут прийти **не по порядку** ("payment_failed" после "payment_succeeded" по повторной попытке) — сравнивать с текущим состоянием счёта и временем события, а не слепо применять (см. [[architecture/distributed-systems|distributed-systems]] про порядок сообщений).

### Шаг 8. Уведомления

Через события из Outbox (`subscription.renewed`, `payment.failed`, `subscription.canceled`) → отдельный consumer отправляет письма. Сбой почтового сервиса не влияет на биллинг (слабая связанность, см. [[architecture/architecture|architecture]] про Event-Driven), а повтор события не должен приводить к двум одинаковым письмам (идемпотентный consumer с дедупликацией по ID события).

### Шаг 9. Тесты

- **Unit**: переходы состояний (включая запрещённые), расчёт следующего периода (31 января, високосный год, переход на летнее время), классификация ошибок платежа.
- **Integration** (PostgreSQL через Testcontainers): уникальные ограничения реально не дают создать второй счёт за период и вторую живую подписку; `SKIP LOCKED` выборка.
- **Идемпотентность**: вызвать `charge_invoice` дважды — одно списание; отправить один вебхук дважды — одна обработка.
- **API**: 401 без токена, нельзя отменить чужую подписку (403/404), 422 на невалидные данные.
- Платёжный провайдер — fake-реализация (см. [[testing]] про test doubles) с управляемыми ответами: успех, отказ, таймаут.

### Шаг 10. Наблюдаемость и production

- **Метрики**: доля успешных продлений, количество подписок в `past_due`, ошибки провайдера по типам, задержка обработки вебхуков, lag очереди задач (см. [[devops/devops|devops]]).
- **Алерты**: резкое падение доли успешных платежей (проблема у провайдера или у нас), растущая очередь неотправленных сообщений Outbox, вебхуки с неверной подписью.
- **Логи** с `subscription_id`/`invoice_id`/request ID — чтобы поддержка могла восстановить историю конкретного клиента.
- **Миграции** — expand/contract, если система уже работает (см. [[devops/devops|devops]]).
- **Безопасность**: данные карт не хранить у себя вообще — только токен карты от провайдера (это резко снижает требования стандарта PCI DSS — Payment Card Industry Data Security Standard), секреты провайдера — в secret manager (см. [[security/security|security]]).

### Что здесь главное

Не знание конкретного фреймворка, а то, что решение **заранее** учитывает: повторные выполнения (идемпотентность на трёх уровнях — API, задачи, вебхуки), сбои внешних систем (таймауты, retry, outbox), гонки (уникальные ограничения, `SKIP LOCKED`, оптимистичная блокировка), неприятные даты и деньги, тестируемость и диагностику в production.

---

## Компонент и система

| Область | Уровень компонента | Уровень системы |
|---|---|---|
| Разработка API | самостоятельная реализация | стандарты API |
| Архитектура | проектирование компонентов | проектирование системы целиком |
| Базы данных | оптимизация запросов | стратегия хранения и масштабирования |
| Микросервисы | разработка сервисов | взаимодействие сервисов |
| Производительность | профилирование и оптимизация | проектирование под высокие нагрузки |
| Code Review | качество кода | инженерные стандарты |
| Технические решения | решения в рамках системы | техническое направление |
| Ответственность | свои задачи и компоненты | технический результат команды или системы |

Как читать эту таблицу на примере системы подписок выше:
- **Уровень компонента** — спроектировать и реализовать биллинг так, как описано: корректно, надёжно, с тестами и мониторингом, в рамках уже существующей архитектуры и инфраструктуры.
- **Уровень системы** добавляет другие вопросы: строить биллинг самим или купить готовый (Stripe Billing) — с расчётом стоимости владения; как биллинг будет масштабироваться при росте в 100 раз; какие договорённости об API и событиях нужны между биллингом и другими командами; какие общие стандарты (формат событий, подход к идемпотентности, требования к алертам) стоит ввести для всех сервисов, чтобы следующая команда не решала те же проблемы с нуля.

Переход с одного уровня на другой — это расширение **радиуса ответственности**: от "мой компонент работает правильно" к "система и команда работают правильно" (см. [[soft-skills]] про рост).
