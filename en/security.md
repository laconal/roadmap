# 9. Security

A Middle should understand common vulnerabilities and how to prevent them — security is not a "separate feature" that can be added later, but a requirement built into every layer of the application from the very beginning. Each special term is explained in parentheses at first use.

## OWASP Top 10

**OWASP (Open Worldwide Application Security Project)** — an open community that regularly publishes a list of the ten most critical categories of web application vulnerabilities. It is not a fixed list of specific attacks but of categories, most of which are covered separately below (Broken Access Control, Injection, etc.) — knowing this particular list as a reference point is important because it reflects real statistics: where developers most often make mistakes in practice.

## SQL Injection

An attack in which an attacker inserts arbitrary SQL code via user input, if the application builds the SQL query through string concatenation rather than parameterization:

```python
# DANGEROUS: vulnerable to SQL injection
query = f"SELECT * FROM users WHERE email = '{user_input}'"
db.execute(query)
# if user_input = "x' OR '1'='1", the query becomes:
# SELECT * FROM users WHERE email = 'x' OR '1'='1'  — returns ALL users

# Safe: a parameterized query
db.execute(text("SELECT * FROM users WHERE email = :email"), {"email": user_input})
```

The DBMS (database management system) receives the parameter value **separately** from the query text and never interprets it as part of SQL syntax, regardless of its contents. ORMs (see [[database]]) such as SQLAlchemy parameterize queries automatically when their API is used correctly — the vulnerability usually appears precisely when writing raw SQL (see [[database]]) via f-strings/concatenation instead of `text()` with parameters.

## XSS (Cross-Site Scripting)

An attack in which an attacker injects malicious JavaScript into a page, which is then executed in the browser of **another** user (the victim) viewing that page:

```python
# DANGEROUS: if the comment contains <script>, it will execute for everyone who views the page
return HTMLResponse(f"<div>{user_comment}</div>")

# Safe: escaping special HTML characters before inserting into HTML
import html
return HTMLResponse(f"<div>{html.escape(user_comment)}</div>")
```

- **Stored XSS** — the malicious script is saved in the DB (for example, as comment text) and executes for everyone who views that page later.
- **Reflected XSS** — the malicious script is passed as part of the URL/request parameter and immediately reflected in the server response without being stored (the victim has to follow a specially crafted link).

Modern frontend frameworks (React, Vue) escape inserted data by default, which significantly reduces the risk — but a backend serving "raw" HTML (as in the example above), or an API whose data is inserted on the frontend without escaping, still requires attention to this issue.

## CSRF (Cross-Site Request Forgery)

An attack in which an attacker makes the browser of a victim (already authenticated on the target site via a cookie, see [[api]]) send an unwanted request to that site on the victim's behalf — for example, via a hidden form on a malicious page that is submitted automatically when the page is opened:

```html
<!-- on a THIRD-PARTY, malicious site -->
<form action="https://bank.example.com/transfer" method="POST">
    <input type="hidden" name="to" value="attacker_account">
    <input type="hidden" name="amount" value="10000">
</form>
<script>document.forms[0].submit()</script>
```

The browser will automatically attach the victim's cookie to this request (since the request goes to the `bank.example.com` domain for which the cookie is set), and if the server doesn't verify the origin of the request, the transaction will be executed on the victim's behalf without their consent.

Protection:
- **`SameSite` cookie** (see [[api]]) — `SameSite=Strict`/`Lax` prevents the browser from sending the cookie with requests initiated from another domain.
- **CSRF token** — the server embeds a hidden unique value in the legitimate form, which must be sent back with the request; the malicious site has no way of knowing this value in advance.
- For APIs where authentication is done not via a cookie but via the `Authorization: Bearer <token>` header (see [[fastapi]] on JWT) — classic CSRF doesn't apply, because a malicious site can't make the browser add an arbitrary header to someone else's request (unlike a cookie, which is attached automatically).

## SSRF (Server-Side Request Forgery)

An attack in which an attacker makes **the server itself** send an HTTP request to an address chosen (fully or partially) by the attacker — for example, through an "upload image by URL" feature:

```python
# DANGEROUS: the server will fetch any URL the user passed
@app.post("/fetch-image")
async def fetch_image(url: str):
    response = await httpx.get(url)   # url = "http://169.254.169.254/latest/meta-data/" — the cloud provider's metadata!
    return response.content
```

This is especially dangerous in cloud environments, where a special internal address (for example, `169.254.169.254` in AWS/GCP) exposes instance metadata, including temporary credentials with access rights to the cloud infrastructure — if the server allows fetching an arbitrary URL, the attacker can make it request this secret data "from itself" and return it in the response.

Protection: an explicit allowlist (a permitted rather than forbidden set of values) of allowed domains/protocols, a ban on internal/private IP ranges in user URLs, validation after DNS resolution (since a domain can resolve to a private address even if the URL looks "safe").

## Broken Access Control

A category of vulnerabilities in which the permission check (authorization — see [[fastapi]]) is missing or insufficient, allowing a user to access data/actions they have no rights to:

```python
# DANGEROUS: no check that the order belongs to the current user (IDOR)
@app.get("/orders/{order_id}")
def get_order(order_id: int, user: User = Depends(get_current_user)):
    return db.get(Order, order_id)  # any authenticated user can request ANY order_id

# Safe
@app.get("/orders/{order_id}")
def get_order(order_id: int, user: User = Depends(get_current_user)):
    order = db.get(Order, order_id)
    if order.user_id != user.id:
        raise HTTPException(403, "Forbidden")
    return order
```

A particular case of this category is **IDOR (Insecure Direct Object Reference)**: a vulnerability where an object identifier (for example, `order_id` in the URL) is used directly to access data without checking that the current user has rights to that specific object — simply changing a number in the URL is enough to see someone else's data.

## Password hashing, Secure cookies, JWT security — a brief reminder

Password hashing (Argon2/bcrypt) and JWT (access/refresh tokens, revocation) are covered in detail in [[fastapi]]. Additional aspects of JWT security:
- **Never store sensitive data** (password, card number) in the JWT payload — the token is signed but **not encrypted**: its contents are easy to read (decode the base64); you just can't forge the signature without the secret key.
- **Verify the signature algorithm on the server** — don't trust the algorithm specified in the token itself without checking (the well-known `alg: none` attack — if a library carelessly lets the token itself declare "I have no signature", and verification accepts it).

**Secure cookies** (see also [[api]]): the flags `HttpOnly` (inaccessible from JS, protection against theft via XSS), `Secure` (HTTPS only), `SameSite` (protection against CSRF) must be set on cookies that store session identifiers/tokens.

## Secrets management

Secrets (DB passwords, API keys, private encryption keys) must never be stored in code/the repository:

```python
# DANGEROUS: the secret is hardcoded and will end up in git history
DATABASE_PASSWORD = "SuperSecret123"

# Correct: the secret comes from an environment variable / secret store
DATABASE_PASSWORD = os.environ["DATABASE_PASSWORD"]
```

In production, specialized secret management systems (HashiCorp Vault, AWS Secrets Manager, cloud Key Management Services) are more often used rather than just `.env` files — they provide access control, auditing (who read a secret and when), and automatic rotation (periodic replacement) of secrets. If a secret has accidentally ended up in git history (even if it was immediately removed in the latest commit), it is considered compromised, since it remains accessible in the repository history, and must be immediately revoked/replaced, not just removed from the file.

## Input validation

The first line of defense against most of the attacks above is not to trust any data coming from the client and to check its structure, type and value range before using it (see [[fastapi]] on Pydantic validation). The principle: **validate at the system boundary** (as soon as the data enters the application), rather than hoping that a check has already been done "somewhere further down the chain".

## Rate limiting — a brief reminder

Covered in detail in [[api]] — besides protecting against overload, rate limiting is also protection against brute-force attacks (see [[python]]/[[fastapi]] on password hashing) on login/password reset endpoints: without limiting the request rate, an attacker can try passwords practically without limit.

## Principle of Least Privilege

Any component of the system (user, service, process, DB account) should have the **minimum necessary** set of rights to perform its task, no more:

```sql
-- Instead of a single DB account with full rights for the whole application:
CREATE ROLE app_readonly WITH LOGIN PASSWORD '...';
GRANT SELECT ON orders, users TO app_readonly;   -- read-only for the reporting service

CREATE ROLE app_write WITH LOGIN PASSWORD '...';
GRANT SELECT, INSERT, UPDATE ON orders TO app_write;  -- no DELETE if the service doesn't need it
```

The practical consequence: a microservice that only needs read access to one table should not connect to the DB under an account with `DROP TABLE` rights for the whole database — if this service is compromised (through any other vulnerability), the damage will be limited to what its own rights allow, rather than the whole system. The same applies to user rights within the application itself (RBAC/ABAC, see [[fastapi]]) — don't grant the "admin" role by default where "viewer" is enough.

---

## Additionally: what else a Middle should know

### Mass assignment

A vulnerability where an API accepts a whole object and writes **all** incoming fields into the model — including those the client should not be able to change:

```python
# DANGEROUS: the client can send {"name": "Alex", "is_admin": true}
@app.patch("/users/me")
def update_me(data: dict, user: User = Depends(get_current_user)):
    for key, value in data.items():
        setattr(user, key, value)

# Safe: a separate schema with only the allowed fields
class UserUpdate(BaseModel):
    model_config = {"extra": "forbid"}  # extra fields are a validation error, not silently ignored
    name: str | None = None
    avatar_url: HttpUrl | None = None
```

Yet another reason to keep separate schemas for input and output (see [[api]], [[fastapi]]).

### Path traversal and file uploads

```python
# DANGEROUS: filename = "../../etc/passwd" — escaping the allowed directory
path = os.path.join(UPLOAD_DIR, filename)

# Safe: generate your own file name, and if needed, check the resulting path
from pathlib import Path
safe_path = (Path(UPLOAD_DIR) / filename).resolve()
if not safe_path.is_relative_to(Path(UPLOAD_DIR).resolve()):
    raise HTTPException(400, "Invalid filename")
```

Rules for uploaded files: limit the size; determine the type by content, not by extension; save under a **generated** name (UUID); store outside directories from which the server executes or serves code; better — in object storage (S3), serving files via time-limited links (presigned URLs).

### Insecure deserialization

```python
pickle.loads(untrusted_bytes)  # DANGEROUS: pickle can execute arbitrary code on load
yaml.load(untrusted_text)      # DANGEROUS in old PyYAML versions: can create arbitrary objects
yaml.safe_load(untrusted_text) # correct
```

`pickle` (see [[python]]) — only for data from a trusted source (for example, an internal cache written by the application itself). For external data — JSON + validation via Pydantic.

### Timing attacks

An ordinary string comparison `==` stops at the first mismatched character — the response time depends slightly on how many characters matched. By measuring it over many attempts, an attacker can guess a secret character by character. Compare secrets (tokens, webhook signatures, API keys) in constant time:

```python
import hmac

def verify_signature(body: bytes, signature: str, secret: str) -> bool:
    expected = hmac.new(secret.encode(), body, "sha256").hexdigest()
    return hmac.compare_digest(expected, signature)  # not expected == signature
```

### Security headers

HTTP response headers that enable the browser's protective mechanisms:
- **`Strict-Transport-Security` (HSTS)** — the browser must access the domain only over HTTPS, even if the user typed `http://` (protection against downgrade attacks — forced downgrade to an unencrypted connection).
- **`Content-Security-Policy` (CSP)** — an allowlist of sources from which the page may load scripts/styles. The strongest protection against the consequences of XSS: even an injected `<script>` won't execute if its source isn't allowed.
- **`X-Content-Type-Options: nosniff`** — prevents the browser from "guessing" the content type (otherwise an uploaded "text" file could be executed as a script).
- **`X-Frame-Options: DENY`** / CSP `frame-ancestors` — prevents embedding the page in an `<iframe>` on other sites, protection against **clickjacking** (the attacker overlays your page with an invisible layer and makes the user click a hidden button).

For a JSON API most of this is less critical, but HSTS and `nosniff` are always worth setting. They are usually configured at the Nginx/Ingress level (see [[devops]]).

### Vulnerabilities in dependencies

Most of an application's code is other people's libraries. Practices:
- Scanning dependencies for known vulnerabilities (CVE — Common Vulnerabilities and Exposures, a public registry of vulnerabilities): `pip-audit`, `npm audit`, GitHub Dependabot / Renovate (automatically create PRs with updates).
- Scanning Docker images (Trivy) — vulnerabilities also exist in the base image's system packages.
- Lock files with hashes (see [[python]]) — protection against package substitution.
- **SBOM (Software Bill of Materials)** — a machine-readable list of all components and versions; lets you quickly answer the question "are we affected by the new vulnerability in library X?".

### Encryption: in transit and at rest

- **In transit** — TLS everywhere, including internal calls between services and connections to the DB (`sslmode=require` / `verify-full` for PostgreSQL). **mTLS (mutual TLS)** — both sides verify certificates, not only the client verifying the server; used for authenticating services to each other (often implemented by a service mesh).
- **At rest** — encryption of disks/backups (usually at the cloud provider level) plus, for especially sensitive fields (passport data, third-party service tokens), application-level encryption before writing to the DB — then a leaked database dump is useless without the key.
- Don't invent your own cryptography: use proven libraries (`cryptography` — for example, `Fernet` for symmetric encryption).

### Log hygiene and auditing

- Never log passwords, tokens, full card numbers, secrets — including accidentally, by logging the whole request body or headers (`Authorization`). Mask sensitive fields centrally.
- Personal data (PII — Personally Identifiable Information: email, phone, address) in logs is also a risk and subject to personal data legislation (GDPR in the EU, 152-FZ in Russia).
- **Audit log** — a separate, tamper-protected record of significant actions: who logged in, who changed permissions, who exported data. Needed for incident investigations and compliance requirements.

### RBAC in the database — "a flexible permission system"

A task from the Middle-level practical check. A `ROLE_PERMISSIONS` dictionary in code (see [[fastapi]]) is a good illustration, but in a real product roles and their permissions often need to be configurable **without a deployment** (a client's administrator creates an "Accountant" role with the required set of permissions). Then the model lives in the DB:

```sql
CREATE TABLE permissions (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code VARCHAR(100) NOT NULL UNIQUE          -- 'orders:read', 'orders:refund', 'users:invite'
);
CREATE TABLE roles (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id BIGINT NOT NULL,                 -- each client has its own roles (see [[architecture]] on multi-tenancy)
    name VARCHAR(100) NOT NULL,
    UNIQUE (tenant_id, name)
);
CREATE TABLE role_permissions (
    role_id BIGINT REFERENCES roles(id) ON DELETE CASCADE,
    permission_id BIGINT REFERENCES permissions(id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, permission_id)
);
CREATE TABLE user_roles (
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    role_id BIGINT REFERENCES roles(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, role_id)
);
```

```python
async def get_user_permissions(user_id: int) -> set[str]:
    cached = await redis.smembers(f"perms:{user_id}")
    if cached:
        return cached
    perms = await repo.load_permission_codes(user_id)  # one JOIN over user_roles → role_permissions → permissions
    await redis.sadd(f"perms:{user_id}", *perms)
    await redis.expire(f"perms:{user_id}", 300)
    return perms

def require_permission(code: str):
    async def checker(user: CurrentUser) -> User:
        if code not in await get_user_permissions(user.id):
            raise HTTPException(403, "Forbidden")
        return user
    return checker

@router.post("/orders/{order_id}/refund", dependencies=[Depends(require_permission("orders:refund"))])
async def refund_order(order_id: int): ...
```

Principles:
- In code, check **permissions** (`"orders:refund"`), not **role names** (`if user.role == "admin"`). Then the composition of roles changes through configuration, without code changes.
- The `resource:action` permission format is clear and easily extensible.
- **Invalidate the permission cache** when a user's roles or a role's composition change — otherwise a revoked permission will remain in effect until the TTL expires (the TTL is only a safety net).
- RBAC answers the question "can the user issue refunds in principle". The question "can they refund **this particular order**" (their own tenant, their own department) is an additional object-level check (ABAC, see [[fastapi]]), and it must not be forgotten either.
