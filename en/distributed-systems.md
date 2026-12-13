# 6. Asynchrony and Distributed Systems

A Middle should understand what happens when an application consists of several processes and services interacting over the network, rather than calling each other directly in memory. Each special term is explained in parentheses at first use.

## Concurrency vs Parallelism

Often confused, but different concepts:

- **Concurrency** — several tasks *make progress* in overlapping time periods, but are not necessarily executed at the same physical moment (for example, one CPU core quickly switches between several tasks — an illusion of simultaneity).
- **Parallelism** — several tasks are executed *truly simultaneously*, on different CPU cores or different machines.

`asyncio` in Python (see [[python]]) gives concurrency (one thread of execution, switching at `await` points), but not parallelism (because of the GIL — see [[python]] — pure Python code in one process doesn't run on several cores simultaneously). `multiprocessing` gives true parallelism through several processes.

## Async programming

Covered in detail in [[python]] (event loop, coroutines, tasks) and [[fastapi]] (async handlers). At the level of distributed systems, asynchrony means that the caller is not blocked waiting for a response — it can initiate an operation and continue with other work, getting the result later (via a callback, Future, event).

## Message brokers and message queues

**Message broker** — an intermediary service that accepts messages from some system components (producers) and delivers them to others (consumers), without producers and consumers needing to know about each other directly or be available on the network at the same time.

**Message queue** — a specific data structure inside the broker: messages are appended to the end of the queue and taken from the front (FIFO — First In, First Out); usually each message is processed by exactly one consumer (unlike Pub/Sub below).

```python
import pika  # pika — a Python client for RabbitMQ

connection = pika.BlockingConnection(pika.ConnectionParameters("localhost"))
channel = connection.channel()
channel.queue_declare(queue="order_processing")

# Producer — sending a message to the queue
channel.basic_publish(exchange="", routing_key="order_processing", body=json.dumps({"order_id": 42}))

# Consumer — processing messages from the queue
def callback(ch, method, properties, body):
    process_order(json.loads(body))
    ch.basic_ack(delivery_tag=method.delivery_tag)  # acknowledging successful processing

channel.basic_consume(queue="order_processing", on_message_callback=callback)
channel.start_consuming()
```

Why is this needed if you can call a function directly: a queue **decouples the producer and consumer in time** (temporal decoupling) — the producer can send a message and immediately continue working without waiting for the consumer to free up and process it; if the consumer is temporarily unavailable (deployment, crash), messages are not lost but wait in the queue.

## Pub/Sub (Publish/Subscribe)

Unlike a queue (where each message is processed by one consumer), in the Pub/Sub model one message (event) is delivered to **all** subscribers interested in that type of event:

```python
# Redis Pub/Sub — a simple example
import redis

r = redis.Redis()

# Publisher
r.publish("order_events", json.dumps({"type": "order_placed", "order_id": 42}))

# Subscriber (in a separate process/service)
pubsub = r.pubsub()
pubsub.subscribe("order_events")
for message in pubsub.listen():
    handle_event(message)
```

This is an infrastructure-level (inter-process, inter-service) implementation of the same principle as the Observer Pattern (see [[architecture]]) within a single process. It is used in Event-Driven Architecture (see [[architecture]]) — several independent services react to the same event without knowing about each other.

## Delivery guarantees

The key question for any messaging system is what happens to a message on failure (the consumer crashed mid-processing, the network was interrupted):

- **At-most-once** — the message is delivered at most once but may be lost on failure (the producer sent it and doesn't wait for confirmation; on a network failure the message is simply lost). Suitable when losing an individual message isn't critical (for example, metrics that don't affect business logic).
- **At-least-once** — the broker guarantees the message will be delivered, resending it if it didn't receive an acknowledgement (ack) from the consumer within the timeout — but this means the same message may be delivered **twice** (if the consumer processed the message but didn't manage to send the `ack` before failing — the broker will consider the delivery failed and send the message again).
- **Exactly-once** — the message is guaranteed to be processed exactly once, without loss or duplication. In practice, this is the hardest and most expensive guarantee to implement in a distributed system (it requires coordination between producer, broker and consumer, often via application-level idempotency — see below — on top of at-least-once at the transport level, rather than "true" exactly-once semantics at the network level).

Most real systems (Kafka, RabbitMQ) give **at-least-once** by default — hence the need for **idempotent consumers**.

## Idempotent consumers

Since at-least-once allows the same message to be delivered again, a consumer must be written so that reprocessing the same message doesn't lead to a repeated side effect (similar to idempotency of HTTP requests, see [[api]]):

```python
def process_order_event(event: dict):
    event_id = event["event_id"]
    if redis_client.get(f"processed:{event_id}"):  # check: already processed?
        return  # the message was already processed — skip reprocessing
    create_order(event["order_data"])
    redis_client.set(f"processed:{event_id}", "1", ex=86400)  # mark as processed, with a TTL
```

The key idea is to store the set (or at least the recent history) of already processed message identifiers and check membership before the actual processing, rather than relying on the broker to deliver the message exactly once.

## Retry policies and exponential backoff

On a transient failure (the network is unavailable, an external service is overloaded), it makes sense to retry the operation, but not endlessly and not instantly:

```python
import time
import random

def retry_with_backoff(func, max_retries=5, base_delay=1):
    for attempt in range(max_retries):
        try:
            return func()
        except TransientError as e:
            if attempt == max_retries - 1:
                raise
            delay = base_delay * (2 ** attempt) + random.uniform(0, 1)  # exponential growth + jitter
            time.sleep(delay)
```

**Exponential backoff** — each subsequent retry waits twice as long as the previous one (1s, 2s, 4s, 8s, ...) — giving an overloaded service time to recover instead of flooding it with repeated requests right away. **Jitter** — adding a small random amount to the delay to avoid the "thundering herd" (many clients that failed at the same time retry at the same moment, creating a new wave of overload).

## Dead Letter Queue (DLQ)

A separate queue to which messages are redirected that couldn't be processed after all allowed retries (for example, a message with an invalid data format that will fail on every processing attempt):

```python
def process_with_dlq(message, max_attempts=3):
    attempts = message.get("attempts", 0)
    try:
        process_message(message)
    except Exception:
        if attempts >= max_attempts:
            send_to_dead_letter_queue(message)  # no more attempts — move to the DLQ for manual analysis
        else:
            requeue_with_incremented_attempts(message, attempts + 1)
```

A DLQ prevents a "poison message" (a message that can never be processed successfully) from blocking the queue endlessly with retries, and lets engineers manually examine and deal with problematic messages separately from the main flow.

## Distributed transactions

When one business operation must atomically affect data in **several independent** services/databases (each with its own ACID guarantees individually, but not jointly), a simple `BEGIN; ... ; COMMIT;` (as in a single DB, see [[database]]) is not enough.

### Two-Phase Commit (2PC)

The classic protocol: the coordinator first asks all participants "are you ready to commit?" (phase 1 — prepare), and only if everyone answered "yes" gives the command to actually commit (phase 2 — commit). The downside: if the coordinator crashes between phases, participants may be stuck in an indeterminate state; it also requires all participants to be available at the same time, which fits poorly with the idea of independent, autonomously deployed microservices.

### Saga pattern

A more common approach in microservice architecture: the business operation is broken into a sequence of local transactions in each individual service, and for each step a **compensating transaction** is defined (an action that undoes the effect of the step if a subsequent step of the saga fails):

```python
class OrderSaga:
    async def execute(self, order_data):
        try:
            order = await order_service.create_order(order_data)       # step 1
            payment = await payment_service.charge(order.total)        # step 2
            await inventory_service.reserve_items(order.items)          # step 3
        except InventoryError:
            await payment_service.refund(payment.id)   # compensation for step 2
            await order_service.cancel_order(order.id)   # compensation for step 1
            raise
```

A saga doesn't provide strict atomicity in the ACID sense (between steps the system is temporarily in an intermediate, partially applied state visible to other parts of the system) — but it doesn't require locking all participants simultaneously and scales better. This is a direct consequence of the fact that between services the **eventual consistency** model (see below) is usually accepted, rather than the strong consistency of a single DB.

## Eventual consistency

A model in which, once new updates stop, all nodes/replicas/services of a distributed system **eventually** converge to the same consistent data state, but at an arbitrary moment between an update and this "convergence", different parts of the system may temporarily see different (stale) versions of the data.

This is a deliberate trade-off against strong consistency (all readers immediately see the latest written version) for the sake of availability and performance (the **CAP theorem** — Consistency/Availability/Partition tolerance: during a network partition, consistency and availability are conflicting goals, and you have to choose what to sacrifice). Examples: DB replication (see [[database]] on replication lag), caches with TTL, search indexes updated asynchronously after writing to the main DB.

## Race conditions

A situation in which the program's result depends on the unpredictable order of execution of several concurrent operations — the classic example is already covered in [[database]] (lost update — during simultaneous read-modify-write without locking).

In distributed systems a race condition can arise even without a shared DB — for example, two services try to "take" the same task from a queue at the same time, or two instances of the same service try to initialize the same resource simultaneously. Solutions: distributed locks (see [[database]] on Redis `SET NX`), optimistic locking (checking the record's version before writing: "update only if the version hasn't changed since reading"), or designing operations to be idempotent and safe under repeated/parallel execution.

## Technologies

- **Redis** — besides caching (see [[database]]), it's used as a broker for simple queues (via `LPUSH`/`BRPOP` lists) and Pub/Sub; it doesn't provide message persistence at the level of specialized brokers (though it partially supports it via RDB/AOF snapshots) and is not suitable for complex delivery scenarios (DLQ, complex routing).
- **RabbitMQ** — a classic message broker implementing the AMQP protocol (Advanced Message Queuing Protocol), with rich message routing (exchanges, which determine to which queues a message is routed and by which rules), DLQ support out of the box; suitable for tasks like "process this particular job once".
- **Kafka** — a distributed event log (an ordered, immutable sequence of records), not a classic queue: messages are not deleted after processing but are stored for a set time/size, and many independent consumer groups can read the same data stream from different positions. Designed for very high throughput and replaying event history (reprocessing); typical for event-driven architectures, analytics, data streaming.
- **Celery** — a Python library for distributed execution of background tasks (a task queue), using one of the brokers (Redis/RabbitMQ) as transport:

```python
from celery import Celery

app = Celery("tasks", broker="redis://localhost:6379/0")

@app.task(bind=True, max_retries=3)
def send_email_task(self, user_id: int):
    try:
        send_email(user_id)
    except TransientError as e:
        raise self.retry(exc=e, countdown=2 ** self.request.retries)  # exponential backoff is built into Celery
```

- **Temporal** — a platform for orchestration (centralized control of a sequence) of long-running, multi-step business processes (durable execution: the execution state of a workflow survives a crash/restart of the worker process, and Temporal itself resumes execution from the right place). Convenient as a more reliable and structured alternative to a hand-rolled Saga pattern (see above) for complex multi-step processes with many conditional transitions and compensations.

A Middle doesn't have to know all the technologies in detail — what matters is understanding the corresponding concepts (delivery guarantees, idempotency, eventual consistency) and being able to choose the right tool for a specific task with justification (simple background task → Celery+Redis; reliable event processing with history replay → Kafka; complex multi-step business process with compensations → Saga/Temporal).

---

## Additionally: what else a Middle should know

### Timeouts — on every network call

The most common cause of cascading failures is calling an external service **without a timeout**. If the external service "hangs", your handlers hang along with it, occupying pool connections (see [[database]]) and threads (see [[fastapi]]) until resources run out — and then it's your service that goes down.

```python
import httpx

client = httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0))  # httpx defaults to 5 s
# requests.get(url) — the requests library has NO default timeout: it may wait forever
```

Every call must have a timeout: HTTP, DB (`statement_timeout`), Redis, broker. **Deadline propagation** — if an incoming request has 2 seconds left before the client's timeout, there is no point in calling a downstream service with a 10-second timeout: nobody will need the result anymore.

### Circuit Breaker

A pattern for protecting against cascading failures, by analogy with an electrical circuit breaker: if an external service is consistently failing, stop calling it for a while, immediately returning an error or a fallback response, instead of having every request wait for the timeout.

Three states:
- **Closed** — normal operation, calls go through, errors are counted.
- **Open** — the error threshold has been exceeded: calls are **not made**, an error is returned immediately (fail fast). Gives the failed service time to recover without pressure from us.
- **Half-Open** — after a pause, a few trial calls are let through: if they succeed — back to Closed; if they fail — Open again.

```python
import time

class CircuitBreaker:
    def __init__(self, failure_threshold=5, reset_timeout=30):
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout
        self.failures = 0
        self.opened_at: float | None = None

    async def call(self, func, *args, **kwargs):
        if self.opened_at is not None:
            if time.monotonic() - self.opened_at < self.reset_timeout:
                raise CircuitOpenError("service unavailable, failing fast")
            # the pause has passed — Half-Open state: let a trial call through
        try:
            result = await func(*args, **kwargs)
        except Exception:
            self.failures += 1
            if self.failures >= self.failure_threshold:
                self.opened_at = time.monotonic()  # -> Open
            raise
        self.failures = 0
        self.opened_at = None  # -> Closed
        return result
```

In practice, ready-made libraries (`purgatory`, `aiobreaker`) or a service mesh (Istio/Linkerd — an infrastructure layer implementing retries/timeouts/circuit breaking for all services at the network level, without code changes) are used. A Circuit Breaker works together with retries (see above): retries are for short-lived failures; the Circuit Breaker ensures retries don't finish off a service that's already down.

### Bulkhead

Isolating resources, like bulkheads in a ship's hull: a breach in one compartment doesn't sink the whole ship. For example, separate connection pools/semaphores (see [[python]] on `asyncio.Semaphore`) for different external dependencies: if a slow recommendation service has exhausted its limit of 20 concurrent calls, calls to the payment service still go through under their own limit.

### Transactional Outbox

Solves the **dual write problem**: you need to save an order to the DB **and** publish an `OrderPlaced` event to the broker. These two operations are not atomic together:

```python
# DANGEROUS: dual write
session.add(order)
session.commit()                  # 1. DB — success
await broker.publish(order_event)  # 2. the process crashed here → the order exists, the event doesn't, other services never learn about it
```

If you swap the order, an event may go out about an order that wasn't saved. The solution is to write the event **to the same DB, in the same transaction**, into a special `outbox` table, while a separate process (a relay) reads it and publishes to the broker:

```python
with session.begin():  # one transaction: either both the order and the event are saved, or nothing
    session.add(order)
    session.add(OutboxMessage(topic="orders", payload=order_event.model_dump_json()))

# A separate relay process (simplified):
async def relay_outbox():
    while True:
        messages = fetch_unpublished_outbox(limit=100)  # e.g., via FOR UPDATE SKIP LOCKED, see [[database]]
        for msg in messages:
            await broker.publish(msg.topic, msg.payload)
            mark_published(msg.id)
        await asyncio.sleep(1)
```

The relay may crash after publishing but before marking "published" — the message will be sent again. Therefore Outbox gives **at-least-once**, and consumers must be idempotent (see above). Instead of polling the table, you can use **CDC (Change Data Capture)**: a tool (for example, Debezium) reads the PostgreSQL WAL (see [[database]]) and publishes changes to the outbox table to Kafka. The mirror pattern on the receiving side is **Inbox**: a table of already processed message IDs for deduplication.

### CAP and PACELC — more precisely

**The CAP theorem**: during a **network partition** (some nodes can't see others), a system is forced to choose between **Consistency** (refuse to respond so as not to return stale data) and **Availability** (respond, possibly with stale data). A common misconception is "pick 2 of 3": network partitions in a distributed system are inevitable, so the real choice is between C and A **during** a partition.

**PACELC** extends CAP: if there is a Partition — choose A or C; **Else** (in normal operation) — choose between **Latency** and **Consistency**. For example, synchronous replication (see [[database]]) chooses C at the cost of L; asynchronous chooses L at the cost of C.

### Message ordering

Global message ordering in a distributed system is almost never guaranteed. In Kafka, ordering is guaranteed **only within a single partition** (a part of a topic processed sequentially). Therefore the message key is chosen so that related events land in the same partition: all events of one order — with the key `order_id`; then `OrderCreated` is guaranteed to be processed before `OrderCancelled` for that order. If processing may arrive out of order, the consumer must take this into account (for example, compare the event's version/timestamp with the current state and ignore stale ones).

### Distributed locks — the catch

A simple Redis lock (`SET NX EX`, see [[database]]) has a fundamental problem: if the process holding the lock "falls asleep" (a long GC pause, overload) for longer than the lock's TTL, the lock will expire, another process will take it — and both will believe they own the resource. The protection is a **fencing token** (a monotonically increasing number issued each time the lock is acquired; the storage rejects writes with a number lower than one already seen). If correctness is critical (money), it's better to rely on the guarantees of the DB itself (transactions, `FOR UPDATE`, unique constraints, optimistic locking — see [[database]]) rather than on a distributed lock.

### Consistent hashing

If you distribute keys across N cache servers as `hash(key) % N`, then adding/removing one server changes the server for almost **all** keys — the cache massively "misses", and the load crashes down on the DB. **Consistent hashing** places both servers and keys on one "ring" of hash values; a key belongs to the nearest server clockwise. When a server is added, only about `1/N` of the keys move. Used in distributed caches, Cassandra (see [[database]]), load balancers with client-to-server affinity.

### Celery in practice — common mistakes

```python
@app.task(
    bind=True,
    acks_late=True,                 # acknowledge the task AFTER execution, not before
    autoretry_for=(TransientError,),
    retry_backoff=True,             # exponential delay between retries
    retry_jitter=True,
    max_retries=5,
    soft_time_limit=60,             # after 60 s, SoftTimeLimitExceeded is raised inside the task — you can clean up
    time_limit=90,                  # after 90 s, the worker process is forcibly killed
)
def charge_invoice(self, invoice_id: int):
    invoice = Invoice.get(invoice_id)  # read the current state by ID
    if invoice.status == "paid":
        return                          # idempotency: a repeated run won't break anything
    ...
```

- **Pass IDs, not objects**: task arguments are serialized into the broker. An ORM object in the arguments is a snapshot at the moment the task was enqueued; by the time it's executed the data may have changed (and an ORM object often can't be serialized at all).
- **Enqueue the task after commit**: if you call `task.delay(order.id)` inside a not-yet-committed transaction, the worker may start executing before the commit and not find the order in the DB. Solutions: enqueue the task after `commit()`, `transaction.on_commit()` in Django (see [[django]]), or Transactional Outbox (see above).
- **`acks_late`**: by default Celery acknowledges (acks) receipt of a task **before** execution — if the worker crashes midway, the task is lost (at-most-once). With `acks_late=True` — redelivery (at-least-once), which means tasks must be idempotent.
- **Redis as a broker and `visibility_timeout`**: an unacknowledged task returns to the queue after `visibility_timeout` (1 hour by default). If a task runs longer, a **second worker** will receive it, and it will be executed twice. The same applies to tasks deferred via `eta`/`countdown` for longer than this timeout.
- **`worker_prefetch_multiplier=1`** for long tasks: otherwise a worker will take several tasks in advance and hold them while other workers sit idle.
- **Separate queues** for fast and slow tasks (bulkhead, see above): otherwise a massive slow export will block sending password reset emails.
- **Celery beat** (the periodic task scheduler) must run as a **single** instance — two copies of beat will enqueue each task twice.

### Kafka: consumer groups, partitions, offsets

- A **topic** is divided into **partitions**; within a **consumer group** (the group of consumers of one service), each partition is read by exactly one consumer. Consequence: the maximum parallelism of a group = the number of partitions; extra consumers sit idle.
- **Offset** — the consumer's position in a partition. The moment the offset is saved (committed) determines the delivery guarantee:
  - commit **after** processing → **at-least-once** (on a crash between processing and commit, the message will be processed again);
  - commit **before** processing → **at-most-once** (on a crash, the message is lost).
- **Rebalancing** — when a consumer is added/fails, partitions are redistributed within the group; repeated processing is possible at that moment — yet another argument for idempotency.
- **Consumer lag** — the difference between the latest message in a partition and the committed offset. A key monitoring metric: growing lag means consumers can't keep up.
- **Retention** — messages are stored for a set time/size regardless of whether they've been read (which is why a new service can read the history from the beginning). **Log compaction** — a mode in which only the latest value is kept for each key (useful for "current state of an entity" topics).

### RabbitMQ: ack, prefetch, exchanges

- An **exchange** decides which queues to send a message to: `direct` — by exact routing key, `topic` — by pattern (`orders.*.created`), `fanout` — to all bound queues (Pub/Sub).
- **`basic_qos(prefetch_count=N)`** — how many unacknowledged messages a consumer can hold at once. Without a limit, RabbitMQ "floods" a single consumer with messages.
- **`nack` with `requeue=True`** for a message that always fails creates an infinite loop (a poison message, see DLQ above). The correct approach is to reject **without** requeue after N attempts so the message goes to a **DLX** (Dead Letter Exchange — RabbitMQ's mechanism for DLQ).

### Periodic tasks (cron) in a distributed system

If a cron task runs in each of 5 service replicas, it will execute 5 times. Options: a separate single scheduler (Celery beat, Kubernetes CronJob — see [[devops]]); a distributed lock for the duration of execution; or designing the task so that repeated/parallel runs are safe (selection via `FOR UPDATE SKIP LOCKED`, unique constraints — see [[database]]). Plus remember time zones and daylight saving time (see [[python]]): "every day at 02:30" local time may not happen, or may happen twice, on the day the clocks change — schedule in UTC.
