# System Design

Middle interviews increasingly include a system design section: in 45–60 minutes, design a service like a "URL shortener" or a "chat". There is no single right answer here — what is evaluated is the **structure of your reasoning**: the ability to clarify requirements, estimate the scale, assemble the system from standard building blocks and explain the trade-offs. The knowledge for this is covered in [[architecture]], [[database]], [[distributed-systems]], [[api]]; here is how to apply it in the task format. Each term is explained in parentheses at first use.

Nobody expects a Middle to design all of Google. They expect the candidate to design a reasonable system for the given scale, not to forget the basics (cache, indexes, queues, failures) and not to overcomplicate where it isn't needed.

## A 45-minute answer plan

| Stage | Time | What to do |
|---|---|---|
| 1. Requirements | 5–7 min | functional and non-functional requirements, what is out of scope |
| 2. Scale estimation | 3–5 min | RPS, data volume, read/write ratio |
| 3. API | 3–5 min | main endpoints |
| 4. Data model | 5 min | entities, keys, choice of storage |
| 5. High-level design | 10 min | blocks and data flows |
| 6. Deep dive | 10–15 min | bottlenecks, scaling, failures |
| 7. Wrap-up | 2–3 min | monitoring, what to improve next |

### 1. Requirements

- **Functional** — what the system does: "create a short link", "follow it", "view click statistics".
- **Non-functional** — what it should be like: number of users, acceptable latency, availability (99.9%? 99.99%?), consistency (is it OK to show slightly stale data?), data retention requirements.
- **Out of scope** — explicitly agree on what we are not designing (authorization, payments, admin panel) so as not to drown.

The mistake is to start drawing a diagram right away. The questions at the beginning are an evaluated part, not a formality (see [[soft-skills]] on decomposition).

### 2. Back-of-the-envelope estimation

The goal is the order of magnitude, not precision: decisions depend on it. 10 RPS and 100,000 RPS are completely different systems.

**Numbers worth remembering:**

| Quantity | Value |
|---|---|
| seconds in a day | 86,400 ≈ 10⁵ |
| 1 million requests per day | ≈ 12 RPS on average |
| 100 million requests per day | ≈ 1,200 RPS |
| peak load | usually 2–5 times the average |
| 1 KB × 1 million records | ≈ 1 GB |
| 1 KB × 1 billion records | ≈ 1 TB |

**Latencies (order of magnitude):**

| Operation | Time |
|---|---|
| read from RAM | ~100 ns |
| random read from SSD | ~0.1 ms |
| Redis request within the same data center | ~0.5 ms |
| network round trip within a data center | ~0.5 ms |
| simple indexed query in PostgreSQL | ~1 ms |
| cross-continent request | 100–150 ms |

**Throughput (very rough, to estimate "is one enough"):**
- one PostgreSQL instance on good hardware — thousands to tens of thousands of simple queries per second;
- one Redis — on the order of 100,000 simple operations per second;
- one Python application process on simple I/O endpoints — hundreds to thousands of RPS.

**Example calculation** for a URL shortener: 100 million new links per month, 100 times more reads than writes.
- Writes: 100 million / (30 × 86,400) ≈ **40 RPS**, ~200 at peak.
- Reads: ×100 ≈ **4,000 RPS**, ~20,000 at peak.
- Storage: 500 bytes per link × 100 million × 12 months × 5 years ≈ **3 TB** over 5 years.

Conclusion from the numbers: writes are small (one DB will cope), reads are the main load, so a **cache** is a must. Every number should lead to a decision; otherwise there's no point in calculating it.

### 3–4. API and data model

Briefly: 3–5 endpoints (see [[api]]) and the main tables with keys. Justify the storage choice through the **access pattern** (how data is read and written), not fashion: "access is always by the short link key, there are no relations or transactions between records — both PostgreSQL and a key-value store would work; we take PostgreSQL while it copes — a familiar tool with reliable backups".

### 5. High-level design

A typical set of blocks:

```
Client → CDN → Load balancer → Application services (stateless, N copies)
                                     │        │           │
                                     ▼        ▼           ▼
                                   Cache     DB        Queue → Workers
                                 (Redis)  (primary +            │
                                          replicas)             ▼
                                                     Object storage / search / analytics
```

For each block — one sentence on "why it's here". A block you can't justify is better removed.

### 6. Deep dive: bottlenecks and failures

The interviewer usually chooses where to dig. Questions worth asking yourself:
- What happens when the load grows 10×? What breaks first?
- What happens if the DB / cache / queue / one of the service instances goes down?
- Where is the single point of failure (SPOF)?
- Where can there be a race condition or duplicate processing (see [[distributed-systems]])?
- Where are the hot keys (data receiving a disproportionately large number of requests)?

### 7. Wrap-up

How we will monitor it (key metrics, see [[devops]]), what we simplified for the sake of time, what we would improve next.

---

## Scaling: tools in order

The order matters: each next step is more complex and expensive than the previous one, and it's worth doing only when the previous ones are not enough.

1. **Query optimization and indexes** (see [[database]]) — the cheapest and often the most effective.
2. **Vertical scaling** (scale up) — a more powerful server. Simple, but has a ceiling and is a single point of failure.
3. **Horizontal scaling of stateless services** (scale out) — more copies of the application behind a load balancer. Requires no state in process memory (see [[architecture]]).
4. **Caching** (see [[architecture]] on cache-aside and invalidation) — for read-heavy load.
5. **Read replicas** (see [[database]]) — take reads off the primary, at the cost of replication lag.
6. **Asynchronous processing via queues** (see [[distributed-systems]]) — everything the client doesn't need immediately.
7. **Partitioning** of large tables (see [[database]]).
8. **Sharding** — the last resort.

### Sharding

Splitting data across **several independent DB servers** when one server can't cope with the write volume or data size.

- **Shard key** — the main decision. A good key distributes data and load evenly, and at the same time most queries touch **one** shard. For example, `user_id` for user data: all of a user's data is on one shard.
- **Methods**: by range (simpler, but risks unevenness: all new records land on one shard), by hash (even, but range queries touch all shards), via a directory (a "key → shard" table, flexible, but yet another component).
- **The cost**: cross-shard queries (JOINs, aggregates) become complex and slow, cross-shard transactions become distributed (see [[distributed-systems]] on Saga), resharding as you grow is a separate painful project (see [[distributed-systems]] on consistent hashing). **Hot shard** — one large client overloads its shard.

So in an interview, a good answer is not "we shard right away", but "one DB with replicas will last N years at this growth; if it's not enough — we shard by such-and-such key, because...".

### Generating unique IDs in a distributed system

A single DB's autoincrement is a bottleneck and a single point of failure with many shards/services. Options:
- **UUID** (v4 random, v7 time-ordered — see [[database]]): generated anywhere without coordination, 128 bits.
- **Snowflake ID** (a scheme invented at Twitter): a 64-bit number made of **41 bits of time** (milliseconds since a chosen epoch) + **10 bits of machine number** + **12 bits of counter** within a millisecond (up to 4096 IDs per millisecond per machine). Compact, time-ordered, no coordination — but machines must be assigned unique numbers and clocks must be watched.
- **Range allocation**: a central service hands each instance a block of IDs (for example, 1000 at a time), and the instance consumes it locally.

---

## Worked problems

### Problem 1: URL shortener

**Requirements**: create a short link for a long URL; redirect when the short one is followed; optionally — click statistics, link expiration. Scale — from the calculation above: ~40 RPS writes, ~4,000 RPS reads, 3 TB over 5 years.

**API:**
```
POST /links            {"url": "https://...", "expires_at": null}  → 201 {"code": "aZ3kQ9x"}
GET  /{code}           → 302 Location: https://...
GET  /links/{code}/stats
```

**Code generation** — the key question:
- **Base62 of a numeric ID** (62 characters: `a–z`, `A–Z`, `0–9`): 7 characters give 62⁷ ≈ 3.5 trillion codes. No collisions, but the codes are sequential — they can be enumerated, revealing the service's volume. The fix is to shuffle the ID with a reversible function before encoding.
- **Random string** + uniqueness check via a unique constraint in the DB (on collision — generate again). Simple and unpredictable; collisions are rare with a large code space.
- **Hash of the URL** (truncated): identical URLs produce the same code (can be a plus), but collisions between different URLs must be handled.

**Storage**: table `links(code PRIMARY KEY, url, created_at, expires_at)`. Access strictly by key.

**Reads**: the main load → Redis cache `code → url` (cache-aside, see [[architecture]]). Popular links will almost always be in the cache. The redirect can be served from a CDN.

**301 or 302?** The browser caches `301 Moved Permanently` and never comes back to us — less load, but we lose click statistics and the ability to change/disable the link. `302 Found` — every click goes through us. A good answer names this trade-off rather than just picking one option.

**Statistics**: don't write to the DB synchronously on every click (that would turn 4,000 RPS of reads into 4,000 RPS of writes). Send click events to a queue/Kafka, aggregate them in batches into a separate analytics store.

**Failures**: Redis is down → reads go to the DB (will it handle 4,000 RPS? — read replicas); expired links — check `expires_at` on read plus periodic cleanup.

### Problem 2: Distributed rate limiter

**Requirements**: limit the number of a client's requests (by API key or IP) to the API, for example 100 requests per minute; the service runs in several instances.

**Where**: in the API Gateway or in the middleware of each service (see [[architecture]], [[fastapi]]).

**State**: can't be in instance memory — each instance has its own counter, and the real limit becomes "100 × number of instances" (see [[fastapi]] on workers without shared memory). A shared Redis is needed.

**Algorithm** (see [[api]], [[algorithms]]): fixed window (simple, but bursts at window boundaries), sliding window on a Sorted Set (precise, more memory), token bucket (allows controlled bursts). Atomicity of check-and-update — via a Lua script in Redis; otherwise two parallel requests will both see "99" and both get through.

**Redis failure**: **fail-open** (let everyone through — the service is available but unprotected) or **fail-closed** (reject everyone — protected but the service is unavailable). For a regular API it's more often fail-open with an alert; for protecting login against password brute-forcing — rather fail-closed.

**Response to the client**: `429 Too Many Requests` + `Retry-After`, `X-RateLimit-Remaining` headers (see [[api]]).

### Problem 3: News feed

**Requirements**: a user publishes posts, follows others, sees a feed of posts from those they follow, sorted by time. Feed reads far outnumber publications.

**The key decision — when to assemble the feed:**

- **Fan-out on read ("pull")**: when the feed is opened — a query "latest posts of everyone I follow". Publishing is cheap, but reading is expensive: with 500 follows it's a merge of 500 lists on every feed open.
- **Fan-out on write ("push")**: when publishing, the post ID is added to a pre-built feed of **each** follower (for example, a list in Redis). Reading is instant, but publishing is expensive.
- **The celebrity problem**: a user has 50 million followers — one post generates 50 million writes. **Hybrid**: fan-out on write for ordinary users, celebrity posts are mixed in at read time (fan-out on read).

**The rest**: fan-out asynchronously via a queue (see [[distributed-systems]]); store only post IDs in the feed (the posts themselves are in the cache/DB by ID); cursor pagination (see [[api]]) — offset breaks when new posts are constantly added to the top of the feed.

### Problem 4: Chat (messenger)

**Requirements**: private and group chats, real-time delivery, message history, "delivered/read" status, delivery to offline users on their next connection.

**Connections**: WebSocket (see [[api]]) to separate **connection servers**. Each holds tens of thousands of open connections. A registry "user → which server holds their connection" (Redis) is needed to deliver a message to a recipient connected to another server; or Pub/Sub between servers (see [[django]] on channel layers — the same idea).

**Sending a message:**
1. The client sends a message with a **client ID** (generated on the device — for idempotency when resending after a dropped connection).
2. The server stores it, assigns a sequence number within the chat, and acknowledges to the sender.
3. The message is delivered to online participants through their connection servers; offline participants get a push notification and will catch up on messages from history when they connect.

**Ordering**: global ordering is not needed and can't be achieved cheaply — ordering **within a single chat** is enough (a monotonic message number in the chat; partitioning events by `chat_id`, see [[distributed-systems]] on ordering in Kafka).

**History storage**: huge write volume, access pattern "last N messages of chat X" — a wide-column store fits well (Cassandra/ScyllaDB, see [[database]]) with partition key `chat_id` and sorting by message number. At moderate scale, PostgreSQL with partitioning will cope too.

**Presence status (online/offline)** — via connection heartbeats (periodic "I'm alive" signals) with TTL in Redis; don't broadcast every change to all contacts instantly — that's an avalanche of events.

---

## Common mistakes in a system design interview

- **Drawing a diagram right away** without requirements and scale estimation.
- **Overcomplication**: microservices, Kafka and sharding for a 50 RPS system (see [[architecture]] on architecture not being an end in itself).
- **Blocks without justification**: "Kafka goes here" without explaining what problem it solves.
- **No trade-offs**: every decision has a cost — you need to name it ("the cache gives speed, but data can be stale up to the TTL").
- **Forgetting about failures**: what happens when each component goes down.
- **Staying silent**: the interviewer evaluates your train of thought, not only the final diagram.
- **Not hearing hints**: if the interviewer asks "what if Redis goes down?" — that's the direction they want to dig into.

## How to prepare

- Work through the classic problems: URL shortener, rate limiter, news feed, chat, notification system, file/video upload, search with autocomplete, booking (with protection against double booking), payment system.
- For each — go through all 7 stages **out loud** or in writing, with numbers.
- Read companies' engineering blogs about real systems — especially incident write-ups (postmortems): they teach you best to think about failures.
- Connect it to your own experience: "on my project we solved a similar problem like this" — a strong signal in an interview. A great foundation for this is the end-to-end example in [[practice]].
