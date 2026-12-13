# 12–13. Practical Check of the Middle Level and the Boundary with Senior

This file ties all the others together: how the knowledge from sections 1–11 comes together in solving a real task. It starts with the roadmap's table of practical tasks with links to the sections where each topic is covered, followed by an end-to-end example ("subscription system") and a comparison of Middle and Senior.

## Practical tasks and where to read about them

| Task | Expected result | Where it's covered |
|---|---|---|
| Design a REST API | Well-thought-out structure of endpoints and schemas | [[api]], [[fastapi]] |
| Design a DB | Normalized schema with constraints and indexes | [[database]] |
| Implement Authentication | Secure JWT/session authentication | [[fastapi]], [[api]] (OAuth2/OIDC, sessions vs JWT), [[security]] |
| Implement RBAC | Flexible permission system | [[security]] (RBAC in the DB), [[fastapi]] (RBAC vs ABAC) |
| Implement Multi-tenancy | Data isolation between tenants | [[architecture]] (models, RLS) |
| Optimize SQL | Eliminating N+1 and slow queries | [[database]] (EXPLAIN, indexes, N+1), [[django]] |
| Implement Background Jobs | Retry, idempotency, failure handling | [[distributed-systems]] (Celery, DLQ, Outbox) |
| Set up Docker | Reproducible environment | [[devops]] |
| Set up CI/CD | Automated testing and deployment | [[devops]], [[git]] |
| Write tests | Unit + Integration | [[testing]] |
| Deal with a production bug | Find the root cause and eliminate it | [[soft-skills]], [[devops]] (diagnostics) |

---

## End-to-end example: subscription system

The roadmap task: *"Build a subscription system with payments, renewals, notifications and handling of failed payments"*. Below is how a Middle could take it from questions to production. This is not the only correct solution but a demonstration of **which questions need to be asked and which decisions need to be made**.

### Step 1. Clarify requirements (before code)

Questions worth asking the customer/product manager (see [[soft-skills]] on decomposition and identifying problems early):
- What plans and periods (month/year)? Is there a trial period?
- Can the plan be changed mid-period? Is proration (proportional recalculation of the cost for a partial period) needed? → *Let's say: not in the first version, plan changes take effect from the next period.*
- What happens on a failed payment: how many attempts, at what intervals, when is access revoked?
- Cancellation — immediately or at the end of the paid period?
- Which payment provider? Does it manage subscriptions itself (Stripe Billing) or only charge money on our request? → *This decision radically changes the amount of work. Let's say: the provider can only charge a saved card; we manage subscriptions ourselves.*
- What notifications (email 3 days before renewal, on a failed payment, on cancellation)?

Write down the answers and non-goals in a short design doc (see [[soft-skills]]).

### Step 2. Domain model and states

A subscription is a classic **state machine** (an entity that is in one of a finite set of states and moves between them only according to allowed rules):

```
                 payment succeeded
  trialing ─────────────────────────> active <──────────────┐
     │                                  │                    │ retry payment succeeded
     │ trial ended, payment             │ renewal:           │
     │ failed                           │ payment failed     │
     ▼                                  ▼                    │
  past_due <──────────────────────── past_due ───────────────┘
     │
     │ all attempts exhausted
     ▼
  canceled            (cancellation by user: active → canceled at period end)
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

class Subscription:  # Aggregate Root (see [[architecture]] on DDD)
    def transition_to(self, new_status: SubscriptionStatus) -> None:
        if new_status not in ALLOWED_TRANSITIONS[self.status]:
            raise InvalidTransitionError(self.status, new_status)  # domain error, see [[python]] on exception hierarchies
        self.status = new_status
```

Transition rules live in the domain rather than being smeared across handlers — they are easy to cover with unit tests (see [[testing]]).

### Step 3. DB schema

```sql
CREATE TABLE plans (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code VARCHAR(50) NOT NULL UNIQUE,
    price_minor BIGINT NOT NULL CHECK (price_minor >= 0),   -- price in minor units (kopecks/cents), see [[python]] on money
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
    version INT NOT NULL DEFAULT 1                          -- optimistic locking, see [[database]]
);
-- at most one "live" subscription per user — guaranteed at the DB level, not only in code
CREATE UNIQUE INDEX uq_subscriptions_user_live ON subscriptions (user_id) WHERE status <> 'canceled';
-- fast lookup of subscriptions that are due for renewal
CREATE INDEX idx_subscriptions_renewal ON subscriptions (current_period_end) WHERE status IN ('active', 'trialing');

CREATE TABLE invoices (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subscription_id BIGINT NOT NULL REFERENCES subscriptions(id),
    period_start TIMESTAMPTZ NOT NULL,
    amount_minor BIGINT NOT NULL,
    status VARCHAR(20) NOT NULL,                            -- open / paid / failed / void
    attempt_count INT NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ,
    UNIQUE (subscription_id, period_start)                  -- ONE invoice per period: re-running renewal won't create a duplicate
);
CREATE INDEX idx_subscription_invoices ON invoices (subscription_id);  -- FK without an index — see [[database]]

CREATE TABLE payment_events (                               -- incoming provider webhooks
    provider_event_id VARCHAR(100) PRIMARY KEY,             -- uniqueness = idempotent processing
    payload JSONB NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

Note how many correctness guarantees the DB itself provides (unique indexes, CHECK, FK), not only the application code: code can contain a bug or run twice; constraints can't.

### Step 4. API

```
GET    /plans                              — list of plans
POST   /subscriptions                      — subscribe (Idempotency-Key, see [[api]])
GET    /subscriptions/me                   — current subscription
POST   /subscriptions/me/cancel            — cancel at period end (an action not reducible to CRUD, see [[api]])
GET    /subscriptions/me/invoices          — invoice history (cursor pagination, see [[api]])
POST   /webhooks/payments                  — provider webhooks (signature verification)
```

### Step 5. Renewal

A periodic task (a single scheduler, see [[distributed-systems]] on cron in a distributed system) every few minutes:

```python
async def renew_due_subscriptions():
    async with session.begin():
        due = await session.scalars(
            select(Subscription)
            .where(Subscription.status.in_(["active", "trialing"]),
                   Subscription.current_period_end <= func.now())
            .limit(100)
            .with_for_update(skip_locked=True)    # parallel workers pick different subscriptions, see [[database]]
        )
        for sub in due:
            if sub.cancel_at_period_end:
                sub.transition_to(SubscriptionStatus.CANCELED)
                continue
            invoice = create_invoice_for_next_period(sub)  # UNIQUE(subscription_id, period_start) protects against duplicates
            session.add(OutboxMessage(topic="invoices.created", payload={"invoice_id": invoice.id}))  # see Outbox
    # charging money is a separate task triggered by the event, outside this transaction
```

```python
@celery_app.task(bind=True, acks_late=True, max_retries=3)
def charge_invoice(self, invoice_id: int):
    invoice = repo.get_invoice(invoice_id)
    if invoice.status != "open":
        return                                         # idempotency: already paid or closed
    result = payment_client.charge(
        amount=invoice.amount_minor,
        idempotency_key=f"invoice-{invoice.id}-attempt-{invoice.attempt_count}",  # the provider won't charge twice
        timeout=10,                                    # a timeout is mandatory, see [[distributed-systems]]
    )
    ...
```

Key decisions:
- **Don't call the payment API inside a DB transaction** — a network call can take seconds, and the transaction would hold locks (see [[database]] on long transactions).
- **An Idempotency-Key for every charge**: if the task crashed after charging but before recording the result, a retry won't charge the money a second time.
- **Dates**: renewing "in a month" from January 31 means February 28/29, not March 3. Use proven logic (for example, `dateutil.relativedelta`), store time in UTC (see [[python]] on datetime).

### Step 6. Failed payments (dunning — the process of repeated collection attempts)

- On failure: the subscription → `past_due`, the invoice gets `next_attempt_at` on a schedule (for example, after 1, 3 and 7 days — this is a "business" retry, as opposed to a technical retry with intervals in seconds, see [[distributed-systems]]).
- Distinguish **errors**: `card_declined` / `insufficient_funds` — a business refusal, retry on the dunning schedule; timeout / provider 5xx — a technical error, retry soon with backoff (and with the same Idempotency-Key — the charge may actually have gone through); `card_expired` — retrying is pointless, ask the user to update the card.
- Decide whether access is retained in `past_due` (grace period) — this is a product decision from step 1.
- After attempts are exhausted → `canceled`, notification to the user.

### Step 7. Provider webhooks

```python
@router.post("/webhooks/payments")
async def payment_webhook(request: Request):
    body = await request.body()
    if not verify_signature(body, request.headers.get("X-Signature"), settings.webhook_secret):  # hmac.compare_digest, see [[security]]
        raise HTTPException(401)
    event = PaymentEvent.model_validate_json(body)
    try:
        await repo.insert_payment_event(event.id, body)   # PRIMARY KEY provider_event_id: repeated webhook → IntegrityError
    except IntegrityError:
        return {"status": "duplicate"}                     # already processed — respond 200 so the provider stops retrying
    process_payment_event.delay(event.id)                  # heavy processing — in the background (see [[api]] on webhooks)
    return {"status": "ok"}
```

Keep in mind that webhooks may arrive **out of order** ("payment_failed" after "payment_succeeded" from a retry attempt) — compare against the current invoice state and the event time instead of applying blindly (see [[distributed-systems]] on message ordering).

### Step 8. Notifications

Via events from the Outbox (`subscription.renewed`, `payment.failed`, `subscription.canceled`) → a separate consumer sends emails. A failure of the mail service doesn't affect billing (loose coupling, see [[architecture]] on Event-Driven), and a repeated event must not lead to two identical emails (an idempotent consumer with deduplication by event ID).

### Step 9. Tests

- **Unit**: state transitions (including forbidden ones), calculating the next period (January 31, leap year, daylight saving time transition), classifying payment errors.
- **Integration** (PostgreSQL via Testcontainers): the unique constraints really prevent creating a second invoice for the period and a second live subscription; the `SKIP LOCKED` selection.
- **Idempotency**: call `charge_invoice` twice — one charge; send the same webhook twice — one processing.
- **API**: 401 without a token, can't cancel someone else's subscription (403/404), 422 on invalid data.
- The payment provider — a fake implementation (see [[testing]] on test doubles) with controllable responses: success, refusal, timeout.

### Step 10. Observability and production

- **Metrics**: share of successful renewals, number of subscriptions in `past_due`, provider errors by type, webhook processing latency, task queue lag (see [[devops]]).
- **Alerts**: a sharp drop in the share of successful payments (a problem at the provider or on our side), a growing queue of unsent Outbox messages, webhooks with an invalid signature.
- **Logs** with `subscription_id`/`invoice_id`/request ID — so support can reconstruct the history of a specific customer.
- **Migrations** — expand/contract, if the system is already running (see [[devops]]).
- **Security**: don't store card data at all — only the card token from the provider (this drastically reduces the requirements of PCI DSS — Payment Card Industry Data Security Standard), provider secrets — in a secret manager (see [[security]]).

### What shows the Middle level here

Not knowledge of a particular framework, but the fact that the solution accounts **in advance** for: repeated executions (idempotency at three levels — API, tasks, webhooks), failures of external systems (timeouts, retry, outbox), races (unique constraints, `SKIP LOCKED`, optimistic locking), nasty dates and money, testability and diagnostics in production.

---

## 13. Middle vs Senior

| Competency | Middle | Senior |
|---|---|---|
| API development | Independently | Designs API standards |
| Architecture | Designs components | Designs the whole system |
| Databases | Optimizes queries | Makes decisions on storage and scaling strategy |
| Microservices | Develops services | Designs service interaction |
| Performance | Profiles and optimizes | Designs for high load |
| Code Review | Checks code quality | Shapes engineering standards |
| Technical decisions | Solves tasks within the system | Defines technical direction |
| Responsibility | For their own tasks and components | For the technical outcome of the team or system |

How to read this table using the subscription system above as an example:
- A **Middle** will design and implement billing as described: correctly, reliably, with tests and monitoring — within the existing architecture and infrastructure.
- A **Senior** additionally resolves system-level questions: build billing ourselves or buy a ready-made one (Stripe Billing) — with a total cost of ownership calculation; how billing will scale with 100× growth; what API and event agreements are needed between billing and other teams; what common standards (event format, approach to idempotency, alerting requirements) are worth introducing for all services so the next team doesn't solve the same problems from scratch.

The transition from Middle to Senior is an expansion of the **radius of responsibility**: from "my component works correctly" to "the system and the team work correctly" (see [[soft-skills]] on growth).
