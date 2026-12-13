# 4. Architecture and Design

This is where the significant difference between a Middle and a Junior begins: a Junior can write code that works; a Middle can design code so that it's easy to change, test and extend without breaking existing functionality. At the same time, a Middle should understand that architecture is always a trade-off, not an end in itself: added complexity is justified only when it really reduces the cost of future changes.

## SOLID

Five principles of object-oriented design (an acronym of the first letters):

### S — Single Responsibility Principle

A class/module should have one reason to change — that is, be responsible for one specific thing.

```python
# Bad: the class is responsible for business logic, sending email, and the report format
class OrderProcessor:
    def process(self, order): ...
    def send_confirmation_email(self, order): ...
    def generate_pdf_invoice(self, order): ...

# Good: each responsibility is its own class
class OrderProcessor:
    def process(self, order): ...

class EmailNotifier:
    def send_confirmation(self, order): ...

class InvoiceGenerator:
    def generate_pdf(self, order): ...
```

If `OrderProcessor` has to change both when the business logic of order processing changes, and when the email format changes, and when the PDF template changes — the class has several reasons to change, which violates the principle.

### O — Open/Closed Principle

Code should be open for extension (you can add new behavior) but closed for modification (you don't need to change existing, already tested code).

```python
# Bad: adding a new payment method requires editing an existing method
class PaymentProcessor:
    def process(self, payment_type, amount):
        if payment_type == "card":
            ...
        elif payment_type == "paypal":
            ...
        # adding "crypto" requires changing THIS method

# Good: a new payment method is added WITHOUT changing existing code
class PaymentMethod(ABC):
    @abstractmethod
    def process(self, amount: float) -> None: ...

class CardPayment(PaymentMethod):
    def process(self, amount: float) -> None: ...

class CryptoPayment(PaymentMethod):  # a new class, we don't touch the old code
    def process(self, amount: float) -> None: ...

def process_payment(method: PaymentMethod, amount: float):
    method.process(amount)
```

### L — Liskov Substitution Principle

An object of a subclass should be usable everywhere an object of the base class is expected, without changing the expected behavior of the program.

```python
class Bird:
    def fly(self): ...

class Penguin(Bird):  # an LSP violation: a penguin can't fly, but inherits Bird
    def fly(self):
        raise NotImplementedError("Penguins can't fly")

# Code that relies on any Bird being able to fly() will break on Penguin
def make_birds_fly(birds: list[Bird]):
    for bird in birds:
        bird.fly()  # fails on Penguin
```

The solution is not to inherit `Penguin` from a `Bird` with a `fly()` method if not all birds fly; instead, extract a separate abstraction (for example, a `Protocol`/interface `FlyingBird`) that `Penguin` doesn't conform to.

### I — Interface Segregation Principle

A client (the code using an interface) shouldn't be forced to depend on methods it doesn't use — several small specialized interfaces are better than one large one.

```python
# Bad: one large interface forces implementing unnecessary methods
class Worker(Protocol):
    def work(self) -> None: ...
    def eat(self) -> None: ...

class RobotWorker(Worker):
    def work(self) -> None: ...
    def eat(self) -> None:  # a robot doesn't need to "eat", but the interface forces it
        raise NotImplementedError

# Good: segregated interfaces
class Workable(Protocol):
    def work(self) -> None: ...

class Eatable(Protocol):
    def eat(self) -> None: ...

class RobotWorker(Workable):  # implements only what's really needed
    def work(self) -> None: ...
```

### D — Dependency Inversion Principle

High-level modules (business logic) shouldn't depend on low-level modules (implementation details — a specific DB, a specific HTTP client); both should depend on abstractions (interfaces).

```python
# Bad: the service depends directly on a specific PostgreSQL implementation
class OrderService:
    def __init__(self):
        self.db = PostgresConnection()  # a hard dependency on a specific technology

# Good: the service depends on an abstraction; the concrete implementation is supplied from outside
class OrderRepository(Protocol):
    def save(self, order: Order) -> None: ...

class OrderService:
    def __init__(self, repository: OrderRepository):  # a dependency on an abstraction, not on PostgreSQL
        self.repository = repository
```

This is exactly the principle underlying Dependency Injection (see [[fastapi]]) — it's not that dependency inversion by itself creates DI, but that DI is one of the ways to *implement* this principle in practice.

## DRY, KISS, YAGNI

- **DRY (Don't Repeat Yourself)** — the same logic shouldn't be duplicated in several places in the code; changing a rule should require editing only one place. An important caveat: DRY applies to *knowledge* (business rules), not to accidental textual similarity of code — two parts of code that look the same but are conceptually unrelated **don't have to** be merged into one abstraction (this is called the "DRY trap", premature abstraction for the sake of visual similarity rather than a real match in meaning).
- **KISS (Keep It Simple, Stupid)** — among several working solutions, choose the one simplest to understand and maintain, without adding complexity "for the future" without a concrete present need.
- **YAGNI (You Aren't Gonna Need It)** — don't implement functionality "just in case" until it's actually needed here and now. A direct consequence for practice: don't build a universal, configurable framework inside the application when the task requires one specific behavior.

These three principles often conflict with excessive enthusiasm for design patterns (below) — a Middle should be able to weigh things up: an abstraction is justified if it really reduces complexity *now*, not in a hypothetical future.

## Separation of Concerns

A more general principle than SRP — different aspects of a program (business logic, data access, presenting data to the user, input validation) should be separated into independent parts of the code, each with its own area of responsibility. The layered architecture of a FastAPI application (router/service/repository, see [[fastapi]]) is a direct consequence of this principle.

## Layered Architecture

```
Presentation Layer (API/UI)  →  Business Logic Layer (Services)  →  Data Access Layer (Repositories)  →  Database
```

Each layer calls only the layer directly beneath it and knows nothing about the layers above it. A simple and widely used model, but when "cross-cutting" calls are abused (for example, when the presentation layer calls the data access layer directly, bypassing business logic), it loses its advantages.

## Clean Architecture

Proposed by Robert Martin ("Uncle Bob"). The central idea is the **Dependency Rule**: code dependencies can point only *inward*, toward more abstract, domain-oriented layers; nothing in the inner layers should know about anything in the outer layers.

```
┌─────────────────────────────────────────┐
│  Frameworks & Drivers (FastAPI, SQLAlchemy, Redis)   │  ← outer layer: technology details
│  ┌─────────────────────────────────────┐ │
│  │  Interface Adapters (Controllers, Repositories impl) │ │
│  │  ┌─────────────────────────────┐   │ │
│  │  │  Use Cases (Application Business Rules)  │   │ │
│  │  │  ┌───────────────────┐     │   │ │
│  │  │  │  Entities (Domain) │     │   │ │  ← inner layer: the core of business rules
│  │  │  └───────────────────┘     │   │ │
│  │  └─────────────────────────────┘   │ │
│  └─────────────────────────────────────┘ │
└─────────────────────────────────────────┘
```

- **Entities** — the core of business rules, independent of anything external (neither the framework nor the DB).
- **Use Cases** — the business logic of specific application operations ("place an order", "register a user"), orchestrating entities.
- **Interface Adapters** — convert data between the format convenient for Use Cases and the format convenient for the outside world (HTTP request → domain object, domain object → DB row).
- **Frameworks & Drivers** — the outermost layer: specific technologies (FastAPI, SQLAlchemy, a specific DB) — it's exactly this layer that can be replaced with minimal impact on the rest of the code, since the inner layers know nothing about it.

The practical meaning for the backend: the business rule "an order can't be canceled after it's been shipped" should live in the Use Case/Entity layer as an ordinary Python class, rather than being "smeared" across SQL queries or FastAPI handlers — such a rule can be tested with a unit test without bringing up a DB or an HTTP server at all.

## Hexagonal Architecture (Ports and Adapters)

Conceptually equivalent to Clean Architecture, but described through the metaphor of "ports and adapters": the application core defines **ports** (abstract interfaces of what it needs from the outside world and what it provides to the outside world), and specific technologies are implemented as **adapters** plugged into these ports.

```python
# A port (an interface defined by the application core)
class NotificationPort(Protocol):
    def notify(self, user_id: int, message: str) -> None: ...

# Adapters (concrete implementations of the port)
class EmailNotificationAdapter(NotificationPort):
    def notify(self, user_id: int, message: str) -> None:
        ...  # sending via SMTP

class SmsNotificationAdapter(NotificationPort):
    def notify(self, user_id: int, message: str) -> None:
        ...  # sending via an SMS gateway
```

The name "hexagonal" is a purely visual metaphor (a hexagon is drawn in diagrams to leave room for several ports on different sides), not a substantive requirement of exactly six sides. The difference from Clean Architecture is more terminological than practical — both models pursue the same goal: isolating business logic from infrastructure details.

## Domain-Driven Design (DDD)

An approach to design in which the structure of the code reflects the structure and language of the domain (the business) as closely as possible, rather than technical implementation details. Key concepts:

- **Ubiquitous Language** — developers and domain experts use the same terms both in code and in discussions (if the business says "application", the code should have an `Application` class, not `Request` or `Ticket`).
- **Entity** — an object with a unique identity that persists over time (a `User` with `id=1` remains the same user even if their name changed).
- **Value Object** — an object defined only by its attributes, without its own identity (`Money(amount=100, currency="USD")` — two objects with the same values are considered equal and interchangeable).

```python
@dataclass(frozen=True)  # frozen=True makes the object immutable — typical for a Value Object
class Money:
    amount: int
    currency: str
```

- **Aggregate** — a group of related objects (entities and value objects) that changes as a single whole and has one "root" entity (the **Aggregate Root**) through which all changes happen, guaranteeing the consistency of the whole group:

```python
class Order:  # Order is the Aggregate Root
    def __init__(self):
        self.items: list[OrderItem] = []  # OrderItem is part of the aggregate, doesn't exist separately from Order

    def add_item(self, product_id: int, quantity: int):
        if quantity <= 0:
            raise ValueError("Quantity must be positive")  # the aggregate's invariant is checked in one place
        self.items.append(OrderItem(product_id, quantity))
```

- **Bounded Context** — an explicit boundary within which a particular domain model and its terms have an unambiguous meaning. For example, the term "Product" in the "Catalog" context (with a description, photos, categories) and in the "Warehouse" context (with stock quantity, location in the warehouse) are conceptually different models, even if both are called "Product"; trying to make one universal `Product` model for the whole application usually leads to a bloated, contradictory class.
- **Domain Events** — the fact that something happened in the domain ("Order placed", "Payment received"), to which other parts of the system can react (see Event-Driven Architecture below).

A Middle doesn't have to introduce the full DDD toolkit (Aggregate, Bounded Context, Domain Events) into every project — a simple CRUD application with a dozen tables doesn't need it. DDD is justified when the business logic is truly complex and important (banking, logistics, billing), not when the complexity is purely technical (many integrations with simple rules).

## Repository Pattern

Abstracts data access behind an interface similar to working with an in-memory collection, hiding the details of a specific storage (SQL, NoSQL, an external API):

```python
class UserRepository(Protocol):
    def get_by_id(self, user_id: int) -> User | None: ...
    def add(self, user: User) -> None: ...

class SqlAlchemyUserRepository(UserRepository):
    def __init__(self, session: Session):
        self.session = session

    def get_by_id(self, user_id: int) -> User | None:
        return self.session.get(User, user_id)

    def add(self, user: User) -> None:
        self.session.add(user)
```

The business logic (service) works with `UserRepository` as an abstraction, not knowing what's "under the hood" — PostgreSQL via SQLAlchemy, MongoDB, or even an external API call. This simplifies unit testing (substituting the repository with a test stand-in — a mock) and lets you change the storage technology with minimal impact on business logic (a direct consequence of the Dependency Inversion Principle above).

## Unit of Work

Covered in detail in [[database]] and [[fastapi]] — a pattern ensuring that several changes made through different repositories are applied to the DB as one atomic transaction (they all commit together or all roll back together).

## Factory Pattern

Encapsulates the logic of creating an object when creation isn't a trivial `ClassName()`, but requires choosing a specific class/configuration depending on conditions:

```python
class NotificationFactory:
    @staticmethod
    def create(channel: str) -> NotificationPort:
        if channel == "email":
            return EmailNotificationAdapter()
        elif channel == "sms":
            return SmsNotificationAdapter()
        raise ValueError(f"Unknown channel: {channel}")
```

Useful when the logic of choosing/configuring an object is non-trivial and repeated in several places — moving it into one place (a factory) is in line with DRY.

## Strategy Pattern

Lets you swap an algorithm (behavior) at runtime by encapsulating different variants in separate interchangeable classes:

```python
class DiscountStrategy(Protocol):
    def calculate(self, total: float) -> float: ...

class NoDiscount(DiscountStrategy):
    def calculate(self, total: float) -> float:
        return total

class PercentageDiscount(DiscountStrategy):
    def __init__(self, percent: float):
        self.percent = percent

    def calculate(self, total: float) -> float:
        return total * (1 - self.percent / 100)

class Order:
    def __init__(self, discount_strategy: DiscountStrategy):
        self.discount_strategy = discount_strategy  # the strategy can be swapped from outside without changing Order

    def total_with_discount(self, total: float) -> float:
        return self.discount_strategy.calculate(total)
```

This is a concrete application of the Open/Closed Principle (see SOLID above) for the case where what varies is specifically the calculation algorithm, not the type of the object itself.

## Adapter Pattern

Converts the interface of one class/library into the interface expected by the calling code — without changing the original class (often used to connect third-party libraries with an "awkward" API to your own code):

```python
class LegacyPaymentGateway:  # a third-party library with an awkward API incompatible with our code
    def execute_payment(self, amount_cents: int, card_data: dict) -> dict:
        ...

class PaymentMethod(Protocol):  # our own desired interface
    def process(self, amount: float) -> None: ...

class LegacyGatewayAdapter(PaymentMethod):  # the adapter between them
    def __init__(self, gateway: LegacyPaymentGateway, card_data: dict):
        self.gateway = gateway
        self.card_data = card_data

    def process(self, amount: float) -> None:
        self.gateway.execute_payment(int(amount * 100), self.card_data)  # adapting the data format
```

## Observer Pattern

Lets an object (the publisher) notify many other objects (subscribers) about events that occurred, without knowing about them directly — subscribers register dynamically:

```python
class OrderPublisher:
    def __init__(self):
        self._subscribers: list[Callable[[Order], None]] = []

    def subscribe(self, callback: Callable[[Order], None]) -> None:
        self._subscribers.append(callback)

    def notify(self, order: Order) -> None:
        for callback in self._subscribers:
            callback(order)

publisher = OrderPublisher()
publisher.subscribe(lambda order: send_confirmation_email(order))
publisher.subscribe(lambda order: update_analytics(order))
```

At the level of a whole system (not a single process), the same principle is implemented through message brokers and Pub/Sub (see [[database]] on Redis and the "Asynchrony and Distributed Systems" section later in the roadmap) — the Observer Pattern is the local, in-process version of the same interaction pattern.

---

## Monolith vs Microservices

**Monolith** — the whole application is deployed and scaled as a single process/deployment unit, even if internally the code is well divided into modules.

**Microservices** — the application is split into a set of independently deployable services, each with its own DB, communicating with each other over the network (usually via HTTP/gRPC or asynchronous messages).

| Criterion | Monolith | Microservices |
|---|---|---|
| Development complexity at the start | lower | higher (infrastructure for many services is needed) |
| Independent scaling of parts | no | yes (you can scale only the loaded service) |
| Independent deployment of parts by teams | no (one release for everything) | yes (teams deploy their service separately) |
| Network latency between components | no (an in-memory function call) | yes (an HTTP/gRPC call between services) |
| Transactional integrity between components | trivial (one DB, one transaction) | hard (distributed transactions, eventual consistency — see section 6) |
| Fault tolerance | the failure of one module can take down the whole application | the failure of one service can be isolated |

Microservices are not a "more correct" architecture by default, but a solution to specific organizational and scale problems (several independent teams, different scaling requirements for different parts of the system). Moving to microservices adds substantial operational complexity (service discovery, distributed tracing of requests across several services, managing many deployments) — it's worth doing when the monolith has really become a bottleneck for the team/scaling, not "because Netflix does it".

## Modular Monolith

An intermediate approach: a single deployment unit (like a monolith), but with clear, strictly enforced boundaries between internal modules (as if they were separate services) — modules communicate with each other through explicit interfaces rather than through arbitrary imports "from anywhere".

```
app/
├── modules/
│   ├── orders/       # the "Orders" module — its own models, services, API routes
│   ├── users/        # the "Users" module — its own models, services, API routes
│   └── payments/     # the "Payments" module
├── shared/           # code shared between modules (minimal, if possible)
```

This gives many of the architectural advantages of microservices (clear boundaries of responsibility, the ability to extract a module into a separate service in the future if needed) without the operational complexity of a distributed system — often a sensible choice for most medium-sized projects where the team isn't large enough to justify full-fledged microservices.

## Event-Driven Architecture

System components interact through events (facts about what happened) rather than through direct synchronous calls to each other — the event publisher doesn't know (and shouldn't know) who, and how many subscribers, will handle it.

```python
# When an order is placed, an event is published instead of directly calling all interested services
await event_bus.publish(OrderPlacedEvent(order_id=order.id, user_id=order.user_id))

# Independent subscribers react to the event without knowing about each other
@event_bus.subscribe(OrderPlacedEvent)
async def send_confirmation(event: OrderPlacedEvent): ...

@event_bus.subscribe(OrderPlacedEvent)
async def update_inventory(event: OrderPlacedEvent): ...
```

The advantage is loose coupling (components know little about each other, which makes it easy to add new subscribers without changing the event publisher) and natural asynchrony. The drawback is that it's harder to trace the full execution path of an operation (there's no single place where the whole chain of an event's effects is visible), which requires distributed tracing tools in production.

## CQRS (Command Query Responsibility Segregation)

The principle of separating operations into **commands** (Commands — change the system's state and return no data, or a minimum) and **queries** (Queries — read data without changing state), often with different data models for each of these purposes:

```python
# Command — changes state
class PlaceOrderCommand:
    def execute(self, user_id: int, items: list[OrderItem]) -> int:  # returns only the id of the created order
        order = Order.create(user_id, items)
        self.repository.save(order)
        return order.id

# Query — only reads, can use a separate model/view optimized for reading
class GetOrderSummaryQuery:
    def execute(self, order_id: int) -> OrderSummaryDTO:  # DTO — Data Transfer Object, a model specifically for the response
        return self.read_db.query(OrderSummaryView).filter_by(order_id=order_id).first()
```

In the advanced form of CQRS, commands and queries can even use **different physical stores** (for example, commands write to a normalized relational DB, while queries read from a denormalized, read-optimized view synchronized asynchronously via events) — but this significantly complicates the system and is justified only with clearly different write and read requirements (a high write rate + complex analytical read queries). For most applications, a simple separation at the code level (commands and queries are different classes/functions) is enough, without separating physical storage.

## REST API Design, Idempotency, Stateless services, Multi-tenancy

These topics are covered in detail in the next section of the roadmap, "5. API and Integrations" — here it's worth noting only the architectural meaning of each:

- **Idempotency** — repeating the same operation with the same parameters shouldn't lead to additional side effects (a repeated `PUT /orders/1` with the same body should leave the system in the same state as if the request had executed once) — critical for reliability with retries in distributed systems.
- **Stateless services** — each request to a service is processed independently, without storing a particular client's state between requests in the service's own memory (any state lives in the DB/Redis). This architectural requirement follows directly from the need for horizontal scaling (see [[fastapi]] on multiple worker processes) — if state is stored in the memory of one process, load balancing across several processes/servers breaks.
- **Multi-tenancy** — an architecture in which one deployment of an application serves many independent clients (tenants), with their data isolated from each other (via separate DB schemas, entirely separate DBs, or via a `tenant_id` column with row-level isolation — row-level security).

---

## Additionally: what else a Middle should know

### API Gateway and BFF (Backend For Frontend)

**API Gateway** — a single entry point in front of many internal services: it routes requests and centrally performs cross-cutting tasks — authentication checks, rate limiting (see [[api]]), TLS, logging — so they aren't duplicated in each service. The risk is turning the gateway into a place where business logic accumulates: it should remain "thin".

**BFF (Backend For Frontend)** — a separate backend layer for a specific client (web, mobile app): it aggregates data from several internal services into a shape convenient for that particular client (one request per screen instead of five) and isolates the client from changes in internal services. Often written by the frontend team — in Node.js (see [[nodejs]]) or GraphQL (see [[api]]).

### Anti-Corruption Layer

A concept from DDD (see above): a translator layer between your domain model and someone else's model (a legacy system, an external provider with an awkward API). It prevents foreign concepts and structures from "leaking" into your domain:

```python
class PaymentProviderACL:
    """Translates the external provider's model into our domain model."""
    def __init__(self, client: ExternalPaymentClient):
        self.client = client

    def get_payment_status(self, payment_id: str) -> PaymentStatus:
        raw = self.client.fetch_txn(payment_id)  # at the provider: {"txn_state": 3, "flags": "R"}
        if raw["txn_state"] == 3 and "R" in raw["flags"]:
            return PaymentStatus.REFUNDED       # on our side: a clear domain status
        ...
```

If the provider changes its format or is replaced by another one, only this layer changes. In essence, it's the Adapter Pattern (see above) applied at the boundary of an entire bounded context.

### Strangler Fig

A way to gradually replace a legacy system without rewriting it all at once (named after the plant that wraps around a tree and gradually replaces it):

1. Put a facade/proxy in front of the old system (often an API Gateway).
2. Implement one piece of functionality in the new system and switch the corresponding routes to it.
3. Repeat until nothing is left in the old system; then turn it off.

Each step is small, verifiable in production and reversible. This is almost always safer than a "big rewrite from scratch", which brings no value for months and is often never finished (see [[soft-skills]] on working with legacy).

### Decorator and Facade (GoF patterns)

- **Decorator (as a design pattern)** — a wrapper that adds behavior to an object without changing its class and with the same interface. For example, a `CachedUserRepository` that implements the same `UserRepository` interface but checks the cache before calling the real repository. Python function decorators (see [[python]]) are a particular language mechanism for the same idea.
- **Facade** — a simple interface to a complex subsystem: for example, `CheckoutService.checkout(cart)` hides the interaction with the cart, warehouse, payments and notifications behind one call.

```python
class CachedUserRepository(UserRepository):  # Decorator: the same interface + caching
    def __init__(self, inner: UserRepository, cache: Cache):
        self.inner = inner
        self.cache = cache

    def get_by_id(self, user_id: int) -> User | None:
        if (cached := self.cache.get(user_id)) is not None:
            return cached
        user = self.inner.get_by_id(user_id)
        self.cache.set(user_id, user)
        return user
```

### Caching as an architectural decision

- **Cache-aside** — the most common pattern: the application first looks in the cache (Redis, see [[database]]); on a miss, it reads from the DB and puts the result in the cache (as in the example above).
- **Invalidation** (removing/updating stale data in the cache) is the main difficulty: when data changes, delete the key from the cache (rather than trying to update it — fewer races), and set a TTL as a safety net.
- **Cache stampede** — a popular key has expired, and hundreds of concurrent requests go to the DB at once to recompute the same value. Solutions: a lock on recomputation (one recomputes, the others wait or get the old value), early refresh before expiration, random TTL jitter.
- A cache is eventual consistency (see [[distributed-systems]]): you need to explicitly decide how stale the data may be for each case. Stock levels when placing an order — can't come from the cache; a product description — can.

### Conway and architecture

**Conway's law**: the architecture of a system mirrors the communication structure of the organization that builds it. The practical consequence: boundaries of services/modules (see Modular Monolith, microservices above) should be drawn so that one team can develop its module with minimal coordination with others. Microservices with one small team often bring all the costs of a distributed system without the organizational benefit.

---

## Multi-tenancy — in detail

A task from the Middle-level practical check: "Implement Multi-tenancy — data isolation between tenants". A **tenant** is a client organization whose data must be fully isolated from other clients of the same SaaS application (SaaS — Software as a Service).

### Three storage models

| Model | Isolation | Cost and operational complexity | When it fits |
|---|---|---|---|
| **Shared DB, shared schema, a `tenant_id` column** | logical (at the query level) | minimal; one schema, one set of migrations | many small tenants (hundreds to millions) |
| **A schema per tenant** (`tenant_42.orders`) | medium | migrations × number of schemas; thousands of schemas in PostgreSQL are already heavy | tens to hundreds of tenants |
| **A separate DB per tenant** | maximal | expensive: infrastructure, connections, migrations of each DB | large clients with requirements for compliance, separate data residency, their own backups |

They're often combined: most clients in the shared schema, large enterprise clients in separate DBs.

### The `tenant_id` model: how not to leak data

The main risk is **forgetting the filter** `WHERE tenant_id = ...` in one query and showing client A the data of client B. This is one of the most serious possible errors in SaaS. Protection is built in several layers:

**1. A filter applied automatically** — in the repository/base query class, rather than manually in each place:

```python
class TenantScopedRepository:
    def __init__(self, session: Session, tenant_id: int):
        self.session = session
        self.tenant_id = tenant_id

    def list_orders(self) -> list[Order]:
        return self.session.scalars(
            select(Order).where(Order.tenant_id == self.tenant_id)  # the filter in one place, not in every handler
        ).all()
```

**2. Row-Level Security (RLS) in PostgreSQL** — a safety net at the level of the DB itself: even if the filter was forgotten in the code, the DB won't return other tenants' rows:

```sql
ALTER TABLE orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE orders FORCE ROW LEVEL SECURITY;  -- apply the policy to the table owner as well

CREATE POLICY tenant_isolation ON orders
    USING (tenant_id = current_setting('app.tenant_id')::bigint);
```

```python
with session.begin():
    session.execute(text("SELECT set_config('app.tenant_id', :tid, true)"), {"tid": str(tenant_id)})
    # true = like SET LOCAL: the value lives only until the end of the CURRENT transaction
    orders = session.scalars(select(Order)).all()  # the DB itself will filter by tenant_id
```

It's important to use precisely a **transaction-scoped** setting (`SET LOCAL` / `set_config(..., true)`): a plain `SET` lives in the connection's session, and with a connection pool / PgBouncer (see [[database]]) it will "stick" to the connection, which will then receive a request from **another** tenant. The application's DB role must not be a superuser (a superuser bypasses RLS).

**3. Constraints and indexes that account for the tenant:**

```sql
CREATE UNIQUE INDEX uq_users_tenant_email ON users (tenant_id, email);  -- email is unique WITHIN a tenant
CREATE INDEX idx_orders_tenant_created ON orders (tenant_id, created_at);  -- tenant_id as the first column
```

### Determining the tenant in a request

Sources: a subdomain (`acme.app.com`), a header, a claim in the JWT (see [[fastapi]]). The rule: **never trust** a tenant identifier sent by the client without checking that the current user really belongs to that tenant — otherwise it's IDOR at the level of an entire organization (see [[security]]). The resolved tenant is conveniently stored in `contextvars` (see [[python]]) for the duration of the request.

### What else is easy to forget

- **Cache keys** must include the tenant: `tenant:42:user:7`, not `user:7` — otherwise one client's data will be served to another from the cache.
- **Background tasks and events** (see [[distributed-systems]]) must carry `tenant_id` explicitly: the HTTP request context isn't carried over there.
- **Noisy neighbor** — one large tenant loads the shared DB and slows down everyone else. Protection: rate limits and quotas per tenant (see [[api]]), separate task queues (bulkhead, see [[distributed-systems]]), moving large clients to separate resources.
- **Isolation tests**: explicitly check that a user of tenant A gets a 404 when requesting a resource of tenant B (see [[testing]]).

---

## An important reminder: architecture is not an end in itself

A Middle doesn't have to introduce Clean Architecture, DDD or CQRS into every project. Developing a small internal CRUD service with simple logic through unnecessary layers of abstraction (Use Cases, Aggregate Roots, separate read/write models) creates **accidental complexity** (complexity artificially added) without a proportionate benefit — extra levels of indirection make the code harder to read and slow down development, bringing no value, since simple CRUD has no complex business rules that need to be isolated.

The criterion a Middle should be guided by when choosing an architecture: **the complexity of the architectural solution should be proportional to the complexity and volatility of the real business rules and organizational requirements (several teams, different scaling rates for parts of the system) of this particular project** — rather than following a "fashionable" pattern by default.
