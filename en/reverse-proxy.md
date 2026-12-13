# Reverse Proxy: Nginx, Traefik, Caddy

A reverse proxy sits in front of almost any production backend service. A Middle should be able to read and adjust its configuration, understand what it does with a request on the way to the application, and from the error code (502, 504, 499, 413) understand where to look for the cause. Related topics: [[networking]] (TCP, TLS, load balancing, keep-alive), [[devops]] (Docker, Kubernetes, monitoring), [[fastapi]] (Uvicorn, ASGI). Each term is explained in parentheses at first use.

## What a reverse proxy is

**Reverse proxy** — a server that accepts client requests **on behalf of** backend servers and forwards them to them. The client sees only the proxy and doesn't know how many servers are behind it or where they are.

- A **forward proxy** acts on behalf of **clients**: a corporate proxy through which employees go out to the internet. The server sees the proxy, not the client.
- A **reverse proxy** acts on behalf of **servers**: Nginx in front of your application. The client sees the proxy, not the server.

```
Clients ──> [ Reverse proxy ] ──> app-1:8000
                      │ ──────> app-2:8000
                      └───────> app-3:8000
```

Similar concepts that are often confused:
- **Load balancer** — one of the functions of a reverse proxy: distributing requests among several servers. A cloud load balancer (AWS ALB, see [[cloud]]) is essentially a managed reverse proxy.
- **API Gateway** (see [[architecture]]) — a reverse proxy with a focus on APIs: authentication, quotas, routing between microservices.
- **Ingress controller** in Kubernetes (see [[devops]]) — a reverse proxy whose configuration is built automatically from Kubernetes objects.

## Why it's needed in front of a Python application

Uvicorn can accept HTTP requests by itself. But a reverse proxy is usually put in front of it anyway, because it takes care of:

1. **TLS termination** — decrypting HTTPS. Certificates, protocols and ciphers are configured in one place; the application receives plain HTTP over the internal network.
2. **Routing** — `/api/` to one service, `/admin/` to another, `static.example.com` to file storage; several domains on one IP address.
3. **Load balancing** between application instances and excluding crashed ones.
4. **Buffering slow clients** — perhaps the most underestimated function (covered below in the section on buffering).
5. **Serving static files** — files are served directly from disk, without Python's involvement.
6. **Response caching, compression** (gzip, brotli, zstd).
7. **Protection**: limiting request rate, request body size, slow attacks; hiding the internal network structure.
8. **A single place for cross-cutting concerns**: security headers (see [[security]]), access logs, request ID.

---

## Nginx

The most widespread web server and reverse proxy, written in C. The classic default choice: maximum performance, a huge ecosystem, documentation and community experience.

### Architecture: why Nginx holds tens of thousands of connections

```
master process (root: reads the config, opens ports 80/443, manages workers)
 ├── worker process ──> an epoll event loop: thousands of connections in one thread
 ├── worker process
 └── worker process     (usually one per CPU core: worker_processes auto)
```

- The **master process** reads the configuration, opens ports and manages workers; it doesn't process requests itself.
- **Worker processes** handle connections. Each worker is a single-threaded **event loop** on `epoll` (see [[python]] on the event loop, [[nodejs]] on libuv — the same idea). A worker doesn't create a thread per connection; it serves thousands of connections, switching between those that have data ready. That's why Nginx spends kilobytes of memory per connection, not megabytes as in "thread per connection" models.
- `worker_connections` — how many connections one worker can hold (keeping in mind that proxying takes **two** connections: from the client and to the upstream).

```nginx
worker_processes auto;          # by the number of CPU cores

events {
    worker_connections 4096;
}
```

### Configuration structure

```nginx
# main context: process settings
user nginx;
worker_processes auto;

events { ... }                  # connection handling parameters

http {                          # everything about HTTP
    upstream app { ... }        # a group of backend servers

    server {                    # a virtual server: port + domain
        listen 443 ssl;
        server_name api.example.com;

        location /api/ { ... }  # rules for URL paths
        location /static/ { ... }
    }
}
```

**Directive inheritance** is a common source of errors: directives are inherited from the outer block into the nested one **only if** the nested block has no directive with the same name. This is especially treacherous for `add_header` and `proxy_set_header`:

```nginx
server {
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options nosniff always;

    location /api/ {
        add_header X-Api-Version 2;   # ALL headers from server are GONE here — only this one remains
    }
}
```

A block that adds one `add_header` of its own loses all the inherited ones. The solution is to repeat the needed headers or move the common set to a file and include it with `include` in each block.

One more detail: without the `always` flag, the `add_header` directive adds the header only to successful responses (2xx, 3xx), not to 4xx/5xx errors. Security headers need `always`.

### Choosing the server block

Nginx picks a `server` by the pair "address:port from `listen`" + "the `Host` header from `server_name`". If no `server_name` matches, the default server (`default_server`) for that port is used. A good practice is an explicit default server that rejects requests with an unknown `Host` (scanners and bots come by IP address):

```nginx
server {
    listen 443 ssl default_server;
    ssl_reject_handshake on;   # for HTTPS: don't serve a certificate for unknown names
}
server {
    listen 80 default_server;
    return 444;                # a special Nginx code: close the connection without a response
}
```

### The order of choosing a location

The rules for matching the request path against `location` are non-obvious, and they're asked about in interviews:

| Syntax | Type | Priority |
|---|---|---|
| `location = /health` | exact match | 1 — if it matches, the search ends immediately |
| `location ^~ /static/` | a prefix that disables regular expressions | 2 — if it's the longest matching prefix, regexes aren't checked |
| `location ~ \.php$` / `~*` | regular expression (`~*` — case-insensitive) | 3 — checked **in the order they appear in the config**, the first match wins |
| `location /api/` | ordinary prefix | 4 — the longest matching prefix is used if no regex matched |

The algorithm: Nginx finds the longest matching prefix and remembers it. If it's `=` — done. If it has `^~` — done. Otherwise it checks the regular expressions in order. The first match wins, and if none matches, the remembered prefix is used.

```nginx
location = /health      { return 200 "ok"; }          # only exactly /health
location ^~ /static/    { root /var/www; }            # static files: the regexes below won't intercept .js files from here
location ~* \.(js|css)$ { expires 30d; }              # any .js/.css outside /static/
location /api/          { proxy_pass http://app; }    # everything starting with /api/
location /              { proxy_pass http://frontend; }
```

### proxy_pass and the trailing slash

Another classic trap: the presence of a path (even just `/`) in `proxy_pass` changes which path the application receives.

```nginx
location /api/ {
    proxy_pass http://app;     # no path: the application gets the path AS IS — /api/users
}

location /api/ {
    proxy_pass http://app/;    # with the path "/": the matched part /api/ is REPLACED with / — the application gets /users
}
```

If the application is served under a prefix (`/api`) and the proxy strips this prefix, FastAPI needs to be told: `FastAPI(root_path="/api")` or `uvicorn --root-path /api`. Otherwise the `/docs` documentation will point to the wrong addresses of the OpenAPI schema.

### A full production example

```nginx
upstream app {
    least_conn;                                  # send to where there are fewer active connections
    server 10.0.11.10:8000 max_fails=3 fail_timeout=30s;
    server 10.0.11.11:8000 max_fails=3 fail_timeout=30s;
    keepalive 32;                                # keep up to 32 idle connections to the upstream open
}

# HTTP → HTTPS
server {
    listen 80;
    server_name api.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    http2 on;
    server_name api.example.com;

    # --- TLS ---
    ssl_certificate     /etc/letsencrypt/live/api.example.com/fullchain.pem;  # fullchain: with intermediate certificates, see [[networking]]
    ssl_certificate_key /etc/letsencrypt/live/api.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:SSL:10m;            # TLS session cache: repeat connections without a full handshake

    # --- security (see [[security]]) ---
    server_tokens off;                           # don't reveal the Nginx version in headers and error pages
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Content-Type-Options nosniff always;
    location ~ /\. { deny all; }                 # never serve .git, .env and other dot files

    # --- limits ---
    client_max_body_size 10m;                    # larger — a 413 response
    client_body_timeout 10s;                     # protection against slow body sending (slowloris-like attacks)

    # --- compression ---
    gzip on;
    gzip_types application/json text/css application/javascript;
    gzip_min_length 1024;

    location /api/ {
        proxy_pass http://app;

        proxy_http_version 1.1;                  # keepalive to the upstream works only with HTTP/1.1...
        proxy_set_header Connection "";          # ...and without the "Connection: close" header

        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Request-ID      $request_id;   # a unique request ID from Nginx — into the application logs, see [[fastapi]]

        proxy_connect_timeout 3s;
        proxy_read_timeout    30s;               # longer — a 504 response
        proxy_send_timeout    30s;
    }

    location /static/ {
        alias /var/www/static/;                  # Nginx itself serves static files, without Python
        expires 30d;
        access_log off;
    }
}
```

Why `keepalive` in the upstream and `proxy_http_version 1.1` with `Connection ""` matter: without them Nginx opens **a new TCP connection to the application for every request**. That means extra latency and thousands of connections in TIME_WAIT (see [[networking]]). At the same time, the application's keep-alive timeout must be greater than the time Nginx keeps an idle connection (`keepalive_timeout` in the upstream block, 60 seconds by default). Otherwise random 502s occur due to a race when the connection is closed (see [[networking]]).

### Load balancing

```nginx
upstream app {
    # the algorithm (round robin by default, see [[networking]])
    # least_conn;                 # to the server with the fewest active connections
    # ip_hash;                    # the client is bound to a server by IP
    # hash $request_uri consistent;  # consistent hashing by key, see [[distributed-systems]]

    server 10.0.11.10:8000 weight=3;                       # receives 3 times more requests
    server 10.0.11.11:8000;
    server 10.0.11.12:8000 backup;                         # only if the others are unavailable
    server 10.0.11.13:8000 max_fails=3 fail_timeout=30s;   # 3 errors in 30 s — exclude for 30 s
}
```

- **Passive health checks** (`max_fails`/`fail_timeout`) — a server is excluded only after real client requests have **already failed** on it. Active checks (a periodic request to `/health`) are absent in the free version of Nginx — they exist in the commercial Nginx Plus, in Traefik, Caddy, HAProxy and cloud load balancers.
- **Retrying on another server** (`proxy_next_upstream`): by default, on a connection error or timeout, Nginx retries the request on the next server. **Non-idempotent** requests (`POST`, `PATCH`) aren't retried by default (since version 1.9.13): if the first server managed to process the request but didn't respond, a retry would create a second order (see [[api]] on idempotency). Explicitly enabling retries for them (`non_idempotent`) is dangerous.

```nginx
proxy_next_upstream error timeout http_502 http_503;
proxy_next_upstream_tries 2;       # no more than 2 attempts — otherwise retries multiply the load during a general outage
```

### Buffering: protecting the application from slow clients

By default (`proxy_buffering on`), Nginx quickly takes **the whole** application response into its buffers (and if the response is large — into a temporary file) and immediately frees the connection to the upstream. Nginx itself then serves the response to a slow client (mobile internet), however long it takes. The body of the incoming request is buffered in the same way (`proxy_request_buffering on`): the application receives the request only once it has arrived in full.

Why this matters for Python: the application has a limited number of workers, DB connections and threads (see [[fastapi]]). Without buffering, a slow client would hold an application resource the whole time it downloads the response at a megabit per second. A hundred such clients — and the service is busy "serving out" rather than working. Slow request sending is the basis of the **slowloris** attack (holding many connections open, sending data a byte at a time).

Buffering must be **disabled** for streaming responses — SSE, streaming (see [[api]], [[fastapi]] on StreamingResponse), otherwise the client will receive the data only at the very end, in one chunk:

```nginx
location /api/events {
    proxy_pass http://app;
    proxy_buffering off;               # send data to the client immediately as it arrives
    proxy_read_timeout 1h;             # the connection is long-lived
}
```

The application can disable buffering for an individual response itself, with the `X-Accel-Buffering: no` header, without changing the Nginx config.

### WebSocket

A WebSocket starts as an ordinary HTTP request with the `Upgrade: websocket` and `Connection: Upgrade` headers (see [[api]]). These are so-called hop-by-hop headers: a proxy doesn't pass them on by default, so they must be passed explicitly:

```nginx
map $http_upgrade $connection_upgrade {    # map: compute a variable from the value of another
    default upgrade;
    ''      close;
}

location /ws/ {
    proxy_pass http://app;
    proxy_http_version 1.1;
    proxy_set_header Upgrade    $http_upgrade;
    proxy_set_header Connection $connection_upgrade;
    proxy_read_timeout 1h;                 # otherwise an idle connection is closed after 60 s by default
}
```

### Response caching

```nginx
proxy_cache_path /var/cache/nginx levels=1:2 keys_zone=api_cache:10m max_size=1g inactive=10m;

location /api/catalog/ {
    proxy_pass http://app;
    proxy_cache api_cache;
    proxy_cache_key "$scheme$host$request_uri";
    proxy_cache_valid 200 5m;                         # cache successful responses for 5 minutes
    proxy_cache_use_stale error timeout updating http_500 http_502 http_503;  # the application is down — serve a stale copy
    proxy_cache_lock on;                              # on a miss, ONE request goes to the application, the others wait for its result
    add_header X-Cache-Status $upstream_cache_status always;  # HIT/MISS/STALE — visible when debugging
}
```

- `proxy_cache_lock` — protection against **cache stampede** (see [[architecture]] on caching): when a popular entry expires, hundreds of concurrent requests don't all go to the application at once.
- `proxy_cache_use_stale` — stale data is better than an error: the product catalog will keep opening during an application outage.
- Never cache personal responses in a shared cache: the cache key above doesn't include the user, and someone else's profile would be served to everyone. By default Nginx doesn't cache responses with `Set-Cookie` and respects `Cache-Control: private`/`no-store` — the application must set these headers correctly (see [[api]]).

### Rate limiting

```nginx
limit_req_zone $binary_remote_addr zone=api_limit:10m rate=10r/s;   # 10 requests per second per IP; 10 MB of memory for counters
limit_req_zone $binary_remote_addr zone=login_limit:10m rate=5r/m;  # for login — 5 per minute (protection against password brute-forcing)

location /api/ {
    limit_req zone=api_limit burst=20 nodelay;   # allow a burst of up to 20 over the limit without delay
    limit_req_status 429;                        # by default Nginx responds with 503 — 429 is more correct (see [[api]])
    proxy_pass http://app;
}

location = /api/auth/login {
    limit_req zone=login_limit burst=5;
    limit_req_status 429;
    proxy_pass http://app;
}
```

- The algorithm is a **leaky bucket** (requests leak out at a constant rate). `burst` is the size of the bucket, that is, how many requests can accumulate over the limit. `nodelay` — process requests from the `burst` immediately rather than spreading them out over time.
- `limit_conn` — limiting the number of **concurrent connections** from one address.
- Nginx limits are counted separately on each server running Nginx. For a global limit across the whole cluster, or by API key/user, you need Redis at the application or gateway level (see [[system-design]] on a distributed rate limiter).

### The client's real IP behind a load balancer

If there's also a cloud load balancer in front of Nginx, `$remote_addr` is the load balancer's address. The `realip` module restores the client's address, but trusts the header **only from known proxies**:

```nginx
set_real_ip_from 10.0.0.0/16;          # addresses of the load balancers we trust
real_ip_header X-Forwarded-For;
real_ip_recursive on;                  # skip all trusted addresses in the chain, take the first untrusted one
```

You must not trust `X-Forwarded-For` from any source: a client can send `X-Forwarded-For: 1.2.3.4` itself and bypass IP-based limits (see [[devops]]). The same rule applies in the application: `uvicorn --proxy-headers --forwarded-allow-ips=<Nginx address>`.

### X-Accel-Redirect: the application checks permissions, Nginx serves the file

The task: serve private files (invoices, documents) only to those who have permission. Serving a large file through Python is slow and ties up a worker. The solution: the application checks permissions and responds with an **empty** response with a special header, and Nginx serves the file itself:

```nginx
location /protected/ {
    internal;                          # this location isn't accessible from outside — only via X-Accel-Redirect
    alias /var/files/;
}
```

```python
@app.get("/invoices/{invoice_id}/download")
def download_invoice(invoice_id: int, user: CurrentUser, db: DbSession):
    invoice = db.get(Invoice, invoice_id)
    if invoice is None or invoice.user_id != user.id:      # the permission check is in the application (see [[security]] on IDOR)
        raise HTTPException(404)
    return Response(headers={"X-Accel-Redirect": f"/protected/invoices/{invoice.file_name}"})
```

For files in S3, the analog is a presigned URL (see [[cloud]]).

### Logs: where the time goes

```nginx
log_format json_log escape=json '{'
    '"time":"$time_iso8601",'
    '"request_id":"$request_id",'
    '"remote_addr":"$remote_addr",'
    '"request":"$request",'
    '"status":$status,'
    '"bytes":$body_bytes_sent,'
    '"request_time":$request_time,'                 # the full time: from the client's first byte to the last byte of the response
    '"upstream_addr":"$upstream_addr",'
    '"upstream_status":"$upstream_status",'
    '"upstream_response_time":"$upstream_response_time"'  # how long the application took to produce the response
'}';
access_log /var/log/nginx/access.log json_log;
```

Comparing the two times immediately shows where the problem is:
- a large `upstream_response_time` — a slow application (next, look at its metrics, the DB — see [[database]]);
- a large `request_time` with a small `upstream_response_time` — a slow client or network; the application has nothing to do with it;
- an `upstream_addr` with several addresses — the request was retried on another server (`proxy_next_upstream`).

### Proxy error codes: what they mean

| Code | Meaning | Typical causes |
|---|---|---|
| **502 Bad Gateway** | the upstream responded incorrectly or closed the connection | the application isn't running or crashed, a wrong address/port in `proxy_pass`, the application listens on `127.0.0.1` in a container, a keep-alive timeout race (see [[networking]]), the process was killed by the OOM killer |
| **503 Service Unavailable** | no available upstreams, or a limit was hit | all servers excluded by `max_fails`, `limit_req` without `limit_req_status 429` |
| **504 Gateway Timeout** | the upstream didn't respond in time | a slow request longer than `proxy_read_timeout` (60 s by default): heavy SQL, a hung external call without a timeout (see [[distributed-systems]]) |
| **499** (a non-standard Nginx code) | the client closed the connection without waiting for the response | the client or an upstream load balancer got tired of waiting — often a symptom of a slow application; the client's timeout is shorter than the response time |
| **413 Content Too Large** | the request body is larger than `client_max_body_size` (1 MB by default) | file uploads — increase the limit for the relevant location |
| **400 Request Header Or Cookie Too Large** | headers are too large | bloated cookies, a huge JWT (see [[api]]) — `large_client_header_buffers` |

### The timeout chain

A request passes through several layers, and each has its own timeout: client → load balancer → Nginx → application → DB/external API. The rule: **the timeout of an inner layer must be smaller than that of an outer one**. Then the layer closest to the cause fires first and returns a meaningful error (for example, the application responds "external service unavailable"), rather than an outer layer silently cutting off the request with a 504. The reverse situation — Nginx waits 60 seconds while the load balancer in front of it waits 30 seconds — produces responses nobody is waiting for anymore and confusion in the logs (see [[distributed-systems]] on deadline propagation).

### Operations

```bash
nginx -t                  # check the configuration syntax — ALWAYS before reloading
nginx -s reload           # apply the new configuration without downtime
nginx -T                  # print the resulting configuration with all includes — handy for debugging
```

`reload` is performed smoothly: the master checks the new config and starts new workers with it, while the old workers stop accepting new connections and exit once they finish their current requests. If the new config is invalid, Nginx keeps running with the old one.

In Docker images, configuration is often parameterized with environment variables via templates: at startup, the official `nginx` image processes `/etc/nginx/templates/*.template` files through `envsubst`.

---

## Traefik

A reverse proxy written in Go, designed for **dynamic** environments: Docker, Kubernetes, containers that constantly appear and disappear. The main idea: route configuration isn't written by hand but is **discovered automatically** (service discovery) from the labels of containers or Kubernetes objects. Start a container with labels — and Traefik immediately starts sending traffic to it, without reloading or editing configs.

### Core concepts

```
Request → EntryPoint (port :443) → Router (rule: Host + Path) → Middlewares (processing chain) → Service (load balancing) → containers
```

- **EntryPoint** — the port on which Traefik accepts traffic (`web` — `:80`, `websecure` — `:443`).
- **Router** — a request-matching rule: `Host(\`api.example.com\`) && PathPrefix(\`/v1\`)`. It determines which middlewares to apply and which service to send the request to.
- **Middleware** — processing of the request along the way: redirect to HTTPS, stripping a prefix, rate limiting, headers, authentication, retries, circuit breaker.
- **Service** — a group of backend addresses and the way of balancing between them.
- **Provider** — a source of configuration: Docker, Kubernetes, files, Consul and others.

The configuration is split into two parts:
- **Static** — set at startup and requires a restart: entry points, providers, certificate issuance.
- **Dynamic** — routers, services, middlewares. Changes on the fly: comes from providers.

### Example: Docker Compose with automatic HTTPS

```yaml
services:
  traefik:
    image: traefik:v3.2
    command:
      - --providers.docker=true
      - --providers.docker.exposedbydefault=false        # publish only containers with traefik.enable=true
      - --entrypoints.web.address=:80
      - --entrypoints.websecure.address=:443
      - --entrypoints.web.http.redirections.entrypoint.to=websecure   # all HTTP → HTTPS
      - --entrypoints.web.http.redirections.entrypoint.scheme=https
      - --certificatesresolvers.le.acme.email=admin@example.com
      - --certificatesresolvers.le.acme.storage=/letsencrypt/acme.json
      - --certificatesresolvers.le.acme.httpchallenge.entrypoint=web  # proving domain ownership via HTTP
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro   # to see containers (see the security section below)
      - letsencrypt:/letsencrypt                        # certificates must survive a restart

  api:
    image: registry.example.com/orders-api:1.4.2
    deploy:
      replicas: 3                                       # Traefik itself balances across all replicas
    labels:
      - traefik.enable=true
      - traefik.http.routers.api.rule=Host(`api.example.com`)
      - traefik.http.routers.api.entrypoints=websecure
      - traefik.http.routers.api.tls.certresolver=le    # a Let's Encrypt certificate will be issued and renewed automatically
      - traefik.http.routers.api.middlewares=api-ratelimit,api-headers
      - traefik.http.services.api.loadbalancer.server.port=8000
      - traefik.http.services.api.loadbalancer.healthcheck.path=/health/ready   # active health checks
      - traefik.http.services.api.loadbalancer.healthcheck.interval=10s
      - traefik.http.middlewares.api-ratelimit.ratelimit.average=100
      - traefik.http.middlewares.api-ratelimit.ratelimit.burst=50
      - traefik.http.middlewares.api-headers.headers.stsSeconds=31536000

volumes:
  letsencrypt:
```

The entire route configuration lives **next to the service**, in its labels. Adding a new service means adding a container with labels, not editing the proxy's shared config.

### Useful middlewares

- `stripPrefix` — strip a path prefix (analogous to the slash in Nginx's `proxy_pass`; don't forget `root_path` in FastAPI).
- `redirectScheme` — redirect to HTTPS.
- `headers` — security headers, CORS.
- `rateLimit`, `inFlightReq` — limiting the request rate and the number of concurrent requests.
- `retry` — retry on a connection error (with the same idempotency caveats as with Nginx).
- `circuitBreaker` — a circuit breaker (see [[distributed-systems]]) at the proxy level: for example, stop sending traffic to a service when the share of network errors exceeds 30%.
- `forwardAuth` — before proxying, send a request to an **external authentication service**. If it responded with 2xx — let the request through (with added headers about the user); otherwise return its response. Lets you move token verification out of each service into one place (see [[architecture]] on API Gateway).
- `basicAuth`, `ipAllowList` — simple protection for internal interfaces.

### Traefik in Kubernetes

Traefik works as an ingress controller: it reads standard `Ingress` objects or its own CRDs (Custom Resource Definitions — custom Kubernetes object types), which are more expressive:

```yaml
apiVersion: traefik.io/v1alpha1
kind: IngressRoute
metadata:
  name: orders-api
spec:
  entryPoints: [websecure]
  routes:
    - match: Host(`api.example.com`) && PathPrefix(`/orders`)
      kind: Rule
      middlewares:
        - name: api-ratelimit
      services:
        - name: orders-api          # a Kubernetes Service
          port: 8000
  tls:
    certResolver: le
```

### Traefik pitfalls

- **Access to the Docker socket**: access to `/var/run/docker.sock` is effectively root access to the host (through the Docker API you can start a privileged container). If Traefik is compromised, the host is compromised too. The `:ro` flag doesn't protect against this: it restricts writing to the socket file itself, not API calls through it. Safer — a **docker socket proxy**: an intermediate container that lets Traefik only read the list of containers.
- **The dashboard** (Traefik's web interface) must not be published without authentication: `--api.insecure=true` is only for local development.
- **Labels sprawl**: a complex service has dozens of label lines, and a typo in a middleware name silently breaks a route. Look for errors in Traefik's logs and on the dashboard.
- **Version differences**: syntax and middleware names changed between v1, v2 and v3 (for example, `ipWhiteList` → `ipAllowList` in v3). Examples from the internet need to be checked against the version.

---

## Caddy

A web server and reverse proxy written in Go whose main idea is **security and simplicity by default**. It's famous for **automatic HTTPS**: just specify the domain name, and Caddy will issue a certificate itself (Let's Encrypt / ZeroSSL), renew it, set up the HTTP-to-HTTPS redirect and enable modern protocols, including HTTP/3.

### Caddyfile: a minimal example

```caddyfile
api.example.com {
    reverse_proxy app:8000
}
```

These three lines give you: HTTPS with an automatically issued and renewed certificate, a redirect from HTTP, HTTP/2 and HTTP/3, proxying with the correct `X-Forwarded-For` / `X-Forwarded-Proto` / `X-Forwarded-Host` headers. An equivalent Nginx configuration would take dozens of lines plus a separate certbot setup for certificates.

### A more complete example

```caddyfile
{
    email admin@example.com          # global options: the contact for notifications from the certificate authority
}

api.example.com {
    encode zstd gzip                 # response compression

    header {
        Strict-Transport-Security "max-age=31536000; includeSubDomains"
        X-Content-Type-Options nosniff
        -Server                      # remove the Server header
    }

    handle_path /static/* {          # handle_path strips the /static prefix
        root * /var/www/static
        file_server
    }

    handle /api/* {
        reverse_proxy app-1:8000 app-2:8000 app-3:8000 {
            lb_policy least_conn             # the load balancing algorithm
            health_uri /health/ready         # active health checks
            health_interval 10s
            lb_try_duration 5s               # if a server is unavailable, try others for 5 s
            transport http {
                dial_timeout 3s
                response_header_timeout 30s
            }
        }
    }

    handle {
        respond "Not found" 404
    }

    log {
        output file /var/log/caddy/api.log
        format json
    }
}
```

- `handle` — mutually exclusive blocks: the first one matching the more specific path is executed, like Nginx's `location` blocks, but with more predictable rules.
- For SSE and streaming, Caddy itself immediately sends data to the client if the response has the `text/event-stream` type. For other cases there's `flush_interval -1` inside `reverse_proxy`.

### On-demand TLS: clients' own domains in SaaS

A strength of Caddy for multi-tenant products (see [[architecture]] on multi-tenancy): clients connect **their own domains** (`shop.client-company.com` → your service), and a certificate for each one is issued **automatically on the first request**:

```caddyfile
{
    on_demand_tls {
        ask http://app:8000/internal/domain-allowed   # before issuing a certificate — ask the application
    }
}

https:// {
    tls {
        on_demand
    }
    reverse_proxy app:8000
}
```

The `ask` endpoint is essential: the application responds with 200 only if the domain is really registered by a client in your system. Without this check, anyone could point arbitrary domains at your server and make Caddy issue certificates for them, hitting the certificate authority's rate limits.

### Configuration via API

Inside Caddy, the whole configuration is JSON. The Caddyfile is just a convenient format that is converted into this JSON. An **admin API** runs on `localhost:2019`, through which the configuration can be changed on the fly without a restart. This lets you manage routes programmatically, for example from your application.

### Caddy pitfalls

- **Certificate storage**: Caddy stores certificates and keys in its data directory (`/data` in the Docker image). If it's not moved to a volume, certificates are reissued every time the container is recreated, and you can hit Let's Encrypt's limits on the number of issuances. With several Caddy instances, shared certificate storage is needed.
- **Plugins require rebuilding**: some features (for example, rate limiting) aren't built in but are plugins. Caddy is built with them into a single binary via the `xcaddy` utility, meaning you need your own image.
- The ecosystem and number of ready-made recipes are smaller than Nginx's; for very fine-grained tuning (complex caching, tricky rules) the capabilities may not be enough.

---

## Comparison and choice

| | Nginx | Traefik | Caddy |
|---|---|---|---|
| Language | C | Go | Go |
| Configuration model | static files, `reload` | auto-discovery (Docker, Kubernetes) + files | Caddyfile / JSON + admin API |
| Changing routes | edit a file + `nginx -s reload` | on the fly, from container labels | on the fly via the API or reload |
| Automatic HTTPS | no (certbot, cert-manager) | yes (ACME) | yes, by default |
| Active health checks | only in Nginx Plus | yes | yes |
| Response caching | powerful, built in | no (only plugins) | via plugins |
| Rate limiting | built in | a built-in middleware | a plugin |
| Performance | the benchmark | high | high |
| Ecosystem and documentation | huge | large | medium |
| Strength | control, performance, static files, cache | dynamic container environments | simplicity, automatic HTTPS, on-demand TLS |

**How to choose:**
- **Nginx** — a reliable default choice when you need full control: fine-tuning, caching, serving static files, high load. You must understand it in any case: it's found almost everywhere.
- **Traefik** — when there are many services and they change often in Docker/Kubernetes, and you want routing to be configured automatically along with the service's deployment.
- **Caddy** — small projects, pet projects, a single server where simplicity and "HTTPS out of the box" matter. Also SaaS where clients connect their own domains.

**Other options worth knowing about:**
- **HAProxy** — a specialized high-performance load balancer (L4 and L7) with very advanced health checks. Often placed in front of databases and in high-load systems.
- **Envoy** — a proxy from Lyft, the basis of service meshes (Istio) and many API Gateways. Configured via API, with advanced built-in mechanisms for retries, circuit breaking and tracing (see [[distributed-systems]]).
- **Cloud load balancers** (AWS ALB, GCP Load Balancer, Yandex ALB — see [[cloud]]) — a managed reverse proxy. In the cloud, these alone are often enough, without your own Nginx.
- **Kubernetes**: the popular ingress controller **ingress-nginx** (based on Nginx) was announced in November 2025 as a project whose maintenance is ending. New clusters increasingly use the **Gateway API** — a more expressive standard replacement for the `Ingress` object, supported by Traefik, Envoy Gateway, Istio, NGINX Gateway Fabric and others.

---

## Checklist: a reverse proxy in front of a Python application

- [ ] TLS: only TLS 1.2+, a certificate with the full chain, automatic renewal, expiry monitoring (see [[networking]]).
- [ ] HTTP → HTTPS redirect, HSTS header (see [[security]]).
- [ ] `Host`, `X-Forwarded-For`, `X-Forwarded-Proto`, `X-Request-ID` are passed; the application trusts them **only** from the proxy (`--proxy-headers --forwarded-allow-ips`).
- [ ] Keep-alive to the upstream is enabled; the application's keep-alive timeout is greater than the proxy's (see [[networking]]).
- [ ] Timeouts are set deliberately and are consistent along the chain.
- [ ] `client_max_body_size` (or its analog) matches real uploads.
- [ ] Buffering is enabled for ordinary responses and disabled for SSE/streaming; for WebSocket, `Upgrade`/`Connection` are passed.
- [ ] Rate limiting at least on sensitive endpoints (login, password reset).
- [ ] Dot files aren't served, the server version is hidden, internal interfaces (dashboard, `/metrics`, admin) are closed off from the internet.
- [ ] Logs in JSON with upstream time and request ID.
- [ ] Health checks are configured; unhealthy instances are excluded from load balancing.
- [ ] The configuration is checked before applying (`nginx -t`) and stored in git (see [[git]]), rather than edited by hand on the server.
