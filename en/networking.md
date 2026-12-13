# Networking for Backend Developers

A backend service is a program that spends most of its time communicating over the network: with clients, the DB, the cache, other services. Many "mysterious" production problems — intermittent 502s, timeouts, "can't connect from the container", "after a DB switchover the service doesn't see the new one" — are explained by networking fundamentals. Plus the classic interview question: **"what happens when you type a URL into the browser?"** — fully covered below. Fragments of this topic are already in [[api]] and [[devops]]; here is the complete picture. Each term is explained in parentheses at first use.

## Layer models: OSI and TCP/IP

Network communication is split into layers; each solves its own task and relies on the one below.

| OSI (7 layers) | TCP/IP (4 layers) | What it does | Examples |
|---|---|---|---|
| 7. Application | Application | meaning of application data | HTTP, DNS, SMTP, PostgreSQL protocol |
| 6. Presentation | — // — | encoding, encryption | TLS (roughly) |
| 5. Session | — // — | sessions | |
| 4. Transport | Transport | delivery between **processes** (ports), reliability | TCP, UDP |
| 3. Network | Internet | delivery between **machines** across networks (addresses, routing) | IP |
| 2. Data Link | Link | transmission within a single network | Ethernet, Wi-Fi |
| 1. Physical | — // — | signals in a cable/over the air | |

For a backend developer, **L3 (IP), L4 (TCP/UDP) and L7 (HTTP)** matter most. Hence the terms "L4 load balancer" (distributes TCP connections without looking inside) and "L7 load balancer" (understands HTTP: routes by URL path, headers, cookies).

## IP addresses, subnets, ports

- **IPv4 address** — a 32-bit number written as four bytes: `192.168.1.10`. **IPv6** — 128-bit (`2001:db8::1`), introduced because IPv4 addresses ran out.
- **CIDR notation** (Classless Inter-Domain Routing) — a way of writing an address range: `10.0.0.0/16` means "the first 16 bits are fixed" → 2¹⁶ = 65,536 addresses (`10.0.0.0`–`10.0.255.255`). `/24` → 256 addresses, `/32` → one address. Used in VPC, subnet and firewall settings (see [[cloud]]).
- **Private ranges** (not routed on the internet, used inside networks): `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`. Plus `127.0.0.0/8` — loopback (the machine itself).
- **NAT (Network Address Translation)** — a device replaces private addresses with a public one when going out to the internet. That's why many machines go out to the internet from one address, and a server sees the NAT's address rather than that of a specific machine.
- **Port** — a 16-bit number (0–65535) identifying a **process** on a machine. A connection is uniquely identified by a 4-tuple: (client IP, client port, server IP, server port). Ports below 1024 are "well-known" (80 — HTTP, 443 — HTTPS, 22 — SSH, 5432 — PostgreSQL, 6379 — Redis). **Ephemeral ports** — temporary ports from the high range that the OS allocates to the client for each outgoing connection.

## TCP and UDP

### TCP (Transmission Control Protocol)

A reliable, ordered byte stream between two processes. It provides:
- **Connection establishment** — the 3-way handshake:

```
Client                     Server
  │ ─────── SYN ─────────────> │   "I want to connect, my initial number is X"
  │ <────── SYN-ACK ────────── │   "agreed, got X, my number is Y"
  │ ─────── ACK ─────────────> │   "got Y"
  │    (connection is open)    │
```

  This is one full round trip (RTT — Round-Trip Time) **before the first byte of data is sent**.
- **Reliability** — every byte is numbered, the receiver acknowledges receipt (ACK); unacknowledged data is resent (retransmission).
- **Ordering** — data is delivered to the application in the order it was sent, even if packets arrived in a different order.
- **Flow control** — the receiver tells how much data it is ready to accept (the window size) so the sender doesn't "flood" it.
- **Congestion control** — the sender starts slowly (**slow start**) and increases the speed as long as the network copes. Consequence: **a new connection transfers data more slowly than a "warmed-up" one** — another reason to reuse connections (keep-alive, connection pools — see [[database]], [[devops]]).
- **Connection closing** — the side that closed the connection first leaves it in the **TIME_WAIT** state (usually 60 seconds on Linux) so that late packets from the old connection don't end up in a new one. Thousands of short connections → thousands of TIME_WAITs → exhaustion of ephemeral ports (see [[devops]]).

### UDP (User Datagram Protocol)

Separate packets (datagrams) without connection establishment, without guarantees of delivery or ordering, and without retransmission. On the other hand — minimal overhead and latency. Used where freshness matters more than completeness, or where reliability is implemented at a higher level: DNS queries, video and voice calls, games, **QUIC/HTTP/3** (see [[api]]) — reliability and encryption are implemented on top of UDP by the protocol itself.

## DNS (Domain Name System)

Translates names (`api.example.com`) into IP addresses. The resolution path:

```
Application → OS stub resolver (/etc/hosts, OS cache)
           → recursive resolver (ISP's, 8.8.8.8, internal DNS of the cloud/Kubernetes)
                → root server:            "these servers are responsible for .com"
                → .com zone server (TLD): "these are responsible for example.com"
                → authoritative server of example.com: "api.example.com = 203.0.113.10"
```

The recursive resolver caches answers for their **TTL**, so the full path is rarely traversed.

**Record types:**

| Record | Purpose |
|---|---|
| A / AAAA | name → IPv4 / IPv6 address |
| CNAME | name → another name (alias); `www.example.com → example.com` |
| MX | the domain's mail servers |
| TXT | arbitrary text: domain ownership verification, SPF/DKIM for mail |
| NS | which servers are authoritative for the zone |

**What matters in practice:**
- **TTL and migrations**: when an IP address changes, some clients keep going to the old address until the TTL expires. Before a planned migration, the TTL is lowered in advance (see [[devops]]).
- **Long-lived connections and DNS**: a DB connection pool holds connections opened to the **old** IP. After a managed DB failover (see [[cloud]]), the DNS name points to the new server, but the application keeps using "dead" connections until they fail with an error. `pool_pre_ping` and limiting the connection lifetime in the pool (`pool_recycle` in SQLAlchemy, see [[database]]) help.
- **A DNS lookup is blocking**: the standard OS function `getaddrinfo` is synchronous; asyncio runs it in a thread pool (as does Node.js — see [[nodejs]] on `dns.lookup`). With slow DNS this quietly ties up threads.
- **"It's always DNS"** — a popular joke among operations engineers, because it's true far too often: with strange network problems, check name resolution first (`dig`, see below).

## TLS (Transport Layer Security)

Encrypts the TCP connection and authenticates the server (see [[api]] on HTTPS).

**TLS 1.3 handshake (simplified):**
1. Client → server: supported algorithms, its part of the key exchange, the name of the desired host (**SNI — Server Name Indication**: lets one IP address serve many domains with different certificates).
2. Server → client: the chosen algorithms, its part of the key exchange, the **certificate**, confirmation. From this point both sides have computed a shared secret key.
3. The client verifies the certificate and starts sending encrypted data.

TLS 1.3 requires **1 RTT** (TLS 1.2 — 2 RTT). On session resumption, **0-RTT** is possible — data is sent immediately, but such data can be intercepted and replayed, so 0-RTT is acceptable only for idempotent requests (see [[api]]).

**Chain of trust**: the server certificate is signed by an intermediate certificate authority (CA), which is signed by a root CA that the browser/OS trusts from the start (the list of root certificates is built into the system). The client checks: signatures along the chain, validity period, domain match.

**Practical problems:**
- **Expired certificate** — a regular cause of large-scale outages. Automatic issuance and renewal (Let's Encrypt + certbot / cert-manager in Kubernetes / cloud load balancer certificates) and monitoring of expiry dates.
- The server doesn't send the **intermediate certificate**: browsers sometimes "complete" the chain themselves, but Python clients (`httpx`, `requests`) don't, and fail with a certificate verification error.
- Never disable certificate verification (`verify=False`) in production "to make it work" — this opens the door to traffic interception (a Man-In-The-Middle attack, MITM).

## Load balancing

**Algorithms:**
- **Round robin** — in turn. Simple, but doesn't account for the different "weight" of requests.
- **Least connections** — to the one with fewer active connections. Better for requests of varying duration.
- **IP hash / consistent hashing** — a client always lands on the same server (see [[distributed-systems]] on consistent hashing). Needed for caches and stateful connections.
- **Weighted** — with weights, for example for a canary release (see [[devops]]): 5% of traffic to the new version.

**Health checks** — the load balancer regularly checks instances and excludes unhealthy ones (see [[devops]] on readiness).

**Sticky sessions** — binding a client to one server via a cookie. Allows keeping state in server memory, but hinders even balancing and loses the state when the server goes down. Not needed for stateless services (see [[architecture]]); for WebSocket, the connection is bound to a server for its entire lifetime anyway.

**Forward vs reverse proxy**: a forward proxy acts on behalf of **clients** (a corporate proxy for going out to the internet); a reverse proxy — on behalf of **servers** (Nginx in front of an application, see [[devops]]).

---

## What happens when you type a URL into the browser

Let's take `https://shop.example.com/orders/42`. The depth of the answer in an interview depends on the situation, but a backend developer should describe the server side in particular detail.

### 1. Browser: parsing the URL and caches

- The URL is parsed into the scheme (`https`), host (`shop.example.com`), path (`/orders/42`). If what was typed doesn't look like an address — it's a search query.
- **HSTS** (see [[security]]): if the domain is on the HSTS list, the browser uses HTTPS immediately, even if `http://` was typed.
- **Browser HTTP cache** (see [[api]] on `Cache-Control`): if there's a fresh response, the request doesn't go to the network at all.

### 2. DNS

Browser DNS cache → OS cache and `/etc/hosts` → recursive resolver → (on a cache miss) root servers, TLD, authoritative server (see DNS above). The result is an IP address, often the address of a **CDN** or load balancer rather than a specific application server.

### 3. Connection: TCP + TLS

- TCP handshake — 1 RTT.
- TLS 1.3 handshake — another 1 RTT; certificate verification.
- (With HTTP/3, QUIC is used instead of TCP+TLS, combining connection and encryption setup — 1 RTT, 0 on resumption.)
- The browser **reuses** the connection for subsequent requests to the same host (keep-alive, HTTP/2 multiplexing).

Example: with a 50 ms RTT to the server, connection setup alone takes ~100 ms before the request is even sent. Hence the value of a CDN (points of presence close to the user — lower RTT) and of connection reuse.

### 4. HTTP request

```
GET /orders/42 HTTP/2
Host: shop.example.com
Cookie: session=...
Accept: text/html
```

The browser adds this domain's cookies (taking `SameSite`, `Secure` into account — see [[security]]) and caching headers (`If-None-Match`).

### 5. The request's path to the application

```
Browser → CDN / edge (static cache, DDoS protection)
        → cloud load balancer (L7, TLS termination, health checks)
        → Ingress / Nginx (routing, limits, X-Forwarded-* headers)
        → Pod / container → Uvicorn (ASGI server, see [[fastapi]])
```

- The **CDN** can respond itself if the resource is cached (static files, sometimes public pages).
- The **load balancer** picks a healthy instance and often terminates TLS: further inside the network, traffic may go over plain HTTP (or be re-encrypted).
- The application learns the client's real IP from `X-Forwarded-For` (see [[devops]] on trusting proxy headers).

### 6. Inside the application

(In detail — in [[fastapi]] on the request lifecycle.)
- Uvicorn parses HTTP and hands the request to the application via ASGI.
- Middleware: request ID, logging, CORS, metrics.
- Routing → dependency resolution: session/token verification (see [[fastapi]]), a DB session from the connection pool (see [[database]]).
- Business logic: permission check (does order 42 belong to the user? — see [[security]] on IDOR), reading from the Redis cache or PostgreSQL (index lookup, see [[database]]).
- Response serialization (Pydantic), the reverse pass through middleware.

### 7. Response

```
HTTP/2 200
Content-Type: text/html; charset=utf-8
Cache-Control: private, max-age=0
Set-Cookie: ...
Content-Encoding: br
```

The response travels back the same way; it may be compressed at the proxy (gzip/brotli).

### 8. Browser: rendering

Parsing HTML → discovering CSS, JS, images → additional requests (often to a CDN, over already open connections) → building the DOM (the tree of page elements) and CSSOM → layout (computing positions) → paint (drawing). If the page is an SPA, it loads JS and then makes requests to the API itself.

### What a backend developer can optimize here

- Number of requests and RTTs: fewer client calls per screen (see [[api]] on BFF/GraphQL), keep-alive, CDN.
- Caching at all levels: HTTP cache headers, CDN, Redis, DB indexes.
- The handler's own time: N+1 against the DB (see [[database]]), sequential external calls that could be made in parallel (`asyncio.gather`/`TaskGroup`, see [[python]]).
- Response size: compression, only the necessary fields, pagination.

---

## Network diagnostics: tools

```bash
ping api.example.com                # is the host reachable and what's the RTT (ICMP is often blocked — no reply doesn't yet mean unreachable)
traceroute api.example.com          # which routers the packets go through; mtr — the same, live
dig api.example.com +short          # what the name resolves to (and dig @8.8.8.8 ... — ask a specific resolver)
nc -zv db.internal 5432             # is the TCP port open (netcat)
curl -v https://api.example.com/health                  # details: DNS, connection, TLS, headers
openssl s_client -connect api.example.com:443 -servername api.example.com   # certificate and TLS chain
tcpdump -i any port 5432 -n         # packet capture — the "last resort" of diagnostics
```

**Breaking down request time with curl** — where exactly the time is spent:

```bash
curl -o /dev/null -s -w "dns: %{time_namelookup}s\nconnect: %{time_connect}s\ntls: %{time_appconnect}s\nfirst byte: %{time_starttransfer}s\ntotal: %{time_total}s\n" https://api.example.com/orders
```

Slow `dns` — a resolver problem; slow `connect` — the network or an overloaded server (the accept queue); `tls` — the handshake; a big difference between `tls` and `first byte` — **the application's own processing time**.

## Common network problems of backend services

### Connect timeout vs read timeout

- **Connect timeout** — failed to establish a TCP connection: the host is unreachable, the port is blocked by a firewall (packets simply "disappear"), the server is overloaded. Usually set short (1–3 s).
- **Read timeout** — the connection exists, but the response didn't arrive in time: the server is processing the request slowly.
- **Connection refused** — the port is **explicitly** closed (nobody is listening on that port on the machine) — arrives instantly. Example: an application in a container listens on `127.0.0.1` instead of `0.0.0.0` (see [[devops]]).

Set both timeouts explicitly (see [[distributed-systems]] on timeouts): `httpx.Timeout(10.0, connect=2.0)`.

### Connection reset by peer

The other side abruptly closed the connection (an RST packet). Common causes: the server crashed or restarted, an intermediate proxy/NAT/firewall forgot about a long-idle connection and reset it, a limit was exceeded on the server side.

### Intermittent 502s behind a load balancer: keep-alive timeout mismatch

A classic and non-obvious problem. The load balancer keeps connections to the application open and reuses them. If **the application closes an idle connection earlier than the load balancer does**, a race occurs: the load balancer sends a new request into the connection at exactly the moment the application closes it — the client gets `502 Bad Gateway`. Rarely, randomly, with no errors in the application logs.

The rule: **the application's keep-alive timeout must be greater than the idle timeout of the load balancer/proxy in front of it.** For example, AWS ALB keeps an idle connection for 60 seconds by default, while Uvicorn closes it after 5 seconds by default — so Uvicorn should be run with `--timeout-keep-alive 65` (or the load balancer's timeout reduced). The same applies to Gunicorn (`--keep-alive`) and to the Nginx → application chain.

### Slow first request

A new connection = DNS + TCP + TLS + slow start. If a service creates a new HTTP client for every request to an external API, every call pays this price. Create the client once (in lifespan, see [[fastapi]]) and reuse its connection pool.

### "Works on the local network, not in Docker/Kubernetes"

Check in order: which address the application listens on (`0.0.0.0`?), whether the service name resolves from inside the container (`dig`/`nslookup` from the container), whether the port is open (`nc -zv`), whether the Security Group / NetworkPolicy allows the traffic (see [[cloud]]), whether the right port is specified in the Service/Ingress.

## What a Middle needs from this

- Confidently explain the path of a request from the browser to the DB and back — with details of the server side.
- Understand TCP at the level of "why reusing connections matters" and "what TIME_WAIT is", TLS — at the level of the chain of trust and certificate problems, DNS — at the level of TTL and caching.
- Distinguish connect timeout, read timeout, connection refused and connection reset — and understand what each of them means.
- Be able to diagnose a network problem with basic tools: `dig`, `curl -v`, `nc`, `openssl s_client`.
- Know about keep-alive timeout mismatch — it separates "has seen production" from "has read the docs".
