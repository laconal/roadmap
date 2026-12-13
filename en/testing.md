# 7. Testing

A Middle should ensure the quality of their own code on their own — not relying only on manual checks or QA engineers. Each special term is explained in parentheses at first use.

## Unit Testing

Checks the behavior of one minimal unit of code (a function, method, class) **in isolation** from its real dependencies — external dependencies (DB, HTTP clients, other services) are replaced with test stand-ins (see Mocking below).

```python
def calculate_discount(total: float, is_premium: bool) -> float:
    if is_premium and total > 100:
        return total * 0.9
    return total

def test_premium_discount_applied_above_threshold():
    result = calculate_discount(total=150, is_premium=True)
    assert result == 135

def test_no_discount_for_non_premium():
    result = calculate_discount(total=150, is_premium=False)
    assert result == 150
```

Signs of a good unit test: runs in milliseconds (doesn't touch the network/disk/DB), is deterministic (the same result on every run regardless of external factors), checks one specific behavior (the test name should explicitly describe this behavior — `test_premium_discount_applied_above_threshold`, not `test_discount`).

## Integration Testing

Checks that several real components work correctly **together** — unlike a unit test, here dependencies (DB, external API) are not replaced with stand-ins; real instances (or ones as close to real as possible) are used.

```python
def test_user_repository_saves_and_retrieves_user(test_db_session):
    repo = UserRepository(test_db_session)  # a REAL test DB, not a mock
    user = User(name="Alex", email="alex@example.com")
    repo.add(user)
    test_db_session.commit()

    retrieved = repo.get_by_id(user.id)
    assert retrieved.email == "alex@example.com"
```

**The roadmap's example**: testing a `Repository` against real PostgreSQL is Integration Testing (it checks that the SQL queries and ORM mapping — see [[database]] — actually work with a real DB); testing a `Service`'s business rules with a mocked `Repository` is Unit Testing (only the service logic is checked, without depending on how the DB actually works).

## E2E Testing (End-to-End)

Checks the whole system from the end user's point of view — through real HTTP requests to a fully deployed application (or the most complete copy of it), often including a real browser for the web interface (via tools like Playwright/Selenium).

```python
def test_user_registration_flow(client: TestClient):
    response = client.post("/register", json={"email": "new@example.com", "password": "secure123"})
    assert response.status_code == 201

    login_response = client.post("/login", json={"email": "new@example.com", "password": "secure123"})
    assert login_response.status_code == 200
    assert "access_token" in login_response.json()
```

E2E tests are the slowest and most fragile (flaky — a test can randomly fail not because of a real bug but because of timings, network delays, execution order) of the three levels, so there should be few of them — only for critical user scenarios (the golden path: registration, checkout, payment), not for every edge case (those should be checked by unit tests).

### The testing pyramid

```
        /\
       /E2E\          — few, slow, expensive to maintain
      /------\
     /Integr. \       — a moderate number
    /----------\
   / Unit tests \     — many, fast, cheap
  /--------------\
```

The rule: most tests should be unit tests (fast, cheap to write and maintain), integration tests should be noticeably fewer, and E2E — a minimum covering only critical scenarios. Inverting this pyramid (many slow E2E tests and few unit tests) is a common antipattern that drastically slows CI (Continuous Integration — see [[devops]]) and makes it harder to diagnose why a test failed.

## Mocking and Fixtures

**Mock** — an object that imitates the behavior of a real dependency in a test, letting you control what it returns and check how and how many times it was called:

```python
from unittest.mock import Mock, patch

def test_order_service_sends_notification_after_creation():
    mock_notifier = Mock()
    service = OrderService(notifier=mock_notifier)

    service.create_order(user_id=1, items=[...])

    mock_notifier.send.assert_called_once()  # check that the method was called exactly once
```

`patch` — temporarily replaces an object/function in a module with a mock, effective only within the test:

```python
@patch("app.services.order_service.send_email")
def test_order_creation_triggers_email(mock_send_email):
    create_order(...)
    mock_send_email.assert_called_once_with(user_id=1)
```

**An important boundary for using mocks**: mock *external* dependencies (network calls, DB, time — `datetime.now()`), not the internal logic of the code under test itself — excessive mocking of internal implementation details makes a test fragile: it starts breaking on any refactoring of the code's internal structure, even if the observable behavior hasn't changed (a test should check *behavior*, not *implementation*).

**Fixture** — reusable code for preparing the test environment/data, executed before (and optionally after) a test:

```python
import pytest

@pytest.fixture
def sample_user():
    return User(name="Alex", email="alex@example.com")

@pytest.fixture
def db_session():
    session = create_test_session()
    yield session  # code after yield runs after the test — cleanup (like a context manager's __exit__)
    session.rollback()
    session.close()

def test_something(sample_user, db_session):  # pytest automatically injects fixtures by parameter name
    ...
```

## Dependency overrides

In FastAPI (see [[fastapi]]), testing endpoints that use `Depends` is simplified by a mechanism for swapping dependencies for test ones without changing the application code itself:

```python
app.dependency_overrides[get_db] = lambda: test_db_session
app.dependency_overrides[get_current_user] = lambda: fake_admin_user

client = TestClient(app)
response = client.get("/admin/stats")  # the endpoint gets test_db_session and fake_admin_user instead of the real ones
```

This makes it possible to test the HTTP layer (routing, validation, response serialization) without bringing up real infrastructure (DB, authentication system) for each test.

## Test database and Testcontainers

Integration tests of repositories/ORM code (see [[database]]) need a real DB, but using the production DB for tests is unacceptable (risk of damaging real data, tests interfering with each other when run in parallel). Options:

- **A separate test DB** with its own schema, cleaned before/after each test (via a transaction with `ROLLBACK` at the end of the test, see [[database]] on transactions — a fast way to "undo" all of a test's changes).
- **In-memory SQLite** — fast, but doesn't fully match PostgreSQL's behavior (different SQL dialects, different constraint behavior) — the risk is that a test passes on SQLite but the real code breaks on PostgreSQL in production.
- **Testcontainers** — a library that brings up a **real** PostgreSQL (or another DB) in a Docker container (see [[devops]]) right before running the tests and destroys it afterward — gives DB behavior as close to production as possible at an acceptable speed (the container starts in seconds):

```python
from testcontainers.postgres import PostgresContainer

@pytest.fixture(scope="session")
def postgres_container():
    with PostgresContainer("postgres:16") as container:
        yield container

@pytest.fixture
def db_session(postgres_container):
    engine = create_engine(postgres_container.get_connection_url())
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
```

## Pytest

The de facto standard testing framework in the Python ecosystem. Key features besides fixtures (see above):

```python
import pytest

@pytest.mark.parametrize("total,is_premium,expected", [
    (150, True, 135),
    (150, False, 150),
    (50, True, 50),
])
def test_discount_calculation(total, is_premium, expected):  # one test run with different data sets
    assert calculate_discount(total, is_premium) == expected

def test_raises_on_invalid_input():
    with pytest.raises(ValueError):  # check that the code raises the expected exception
        calculate_discount(total=-10, is_premium=True)

@pytest.mark.asyncio  # marker for asynchronous tests (requires pytest-asyncio)
async def test_async_function():
    result = await fetch_data()
    assert result is not None
```

`parametrize` — avoids duplicating the same test structure for different inputs (a consequence of DRY, see [[architecture]]).

## Code coverage

A metric showing what fraction of lines/branches of code was executed by at least one test:

```bash
pytest --cov=app --cov-report=html
```

**An important caveat**: a high coverage percentage (for example, 95%) doesn't guarantee the absence of bugs — coverage only measures that a line of code was *executed*, not that its behavior was *meaningfully checked* (a test can execute a line but contain no meaningful `assert` verifying its correctness). Chasing 100% coverage often leads to writing trivial, low-value tests (for example, tests of auto-generated getters/setters) instead of meaningful tests of critical business logic. A reasonable approach is high coverage for core business logic, with lower coverage acceptable for simple "glue code" with minimal logic.

## Regression testing

Not a separate kind of test but a practice: after fixing a specific bug, write a test that reproduces exactly this bug and add it to the permanent test suite — so the same bug doesn't quietly "come back" with future code changes (a regression — the return of an already fixed problem). The entire suite of unit/integration tests run before each release/in CI essentially performs regression testing — it protects against unintentionally breaking already working functionality when new code is added.

---

## Additionally: what else a Middle should know

### Test doubles — precise terminology

"Mock" is often used as a general word, but the literature distinguishes five kinds:
- **Dummy** — passed only to fill a parameter, never used.
- **Stub** — returns predefined answers (`repo.get_by_id.return_value = user`). We check the **state/result** of the code under test.
- **Spy** — a stub that additionally records how it was called.
- **Mock** — an object with expectations about calls; the test checks **interaction** (`assert_called_once_with(...)`).
- **Fake** — a working but simplified implementation: for example, a repository backed by an ordinary in-memory `dict` instead of PostgreSQL.

```python
class FakeUserRepository:  # fake: real behavior without a DB
    def __init__(self):
        self._users: dict[int, User] = {}

    def add(self, user: User) -> None:
        self._users[user.id] = user

    def get_by_id(self, user_id: int) -> User | None:
        return self._users.get(user_id)
```

Fakes often give more robust tests than mocks: the test checks the result, not the exact sequence of calls, so it doesn't break on refactoring. They work especially well with the Repository pattern (see [[architecture]]).

### Property-based testing

Instead of manually inventing examples, we describe a **property** that must hold for any input, and the library generates hundreds of random (including awkward — empty strings, huge numbers, unicode) examples:

```python
from hypothesis import given, strategies as st

@given(st.lists(st.integers()))
def test_sort_is_idempotent(xs):
    assert sorted(sorted(xs)) == sorted(xs)

@given(st.text())
def test_encode_decode_roundtrip(s):
    assert decode(encode(s)) == s  # "round trip" — a classic property for serialization
```

If a test fails, Hypothesis **minimizes** (shrinking) the example to the simplest one on which the error reproduces. Excellent at finding edge cases in parsers, serialization, money/date calculations.

### Contract testing

In microservices (see [[architecture]]), "bring up all services at once" integration tests are slow and fragile. **Contract tests** check that an API provider service meets the expectations of specific consumers:
- **Pact** — consumer-driven contracts: the consumer describes which requests it makes and which responses it expects; the provider checks in its CI that it satisfies all of its consumers' contracts.
- **Schemathesis** — generates thousands of requests based on the OpenAPI schema (see [[fastapi]]) and checks that the API doesn't fail with 500 and responds according to its own schema. Finds unhandled errors on edge-case data almost for free.

### Load testing

Checking the system's behavior under load — before real users create it:

```python
# locustfile.py
from locust import HttpUser, task, between

class ApiUser(HttpUser):
    wait_time = between(1, 3)

    @task(3)  # weight: this scenario runs 3 times as often
    def list_orders(self):
        self.client.get("/orders")

    @task
    def create_order(self):
        self.client.post("/orders", json={"items": [{"product_id": 1, "quantity": 2}]})
```

Tools: **Locust** (scenarios in Python), **k6** (in JavaScript). Look at latency **percentiles** (p95, p99 — the time within which 95%/99% of requests were processed), not the average: an average of 100 ms can hide that every hundredth user waits 5 seconds. Test on an environment close to production in data and resources — everything is fast on an empty DB.

### Flaky tests

A test that sometimes passes and sometimes fails without code changes. It's dangerous because the team gets used to rerunning CI and stops trusting tests altogether. Common causes and fixes:
- **Time** (`datetime.now()`, time zones, "the test fails after midnight") — freeze time with `time-machine`/`freezegun`.
- **Shared state between tests** (global variables, an uncleaned DB) — isolation via a transaction with rollback (see above), running in random order (`pytest-randomly`) to reveal dependencies between tests.
- **Asynchrony and `sleep`** ("let's wait 1 second for the task to complete") — wait for a specific condition with a timeout rather than a fixed time.
- **Real network/external services** — replace with fakes/stubs or Testcontainers (see above).

To speed up a large test suite — parallel execution via `pytest-xdist` (`pytest -n auto`), which additionally reveals tests that depend on shared state.

### TDD (Test-Driven Development)

The **Red → Green → Refactor** cycle: first write a failing test for the desired behavior (red), then the minimal code to make the test pass (green), then improve the code while keeping the tests green (refactor). A Middle doesn't have to work strictly by TDD, but the technique is especially useful when fixing bugs (first a test reproducing the bug — see regression testing above) and when implementing clearly specified logic (calculations, validation rules). A side effect of TDD is that code ends up testable "by construction", with explicit dependencies (see [[architecture]] on Dependency Inversion).

### pytest fixtures: scope and conftest.py

```python
# tests/conftest.py — fixtures from here are automatically available to all tests in the directory and subdirectories
import pytest

@pytest.fixture(scope="session")   # created ONCE for the whole test run
def engine(postgres_container):
    engine = create_engine(postgres_container.get_connection_url())
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()

@pytest.fixture                   # scope="function" by default — a new one for each test
def db_session(engine):
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)
    yield session
    session.close()
    transaction.rollback()        # everything the test did is rolled back — the next test sees a clean DB
    connection.close()
```

Scope: `function` (default) → `class` → `module` → `session`. Expensive resources (a DB container, an engine) get a wide scope, and mutable state (session, data) a narrow one, so tests don't affect each other. `autouse=True` — the fixture is applied to all tests automatically (convenient, for example, for freezing time, but don't overuse it — it's implicit behavior).

### Test data factories

Instead of manually filling in 15 required model fields in every test:

```python
import factory

class UserFactory(factory.Factory):  # factory_boy
    class Meta:
        model = User
    email = factory.Sequence(lambda n: f"user{n}@example.com")  # unique values
    name = factory.Faker("name")
    is_active = True

def test_inactive_user_cannot_login():
    user = UserFactory(is_active=False)   # specify only what matters for THIS test
    ...
```

The test explicitly shows which data is essential for the behavior being checked, and model changes (a new required field) are fixed in one place — the factory. An alternative for Pydantic/dataclasses is `polyfactory`.

### Testing strategy for a layered application

How to distribute tests across layers (see [[fastapi]] on layers, [[architecture]]):
- **Domain logic and services** — the most unit tests: rules, calculations, state transitions, edge cases. With fake repositories.
- **Repositories** — integration tests with real PostgreSQL (Testcontainers): check SQL, constraints, mapping.
- **API layer** — a few tests per endpoint via `TestClient`: response codes, validation, serialization, and necessarily **negative scenarios**: no token → 401, someone else's resource → 403/404, invalid data → 422. Access control tests are protection against Broken Access Control (see [[security]]).
- **E2E** — a few key user scenarios.

### Testing background tasks

It's better to keep the task body in an ordinary function/service and test it directly, leaving the Celery task as a thin wrapper. The `task_always_eager` mode (run tasks synchronously, without a broker) is convenient but hides real problems: argument serialization, redeliveries, execution order. For critical tasks, explicitly test idempotency: call the task twice with the same argument and check that there's a single effect.

### Mutation testing

The answer to the question "coverage is 90%, but are the tests any good?" (see code coverage above). A tool (`mutmut`) makes small changes to the code — "mutants" (`>` → `>=`, `+` → `-`, deleting a line) — and runs the tests. If the tests **didn't fail** on a mutant, this piece of behavior is effectively not being checked. It's slow, so it's run selectively — for critical business logic (money, access rights).
