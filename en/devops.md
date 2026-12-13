# 8. DevOps and Infrastructure

A backend developer doesn't have to be a DevOps Engineer, but should be able to deploy and maintain their own application in production independently. Each special term is explained in parentheses at first use.

## Linux

### File system and permissions

```bash
ls -l app.py
# -rw-r--r-- 1 user group 1234 Nov 3 10:00 app.py
```

Permissions are split into three groups of three bits (read/write/execute) for the owner, the group and others:

```bash
chmod 755 script.sh   # owner: rwx (7), group: r-x (5), others: r-x (5)
chmod +x script.sh    # add execute permission for everyone who already has read permission
chown user:group file # change the file's owner and group
```

### Processes and signals

```bash
ps aux | grep python     # list running processes
kill -15 1234             # SIGTERM — a request to terminate gracefully (graceful shutdown, see [[fastapi]])
kill -9 1234               # SIGKILL — immediate forced termination, with no chance to "clean up after itself"
```

A process can catch and handle most signals (for example, perform cleanup — releasing resources — before terminating upon receiving `SIGTERM`), but not `SIGKILL` — this signal is handled directly by the OS kernel, bypassing the process.

### Systemd

The standard init system in modern Linux distributions (the process with PID 1 that manages the startup and lifecycle of other processes/services) and service manager:

```ini
# /etc/systemd/system/myapp.service
[Unit]
Description=My FastAPI App
After=network.target

[Service]
ExecStart=/usr/bin/python3 -m uvicorn app.main:app
# automatic restart if the process crashes (comments in unit files — only on their own line)
Restart=always
User=appuser

[Install]
WantedBy=multi-user.target
```

```bash
systemctl start myapp
systemctl enable myapp   # start automatically at system boot
journalctl -u myapp -f   # view the service's logs in real time
```

### Environment variables

A way of passing configuration into the application without hardcoding values into the code — critical for secrets (passwords, API keys) and values that differ between environments (dev/staging/production):

```bash
export DATABASE_URL="postgresql://user:pass@localhost/db"
```

See [[fastapi]] on `pydantic-settings` — the standard way to read environment variables in a Python application with validation.

### SSH (Secure Shell)

A protocol for secure remote access to a server over an encrypted connection:

```bash
ssh-keygen -t ed25519           # generate a key pair (private + public)
ssh-copy-id user@server          # copy the public key to the server for passwordless login
ssh user@server
scp file.txt user@server:/path/  # copy a file to a remote server over the same protocol
```

Key-based authentication (rather than password-based) is a standard security practice: the private key is never sent over the network; the server verifies possession of it via a cryptographic challenge-response.

### Networking basics

```bash
curl -I https://example.com        # HEAD request, response headers only
netstat -tlnp                        # list open ports and the processes listening on them
ping example.com                     # check host reachability over the network
dig example.com                      # DNS query (see below)
```

### Bash scripting

```bash
#!/bin/bash
set -euo pipefail   # e: fail on any error; u: fail on use of an undefined variable; pipefail: fail if any command in a pipe fails

for file in *.log; do
    if [[ -s "$file" ]]; then   # -s: the file exists and is not empty
        gzip "$file"
    fi
done
```

`set -euo pipefail` — the standard "protective" line at the start of production bash scripts, preventing errors from being silently ignored halfway through execution.

## Docker

### Dockerfile

A text recipe for building an image (an immutable "snapshot" of the file system and the application's dependencies):

```dockerfile
FROM python:3.12-slim AS builder
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN pip install uv && uv sync --frozen --no-dev

FROM python:3.12-slim
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY . .
ENV PATH="/app/.venv/bin:$PATH"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### Multi-stage builds

In the example above there are two stages (`builder` and the final one): the first stage installs dependencies (including compilers and build tools needed only for installation, not for running the application), the second copies only the finished result (`.venv` — the virtual environment) without the extra build tools. This reduces the size of the final image and shrinks the attack surface (the set of potentially vulnerable components available to an attacker).

### Docker Compose

A tool for describing and running several related containers with one command (application + DB + Redis for local development):

```yaml
services:
  app:
    build: .
    ports: ["8000:8000"]
    environment:
      DATABASE_URL: postgresql://user:pass@db/mydb
    depends_on: [db]
  db:
    image: postgres:16
    environment:
      POSTGRES_PASSWORD: pass
    volumes: ["pgdata:/var/lib/postgresql/data"]

volumes:
  pgdata:
```

### Volumes

A mechanism for persisting a container's data beyond its lifecycle — without a volume, all data written inside the container (for example, DB files) would be lost when it's deleted/recreated, since the container's file system is ephemeral by default (temporary, living no longer than the container itself).

### Networks

By default Docker isolates containers from each other at the network level; `docker-compose` automatically creates a shared network for the services of one project, letting them reach each other by service name as a hostname (`db`, rather than an IP address, which may change when the container is recreated).

### Container lifecycle

```bash
docker build -t myapp .
docker run -d --name myapp-instance myapp   # -d: detached, in the background
docker stop myapp-instance    # sends SIGTERM, then SIGKILL after a timeout if the process didn't exit on its own
docker logs -f myapp-instance
docker exec -it myapp-instance bash   # run a command (here — open a shell) inside an already running container
```

## CI/CD (Continuous Integration / Continuous Deployment)

**CI (Continuous Integration)** — the practice of frequently (on every push/pull request) automatically merging code changes with automatic test runs, to detect conflicts and regressions (see [[testing]]) as early as possible rather than at the manual testing stage before a release.

**CD (Continuous Deployment/Delivery)** — automatically deploying code that has passed CI to a staging/production environment with no (or almost no) manual intervention.

```yaml
# .github/workflows/ci.yml (GitHub Actions)
name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env: { POSTGRES_PASSWORD: test }
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install uv && uv sync
      - run: uv run pytest --cov=app
      - run: uv run ruff check .   # a linter — static analysis of style and potential code errors
  deploy:
    needs: test   # the deploy runs only if the "test" job succeeded
    if: github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    steps:
      - run: ./deploy.sh
```

**Build pipeline** — the sequence of automated steps from source code to a finished artifact (the build result: a Docker image, a built package). **Deployment pipeline** — the sequence of steps from a finished artifact to an application running in the target environment (including, for example, DB migrations — see [[database]] — before switching traffic to the new version).

## Web infrastructure

### Nginx and reverse proxy

Here — a basic example. A detailed look at Nginx, Traefik and Caddy is in [[reverse-proxy]].

**Reverse proxy** — a server that accepts external requests and forwards them to internal backend servers, hiding their real infrastructure from the client:

```nginx
server {
    listen 443 ssl;
    server_name api.example.com;
    ssl_certificate /etc/ssl/cert.pem;
    ssl_certificate_key /etc/ssl/key.pem;

    location / {
        proxy_pass http://127.0.0.1:8000;   # forwarding to Uvicorn running locally
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

Nginx as a reverse proxy in front of Uvicorn (see [[fastapi]]) is typically responsible for TLS termination (decrypting HTTPS), serving static files directly (without loading the Python application), and basic protection (request body size limits, timeouts).

### Load balancing

Distributing incoming requests across several instances of a backend service (see [[fastapi]] on multiple worker processes) to spread the load and for fault tolerance (if one instance goes down, the load balancer redirects traffic to the others):

```nginx
upstream backend {
    server 127.0.0.1:8000;
    server 127.0.0.1:8001;
    server 127.0.0.1:8002;
}
server {
    location / {
        proxy_pass http://backend;   # round-robin by default — requests are distributed in a circle
    }
}
```

### TLS/SSL

Covered in detail in [[api]] — the encryption protocol that provides HTTPS.

### DNS (Domain Name System)

A distributed system that translates human-readable domain names (`example.com`) into server IP addresses:

```bash
dig example.com A      # A record — IPv4 address
dig example.com CNAME  # CNAME — an alias to another domain name
```

An important detail for a backend developer is the **TTL of a DNS record** (the time for which clients/intermediate DNS servers cache the result): when a server's IP address changes (for example, when migrating to new infrastructure), some clients will keep going to the old address until the TTL expires — this has to be taken into account when planning zero-downtime migrations.

### HTTP caching

Covered in detail in [[api]] (`Cache-Control`, `ETag`) — at the infrastructure level, caching is often additionally implemented via a CDN (Content Delivery Network — a geographically distributed network of servers storing copies of static content closer to the user).

## Monitoring

### Application logs

```python
import logging
import structlog  # structlog — a library for structured (not just text) logging

logger = structlog.get_logger()
logger.info("order_created", order_id=order.id, user_id=user.id, total=order.total)
```

**Structured logging** (writing in a machine-readable format, for example JSON, with explicit fields rather than free text) significantly simplifies subsequent searching and aggregation of logs in systems like Elasticsearch/Loki — you can search precisely for `order_id=42` rather than parse text with regular expressions.

### Metrics

Numerical indicators collected over time to observe the state of the system: requests per second, response time (latency), error rate, CPU/memory usage.

### Prometheus and Grafana

**Prometheus** — a system for collecting and storing metrics using the **pull** model (Prometheus itself periodically scrapes applications via the HTTP endpoint `/metrics`, rather than applications "pushing" metrics somewhere themselves):

```python
from prometheus_client import Counter, Histogram

REQUEST_COUNT = Counter("http_requests_total", "Total HTTP requests", ["method", "status"])
REQUEST_LATENCY = Histogram("http_request_duration_seconds", "Request latency")

@app.middleware("http")
async def track_metrics(request, call_next):
    with REQUEST_LATENCY.time():
        response = await call_next(request)
    REQUEST_COUNT.labels(method=request.method, status=response.status_code).inc()
    return response
```

**Grafana** — a tool for visualizing metrics (from Prometheus and other sources) through configurable dashboards (panels with charts) and alerting (automatic notifications when a metric goes past a threshold, for example "error rate > 5% over the last 5 minutes").

### Distributed tracing and OpenTelemetry

**Distributed tracing** — a way to follow the path of a single request through many services in a microservice architecture (see [[architecture]]): each request gets a unique trace ID passed between services, and each operation along this path gets its own span (a time interval with the metadata of a specific operation), which makes it possible to build a complete timeline of where exactly the request spent its time (in which service, in which specific DB call).

**OpenTelemetry** — an open, vendor-neutral standard and set of libraries for collecting logs, metrics and traces in a unified way, which are then exported to any compatible analysis system (Jaeger, Grafana Tempo, commercial APM — Application Performance Monitoring — solutions).

```python
from opentelemetry import trace

tracer = trace.get_tracer(__name__)

@app.get("/orders/{order_id}")
async def get_order(order_id: int):
    with tracer.start_as_current_span("fetch_order_from_db"):  # an explicit span for a specific operation
        order = await db.fetch_order(order_id)
    return order
```

Without distributed tracing, diagnosing "which of the 10 services in the call chain caused a 2-second response delay" turns into a scattered search through each service's logs separately — with tracing it's one query to the tracing system that shows the complete picture at once.

---

## Additionally: what else a Middle should know

### Health checks: liveness vs readiness

The orchestrator (Kubernetes, a load balancer) needs to know whether a service instance is alive and whether traffic can be sent to it. These are **different** questions:

- **Liveness** — "has the process hung?". If the check fails, the container is **restarted**. It should be as simple as possible: the process responds to HTTP — so it's alive.
- **Readiness** — "is it ready to receive traffic right now?". If not, the instance is **temporarily removed from load balancing**, but not restarted. Here it's appropriate to check dependencies (is the DB reachable) and whether warm-up has completed.
- **Startup** — for slow-starting applications: until it passes, liveness isn't checked.

```python
@app.get("/health/live")
async def live():
    return {"status": "ok"}  # without touching the DB!

@app.get("/health/ready")
async def ready(request: Request):
    await request.app.state.db_pool.execute("SELECT 1")
    return {"status": "ready"}
```

**A classic mistake** is checking the DB in liveness: during a short DB outage, Kubernetes will start restarting **all** instances of the service at once, turning a small problem into a complete outage (a cascading failure).

### Kubernetes — the minimum for a backend developer

**Kubernetes (K8s)** — a container orchestrator: runs containers on a cluster of machines, restarts crashed ones, scales, rolls out new versions.

```yaml
apiVersion: apps/v1
kind: Deployment          # Deployment — a description of the desired state: which image, how many copies
metadata:
  name: orders-api
spec:
  replicas: 3
  selector:
    matchLabels: { app: orders-api }
  template:
    metadata:
      labels: { app: orders-api }
    spec:
      containers:
        - name: api
          image: registry.example.com/orders-api:1.4.2   # a specific tag, not latest
          ports: [{ containerPort: 8000 }]
          envFrom:
            - configMapRef: { name: orders-config }       # configuration
            - secretRef: { name: orders-secrets }         # secrets
          resources:
            requests: { cpu: "250m", memory: "256Mi" }    # guaranteed resources (for scheduling)
            limits: { memory: "512Mi" }                   # the ceiling: exceed the memory — the container is killed (OOMKilled)
          readinessProbe:
            httpGet: { path: /health/ready, port: 8000 }
          livenessProbe:
            httpGet: { path: /health/live, port: 8000 }
```

The main objects:
- **Pod** — the minimal unit: one or more containers with a shared network. Ephemeral — it can be recreated on another machine at any moment (hence the stateless requirement, see [[architecture]]).
- **Deployment** — manages a set of identical Pods and their updates.
- **Service** — a stable internal address (DNS name) and load balancing across Pods.
- **Ingress** — rules for routing external HTTP traffic to Services (the role of the Nginx reverse proxy, see above).
- **ConfigMap / Secret** — configuration and secrets passed into containers (a Secret is only base64-encoded by default, not encrypted — see [[security]]).
- **HPA (Horizontal Pod Autoscaler)** — automatically changes the number of replicas based on metrics (CPU, RPS).

Important for Python: with `limits.memory` and several Uvicorn workers (see [[fastapi]]), the memory limit is shared among all processes of the container. In Kubernetes, people often run **one worker per container** and scale by the number of Pods.

### Deployment strategies

- **Rolling update** — the default in Kubernetes: Pods of the new version replace the old ones one at a time. This means that for some time **both versions run simultaneously** — against the same DB.
- **Blue-Green** — two complete environments: the old one ("blue") serves traffic, the new one ("green") is brought up alongside; traffic switching is instant, rollback means switching back.
- **Canary release** — the new version first receives a small share of traffic (for example, 5%); if error metrics are normal, the share is increased.
- **Feature flags** — new code is rolled out turned off and is turned on by configuration (for some users or all) without a deployment. It separates "deploy" from "release". Requires discipline: remove flags that have served their purpose, otherwise the code becomes overgrown with branches.

The consequence for DB migrations (see [[database]]): since the old and new versions of the code run simultaneously, a migration must be compatible **with both**. The **expand/contract** pattern: first add the new thing (a column) so that the old code doesn't break → deploy code that uses the new thing → remove the old thing in a separate release.

### The Twelve-Factor App

A set of principles for cloud services. The key ones for a Middle:
- **Config** — configuration in environment variables, not in code (see above, [[fastapi]] on pydantic-settings).
- **Backing services** — the DB, Redis, the broker are attached resources whose address is set by configuration.
- **Processes** — processes are stateless; state lives in external stores (see [[architecture]]).
- **Disposability** — fast startup and a correct graceful shutdown (see [[fastapi]]).
- **Dev/prod parity** — environments are as similar as possible (the same PostgreSQL in tests via Testcontainers, see [[testing]], not SQLite).
- **Logs** — the application writes logs to stdout as an event stream; collecting and storing them is the infrastructure's job.

### Practices for Docker images

- Run the application **not as root** (`USER appuser` in the Dockerfile) — if the container is compromised, the attacker has fewer capabilities (see [[security]] on least privilege).
- `.dockerignore` — don't copy `.git`, `.env`, `node_modules`, local venvs into the image.
- Pin base image versions (`python:3.12.7-slim`, or better by digest — the image's hash), not `latest`: otherwise the same build today and tomorrow produces different images.
- Layer order: first copy the dependency files and install them, then the code (as in the example above) — then when the code changes, the dependency layer is taken from the cache, and the build is several times faster.
- **The exec form of CMD** (`CMD ["uvicorn", ...]`), not the shell form (`CMD uvicorn ...`): in the shell form, PID 1 is `/bin/sh`, which doesn't pass `SIGTERM` on to the application, and graceful shutdown doesn't work — the container gets killed by `SIGKILL` after the timeout.

### Observability: request ID, SLO, alerts

- **Correlation ID / request ID** — a unique identifier assigned to a request on entry (or taken from the `X-Request-ID` header), added to **all** logs of that request and passed on to downstream services. It lets you find all logs related to a specific user complaint with a single search. OpenTelemetry (see above) provides a trace ID that can be used the same way.
- **SLI / SLO / error budget**: **SLI (Service Level Indicator)** — a measurable indicator ("the share of requests processed successfully in under 300 ms"); **SLO (Service Level Objective)** — the target ("99.9% over 30 days"); **error budget** — the allowed amount of "bad" (0.1%): while the budget isn't exhausted, you can afford the risk of frequent releases; once it's exhausted, the priority is stability.
- **Methods for choosing metrics**: **RED** for services — Rate (requests per second), Errors, Duration; **USE** for resources — Utilization, Saturation (queueing), Errors.
- Alert on **symptoms** that users feel (the share of errors has grown, p99 latency), not on every internal cause (CPU at 80%) — otherwise on-call engineers drown in noise and miss what matters.

### Diagnosing problems on a Linux server

The minimal set of commands when "the service is slow" or "it's down":

```bash
top / htop                  # CPU and memory load by process
free -h                     # memory: how much is free, how much is used for the file system cache
df -h                       # disk space — a full disk (often from logs) is a classic cause of outages
du -sh /var/log/*           # what exactly is taking up space
ss -tlnp                    # which ports are listening and by which processes (the modern replacement for netstat)
ss -s                       # connection summary: thousands of connections in TIME_WAIT — something to think about
lsof -p <PID> | wc -l       # how many file descriptors the process has open
ulimit -n                   # the descriptor limit: "Too many open files" — you've hit it
dmesg -T | grep -i oom      # whether the kernel's OOM killer killed the process (Out Of Memory killer — kills processes when memory runs out)
journalctl -u myapp --since "10 min ago"
strace -p <PID> -f          # which system calls the process is making right now (what it's "hanging" on)
```

The order of thinking: first **resources** (CPU, memory, disk, descriptors, connections), then **logs** and **metrics** for the period of the problem, then — what changed right before it started (a deployment, traffic growth, a configuration change).

### Networking: what a backend developer needs to understand

- **`127.0.0.1` vs `0.0.0.0`**: an application listening on `127.0.0.1` (localhost) is reachable only from inside the same machine/container. Inside a Docker container you need to listen on `0.0.0.0` (all interfaces) — otherwise "the container is running, the port is published, but you can't connect from outside". A classic mistake.
- **A TCP connection** is established with a three-way handshake (SYN → SYN-ACK → ACK), plus a TLS handshake on top — these are noticeable delays. That's why HTTP clients and connection pools must be **reused**: create an `httpx.AsyncClient` once per application (for example, in lifespan, see [[fastapi]]), not per request. Otherwise — extra latency and exhaustion of ephemeral ports (temporary ports the OS allocates for outgoing connections) due to many connections in the `TIME_WAIT` state.
- **Proxy headers**: behind Nginx/a load balancer, the application sees the proxy's IP rather than the client's, and HTTP instead of HTTPS. The proxy passes the real values in `X-Forwarded-For` / `X-Forwarded-Proto`; Uvicorn must trust them (`--proxy-headers --forwarded-allow-ips=<proxy address>`). You must not trust these headers **from anyone** — a client can forge `X-Forwarded-For` and bypass IP-based rate limiting (see [[api]]).
- **DNS inside Docker/Kubernetes**: services find each other by name (`db`, `orders-api.default.svc.cluster.local`); when there are connection problems, first check whether the name resolves from inside the container.

### Logs: rotation and volume

Logs without rotation will one day fill up the disk. For ordinary files — `logrotate`; for Docker — log driver limits (`max-size`, `max-file`), otherwise a container's JSON log files grow indefinitely. In Kubernetes, an agent (Fluent Bit, Promtail/Alloy) collects logs from stdout and sends them to centralized storage (Loki, Elasticsearch). A permanent `DEBUG` level in production is expensive (storage volume) and risky (sensitive data ends up in debug logs more often, see [[security]]).
