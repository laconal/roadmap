# 5. API and Integrations

A Middle should be able to design APIs that are convenient for other developers to use — both within the team and for external consumers. Each special term is explained in parentheses at first use.

## REST API conventions

**REST (Representational State Transfer)** — an architectural style of API where each resource (an entity, for example a "user" or an "order") is identified by a URL, and interaction with it happens through standard HTTP methods.

```
GET    /users          — list of users
GET    /users/42       — a specific user
POST   /users          — create a user
PUT    /users/42       — fully replace a user
PATCH  /users/42       — partially update a user
DELETE /users/42       — delete a user
```

Key conventions:
- Plural nouns for collections (`/users`, not `/getUsers` — the action itself is already expressed by the HTTP method, no need to duplicate it in the path).
- The hierarchy of nested resources reflects real relationships: `/users/42/orders` — the orders of a specific user.
- Resources, not actions, in the URL: `POST /orders/42/cancel` is an acceptable exception for actions that don't reduce to CRUD (Create/Read/Update/Delete), but you shouldn't do `/users/42/updateEmail` instead of `PATCH /users/42`.

## HTTP methods and status codes

### Methods and their properties

| Method | Idempotent (a repeated call doesn't change the result) | Safe (doesn't change server state) |
|---|---|---|
| GET | yes | yes |
| HEAD | yes | yes |
| PUT | yes | no |
| DELETE | yes | no |
| POST | no | no |
| PATCH | no (in general) | no |

**Idempotency** — repeating the same operation with the same parameters leads to the same result as doing it once. `PUT /users/42` with the same request body, called once or 5 times in a row, leaves the user in the same state — unlike `POST /users`, repeating which will create 5 different users. This is critical for reliability with retries in distributed systems — if the client didn't get a response (for example, due to a network failure) and doesn't know whether the request was applied, it's safe to repeat precisely an idempotent request.

### Status codes

| Range | Category | Examples |
|---|---|---|
| 2xx | Success | `200 OK`, `201 Created`, `204 No Content` |
| 3xx | Redirection | `301 Moved Permanently`, `304 Not Modified` |
| 4xx | Client error | `400 Bad Request`, `401 Unauthorized`, `403 Forbidden`, `404 Not Found`, `409 Conflict`, `422 Unprocessable Entity`, `429 Too Many Requests` |
| 5xx | Server error | `500 Internal Server Error`, `502 Bad Gateway`, `503 Service Unavailable` |

Common mistakes in choosing a code:
- `401 Unauthorized` — the client is not authenticated (no token/invalid token). `403 Forbidden` — the client is authenticated but doesn't have rights to this action (authorization). Confusing them is a common mistake (see [[fastapi]]).
- `404` for a resource that exists but the client isn't allowed to see — sometimes deliberately used instead of `403` so as not to reveal the very existence of the resource (for example, another user's private document).
- `409 Conflict` — the request logically can't be fulfilled in the current state of the resource (for example, an attempt to create a user with an email that's already taken).
- `422 Unprocessable Entity` — the request is syntactically correct (valid JSON), but the data fails validation (for example, the email doesn't match the format). FastAPI returns exactly this code on Pydantic validation errors (see [[fastapi]]).

## Request/Response schemas

An explicitly defined data structure for each endpoint — what is accepted as input and what is returned as output, usually described via Pydantic models in FastAPI (see [[fastapi]]):

```python
class UserCreateRequest(BaseModel):
    name: str
    email: EmailStr

class UserResponse(BaseModel):
    id: int
    name: str
    email: EmailStr
    created_at: datetime
```

An important principle — **different schemas for different data directions**: `UserCreateRequest` doesn't contain `id`/`created_at` (the server assigns them), `UserResponse` doesn't contain `password` (even if it's in the internal DB model) — this prevents both excessive expectations from the client and accidental leakage of sensitive data.

## Pagination

### Offset-based pagination

```
GET /users?offset=40&limit=20
```

```python
@app.get("/users")
def list_users(offset: int = 0, limit: int = 20, db: Session = Depends(get_db)):
    return db.query(User).offset(offset).limit(limit).all()
```

Simple to implement, supports jumping directly to an arbitrary page ("page 5 of 10"), but has two significant drawbacks:
- **Performance at large offsets**: `OFFSET 100000 LIMIT 20` in SQL requires the DB to physically go through (and discard) all the first 100,000 rows before returning the required 20 — the larger the offset, the slower the query.
- **Instability under concurrent changes**: if between requesting page 1 and page 2 someone deleted a row from the beginning of the result, all subsequent numbering "shifts", and you may skip or see an element twice (so-called page drift).

### Cursor-based pagination

```
GET /users?cursor=eyJpZCI6NDJ9&limit=20
```

```python
@app.get("/users")
def list_users(cursor: str | None = None, limit: int = 20, db: Session = Depends(get_db)):
    query = db.query(User).order_by(User.id)
    if cursor:
        last_id = decode_cursor(cursor)  # the cursor is an encoded value of the last element of the previous page
        query = query.filter(User.id > last_id)
    users = query.limit(limit).all()
    next_cursor = encode_cursor(users[-1].id) if users else None
    return {"users": users, "next_cursor": next_cursor}
```

The cursor is an opaque (the client shouldn't try to interpret it) identifier of a position in the result (usually the value of the sort field of the last element of the previous page). The SQL query `WHERE id > :last_id ORDER BY id LIMIT 20` is efficient given an index on `id`, regardless of how "deep" in the results the page is — there's no need to physically skip previous rows. The drawback: you can't jump to an arbitrary page right away (only "forward"/"backward" relative to the current position), which is usually acceptable for infinite scroll in a UI, but not for traditional numbered page navigation.

## Filtering and sorting

```
GET /orders?status=completed&min_total=100&sort=-created_at
```

Conventions:
- Filters are ordinary query parameters (`status=completed`) matching the resource's field names.
- Sorting — often via a `sort` parameter with a `-` sign for descending (`-created_at` = sorting by date descending, `created_at` without a sign = ascending), or separate `sort_by`/`sort_order`.
- For complex filters (ranges, multiple values) — either extended query parameter syntax (`min_total`, `max_total`), or switching to `POST /orders/search` with a request body if the filters are too complex to fit into the query string.

## API versioning

Ways of versioning:
- **In the URL path** (`/api/v1/users`) — the most explicit way and the easiest to debug, but it means duplicating routers/schemas during the transition period (see [[fastapi]]).
- **Via a header** (`Accept: application/vnd.myapi.v2+json`) — cleaner from a REST point of view (the resource URL doesn't change between versions), but less visible when debugging and harder to test manually in a browser.
- **Via a query parameter** (`/users?version=2`) — rarely used as the main way, but convenient as a fallback.

An important principle — **minor changes don't require versioning**: adding a new optional field to a response is usually safe for existing clients (provided that clients ignore unknown fields rather than break on them). Versioning is needed for **breaking changes** (changes that break backward compatibility — renaming/removing existing fields, changing a field's type, changing whether a parameter is required).

## Authentication and Authorization (a brief reminder)

Covered in detail in [[fastapi]] (JWT, access/refresh tokens, RBAC/ABAC) — at the API design level it's important to explicitly document the authentication scheme in OpenAPI (see [[fastapi]] on `Security()`), so API clients understand how to pass the token without consulting separate documentation.

## Rate limiting

Protects the API from being overloaded by a single client (intentionally — a DoS attack, Denial of Service — or unintentionally — a bug in client code that fires requests in a loop without pausing).

```python
from fastapi import Request, HTTPException
import redis

r = redis.Redis()

async def rate_limit(request: Request):
    client_id = request.client.host  # you can also use an API key/user_id instead of the IP
    key = f"rate:{client_id}"
    current = r.incr(key)
    if current == 1:
        r.expire(key, 60)  # a 60-second window
    if current > 100:
        raise HTTPException(status_code=429, detail="Too Many Requests")
```

**Rate limiting algorithms**:
- **Fixed window** — a simple counter per time interval (as in the example above); the downside is that a burst of requests at the boundary of two windows can let through twice as many requests as the limit.
- **Sliding window** — takes into account the exact time of each request over the last period; more precise, but requires more memory to store timestamps.
- **Token bucket** — the "bucket" is refilled with tokens at a fixed rate, each request spends a token; it allows short-term bursts of requests if tokens have accumulated in the bucket, while limiting the average rate.

The response when the limit is exceeded should include the `Retry-After` header (how many seconds until a retry is allowed) and/or `X-RateLimit-Remaining` (how many requests remain in the current window) — so the client can adapt rather than guess.

## Webhooks

A mechanism that is the reverse of an ordinary API request: instead of the client periodically asking the server for changes (polling), the server itself sends an HTTP request to the client when an event occurs (for example, a payment provider notifies your backend that a payment has completed).

```python
@app.post("/webhooks/payment")
async def handle_payment_webhook(request: Request):
    signature = request.headers.get("X-Signature")
    body = await request.body()
    if not verify_signature(body, signature, WEBHOOK_SECRET):  # signature verification is mandatory!
        raise HTTPException(401, "Invalid signature")
    event = parse_webhook_event(body)
    await process_payment_event(event)
    return {"status": "ok"}
```

Critical requirements for webhook handling:
- **Signature verification** — the sender usually signs the request body with a shared secret so the receiver can make sure the request really comes from the legitimate sender and not from an attacker forging the webhook.
- **Idempotent processing** — the sender may resend the same webhook (due to a timeout on its side, not having received a response in time); the receiver must handle the repeat safely (for example, check by a unique `event_id` whether it has already been processed).
- **A fast `200 OK` response** — heavy processing of the event is better moved to a background task/queue (see [[fastapi]] on Background Tasks and [[distributed-systems]] on message brokers), so as not to keep the sender waiting and not risk a timeout on its side, which would lead to a resend.

## SSE and WebSockets

**SSE (Server-Sent Events)** — a one-way channel from server to client over ordinary HTTP: the server keeps the connection open and gradually sends events in a text format; the browser automatically reconnects on disconnection.

```python
from fastapi.responses import StreamingResponse

@app.get("/events")
async def stream_events():
    async def event_generator():
        while True:
            yield f"data: {get_latest_update()}\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(event_generator(), media_type="text/event-stream")
```

Suitable for one-way updates (live feeds, progress of a long operation) — simpler in implementation and infrastructure than WebSockets, since it's just a long-lived HTTP response.

**WebSockets** — a full-duplex (both sides can send data at any time, independently of each other) protocol over TCP, established via a special "upgrade" of an ordinary HTTP connection:

```python
@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_text()
            await websocket.send_text(f"Echo: {data}")
    except WebSocketDisconnect:
        ...
```

Needed when two-way low-latency communication is required (chat, multiplayer games, live collaborative editing) — but it significantly complicates the infrastructure compared to ordinary HTTP: the connection is long-lived (stateful — the server must remember who exactly this particular connection is with), which fits poorly with the idea of stateless services (see [[architecture]]) and requires additional solutions for horizontal scaling (for example, Redis Pub/Sub to distribute messages between server replicas serving different WebSocket connections of the same "chat").

## OpenAPI / Swagger (a brief reminder)

Covered in detail in [[fastapi]] — auto-generating the API schema from code, interactive documentation, auto-generating client SDKs.

## gRPC and Protocol Buffers

**gRPC** — an RPC framework (Remote Procedure Call: calling a method on a remote server looks in code like calling an ordinary local function) from Google, running over HTTP/2 and using **Protocol Buffers (protobuf)** — a binary data serialization format with a strict, explicitly described schema (unlike JSON, which is text-based and has no built-in schema):

```protobuf
// The schema is defined in a .proto file
service UserService {
    rpc GetUser (GetUserRequest) returns (UserResponse);
}
message GetUserRequest {
    int32 user_id = 1;
}
message UserResponse {
    int32 id = 1;
    string name = 2;
}
```

Advantages of gRPC compared to REST/JSON:
- Binary protobuf serialization is more compact and faster to parse than text JSON.
- HTTP/2 supports multiplexing (several requests over one TCP connection without queuing) and bidirectional streaming out of the box.
- Strict typing of the contract (the `.proto` schema) and auto-generation of client/server code in many languages — less risk of mismatch between client and server.

Drawbacks: not directly readable in a browser (without special proxies like grpc-web), less convenient for manual debugging (curl won't show binary data as easily as JSON), a higher entry threshold. In practice, gRPC is more often used for internal communication between microservices (where performance and strict contract typing matter), while public APIs for external clients more often stay on REST/JSON — a more universal and human-readable format.

## HTTP at the protocol level

### Headers

Request/response metadata that isn't part of the data "body" itself: `Content-Type` (the body format — `application/json`, `multipart/form-data`), `Authorization` (the access token), `Cache-Control` (caching rules, see below), `ETag` (the identifier of a specific version of a resource for conditional requests).

### Cookies

Small pieces of data that the server asks the browser to store and automatically send with every subsequent request to the same domain. Security flags (see [[security]] for more):
- `HttpOnly` — the cookie is inaccessible from JavaScript (protection against theft via XSS).
- `Secure` — the cookie is sent only over HTTPS.
- `SameSite=Strict/Lax` — restricts sending the cookie with cross-site requests (protection against CSRF).

### Caching at the HTTP level

```
Cache-Control: max-age=3600, public
ETag: "abc123"
```

`Cache-Control: max-age=3600` — the browser/intermediate cache (a CDN — Content Delivery Network) may use the stored copy of the response for up to 3600 seconds without re-requesting the server. `ETag` — a "fingerprint" of a specific version of the resource; on a repeat request the client can send `If-None-Match: "abc123"`, and if the resource hasn't changed, the server responds with `304 Not Modified` without retransmitting the response body — saving traffic.

### TLS (Transport Layer Security)

A transport-layer encryption protocol that provides HTTPS (HTTP over TLS). It guarantees confidentiality (data isn't readable if intercepted), integrity (data isn't modified in transit) and server authenticity (the client can verify that it's really talking to the claimed domain, via a certificate — a digital document signed by a trusted certificate authority).

### Keep-Alive

By default in HTTP/1.1, the TCP connection isn't closed after one request-response, but remains open for subsequent requests to the same server (`Connection: keep-alive`) — this avoids the overhead of re-establishing the TCP connection (and the TLS handshake — the procedure for establishing an encrypted connection) for each individual request.

---

## Additionally: what else a Middle should know

### Idempotency-Key — idempotency for POST

`POST` is not idempotent by nature (see above), but for critical operations (creating a payment) the client needs to safely retry the request on a network failure. A common pattern (used, for example, by Stripe) — the client generates a unique key and passes it in a header:

```
POST /payments
Idempotency-Key: 3f1c9e2a-7b4d-4e8f-9a6b-1c2d3e4f5a6b
```

```python
@app.post("/payments")
async def create_payment(body: PaymentRequest, idempotency_key: str = Header(...)):
    saved = await idempotency_store.get(idempotency_key)
    if saved:
        if saved.request_hash != hash_request(body):
            raise HTTPException(422, "Idempotency-Key reused with different request")
        return saved.response  # a repeat: return the saved response, the payment is NOT created a second time
    response = await process_payment(body)
    await idempotency_store.save(idempotency_key, hash_request(body), response, ttl=86400)
    return response
```

A subtlety: two identical requests can arrive **at the same time** — checking and writing the key must be done atomically (a unique constraint on the key in the DB or `SET NX` in Redis, see [[database]]); otherwise both will pass the "key doesn't exist yet" check.

### Long operations: 202 Accepted

If an operation takes minutes (generating a report, importing a file), don't keep the HTTP connection open:

```
POST /reports        → 202 Accepted
                       Location: /jobs/8f3a
GET  /jobs/8f3a      → 200 {"status": "processing", "progress": 40}
GET  /jobs/8f3a      → 200 {"status": "done", "result_url": "/reports/123"}
```

The work itself is performed in a background task queue (see [[distributed-systems]]). Instead of polling, the client can be sent a webhook (see above) or an event via SSE/WebSocket on completion.

### A unified error format

All API errors should have one structure — then clients won't have to parse a dozen formats. The standard is **RFC 9457 "Problem Details for HTTP APIs"** (replaced RFC 7807):

```json
{
  "type": "https://api.example.com/errors/insufficient-funds",
  "title": "Insufficient funds",
  "status": 409,
  "detail": "Account balance is 30.00, but 50.00 is required",
  "instance": "/payments/abc123"
}
```

Return a machine-readable error code (`type` or a separate `code` field) rather than making the client parse the message text. Never return a stack trace or internal details in the response (see [[security]]). In FastAPI this is implemented via exception handlers (see [[fastapi]]).

### Backward compatibility: rules for evolving an API

- **Adding** new optional fields to a response is safe.
- **Removing/renaming** fields, changing their type, making an optional parameter required — a breaking change (a new version is needed, see versioning above).
- **Tolerant Reader** (a consequence of Postel's principle: "be conservative in what you send, be liberal in what you accept") — clients and consumers should ignore unfamiliar fields rather than fail on them. Then adding fields never breaks anyone.
- Old versions are retired gradually: announce a shutdown date, return `Deprecation`/`Sunset` headers, track in the logs who still uses the old version.

### Batch operations and partial success

`POST /users/batch` with 100 items, 3 of which are invalid: return an error for the whole thing or create 97? The decision must be made explicitly and documented. If partial success is allowed — return a result for each item:

```json
{"results": [
  {"index": 0, "status": "created", "id": 501},
  {"index": 1, "status": "error", "error": {"code": "invalid_email"}}
]}
```

And be sure to limit the maximum batch size — otherwise one request with a million items will take the service down.

### GraphQL — an alternative to REST

**GraphQL** — a query language for APIs in which the client itself specifies **which fields** it needs, via a single endpoint:

```graphql
query {
  user(id: 42) {
    name
    orders(last: 3) { id total }
  }
}
```

- **Pros**: no over-fetching (getting extra fields) and no under-fetching (having to make several requests to gather the data for one screen); a strictly typed schema; convenient for frontends with many different screens.
- **Cons**: the N+1 problem moves to the level of resolvers (functions that compute individual fields) — it's solved with the **DataLoader** pattern (collects requests within one event loop "tick" and makes one batch query with `WHERE id IN (...)`, analogous to `selectinload`, see [[database]]); HTTP caching is harder (everything goes via `POST` to one URL); protection against overly "deep"/expensive queries is needed (limits on query depth and cost).
- In Python — the **Strawberry** library (integrates well with FastAPI). It's often used as a BFF layer (see [[architecture]]) on top of internal REST/gRPC services.

### Integrations with external APIs

When calling someone else's API (a payment provider, a CRM), a Middle should build in by default: timeouts and retries with backoff (see [[distributed-systems]]), handling of the provider's rate limits (respect `429` and `Retry-After`), idempotent retries (Idempotency-Key, if the provider supports it), isolating the external API client behind an adapter (see [[architecture]] on Adapter/Anti-Corruption Layer), and logging requests/responses without secrets (see [[security]]) — for resolving disputes with the provider.

### OAuth 2.0 and OpenID Connect

**OAuth 2.0** — a **delegated authorization** protocol: it lets an application get limited access to a user's resources in another service **without learning their password** ("allow this application to read my Google calendar"). Roles:
- **Resource Owner** — the user, the owner of the data.
- **Client** — the application that wants to get access.
- **Authorization Server** — the server that authenticates the user and issues tokens (Google, Keycloak, Auth0, Okta).
- **Resource Server** — the API that accepts the access token and returns data (often — your backend).

**The main flows (scenarios for obtaining a token):**

- **Authorization Code + PKCE** — the standard for web, mobile and SPA applications (SPA — Single Page Application, a single-page browser application):
  1. The client generates a random `code_verifier` and its hash `code_challenge`, and redirects the user to the Authorization Server with the `code_challenge`.
  2. The user logs in and gives consent; the server redirects back with a one-time `code`.
  3. The client exchanges the `code` + the original `code_verifier` for tokens.

  **PKCE** (Proof Key for Code Exchange, pronounced "pixy") protects against interception of the `code`: without the `code_verifier`, which was never passed through the browser redirect, it's impossible to exchange a stolen code for a token.
- **Client Credentials** — for **service-to-service** communication without a user: the service authenticates with its `client_id` + `client_secret` and gets a token to call another internal API.
- **Refresh Token** — obtaining a new access token without logging in again (see [[fastapi]]).
- **Deprecated**: the Implicit flow (the token right in the redirect URL) and Resource Owner Password Credentials (the client collects the user's login/password) — removed in OAuth 2.1; don't use them in new systems.

**OpenID Connect (OIDC)** — an **authentication** layer on top of OAuth 2.0. OAuth by itself answers "what is the application allowed to do", but not "who is the user". OIDC adds an **ID token** — a JWT with information about the user (`sub`, `email`, `name`) — this is what "Sign in with Google" buttons are built on. Don't confuse them: the **ID token** is for the client ("who logged in"), the **access token** is for calling the API.

**Verifying a JWT from an external provider** (your backend as a Resource Server):

```python
import jwt  # PyJWT

jwks_client = jwt.PyJWKClient("https://auth.example.com/.well-known/jwks.json")  # the provider's public keys (cached)

def verify_access_token(token: str) -> dict:
    signing_key = jwks_client.get_signing_key_from_jwt(token)  # the key is selected by the kid (key id) from the token header
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],                 # an explicit list of algorithms, see [[security]] on alg: none
        audience="orders-api",                # aud — the token was issued specifically for OUR API
        issuer="https://auth.example.com/",   # iss — issued by the expected provider
    )  # exp (expiration) is checked automatically
```

The provider signs tokens with a **private** key (asymmetric cryptography — RS256/ES256), and your API verifies the signature with a **public** key from the JWKS (JSON Web Key Set — a published set of public keys). This lets the provider rotate keys (key rotation): a new key appears in the JWKS with a new `kid`. Checking `aud` is mandatory — otherwise a token issued for another service of the same organization will be accepted by your API.

### Sessions vs JWT

| | Server-side session (ID in a cookie, data in Redis/DB) | JWT |
|---|---|---|
| Revocation (logout, blocking) | instant: delete the session | difficult (see [[fastapi]] on revocation) |
| Storage on the server | required | not required (stateless) |
| Size | a small ID | a token with claims (hundreds of bytes to kilobytes), in every request |
| Suitable for | first-party browser web applications | service-to-service, mobile clients, third-party integrations, SSO |

For an ordinary web application where you own both the frontend and the backend, a server-side session in an `HttpOnly` cookie is often simpler and safer than JWT. Storing a JWT in the browser's `localStorage` is bad practice: it's readable by any JavaScript on the page, meaning it gets stolen by any XSS (see [[security]]).

### CORS — details

- CORS is not server protection but a **relaxation** of the browser's **Same-Origin Policy** (by default a script on page `a.com` can't read responses from `b.com`). Non-browser clients (curl, another backend) ignore CORS entirely — CORS doesn't replace authorization.
- `Access-Control-Allow-Origin: *` **can't** be combined with `Access-Control-Allow-Credentials: true` (sending cookies) — you need to specify a concrete origin.
- An antipattern is to "reflect" any incoming `Origin` into `Access-Control-Allow-Origin` together with credentials: this effectively allows any site to make requests on behalf of a logged-in user and read the responses. Origins — only from an explicit allowlist.

### HTTP/2 and HTTP/3

- **HTTP/2** — a binary protocol (instead of the text-based HTTP/1.1), **multiplexing** (many parallel requests in one TCP connection, without a "request after request" queue), header compression (HPACK). It eliminates head-of-line blocking (a slow response delays all the ones queued behind it) at the HTTP level.
- **HTTP/3** — runs over **QUIC** (a protocol over UDP): it eliminates head-of-line blocking at the TCP level as well (losing one packet in TCP delays all streams of the connection), establishes connections faster, and copes better with network changes (Wi-Fi → mobile).
- In practice, HTTP/2/3 is usually terminated at Nginx/the load balancer/the CDN (see [[devops]]), while HTTP/1.1 remains between the proxy and the Python application — and that's fine.
