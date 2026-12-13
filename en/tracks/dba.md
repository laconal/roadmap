# DBA (Database Administrator) — PostgreSQL, Middle–Senior Level

A file for those who want to administer databases: ensure their performance, reliability, fault tolerance and security. The main focus is **PostgreSQL** as the most popular open-source relational DB. At the end — a comparison with MySQL and an overview of other systems. Working with a DB from a developer's perspective (SQL, indexes, transactions, ORM) is covered in [[database]]: here it's assumed to be familiar. Each term is explained in parentheses at first use.

## The role: DBA and DBRE

- **A classic DBA** — installation, configuration, backups, monitoring, query tuning, access rights, upgrades.
- **DBRE (Database Reliability Engineer)** — a DBA in the spirit of SRE (see [[devops-sre]]): DB infrastructure is described as code, recovery is automated and regularly tested, reliability is measured through SLOs, and developers are given self-service, safe access to schema changes.

| Area | Middle | Senior |
|---|---|---|
| Performance | finds slow queries, reads plans, proposes indexes | diagnoses systemic problems (locks, bloat, wraparound, contention), tunes for the load |
| HA and replication | sets up and maintains replicas, understands lag | designs a fault-tolerant cluster (Patroni), performs failover/switchover, prevents split brain |
| Backups | sets up backups, performs restores | guarantees RPO/RTO, regular restore drills, PITR under stress |
| Schema changes | applies migrations safely | sets the rules for safe migrations for all teams, automates checking them |
| Upgrades | minor upgrades | major upgrades with minimal downtime |
| Scaling | partitioning, connection pooling | a growth strategy: sharding, splitting the load, choosing technologies |

---

## 1. PostgreSQL architecture

### The process model

```
postmaster (the main process)
 ├── a backend process for EACH client connection (fork)
 ├── checkpointer            — performs checkpoints
 ├── background writer       — gradually writes "dirty" pages to disk
 ├── walwriter               — flushes WAL buffers to disk
 ├── autovacuum launcher → autovacuum workers
 ├── WAL sender (for each replica) / WAL receiver (on a replica)
 └── stats, logical replication workers, ...
```

**One process per connection** is a key property of PostgreSQL. Each connection is a separate OS process with its own memory (several megabytes or more), and thousands of connections mean thousands of processes, context switches and contention for shared structures. That's why `max_connections` is kept small (hundreds, not thousands), and a connection pooler is put in front of the DB (see section 9).

### Memory

- **shared_buffers** — PostgreSQL's shared cache of data pages in shared memory.
- **The OS page cache** — PostgreSQL reads files through the OS, so data is cached **twice** (double buffering): in shared_buffers and in the page cache (see [[sysadmin]]). Hence the recommendation not to give almost all the memory to shared_buffers.
- **work_mem** — memory for one sort or hash operation **within one query**. Important: one query can have several such operations, and each connection uses its own — total consumption can be `work_mem × operations × connections`. If there isn't enough memory, the operation "spills" to disk into temporary files (visible in `EXPLAIN ANALYZE` as `Sort Method: external merge Disk`).
- **maintenance_work_mem** — for maintenance operations: VACUUM, CREATE INDEX.

### Data storage

- Data is stored in files in **pages** (blocks) of 8 KB. A table (the heap — rows are stored in no particular order) and each index are separate sets of files in `$PGDATA/base/<database oid>/`.
- **TOAST** — large values (long text, JSONB) are stored separately and compressed (see [[database]]).
- **FSM (Free Space Map)** — a map of free space in pages: where to insert new rows.
- **Visibility Map** — marks pages in which all rows are visible to all transactions. It lets VACUUM skip such pages, and lets queries perform an **index-only scan** without going to the table.

---

## 2. Configuration and tuning

A starting point for a server with 64 GB of RAM, SSDs, and a predominantly OLTP load (OLTP — Online Transaction Processing: many short transactions):

```ini
# postgresql.conf (guidelines, not dogma — check against your own load)
max_connections = 300                    # together with a connection pooler
shared_buffers = 16GB                    # ~25% of RAM — the classic starting point
effective_cache_size = 48GB              # an estimate for the PLANNER: shared_buffers + OS page cache (~75% of RAM); allocates no memory
work_mem = 32MB                          # careful: multiplied by operations and connections
maintenance_work_mem = 2GB
huge_pages = try                         # large memory pages — less overhead on address translation

random_page_cost = 1.1                   # for SSDs: a random read is almost as cheap as a sequential one
effective_io_concurrency = 200           # for SSD/NVMe

wal_level = replica                      # logical — if logical replication is needed
max_wal_size = 16GB                      # less frequent checkpoints → fewer write bursts
min_wal_size = 2GB
checkpoint_timeout = 15min
checkpoint_completion_target = 0.9       # spread the checkpoint write over 90% of the interval

shared_preload_libraries = 'pg_stat_statements,auto_explain'

log_min_duration_statement = 500ms       # log queries longer than 500 ms
log_lock_waits = on                      # log lock waits longer than deadlock_timeout
log_temp_files = 0                       # log any temporary files (a sign of insufficient work_mem)
log_autovacuum_min_duration = 1s
log_checkpoints = on

idle_in_transaction_session_timeout = 60s   # see [[database]] on the danger of "idle in transaction"
statement_timeout = 0                    # not globally, but set it for application roles (ALTER ROLE ... SET)
```

- The default `random_page_cost` of 4.0 is designed for spinning disks: the planner considers a random read 4 times more expensive than a sequential one and, on SSDs, unjustifiably avoids indexes.
- Tools like PGTune give starting values, but the final ones come from monitoring the real load.
- Some parameters take effect without a restart (`SELECT pg_reload_conf();`), others (`shared_buffers`, `max_connections`, `shared_preload_libraries`) only with a restart. To find out: `SELECT name, context FROM pg_settings WHERE name = '...';` (`postmaster` — a restart is needed).
- `ALTER ROLE app SET statement_timeout = '30s';` — timeouts and parameters at the role or database level, rather than one value for everyone.

---

## 3. WAL and checkpoints

**WAL (Write-Ahead Log, see [[database]])**: any change is first written to the WAL and flushed to disk on `COMMIT`, while the modified data pages are written to the table files later, in the background. On a crash, PostgreSQL replays the WAL from the last checkpoint.

- **Checkpoint** — the moment when all "dirty" pages are guaranteed to have been written to the data files; the WAL before this moment is no longer needed for crash recovery. Frequent checkpoints mean write bursts and more WAL (see below); infrequent ones mean longer crash recovery.
- **full_page_writes** — after each checkpoint, the first modification of a page writes **the whole page** to the WAL (protection against partially written pages on a crash). That's why too-frequent checkpoints sharply increase the volume of WAL.
- `checkpoints are occurring too frequently` in the logs is a reason to increase `max_wal_size`.
- The WAL is the basis of replication (replicas replay the same stream), backups with PITR (the WAL archive) and logical replication (`wal_level = logical`).

---

## 4. MVCC, VACUUM and wraparound — the DBA's main area of responsibility

### A recap: how MVCC leaves garbage behind

`UPDATE` creates a new version of a row; the old one becomes "dead" for new transactions but physically stays in the page (see [[database]]). `DELETE` also only marks the row. **VACUUM** removes dead versions: it marks their space as free for reuse (an ordinary VACUUM doesn't return space to the OS and doesn't lock the table for reads and writes).

### HOT updates

**HOT (Heap-Only Tuple)** — an optimization: if an `UPDATE` doesn't change any indexed column **and** there's free space in the same page, the new version is placed in the same page, and the indexes **aren't updated** at all. This is much cheaper than an ordinary update.

- The share of HOT updates: `n_tup_hot_upd / n_tup_upd` in `pg_stat_user_tables`.
- For frequently updated tables, **fillfactor** is reduced (`ALTER TABLE ... SET (fillfactor = 80)`), leaving 20% of space in each page for new versions.
- An unnecessary index on a frequently changed column breaks HOT for the whole table — another reason not to create indexes "just in case".

### Tuning autovacuum

By default, autovacuum runs for a table when the number of dead rows exceeds `autovacuum_vacuum_threshold + autovacuum_vacuum_scale_factor × number_of_rows` (50 + 20% by default). For a table of 500 million rows, that's 100 million dead rows — too late: the table is already bloated. For large and actively modified tables, the parameters are set individually:

```sql
ALTER TABLE orders SET (
    autovacuum_vacuum_scale_factor = 0.01,     -- 1% instead of 20%
    autovacuum_analyze_scale_factor = 0.005,
    autovacuum_vacuum_cost_limit = 2000        -- let vacuum work faster
);
```

Globally, on a powerful server, `autovacuum_max_workers` and `autovacuum_vacuum_cost_limit` are also increased: by default autovacuum is deliberately "polite" and on a loaded system can't keep up with the flow of changes.

### What gets in VACUUM's way

VACUUM can't remove a row version that some transaction could **theoretically** still see. The cleanup horizon (the oldest version still needed) is held back by:
- **Long transactions** and `idle in transaction` sessions (see [[database]]).
- **Replication slots** that nobody reads (a crashed replica, an abandoned CDC connector) — they hold back both the cleanup horizon and **all the WAL** since the point they fell behind: the WAL disk fills up until the server stops.
- **hot_standby_feedback = on** on replicas — a long query on a replica holds back the cleanup horizon on the primary.
- Forgotten prepared transactions (`PREPARE TRANSACTION`).

```sql
-- what's holding back the cleanup horizon
SELECT pid, usename, state, xact_start, now() - xact_start AS duration, backend_xmin, left(query, 80)
FROM pg_stat_activity
WHERE backend_xmin IS NOT NULL
ORDER BY age(backend_xmin) DESC
LIMIT 10;

-- replication slots and how much WAL they retain
SELECT slot_name, slot_type, active,
       pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)) AS retained_wal
FROM pg_replication_slots;
```

### Bloat

If dead rows aren't removed in time, tables and indexes swell: queries read more pages, the cache is used less effectively. An ordinary VACUUM doesn't return space to the OS. Ways to get it back:
- `VACUUM FULL` — rewrites the whole table, but takes an **ACCESS EXCLUSIVE** lock for the whole time: the table is completely unavailable. Almost never used in production.
- **pg_repack** — an extension that rebuilds a table online, with a brief lock at the end.
- `REINDEX INDEX CONCURRENTLY` — rebuilding a bloated index without blocking writes.

To estimate bloat — the `pgstattuple` extension (precise, but reads the whole table) or statistical estimation queries from open-source script collections.

### Transaction ID wraparound — what a Senior DBA must know about

Transaction IDs (XIDs) in PostgreSQL are **32-bit** and used in a circle: row visibility is determined by comparing XIDs "modulo", and at any moment about 2 billion transactions are considered "in the past" and 2 billion "in the future". If an old row isn't **frozen** (marked as "visible to everyone, always"), then after about 2 billion new transactions it suddenly turns out to be "from the future" — that is, it becomes **invisible**. That's data loss.

Protection:
- VACUUM freezes old rows. When the age of a table's oldest unfrozen XID exceeds `autovacuum_freeze_max_age` (200 million by default), an **aggressive** autovacuum "to prevent wraparound" starts — it can't be canceled, and it can read large tables intensively for a long time.
- If freezing can't keep up (it's blocked by long transactions, abandoned replication slots, disabled autovacuum), then as the limit approaches PostgreSQL **stops issuing new XIDs** — the database becomes read-only until VACUUM has been run. For production, that's a complete halt of writes.

```sql
-- the age of the oldest XID by database: alert long before the danger zone
SELECT datname, age(datfrozenxid) AS xid_age,
       round(100.0 * age(datfrozenxid) / 2000000000, 1) AS pct_to_wraparound
FROM pg_database ORDER BY xid_age DESC;

-- the "oldest" tables
SELECT c.oid::regclass AS table_name, age(c.relfrozenxid) AS xid_age,
       pg_size_pretty(pg_total_relation_size(c.oid)) AS size
FROM pg_class c
WHERE c.relkind IN ('r', 'm', 't')
ORDER BY age(c.relfrozenxid) DESC
LIMIT 10;
```

A similar problem exists for **MultiXact IDs** (identifiers used when several transactions share row locks) — monitor `mxid_age(datminmxid)`.

---

## 5. Locks

### Table lock modes

| Mode | Taken by | Conflicts with (simplified) |
|---|---|---|
| ACCESS SHARE | `SELECT` | only ACCESS EXCLUSIVE |
| ROW SHARE | `SELECT ... FOR UPDATE/SHARE` | EXCLUSIVE, ACCESS EXCLUSIVE |
| ROW EXCLUSIVE | `INSERT`, `UPDATE`, `DELETE` | SHARE and stricter |
| SHARE UPDATE EXCLUSIVE | `VACUUM`, `ANALYZE`, `CREATE INDEX CONCURRENTLY`, `VALIDATE CONSTRAINT` | itself and stricter — **doesn't block reads and writes** |
| SHARE | `CREATE INDEX` (without CONCURRENTLY) | blocks writes (ROW EXCLUSIVE) |
| ACCESS EXCLUSIVE | most `ALTER TABLE`, `DROP`, `TRUNCATE`, `VACUUM FULL` | **everything**, including an ordinary `SELECT` |

Besides table locks there are **row** locks (`FOR UPDATE` and the like, stored in the rows themselves) and **advisory** locks (locks on an arbitrary number whose meaning is defined by the application, for example "only one instance of the task runs at a time").

### The lock queue — a classic cause of outages during migrations

```
Session 1:  a long SELECT ... (holds ACCESS SHARE for 10 minutes, e.g. a report)
Session 2:  ALTER TABLE orders ADD COLUMN ... (waits for ACCESS EXCLUSIVE — gets in the queue)
Sessions 3…N: ordinary SELECT/INSERT on orders — queue up BEHIND the ALTER TABLE
            → within seconds connections are exhausted and the application is down
```

Even an "instant" `ALTER TABLE` (adding a column without a default value takes milliseconds) can take production down if it has to **wait** for a lock: while it waits, it blocks everyone who came after it. The solution is to limit the wait and retry:

```sql
SET lock_timeout = '3s';                       -- don't wait for the lock longer than 3 seconds — better to fail and retry
ALTER TABLE orders ADD COLUMN source text;
```

The migration tool or script retries several times with a pause. This rule is worth establishing for all teams (see section 10 on safe schema changes).

### Diagnosing locks

```sql
-- who is blocking whom
SELECT blocked.pid AS blocked_pid,
       left(blocked.query, 60) AS blocked_query,
       blocking.pid AS blocking_pid,
       left(blocking.query, 60) AS blocking_query,
       blocking.state AS blocking_state,
       now() - blocking.xact_start AS blocking_xact_duration
FROM pg_stat_activity blocked
JOIN LATERAL unnest(pg_blocking_pids(blocked.pid)) AS b(pid) ON true
JOIN pg_stat_activity blocking ON blocking.pid = b.pid;

SELECT pg_cancel_backend(<pid>);     -- cancel the session's current query (gently)
SELECT pg_terminate_backend(<pid>);  -- terminate the whole session (the transaction is rolled back)
```

---

## 6. Query performance

### pg_stat_statements — the main tool

The extension collects statistics on **normalized** queries (with parameters replaced by `$1`, `$2`): how many times a query ran, total and average time, how many rows, how many pages were read from the cache and from disk.

```sql
CREATE EXTENSION pg_stat_statements;

-- top queries by TOTAL time: these are the ones that load the server most
SELECT left(query, 80) AS query,
       calls,
       round(total_exec_time::numeric / 1000, 1) AS total_sec,
       round(mean_exec_time::numeric, 2) AS mean_ms,
       rows,
       round(100.0 * shared_blks_hit / nullif(shared_blks_hit + shared_blks_read, 0), 1) AS cache_hit_pct
FROM pg_stat_statements
ORDER BY total_exec_time DESC
LIMIT 20;
```

It makes sense to optimize first the queries with the largest **total** time: a 5 ms query executed a million times an hour matters more than a 10-second report once a day.

### auto_explain

Automatically writes to the log the plans of queries longer than a given threshold — lets you see the real plan of a slow query in production, where it's hard to reproduce manually:

```ini
auto_explain.log_min_duration = '1s'
auto_explain.log_analyze = on
auto_explain.log_buffers = on
auto_explain.sample_rate = 0.1      # analyze only 10% of queries — log_analyze adds overhead
```

### Planner statistics

The planner chooses a plan based on statistics about the distribution of data (collected by `ANALYZE`):
- `default_statistics_target` (100 by default) — how many values and buckets to store; for columns with an uneven distribution it's increased: `ALTER TABLE orders ALTER COLUMN status SET STATISTICS 1000;`.
- **Extended statistics** — for correlated columns. By default the planner considers columns independent: for `WHERE city = 'Munich' AND region = 'Bavaria'` it multiplies the selectivities and badly underestimates the number of rows, although one condition actually follows from the other. The solution:

```sql
CREATE STATISTICS orders_city_region (dependencies) ON city, region FROM orders;
ANALYZE orders;
```

### Plan regressions and prepared statements

- A suddenly slow query that was fast yesterday is often a **plan change** due to changed statistics or data growth. Compare plans (auto_explain), check that statistics are up to date.
- **Prepared statements** (used by many drivers): after five executions, PostgreSQL may switch to a **generic plan** — one plan for any parameter values. For data with a highly uneven distribution (status `'pending'` for 0.1% of rows, `'done'` for 99%), a generic plan can be bad for some values. The `plan_cache_mode` parameter (`force_custom_plan`) controls this behavior.

### Working with indexes

```sql
-- indexes that aren't used (since the statistics were reset) — candidates for removal
SELECT s.relname AS table_name, s.indexrelname AS index_name,
       pg_size_pretty(pg_relation_size(s.indexrelid)) AS size, s.idx_scan
FROM pg_stat_user_indexes s
JOIN pg_index i ON i.indexrelid = s.indexrelid
WHERE s.idx_scan = 0 AND NOT i.indisunique      -- unique indexes are needed for constraints, even if they're not read
ORDER BY pg_relation_size(s.indexrelid) DESC;
```

Every unnecessary index slows down writes, interferes with HOT updates, takes up space and memory. Before deleting one — check the statistics on **all** replicas (an index may be used only for reads on replicas) and over a sufficiently long period (monthly reports). More on index types in [[database]].

---

## 7. Monitoring

### What to monitor

| Metric | Why it matters |
|---|---|
| Connections (active, idle, idle in transaction) relative to `max_connections` | running out of connections = the application fails |
| TPS, query latency (from pg_stat_statements) | overall load and performance |
| Cache hit ratio | usually > 99% for OLTP; a drop means the working set doesn't fit in memory |
| Replication lag (in bytes and seconds) | stale data on replicas, risk of data loss on failover |
| XID / MultiXact age (wraparound) | see section 4 — a critical outage |
| WAL retained by slots, WAL disk usage | a full disk = the DB stops |
| Dead rows, time of the last autovacuum per table | bloat, cleanup falling behind |
| The longest transaction / query | holding back the cleanup horizon, locks |
| Lock waits, deadlocks | contention, application bugs |
| Temporary files | insufficient work_mem |
| Checkpoint frequency | `max_wal_size` too small |
| OS resources: disk (space, latency), CPU, memory | see [[sysadmin]] |

Tools: `postgres_exporter` + Prometheus + Grafana (see [[devops-sre]]), pgwatch, and for historical analysis — Performance Insights in the clouds, pganalyze, `pg_stat_kcache`.

### Everyday queries

```sql
-- what's running right now and for how long
SELECT pid, usename, application_name, client_addr, state, wait_event_type, wait_event,
       now() - query_start AS duration, left(query, 100) AS query
FROM pg_stat_activity
WHERE state <> 'idle' AND pid <> pg_backend_pid()
ORDER BY duration DESC;

-- table sizes including indexes and TOAST
SELECT relname, pg_size_pretty(pg_total_relation_size(relid)) AS total,
       pg_size_pretty(pg_relation_size(relid)) AS heap,
       n_live_tup, n_dead_tup, last_autovacuum, last_autoanalyze
FROM pg_stat_user_tables
ORDER BY pg_total_relation_size(relid) DESC
LIMIT 20;

-- the overall cache hit ratio
SELECT round(100.0 * sum(blks_hit) / nullif(sum(blks_hit) + sum(blks_read), 0), 2) AS cache_hit_pct
FROM pg_stat_database;
```

`wait_event_type` / `wait_event` in `pg_stat_activity` show **what a query is waiting for**: a lock (`Lock`), the disk (`IO`), a lightweight internal lock (`LWLock`), the client (`Client`). A summary of the waits of all active sessions is a quick way to understand what the database is bottlenecked on.

---

## 8. Replication and high availability

### Physical streaming replication

A replica receives the WAL stream from the primary and replays it — the result is a byte-for-byte copy of the whole cluster (see [[database]] on replication).

**`synchronous_commit` levels** — what "the transaction is confirmed" means:

| Value | Confirmation after | Risk of data loss |
|---|---|---|
| `off` | the WAL is written to memory (flushing to disk is asynchronous) | the last milliseconds of transactions if the primary itself crashes |
| `local` | the WAL is on the primary's disk | if the primary is lost — data that hadn't reached the replica |
| `remote_write` | the replica received the WAL and handed it to the OS | if the primary and the replica's OS fail simultaneously |
| `on` (with `synchronous_standby_names` set) | the WAL is on the synchronous replica's disk | no loss if one node fails |
| `remote_apply` | the replica has **applied** the changes | like `on` + a read from the replica immediately sees the transaction |

Synchronous replication adds a network round trip of latency to every `COMMIT` and **stops writes** if the synchronous replica is unavailable. That's why a quorum is used: `synchronous_standby_names = 'ANY 1 (replica1, replica2)'` — confirmation from any one of the two is enough. `synchronous_commit` can even be changed at the level of an individual transaction: payments — `on`, logs of user actions — `local`.

**Replication slots** guarantee that the primary won't delete WAL that a replica hasn't received yet. The flip side: a disconnected replica with a slot retains WAL indefinitely (see section 4). The protection is `max_slot_wal_keep_size`.

**Monitoring lag:**

```sql
-- on the primary
SELECT client_addr, state, sync_state,
       pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn)) AS replay_lag_bytes,
       replay_lag
FROM pg_stat_replication;
```

### Logical replication

It transfers not the bytes of pages but **logical changes to rows** of selected tables (`CREATE PUBLICATION` on the source, `CREATE SUBSCRIPTION` on the target). It lets you:
- Replicate between **different major versions** of PostgreSQL → an upgrade with minimal downtime (section 11).
- Replicate a subset of tables, combine data from several databases.
- It serves as the basis of CDC (see [[distributed-systems]] on Debezium).

Limitations: DDL (schema changes) isn't replicated automatically, sequences require separate synchronization, tables must have a primary key (or another replica identity).

### Automatic failover: Patroni

PostgreSQL itself can't automatically switch the primary role. The most common solution is **Patroni**:

```
        etcd / Consul / ZooKeeper / Kubernetes API  (DCS — a distributed configuration store)
             ▲            ▲            ▲
         Patroni      Patroni      Patroni         ← an agent on each node
         PG primary   PG replica   PG replica
             ▲
   HAProxy / PgBouncer / DNS / VIP  ← directs clients to the current primary
```

- Each Patroni agent manages its own PostgreSQL and regularly updates a **leader key** with a TTL in the DCS. If the primary stops renewing the key (the node crashed or lost connectivity), the replicas hold an election, and the most up-to-date one becomes the new primary.
- **Fencing / split-brain protection** (split brain is a situation where two nodes simultaneously consider themselves primary and accept writes — the data diverges): a primary that has lost contact with the DCS **switches itself to read-only mode**. Without a quorum in the DCS, promotion is impossible. That's why the DCS must be fault-tolerant (3 or 5 etcd nodes).
- **Client routing**: HAProxy checks Patroni's REST API (`/primary` responds with 200 only on the leader) and sends writes to the current primary; reads — to `/replica`.
- **Switchover** (a planned role switch, for example for node maintenance) — `patronictl switchover`, without data loss. **Failover** — an emergency switch.
- After a failover, the former primary may have "extra" transactions that never reached the replicas. To bring it back into the cluster as a replica, its state is rewound with the **pg_rewind** tool (Patroni does this automatically).

In Kubernetes the same problem is solved by **operators** (CloudNativePG, Zalando Postgres Operator, see [[devops-sre]]), in the clouds — by managed services with Multi-AZ (see [[cloud]]).

**An important thought for a Senior**: automatic failover isn't a panacea. False positives (a brief network problem → a switchover → loss of the last transactions with asynchronous replication → all clients reconnecting) are sometimes worse than a short outage. TTL and quorum settings, the replication mode and the application's behavior during a switch (reconnecting, retrying idempotent operations — see [[distributed-systems]]) need to be designed and **verified with drills**.

---

## 9. Connection pooling

The basics are in [[database]]. Details for the DBA:

### PgBouncer: modes

| Mode | A DB connection is given to the client | Limitations |
|---|---|---|
| session | for the client's whole session | almost none; little gain if clients hold connections permanently |
| transaction | for the duration of a transaction | session features don't work: `SET`, session-level advisory locks, `LISTEN`, temporary tables across transactions (prepared statements — with caveats, see [[database]]) |
| statement | for one query | multi-statement transactions aren't possible; rarely used |

### Pool size

More connections doesn't mean faster. The number of simultaneously **active** queries a database processes efficiently is limited by CPU cores and disks; beyond that, queries compete for resources and locks, and overall throughput drops. A popular starting estimate is around `number_of_cores × 2` (plus an adjustment for disks) active connections; after that — load testing. Little's law (see [[system-architecture]]) helps calculate how many connections are really needed: at 4,000 queries per second of 2 ms each, only 8 connections are busy on average.

```ini
# pgbouncer.ini (fragment)
[pgbouncer]
pool_mode = transaction
; how many clients can connect to PgBouncer
max_client_conn = 5000
; how many real DB connections per (database, user) pair
default_pool_size = 40
reserve_pool_size = 10
server_idle_timeout = 600
; how many seconds a client waits for a free connection before getting an error
query_wait_timeout = 30
```

Alternatives to PgBouncer: Odyssey (multithreaded, from Yandex), PgCat (with support for sharding and read balancing), RDS Proxy in AWS.

---

## 10. Safe schema changes in production

A summary of the rules a DBA introduces for all teams (in addition to [[database]] on migrations and [[devops]] on expand/contract):

| Operation | Danger | Safe way |
|---|---|---|
| Any `ALTER TABLE` | the lock queue | `SET lock_timeout = '3s'` + retries |
| Creating an index | `CREATE INDEX` blocks writes | `CREATE INDEX CONCURRENTLY` (not inside a transaction; on failure it leaves an invalid index — check for it and drop it) |
| Adding a column with a default value | before PG11 — a table rewrite | since PG11 it's added instantly if the value isn't volatile (a constant or `now()` — it's evaluated once). With a volatile function (`random()`, `gen_random_uuid()`, `clock_timestamp()`) the whole table is still rewritten — add the column without a default and fill it in batches |
| Adding `NOT NULL` | a full table scan under ACCESS EXCLUSIVE | `ADD CONSTRAINT ... CHECK (col IS NOT NULL) NOT VALID` → `VALIDATE CONSTRAINT` (without blocking writes) → `SET NOT NULL` (since PG12 it uses the validated CHECK and doesn't scan the table) → drop the CHECK |
| A foreign key / CHECK | checking all rows under a lock | `ADD CONSTRAINT ... NOT VALID`, then `VALIDATE CONSTRAINT` |
| Changing a column's type (`int` → `bigint`) | rewriting the whole table under ACCESS EXCLUSIVE | a new column + a trigger/dual writes + a background data transfer in batches + switchover + dropping the old one |
| Renaming a column or table | old application code will break | expand/contract over several releases |
| A mass data update (backfill) | a long transaction, row locks, bloat, replica lag | in batches of 1–10 thousand rows in separate transactions, with pauses and replication lag monitoring |
| Dropping a column | old code (and an ORM that lists columns) will fail | first remove its usage from the code, then drop it |

Checking these rules is automated: migration linters (for example, **squawk** for PostgreSQL SQL migrations) in CI (see [[devops-sre]]).

---

## 11. Backups, recovery and upgrades

### Backups

The basics are in [[database]]. At the DBA level:
- **pgBackRest / WAL-G / Barman** — physical backups: full, differential (changes since the last full one) and incremental (changes since the last backup of any kind), parallel, with compression and encryption, to S3-compatible storage, with continuous WAL archiving. PostgreSQL 17 also introduced built-in incremental backups in `pg_basebackup`.
- **Verifying backups**: pgBackRest can verify checksums, but the only real verification is a regular automated **restore** into a separate environment, with data checks and timing.
- **RPO** is determined by the WAL archiving frequency (`archive_timeout` for low-activity databases) and the replication mode; **RTO** — by the time to restore the base backup + replay the WAL (depends on the volume; hours for large databases). If the RTO must be minutes, you need a hot standby (a replica), not just a backup.

**PITR — point-in-time recovery** (for example, to just before an erroneous `DELETE` at 14:32):

```ini
# recovery parameters (postgresql.conf, or passed to the backup tool)
restore_command = 'pgbackrest --stanza=main archive-get %f "%p"'
recovery_target_time = '2026-11-03 14:31:00+00'
recovery_target_action = 'pause'        # stop and let you check the data before opening the database
```

The restore is usually done **alongside**, into a separate instance, and then the needed data is transferred into the working database: rolling the whole database back to a moment before the mistake would destroy all legitimate changes made after that moment.

**A delayed replica** (`recovery_min_apply_delay = '1h'`) — a replica that applies changes with an hour's delay. It protects against human error: after an erroneous `DROP TABLE` you have an hour to stop replay on it and retrieve the data — faster than PITR from a backup.

### Version upgrades

- **Minor versions** (17.1 → 17.2): only bug and security fixes; the data format doesn't change — replace the binaries and restart (on a cluster — one node at a time, starting with replicas, then a switchover). Apply them regularly.
- **Major versions** (16 → 17): the storage format changes.
  - **pg_upgrade** — converts the data directory. With the `--link` mode (hard links instead of copying files), it takes minutes even for large databases. Downtime = the time pg_upgrade runs. Before PostgreSQL 18, planner statistics weren't carried over — after the upgrade, `vacuumdb --all --analyze-in-stages` is mandatory, otherwise query plans will be bad for the first few hours; since PostgreSQL 18, pg_upgrade preserves statistics.
  - **Logical replication** from the old version to the new one → switching the application → downtime of seconds. More complex: DDL and sequences need separate attention.
- Always: read the release notes for incompatibilities, check extension compatibility, run the application's load test on the new version, have a rollback plan.

---

## 12. Security

- **pg_hba.conf** — who can connect, from where, to which database and by which method. The `scram-sha-256` method (not the obsolete `md5`, let alone `trust`); `hostssl` — TLS only; access only from the necessary subnets.

```
# TYPE   DATABASE  USER       ADDRESS          METHOD
hostssl  orders    orders_app 10.0.11.0/24     scram-sha-256
hostssl  orders    migrator   10.0.5.10/32     scram-sha-256
hostssl  all       all        0.0.0.0/0        reject
```

- **Roles and privileges** per the principle of least privilege (see [[security]]): separate roles for the application (only DML on its own tables), for migrations (the schema owner, DDL), for analytics (read-only, often only on a replica), for people (personal ones, without a shared password).
- Since PostgreSQL 15, the `PUBLIC` role has had the `CREATE` privilege on the `public` schema revoked — in databases created before the upgrade, this has to be done manually: `REVOKE CREATE ON SCHEMA public FROM PUBLIC;`.
- **DEFAULT PRIVILEGES** — privileges on **future** tables: `ALTER DEFAULT PRIVILEGES FOR ROLE migrator IN SCHEMA app GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO orders_app;` — otherwise every new migration requires granting privileges manually.
- The superuser — only for administration, never for the application (a superuser bypasses RLS and can read server files and execute OS commands via `COPY ... PROGRAM`).
- **RLS** (Row-Level Security) — data isolation, for example between tenants (see [[architecture]]).
- **pgaudit** — a detailed audit log: who ran which queries against which objects.
- Encryption: TLS for connections, encryption of disks and backups (see [[cybersecurity]]).

---

## 13. Scaling

- **Vertical** — a more powerful server. For PostgreSQL this often goes surprisingly far: modern servers with hundreds of cores, terabytes of memory and NVMe handle very large loads.
- **Read replicas** + routing of read queries (taking lag into account, see [[database]]).
- **Partitioning** large tables (see [[database]]): the **pg_partman** extension automates creating future partitions and dropping old ones; `ALTER TABLE ... DETACH PARTITION ... CONCURRENTLY` detaches a partition without a long lock.
- **Sharding** — **Citus** (a PostgreSQL extension: tables distributed across nodes by a shard key, distributed queries), sharding at the application level or via a proxy (PgCat). The trade-offs of sharding — in [[system-design]].
- **Splitting the load**: analytical queries go to a separate analytical store (see below), not to the OLTP database.

---

## 14. Other DBMSs a DBA should know

### MySQL / MariaDB — key differences from PostgreSQL

- **InnoDB stores a table as a clustered index** on the primary key: rows are physically ordered by the key, and secondary indexes store the primary key value. Consequences: a random primary key (UUIDv4) is especially harmful (see [[database]]); a secondary index with a long primary key takes more space.
- The default isolation is `REPEATABLE READ` with **gap locks** (locks on the "gaps" between index values): more locks and deadlocks with concurrent inserts than those used to PostgreSQL expect.
- Old row versions are kept in a separate **undo log**, not in the table itself: there's no VACUUM, but long transactions bloat the undo log.
- Replication is via the **binlog** (a log of changes at the row or statement level); HA tools — Orchestrator, MySQL InnoDB Cluster (Group Replication); online schema changes — gh-ost, pt-online-schema-change.
- The Percona Toolkit is the standard toolset for operating MySQL.

### Analytical (OLAP) stores

**OLAP (Online Analytical Processing)** — aggregations over huge volumes of data ("revenue by region for the year"). Row-oriented OLTP databases are a poor fit: they read whole rows when you need 3 columns out of 50. **Columnar** stores (ClickHouse, BigQuery, Snowflake, Redshift; the embedded DuckDB) store data by column, compress it extremely well and scan billions of rows in seconds. Data is delivered from OLTP via CDC/ETL (see [[distributed-systems]]).

### Redis and others

The operational aspects of Redis (persistence, eviction, big keys) are in [[database]]. Plus fault tolerance: **Redis Sentinel** (automatic failover for a primary + replicas setup) and **Redis Cluster** (sharding keys across nodes by 16384 slots).

---

## Interview questions

**Middle:**
1. How does MVCC work in PostgreSQL, and why is VACUUM needed? How does VACUUM differ from VACUUM FULL?
2. How do you find the most "expensive" queries on a server?
3. How do you read an execution plan, and what does a large discrepancy between the estimated and actual row counts mean?
4. Why can't you set `max_connections = 5000`? How do you serve 5000 clients?
5. How does streaming replication work? How does synchronous differ from asynchronous?
6. How do you perform point-in-time recovery (PITR)?
7. How do you safely create an index on a large, heavily loaded table?
8. What is a replication slot, and why is an unused slot dangerous?

**Senior:**
1. What is transaction ID wraparound, how do you monitor it, and what do you do if the database is approaching the limit?
2. A migration with `ALTER TABLE ADD COLUMN` took production down, even though adding a column is "instant". Why, and what rules would you introduce?
3. Design a fault-tolerant PostgreSQL cluster with RPO = 0 and RTO < 1 minute. What are the trade-offs and risks?
4. How would you upgrade a 5 TB database from PostgreSQL 15 to 17 with no more than 5 minutes of downtime?
5. After switching over to a new replica, queries became 10 times slower. Possible causes.
6. How do you get rid of bloat in a large table without downtime?
7. How do you change the type of the primary key from `int` to `bigint` in a 2-billion-row table under load?
8. At what point would you propose sharding, and what alternatives would you consider first?

## Practical assignments

1. Run PostgreSQL in Docker, enable `pg_stat_statements` and `auto_explain`, generate load (`pgbench` and your own queries), find and optimize the top 3 queries.
2. Build a 3-node Patroni cluster with etcd and HAProxy; perform a switchover and an emergency failover (kill the primary), measure the unavailability time and check whether transactions were lost with asynchronous and synchronous replication.
3. Set up pgBackRest to S3-compatible storage (MinIO), perform PITR to a moment before an "erroneous" `DELETE`.
4. Reproduce the lock queue: a long `SELECT` + `ALTER TABLE` + a stream of ordinary queries; then repeat with `lock_timeout`.
5. Create a bloated table and reclaim the space with pg_repack; compare with `VACUUM FULL`.
6. Perform a major upgrade in two ways: `pg_upgrade --link` and via logical replication.
7. Set up monitoring: postgres_exporter + Grafana with alerts on replication lag, XID age, retained WAL, long transactions.

## Learning order

1. SQL and working with a DB as a developer ([[database]]).
2. PostgreSQL architecture: processes, memory, storage, WAL.
3. MVCC, VACUUM, wraparound.
4. Performance: plans, statistics, indexes, pg_stat_statements.
5. Monitoring and diagnostics: locks, waits, system views.
6. Backups and recovery — with PITR practice.
7. Replication and HA (Patroni), connection pooling.
8. Security, upgrades, scaling.
9. Linux at an administrator's level ([[sysadmin]]) — the DB runs on top of the OS, and many DB problems are problems with disks, memory and the network.

Reading and resources: the official PostgreSQL documentation (one of the best of any open-source project), "PostgreSQL Internals" (Egor Rogov, freely available from Postgres Professional, also in English — an in-depth explanation of the internals), "The Art of PostgreSQL" (Dimitri Fontaine), "Database Reliability Engineering" (Campbell, Majors). Certifications: Postgres Professional (the "Professional" and "Expert" levels).
