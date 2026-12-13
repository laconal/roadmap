# 2. Backend Frameworks (FastAPI)

A Middle should not just be able to write `@app.get(...)` endpoints (an endpoint is the API endpoint that handles a specific URL and HTTP method), but understand what happens inside the framework: how the request lifecycle is built at the ASGI level (see below), how DI works internally, where to validate data and handle errors correctly. This is an in-depth version with internals and Middle/Middle+ level nuances. Each special term is explained in parentheses at first use.

## Dependency Injection (DI) — in depth

### How FastAPI builds the dependency tree

When an endpoint is registered, FastAPI uses `inspect.signature()` (Python's built-in mechanism for analyzing a function's signature — its parameters and type annotations — at runtime, "introspection") to analyze the function's signature and recursively build a **dependency tree**: if `get_current_user` depends on `get_db`, and the endpoint depends on `get_current_user`, FastAPI unfolds this into a graph (a structure of nodes and the links between them) and determines the order of resolution (from the "leaves" of the graph — dependencies without dependencies of their own — to the "root", that is, the endpoint itself).

```python
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    ...

def require_admin(user: User = Depends(get_current_user)) -> User:
    ...

@app.get("/admin/stats")
def admin_stats(admin: User = Depends(require_admin)):
    # resolution graph: get_db -> get_current_user -> require_admin -> admin_stats
    ...
```

### Dependency caching within a request

If the same callable dependency (a callable function/class passed to `Depends(...)`) occurs several times in the dependency tree of one request, FastAPI calls it **only once** and caches the result for the duration of processing that particular request (the cache key is the callable itself). This prevents, for example, opening a DB session (a connection to the database for executing queries) twice if both `get_current_user` and another part of the endpoint independently request `get_db`.

```python
@app.get("/report")
def report(
    user: User = Depends(get_current_user),   # uses get_db internally
    db: Session = Depends(get_db),             # the same get_db call as above — returns the cached result
):
    # user and db use one and the same session, not two different ones
    ...
```

To disable the cache for a specific case (for example, when a guaranteed new, separate transaction is needed):

```python
Depends(get_db, use_cache=False)
```

### Sync vs async dependencies

If a dependency is declared as an ordinary `def` (a synchronous function — runs from start to finish without the ability to "yield" control to other code midway), FastAPI runs it in a thread pool (a pool of OS threads, via `anyio.to_thread.run_sync`) so as not to block the event loop (the central dispatcher of asynchronous execution, see [[python]] for details) — exactly as with handlers (request handlers). If a dependency is `async def`, it runs directly in the event loop. Mixing them in one tree is allowed: some dependencies can be sync, others async.

### `Annotated` — the modern way to declare dependencies

```python
from typing import Annotated

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]

@app.get("/users/{user_id}")
def get_user(user_id: int, db: DbSession, user: CurrentUser):
    ...
```

`Annotated` is a standard Python construct for "attaching" additional metadata to a type without changing the type itself. It eliminates repeating `Depends(...)` in every function signature and makes such types reusable, like ordinary type aliases — the currently recommended practice (instead of `db: Session = Depends(get_db)` repeated separately in every endpoint).

### Classes as dependencies

```python
class Pagination:  # pagination — splitting the result into pages
    def __init__(self, page: int = 1, size: int = 20):
        self.offset = (page - 1) * size
        self.limit = size

@app.get("/items")
def list_items(pagination: Pagination = Depends()):
    # FastAPI calls Pagination(page=..., size=...), taking page/size from the request's query parameters
    ...
```

A class as a dependency lets you group several related query/path parameters (parameters from the query string/URL path) into one object with its own validation, without creating a separate wrapper function for it.

### `Security()` and OAuth2 scopes

`Security()` is a specialization of `Depends()` for authentication (verifying the user's identity) that can additionally work with **scopes** (areas of access rights in the OAuth2 protocol — an authorization standard) and correctly reflects this in the auto-generated OpenAPI schema (the API description, see below):

```python
from fastapi.security import OAuth2PasswordBearer, SecurityScopes

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token", scopes={"items:read": "Read items", "items:write": "Write items"})

def get_current_user(security_scopes: SecurityScopes, token: str = Depends(oauth2_scheme)) -> User:
    payload = decode_token(token)
    token_scopes = payload.get("scopes", [])
    for scope in security_scopes.scopes:
        if scope not in token_scopes:
            raise HTTPException(status_code=403, detail="Not enough permissions")
    return fetch_user(payload["sub"])

@app.get("/items")
def list_items(user: User = Security(get_current_user, scopes=["items:read"])):
    ...
```

### Dependency Injection containers vs the built-in `Depends`

FastAPI's built-in DI is tied to the HTTP request (request-scoped — it lives exactly for the processing of one request). For complex applications with application-wide singletons (objects that exist in a single instance for the whole process — configuration, a connection pool, clients for external services), separate DI containers are sometimes used (for example, the `dependency-injector` library), which provide explicit **scopes** (singleton/factory/request-scoped) and lifecycle management (when an object is created and when it is destroyed) outside the context of a single request — a more explicit alternative to storing global dependencies in `app.state` (an object attached to the application that lives for the whole time it runs).

---

## Middleware — in depth

### The ASGI protocol: what middleware actually wraps

**ASGI (Asynchronous Server Gateway Interface)** — the standard by which a web server (for example, Uvicorn) passes requests to a Python application. An ASGI application is an asynchronous callable with the signature `async def app(scope, receive, send)`:
- `scope` — a dictionary with request metadata (method, path, headers, connection type — `http`/`websocket`/`lifespan`).
- `receive` — an asynchronous function for receiving events (the request body, chunks of data in streaming).
- `send` — an asynchronous function for sending response events (headers, body, completion signal).

Middleware in "pure" ASGI form is a wrapper around this trio of functions:

```python
class RawASGIMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            # you can modify scope before calling the next processing layer
            ...
        await self.app(scope, receive, send)
```

### `BaseHTTPMiddleware` and its limitations

FastAPI/Starlette (a lightweight ASGI framework on which FastAPI is built) provides the higher-level `BaseHTTPMiddleware` (`@app.middleware("http")`), which is more convenient to write (`async def middleware(request, call_next)`), but has a known architectural limitation: it **buffers** (accumulates entirely in memory before passing it on) the whole response, which can break streaming responses (`StreamingResponse` — a response sent to the client in chunks as they become ready, rather than all at once) and affects the behavior of `BackgroundTasks` (background tasks, see below) started deeper in the processing stack (in edge cases — rare boundary situations — they may fail to complete correctly when exceptions occur). For high-load or streaming scenarios, it's recommended to write middleware directly at the pure ASGI level.

### Built-in middleware

```python
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

app.add_middleware(CORSMiddleware, allow_origins=["https://example.com"], allow_credentials=True)
app.add_middleware(GZipMiddleware, minimum_size=1000)  # compresses responses larger than 1000 bytes with gzip
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["example.com", "*.example.com"])
```

**CORS (Cross-Origin Resource Sharing)** and preflight requests: for a "non-simple" cross-site request (for example, with the `Content-Type: application/json` header or custom headers), the browser first sends a **preflight** request with the `OPTIONS` method asking "am I allowed to make such a request", and only after a positive answer with the required `Access-Control-Allow-*` headers does it send the real request. `CORSMiddleware` handles this logic automatically — without it, the preflight request gets a `404` (since the `OPTIONS` method isn't explicitly registered on any route), and the browser blocks sending the real request.

### Registration order — the "onion"

```python
app.add_middleware(MiddlewareA)
app.add_middleware(MiddlewareB)
# order of execution on the way in: B -> A -> handler
# order on the way out (for the response): handler -> A -> B
```

The middleware added **last** ends up **outside** all the others (the "onion" — layers wrap each other like the layers of an onion) — this matters when the order of execution is important (for example, middleware measuring request processing time should be the outermost layer so it accounts for the full time, including the work of all other middleware).

---

## Request lifecycle — in depth

### The full path of a request, including infrastructure

1. **Nginx/Load Balancer** (distributes requests among several servers) — terminates (decrypts) TLS (Transport Layer Security — the connection encryption protocol), proxies the request to the backend.
2. **Gunicorn** (optionally, as a process manager) starts several **Uvicorn worker processes**.
3. Each **Uvicorn worker** is a separate operating system process with its own event loop (based on `uvloop` — an event loop implementation written in Cython — a Python extension compiled to C for maximum speed — on top of the `libuv` library, significantly faster than the standard `asyncio` event loop).
4. The ASGI server (Uvicorn) parses HTTP/1.1 or HTTP/2, forms `scope`/`receive`/`send` (see above on ASGI) and passes the request to the application.
5. Passing through the middleware stack → routing (determining which handler to pass the request to, done by Starlette) → dependency resolution → data validation via Pydantic → executing the handler → serialization (converting a Python object to JSON) according to `response_model` → the reverse pass through middleware → sending the response to the client.

### Why several worker processes rather than threads

Each Uvicorn worker is a **separate process** (not a thread within one process), because one process with one event loop can handle a great many concurrent (simultaneously "in progress", though not parallel in the strict sense) I/O-bound (limited by input/output speed rather than computation) requests, but uses only one CPU core for executing the Python code itself (because of the GIL — see [[python]]). That's why a typical production launch uses several processes:

```bash
gunicorn app.main:app -k uvicorn.workers.UvicornWorker -w 4  # 4 processes for 4 CPU cores
```

Each worker **doesn't share memory** with other processes — hence an important consequence: **state in the RAM of one process (a cache in a global variable, a rate limiter on an ordinary in-memory `dict`) won't be shared between workers**. Request A may land in worker 1, and request B from the same client in worker 2, which will have its own independent cache/counter. For state that must be shared by all workers, you need external storage (for example, Redis).

### Graceful shutdown

On receiving the `SIGTERM` signal (the standard OS signal requesting a process to terminate properly; for example, during a deployment/restart), Uvicorn/Gunicorn must properly finish processing requests already in progress before stopping. For this, the `lifespan` code block after `yield` (see below — releasing the connection pool) and the `--timeout-graceful-shutdown` setting (how many seconds to wait for active requests to finish before a forced stop) are useful. Without this, an abrupt stop during active requests causes dropped connections for clients.

---

## Pydantic and validation — in depth

### `model_validator` and the order of validation

```python
from pydantic import BaseModel, model_validator

class DateRange(BaseModel):
    start_date: date
    end_date: date

    @model_validator(mode="after")  # runs AFTER validation of the model's individual fields
    def check_dates(self) -> "DateRange":
        if self.start_date > self.end_date:
            raise ValueError("start_date must be before end_date")
        return self
```

`mode="before"` gives access to the "raw" input data (before type coercion — for example, a string hasn't yet been turned into a `date`) — useful for preprocessing (for example, normalizing a string before parsing). `mode="after"` works with the fully validated model — suitable for checks that depend on several fields at once (as in the example above — cross-field validation, which can't be expressed via a `field_validator` of one individual field).

### `computed_field` — computed fields in serialization

```python
from pydantic import BaseModel, computed_field

class Order(BaseModel):
    price: float
    quantity: int

    @computed_field
    @property
    def total(self) -> float:
        return self.price * self.quantity
```

`total` isn't accepted as input when creating a model object, but ends up in the serialized (converted to JSON) response — convenient for derived values (computed from other fields) that the API must return to the client but not accept from it as input.

### Discriminated Unions — polymorphic schemas

```python
from typing import Literal, Union
from pydantic import BaseModel, Field

class CardPayment(BaseModel):
    type: Literal["card"]
    card_number: str

class PaypalPayment(BaseModel):
    type: Literal["paypal"]
    email: str

class PaymentRequest(BaseModel):
    payment: Union[CardPayment, PaypalPayment] = Field(discriminator="type")
```

The `type` field serves as a "discriminator": Pydantic uses its value to immediately choose the right model for validating the input data, instead of trying the whole `Union` (the union of possible types) in turn (which is slower and can produce ambiguous or wrong errors with structurally similar schemas). This is a key pattern for APIs that accept different "shapes" of one resource (different payment types, different event types in a webhook — an HTTP notification about an event sent by one service to another).

### Strict vs lax mode

By default, Pydantic v2 in "lax" mode performs reasonable type coercions (for example, the string `"123"` automatically becomes `int(123)` for an `int` field). In `strict` mode such coercions are forbidden:

```python
class StrictModel(BaseModel):
    model_config = {"strict": True}
    age: int

StrictModel(age="25")  # ValidationError in strict mode, although in lax mode it would work without an error
```

Strict mode is useful for internal APIs between trusted services, where implicit type coercions can mask serialization errors on the sender's side.

### `pydantic-settings` — application configuration

```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    database_url: str
    redis_url: str
    debug: bool = False

    model_config = {"env_file": ".env"}

settings = Settings()  # automatically reads environment variables / the .env file with type validation
```

Gives configuration validation right at application startup (if a required environment variable is missing, the application won't start, with a clear error right away, rather than crashing in the middle of processing some request at an arbitrary moment later).

### Why Pydantic v2 is faster

Pydantic v2 rewrote its core validation engine in Rust (`pydantic-core`), leaving the Python layer only a "thin" API wrapper (the interface for use from code). This gives a 5–50× performance gain compared to v1 on typical validation/serialization operations — which is significant, given that in FastAPI Pydantic runs on **every** request (validating incoming data + serializing the outgoing response).

---

## Exception handlers — in depth

### The order of handler resolution

FastAPI looks for a handler for a raised exception first by its exact class, and if it doesn't find one, it goes up the inheritance hierarchy (from the specific class to its parents) to the first registered ancestor:

```python
@app.exception_handler(AppError)        # a general handler for ALL subclasses of AppError
async def app_error_handler(request, exc): ...

@app.exception_handler(NotFoundError)   # more specific — overrides the general one specifically for NotFoundError
async def not_found_handler(request, exc): ...
```

If a `NotFoundError(AppError)` exception is raised, `not_found_handler` fires, as the more specific registered handler; other `AppError` subclasses that have no separate handler of their own go to the general `app_error_handler`.

### Overriding the standard handlers

```python
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler

@app.exception_handler(RequestValidationError)
async def custom_validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"error": "validation_failed", "fields": exc.errors()},
    )
```

Useful for bringing the error format to a single API contract — for example, to the [RFC 9457 Problem Details](https://www.rfc-editor.org/rfc/rfc9457) standard (which in 2023 replaced the older RFC 7807) (a formalized structure for describing errors with the fields `type`, `title`, `status`, `detail`), so that all endpoints return errors in the same format, regardless of whether it's a Pydantic validation error, a domain (business-level) error, or an uncaught exception anywhere in the code.

---

## Background Tasks — in depth

### The risks of sharing request resources

```python
@app.post("/orders")
def create_order(order: OrderCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    create_order_in_db(db, order)
    background_tasks.add_task(send_confirmation_email, db, order.id)  # dangerous: the request's db session is passed in
    return {"status": "created"}
```

**The problem**: the DB session from `Depends(get_db)` is closed right after the response is formed (in the dependency's own `finally` block), while `BackgroundTasks` run **after** the response is sent to the client — so by the time the background task actually runs, the session may already be closed, and trying to use it inside `send_confirmation_email` will cause an error. The correct approach is to open a separate, new DB session for the background task inside the task function itself, rather than passing the original request's session into it.

### When BackgroundTasks aren't enough

`BackgroundTasks` don't survive:
- A restart/crash of the worker process before the task completes — the task is simply lost without any log of it or a retry.
- Horizontal scaling — the task always runs in the same process that accepted the original HTTP request; it can't be "handed out" to a separate pool of specialized workers.

For critical operations (payment processing, sending important notifications where loss is unacceptable), you need a full-fledged task queue with persistence — saving the task to disk/external storage (Celery/RQ/Temporal, see the section on message brokers) — there the task is physically stored in the broker (Redis/RabbitMQ) and survives a worker restart, plus it supports retries with backoff (a gradually increasing pause between attempts).

---

## Lifespan events — in depth

### Composing several lifespan blocks

For large applications with several independent resources, it's convenient to split `lifespan` into separate context managers (see [[python]]) and combine them:

```python
from contextlib import asynccontextmanager, AsyncExitStack

@asynccontextmanager
async def db_lifespan(app: FastAPI):
    app.state.db_pool = await create_db_pool()
    yield
    await app.state.db_pool.close()

@asynccontextmanager
async def redis_lifespan(app: FastAPI):
    app.state.redis = await create_redis_client()
    yield
    await app.state.redis.close()

@asynccontextmanager
async def combined_lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:  # AsyncExitStack — the asynchronous version of ExitStack (see [[python]])
        await stack.enter_async_context(db_lifespan(app))
        await stack.enter_async_context(redis_lifespan(app))
        yield

app = FastAPI(lifespan=combined_lifespan)
```

This gives modularity: resources are initialized and released independently of each other, and the order of release is strictly the reverse of the order of initialization (as with nested `with` statements), which matters if one resource logically depends on another.

### Accessing lifespan resources from requests

```python
@app.get("/health")
async def health(request: Request):
    pool = request.app.state.db_pool  # access to a resource created earlier in lifespan
    ...
```

Resources created in `lifespan` live in `app.state` (a state store attached to the application object for the whole time it runs) and are accessible from any handler via `request.app.state`, without requiring another `Depends` to create them (unlike per-request resources, such as a DB session).

---

## Authentication and Authorization — in depth

A reminder of the difference: **authentication** answers the question "who are you?" (verifying identity), **authorization** — "what are you allowed to do?" (checking the permissions of an already identified user).

### Access + Refresh tokens

A short-lived access token (usually 15–30 minutes of life) reduces the risk if it leaks, while a long-lived refresh token (days/weeks of life) is used only to obtain a new access token and isn't sent with every ordinary API request:

```python
def create_access_token(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=30)  # not utcnow() — deprecated since Python 3.12, see [[python]]
    return jwt.encode({"sub": str(user_id), "exp": expire, "type": "access"}, SECRET_KEY, algorithm="HS256")

def create_refresh_token(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=30)
    return jwt.encode({"sub": str(user_id), "exp": expire, "type": "refresh"}, SECRET_KEY, algorithm="HS256")

@app.post("/token/refresh")
def refresh_token(refresh_token: str):
    payload = jwt.decode(refresh_token, SECRET_KEY, algorithms=["HS256"])
    if payload.get("type") != "refresh":
        raise HTTPException(401, "Invalid token type")
    return {"access_token": create_access_token(payload["sub"])}
```

`jwt` here is **JWT (JSON Web Token)**, a compact, self-contained token format: the token itself already encodes the data (the `payload`) and a digital signature by which the server can verify that the token hasn't been forged, without querying the DB on every request.

### Revocation

JWT is **stateless** by nature (it doesn't store state on the server) — the server doesn't keep a list of issued tokens, so it's impossible to directly "revoke" a particular token before it expires. Common patterns:
- **A blacklist in Redis**: on logout/compromise, the token's identifier (the `jti` claim — "JWT ID", a unique identifier encoded in the token itself) is added to Redis with a TTL (the entry's lifetime) equal to the token's remaining lifetime; each request additionally checks whether the token is blacklisted (this brings back a stateful check — with a call to external storage — but only for the relatively rare revocation cases).
- **A short access token + refresh rotation**: on each access token refresh, the old refresh token is invalidated (marked as invalid) and a new one is issued (refresh token rotation) — if a stolen refresh token was used by an attacker, this is detected on an attempt to reuse a token that the legitimate user has already invalidated.

### Password hashing

```python
from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")

hashed = pwd_context.hash("user_password")
pwd_context.verify("user_password", hashed)  # True
```

**Hashing** — a one-way (irreversible) transformation of a password into a fixed-length string from which the original password can't be recovered. **Argon2** (the winner of the open Password Hashing Competition) or **bcrypt** are mandatory instead of fast hash functions (`md5`, `sha256`) for passwords: they are deliberately designed to be slow and memory-hungry, which makes brute-force attacks (trying all possible password variants) economically unviable. Never store passwords in plain text or with reversible encryption — only a one-way hash with a "salt" (a random addition to the password before hashing, built into the Argon2/bcrypt algorithm itself; it protects against attacks using precomputed hash tables).

### RBAC vs ABAC — implementation patterns

**RBAC (Role-Based Access Control)** — permissions are determined by the user's role:

```python
class Role(str, Enum):
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"

ROLE_PERMISSIONS = {
    Role.ADMIN: {"users:read", "users:write", "users:delete"},
    Role.EDITOR: {"users:read", "users:write"},
    Role.VIEWER: {"users:read"},
}

def require_permission(permission: str):
    def checker(user: User = Depends(get_current_user)) -> User:
        if permission not in ROLE_PERMISSIONS.get(user.role, set()):
            raise HTTPException(403, "Forbidden")
        return user
    return checker

@app.delete("/users/{user_id}")
def delete_user(user_id: int, user: User = Depends(require_permission("users:delete"))):
    ...
```

**ABAC (Attribute-Based Access Control)** — permissions depend on attributes of the user, the resource and the request context (not only the role), for example: "an editor can edit a document only if they are the author of that document, and only during working hours":

```python
def can_edit_document(user: User, document: Document) -> bool:
    return document.owner_id == user.id or user.role == Role.ADMIN

@app.put("/documents/{doc_id}")
def update_document(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    document = db.get(Document, doc_id)
    if not can_edit_document(user, document):
        raise HTTPException(403, "Forbidden")
    ...
```

RBAC is easier to maintain for typical, fixed access levels; ABAC is more flexible but harder to test and explain (the rules grow combinatorially as new attributes are added). In practice, a hybrid is often used: roles for the basic permission structure + targeted ABAC checks of ownership of a specific resource on top.

---

## Working with asynchronous handlers — in depth

### The thread pool for synchronous handlers

```python
@app.get("/sync-endpoint")
def sync_endpoint():
    result = blocking_call()  # runs in the thread pool via anyio.to_thread.run_sync
    return result
```

The default thread pool size is limited (via `anyio`'s `CapacityLimiter`, usually up to 40 threads at once). If there are many synchronous endpoints with slow blocking calls and they run concurrently more often than the pool size allows, requests will **queue up** waiting for a free thread, increasing response time (latency), even if the event loop itself isn't overloaded. This is an important point when diagnosing "inexplicable" delays in production.

### Explicitly moving blocking code to a thread

```python
import asyncio

@app.get("/mixed")
async def mixed_endpoint():
    result = await asyncio.to_thread(cpu_or_blocking_function, arg)
    return result
```

Used when most of the endpoint is asynchronous (for example, asynchronous DB queries), but one particular call is synchronous and blocking (for example, an old library without an async version) — we move just that call to a separate thread, without turning the whole handler into a synchronous one.

### Antipattern: synchronous blocking code inside `async def`

```python
@app.get("/bad-endpoint")
async def bad_endpoint():
    time.sleep(2)  # blocks the WHOLE event loop — ALL other requests of this worker hang for 2 seconds
    return {"status": "ok"}
```

This is one of the most common mistakes made by developers moving from synchronous frameworks to FastAPI — `async def` doesn't automatically make code non-blocking by itself; ensuring non-blocking behavior is the responsibility of the developer, who must use async-compatible libraries inside the handler.

---

## OpenAPI (the REST API description standard) and documentation — in depth

### Configuring the security scheme

```python
from fastapi.security import HTTPBearer

bearer_scheme = HTTPBearer()

@app.get("/protected", dependencies=[Depends(bearer_scheme)])
def protected_route():
    ...
```

This not only adds a check of the `Authorization` header at the code level, but also registers the corresponding security scheme in the auto-generated OpenAPI schema, which makes an "Authorize" button appear in Swagger UI (the built-in interactive API documentation interface available at `/docs`), letting you test protected endpoints right from the browser.

### Customizing `operationId` and excluding from the schema

```python
@app.get("/internal/debug", include_in_schema=False)  # won't appear in the OpenAPI schema at all
def debug_endpoint():
    ...

@app.get("/users/{user_id}", operation_id="getUserById")  # controlling the name for client SDK generation
def get_user(user_id: int):
    ...
```

`operation_id` matters when auto-generating client SDKs (software development kits — ready-made client code for working with the API, for example via `openapi-generator` or `orval` for TypeScript) — by default FastAPI generates it from the function name and path, which can lead to non-obvious method names in the generated client.

### API versioning via tags and prefixes

```python
v1_router = APIRouter(prefix="/api/v1", tags=["v1"])
v2_router = APIRouter(prefix="/api/v2", tags=["v2"])

app.include_router(v1_router)
app.include_router(v2_router)
```

Explicit versioning in the URL path is the most common approach and the simplest for clients (unlike versioning via the `Accept` header, which is less visible and harder to debug), although it requires supporting several versions of schemas/handlers simultaneously during the transition period.

---

## Organizing the application into layers — in depth

### Unit of Work — an explicit implementation of the transaction boundary

```python
class UnitOfWork:
    def __init__(self, session_factory):
        self.session_factory = session_factory

    def __enter__(self):
        self.session = self.session_factory()
        self.users = UserRepository(self.session)
        self.orders = OrderRepository(self.session)
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is not None:
            self.session.rollback()
        else:
            self.session.commit()
        self.session.close()

# In the service:
class OrderService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]):
        self.uow_factory = uow_factory

    def place_order(self, user_id: int, items: list[OrderItem]) -> Order:
        with self.uow_factory() as uow:
            user = uow.users.get_by_id(user_id)
            order = Order.create(user, items)
            uow.orders.add(order)
            # the commit happens automatically on leaving the with block if there were no exceptions
            return order
```

**Unit of Work** (see [[database]] for details) guarantees that several operations with different repositories (a repository is the layer responsible for data access for a particular entity; for example, debiting funds + creating an order) happen within one transaction and either all commit together or all roll back together on an error — the pattern is especially important when one business operation affects several entities/tables at once.

### Testing by layer

```python
# A unit test of the service — the repository is mocked (replaced with a test "stub"), no real DB
def test_place_order_raises_when_user_not_found():
    mock_uow = Mock(spec=UnitOfWork)
    mock_uow.users.get_by_id.return_value = None
    service = OrderService(uow_factory=lambda: mock_uow)
    with pytest.raises(UserNotFoundError):
        service.place_order(user_id=999, items=[])

# An integration test of the repository — a real test DB (for example, via testcontainers — a library that brings up a real DB in a Docker container for the test)
def test_user_repository_get_by_id(test_db_session):
    repo = UserRepository(test_db_session)
    user = repo.get_by_id(1)
    assert user is not None
```

This separation gives fast unit tests of business logic (without bringing up a real DB — milliseconds per test) and separate, slower integration tests that check specifically the correctness of SQL queries and ORM mapping — there's no need to run the whole stack to check one isolated business rule.

### DI containers on top of FastAPI's `Depends`

For complex applications with many services/repositories, some teams use dedicated DI libraries (`dependency-injector`) instead of manually writing long chains of `Depends(get_x)` — this gives an explicit separation into `Singleton`/`Factory`/`Resource` providers (different strategies for creating objects and managing their lifecycle) and more predictable lifecycle management outside the context of a single request, although for most medium-sized projects the built-in `Depends` is quite sufficient, and you shouldn't add an extra abstraction without a clear need.

---

## Additionally: what else a Middle should know

### File uploads

```python
from fastapi import UploadFile

@app.post("/avatars")
async def upload_avatar(file: UploadFile):
    content = await file.read(1024)  # read in chunks, not the whole file at once
    ...
```

`UploadFile` is built on `SpooledTemporaryFile` (a temporary file that keeps data in memory up to a size threshold and then "spills" it to disk) — large files don't occupy all the RAM. But FastAPI itself doesn't set a maximum upload size — that's done at the Nginx level (`client_max_body_size`, see [[devops]]) or with an explicit check. Check the file type by its content (magic bytes — a signature at the beginning of the file), not by the extension or the client's `Content-Type` — those are easy to forge (see [[security]]).

### Streaming responses

```python
from fastapi.responses import StreamingResponse

@app.get("/reports/export")
async def export_report():
    async def generate_csv():
        yield "id,total\n"
        async for row in fetch_orders_stream():  # an asynchronous generator, see [[python]]
            yield f"{row.id},{row.total}\n"
    return StreamingResponse(generate_csv(), media_type="text/csv")
```

For large exports, send data in chunks as it's read from the DB, rather than assembling the whole result in memory. For ready-made files on disk — `FileResponse`.

### Asynchronous testing

```python
import httpx
import pytest

@pytest.mark.asyncio
async def test_get_user():
    transport = httpx.ASGITransport(app=app)  # requests go directly to the ASGI application, without a real network
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/users/1")
    assert response.status_code == 200
```

`TestClient` is synchronous and convenient for most tests (lifespan runs when it's used as `with TestClient(app) as client:`). `httpx.AsyncClient` is needed when the test itself must be asynchronous (for example, it works concurrently with an async DB session). Important: `ASGITransport` **doesn't run lifespan** — for that, `asgi-lifespan` (`LifespanManager`) is used.

### Router-level dependencies

```python
admin_router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])
```

The check applies to **all** endpoints of the router — you can't accidentally forget it on a new endpoint (a common cause of Broken Access Control, see [[security]]).

### Library freshness

Many FastAPI tutorials are out of date when it comes to security:
- `python-jose` is rarely updated — for JWT, the FastAPI documentation now uses **PyJWT**.
- `passlib` hasn't been updated since 2020 and emits warnings on new Python versions — **pwdlib** or **argon2-cffi** / **bcrypt** directly are used instead.

The habit of checking whether a library is alive (the date of the latest release, open issues) before adding it to a project is part of Middle maturity (see [[security]] on supply chain).

### PATCH: partial update

```python
class UserPatch(BaseModel):
    name: str | None = None
    bio: str | None = None

@app.patch("/users/{user_id}")
def patch_user(user_id: int, data: UserPatch, db: DbSession):
    user = db.get(User, user_id)
    updates = data.model_dump(exclude_unset=True)  # only the fields the client ACTUALLY sent
    for field, value in updates.items():
        setattr(user, field, value)
```

The key subtlety is distinguishing "the field wasn't sent" (don't touch it) from "`null` was sent" (clear the value). `model_dump()` without `exclude_unset=True` returns `None` for all fields that weren't passed — and PATCH turns into "wipe everything that wasn't sent".

### Request ID via middleware and contextvars

```python
import uuid
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    request_id_var.set(request_id)   # available anywhere during processing of this request (see [[python]] on contextvars)
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response
```

Then a logging filter adds `request_id_var.get()` to every log record — and all logs of one request are found with a single search (see [[devops]] on correlation ID).

### Settings as a dependency

```python
from functools import lru_cache

@lru_cache  # Settings is created once, not on every request
def get_settings() -> Settings:
    return Settings()

@app.get("/info")
def info(settings: Annotated[Settings, Depends(get_settings)]):
    return {"debug": settings.debug}
```

Unlike a global module-level variable `settings = Settings()`, such a dependency can be overridden in tests via `dependency_overrides` (see above), rather than requiring environment variables at import time.

### WebSocket authentication

The browser WebSocket API **doesn't allow** adding an `Authorization` header when connecting. Options: a cookie (sent automatically — then you need to check the `Origin` header, otherwise a CSRF analog for WebSocket is possible), a short-lived one-time token in a query parameter (not a long-lived access token — the URL ends up in proxy logs), or a token as the first message after connecting. Check **before** `websocket.accept()`; on failure, close with code `1008` (policy violation).

A detailed look at the Django ecosystem is in [[django]].

---

## Alternative frameworks: Django/DRF, Flask — in depth

### Django ORM vs SQLAlchemy — an architectural difference

The Django ORM implements the **Active Record** pattern (the model itself knows how to save itself: `user.save()`), whereas SQLAlchemy is by default closer to the **Data Mapper** pattern (the model is just data, and a separate `Session` object is responsible for persistence, that is, saving: `session.add(user); session.commit()`). Data Mapper gives a cleaner separation of the domain (business logic) from persistence (the model isn't tied directly to the way it's stored in the DB), which fits better with Clean/Hexagonal Architecture (architectural approaches, see the next section "Architecture"), but requires more boilerplate code (repetitive "glue" code) for simple CRUD operations, where Django's Active Record conciseness is more convenient.

### ASGI support in Django

Since Django 3.1+, Django supports ASGI (see above) and async views (asynchronous handlers), but the ecosystem (many third-party packages, some methods of the Django ORM itself) is still partly synchronous — a full-fledged asynchronous Django ORM (methods `aget`, `acreate` etc., with the "a" prefix for "async") appeared later and hasn't yet reached the same maturity as the asynchronous FastAPI stack + SQLAlchemy 2.x async + `asyncpg` (an asynchronous PostgreSQL driver).

### When Flask is still justified

Flask remains a good choice for very simple services (a handler for a single webhook, a small internal tool), where the overhead of FastAPI's Pydantic schema/DI structure isn't justified, or when the team already has a large ecosystem of Flask extensions and established patterns for working with it. For a new backend service with non-trivial business logic and performance/auto-documentation requirements, FastAPI is almost always preferable as of 2026.
