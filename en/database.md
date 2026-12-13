# 3. Databases

A critically important competency of a Middle Backend Engineer. This file is written at an in-depth level — with PostgreSQL internals (how indexes work, what happens during `EXPLAIN ANALYZE`, how isolation levels are implemented at the MVCC level) and SQLAlchemy 2.x (Identity Map, Unit of Work, lazy/eager loading). Each special term is explained in parentheses at first use.

## PostgreSQL: DDL, DML, DCL

Three categories of SQL commands by purpose:

- **DDL (Data Definition Language)** — defines the structure of the database: creating and altering tables, indexes. Commands: `CREATE TABLE`, `ALTER TABLE`, `DROP TABLE`, `CREATE INDEX`.
- **DML (Data Manipulation Language)** — works with the data itself inside tables: `SELECT`, `INSERT`, `UPDATE`, `DELETE`.
- **DCL (Data Control Language)** — manages users'/roles' rights on DB objects: `GRANT` (grant a right), `REVOKE` (revoke a right).

```sql
-- DDL
CREATE TABLE users (
    id BIGSERIAL PRIMARY KEY,            -- BIGSERIAL = an auto-incrementing (self-increasing) 64-bit integer type
    email VARCHAR(255) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()  -- TIMESTAMPTZ = date and time with time zone
);

-- DML
INSERT INTO users (email) VALUES ('alex@example.com');
SELECT * FROM users WHERE email = 'alex@example.com';
UPDATE users SET email = 'new@example.com' WHERE id = 1;
DELETE FROM users WHERE id = 1;

-- DCL
GRANT SELECT, INSERT ON users TO app_readonly_role;
REVOKE DELETE ON users FROM app_readonly_role;
```

An important detail: most DDL commands in PostgreSQL run in a transaction and can be rolled back (`ROLLBACK`) — unlike, for example, MySQL, where many DDL operations are committed immediately and irreversibly. But some operations (for example, adding a column with a `NOT NULL` constraint without a default value on a large table in old Postgres versions) require an `ACCESS EXCLUSIVE` lock for the duration of execution (the strictest type of lock: nobody else can read or write the table until the operation finishes) — this is critical for production migrations on large tables (see the Migrations section below).

## JOIN, Subqueries, CTE

### JOIN

```sql
-- INNER JOIN — only rows that have a match in BOTH tables
SELECT u.name, o.total
FROM users u
INNER JOIN orders o ON o.user_id = u.id;

-- LEFT JOIN — all rows from users, even if the user has no orders
-- (fields from orders will be NULL for such rows)
SELECT u.name, o.total
FROM users u
LEFT JOIN orders o ON o.user_id = u.id;

-- Self join (joining a table with itself) — e.g., the "employee -> their manager" hierarchy
SELECT e.name AS employee, m.name AS manager
FROM employees e
LEFT JOIN employees m ON e.manager_id = m.id;
```

At execution time, PostgreSQL itself chooses (through the query planner — the component that decides how to physically execute a query) one of three join algorithms, depending on the sizes of the tables and the presence of indexes:

- **Nested Loop** — for each row of one table, a match in the other is searched for (by iteration or via an index). Efficient if one of the tables is small or there's a suitable index.
- **Hash Join** — builds a hash table (a structure for fast lookup by key, O(1) on average) from the smaller of the tables, then goes through the larger one, checking for matches by hash. Efficient for large tables without suitable indexes.
- **Merge Join** — both tables are first sorted by the join key and merged similarly to the merge sort algorithm (merging two sorted lists into one in a single pass). Efficient if the data is already sorted (for example, thanks to an index).

### Subqueries

```sql
-- A scalar subquery — returns a single value
SELECT name FROM users WHERE id = (SELECT user_id FROM orders ORDER BY total DESC LIMIT 1);

-- A correlated subquery — refers to the outer query (u.id) and is executed for each of its rows
SELECT u.name
FROM users u
WHERE EXISTS (SELECT 1 FROM orders o WHERE o.user_id = u.id AND o.total > 1000);
```

`EXISTS` (checking "does at least one matching row exist") is usually more efficient than `IN (SELECT ...)` for large subqueries, since it can stop at the very first match without computing the whole result of the subquery.

### CTE (Common Table Expression)

A CTE is a named temporary query result that can then be used like an ordinary table; it's written with `WITH`:

```sql
WITH high_value_users AS (
    SELECT user_id, SUM(total) AS lifetime_value
    FROM orders
    GROUP BY user_id
    HAVING SUM(total) > 10000
)
SELECT u.name, h.lifetime_value
FROM high_value_users h
JOIN users u ON u.id = h.user_id
ORDER BY h.lifetime_value DESC;
```

A CTE improves the readability of complex queries by breaking them into named logical steps — just like intermediate variables in code instead of one huge expression. Since PostgreSQL 12+, ordinary CTEs are automatically "inlined" by the planner right into the main query, as if they were a subquery — that is, they're no longer an "optimization barrier" (previously the planner treated each CTE as a separate, independently optimized block, which sometimes prevented finding the best overall plan). To force a CTE to be computed once and its result saved (for example, if the CTE is used several times in the query), write `WITH x AS MATERIALIZED (...)`.

**Recursive CTEs** — a CTE that refers to itself; used for hierarchical/graph data (a category tree, an organizational structure):

```sql
WITH RECURSIVE subordinates AS (
    SELECT id, name, manager_id FROM employees WHERE id = 1  -- the base case (the starting point)
    UNION ALL
    SELECT e.id, e.name, e.manager_id
    FROM employees e
    JOIN subordinates s ON e.manager_id = s.id  -- the recursive step: find the subordinates of those already found
)
SELECT * FROM subordinates;
```

## Aggregate functions

An aggregate function collapses a set of rows into one summary value (sum, count, average, etc.):

```sql
SELECT
    user_id,
    COUNT(*) AS orders_count,        -- number of rows in the group
    SUM(total) AS total_spent,       -- sum of values
    AVG(total) AS avg_order,         -- average value
    MAX(total) AS biggest_order,
    MIN(created_at) AS first_order_date
FROM orders
GROUP BY user_id
HAVING COUNT(*) > 5;  -- HAVING filters AFTER aggregation (by groups), WHERE — BEFORE (by individual rows)
```

An important rule: `WHERE` selects rows before they're grouped and aggregated; `HAVING` selects already aggregated groups. You can't write `WHERE COUNT(*) > 5` — at the `WHERE` stage the aggregate hasn't been computed yet, so such conditions need `HAVING`.

`FILTER` — a way to compute several different aggregates with different conditions in one query, without separate subqueries:

```sql
SELECT
    COUNT(*) FILTER (WHERE status = 'completed') AS completed_count,
    COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_count
FROM orders;
```

## Window functions

Unlike `GROUP BY` (which collapses many rows into one row per group), **window functions** compute an aggregate for each row but **don't collapse** the other rows — the "window" (the set of rows for the computation) is defined separately for each row of the result.

```sql
SELECT
    user_id,
    order_date,
    total,
    SUM(total) OVER (PARTITION BY user_id ORDER BY order_date) AS running_total,  -- a running total
    ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY order_date DESC) AS order_rank,
    LAG(total) OVER (PARTITION BY user_id ORDER BY order_date) AS previous_order_total
FROM orders;
```

- `PARTITION BY` — analogous to `GROUP BY`, but without collapsing rows: it just splits the result into "windows" (groups of rows) within which the function is computed.
- `ROW_NUMBER()` — assigns each row of the window a sequence number (1, 2, 3, ...). `RANK()` — also numbering, but for equal values it gives the same rank and skips the following numbers (1, 1, 3). `DENSE_RANK()` — like `RANK()`, but without skipping numbers (1, 1, 2).
- `LAG()` — fetches a value from the **previous** row of the window; `LEAD()` — from the **next** one. Handy for computing the difference between consecutive records (for example, "how much the order total grew compared to the previous one") without joining the table to itself.

**A practical example — get the latest order of each user**:

```sql
SELECT * FROM (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY created_at DESC) AS rn
    FROM orders
) ranked
WHERE rn = 1;  -- keep only the most recent row (rn=1) in each user_id group
```

This task is hard to solve neatly without window functions: an ordinary `GROUP BY user_id, MAX(created_at)` gives only the date, not the other fields of that very row (total, status, etc.) without an additional join.

## Indexes: B-Tree, GIN, GiST, BRIN

An index is a separate data structure that stores the values of a column (or columns) in a form optimized for searching, so as not to scan the whole table row by row (like the alphabetical index at the back of a book instead of reading the whole book to find a word).

### B-Tree (balanced tree — the default index type)

A structure in which each node contains a range of values and pointers to child nodes, and the leaves contain references to table rows. "Balanced" means that the path from the root to any leaf has the same length, so search is predictably fast. Efficient for:
- Exact match (`=`).
- Range conditions (`<`, `>`, `BETWEEN`).
- Sorting (`ORDER BY`) by the indexed column — Postgres can read the data directly in the required order from the index, without performing a separate sort operation.

```sql
CREATE INDEX idx_users_email ON users(email);
```

A B-Tree lookup takes O(log n) — logarithmic time: when the number of rows doubles, the depth of the tree to traverse grows by only 1 level (rather than in proportion to the number of rows, as with a full scan).

### GIN (Generalized Inverted Index)

"Inverted" means the index stores not "row → its values" but the reverse: "value/element → the list of rows where it occurs" (like the index at the back of a book: word → page numbers). It's intended for composite data types where you need to search by **elements inside** a value: arrays, `JSONB` (Postgres's binary JSON storage format), full-text search.

```sql
CREATE INDEX idx_products_tags ON products USING GIN (tags);  -- tags: TEXT[] (an array of strings)
SELECT * FROM products WHERE tags @> ARRAY['electronics'];  -- @> means "contains"

CREATE INDEX idx_products_data ON products USING GIN (data);  -- data: JSONB
SELECT * FROM products WHERE data @> '{"category": "electronics"}';
```

GIN is fast for searching by element containment, but relatively slow on writes (each insert/update requires updating many index entries — one for each element of the value).

### GiST (Generalized Search Tree)

Used for geometric data and range types (`tsrange` — a range of timestamps, `int4range` — a range of integers), as well as for "nearest neighbor" searches:

```sql
CREATE INDEX idx_events_period ON events USING GiST (during);  -- during: TSRANGE (a time range)
SELECT * FROM events WHERE during && '[2026-01-01, 2026-02-01)'::tsrange;  -- && means "overlaps with"
```

### BRIN (Block Range Index)

For very large tables in which the data is physically written in an order that correlates with the column's value (a typical example is a log table, where new rows with an increasing `created_at` are always appended to the end). Instead of an index entry for each individual row, BRIN stores only **the minimum and maximum value per block of disk pages** (a block is the physical unit of data storage, usually 8 KB in Postgres) — so the index is hundreds of times more compact than a B-Tree, but works efficiently only when the data really is physically ordered by this column.

```sql
CREATE INDEX idx_logs_created_at ON logs USING BRIN (created_at);
```

### Composite indexes (an index on several columns at once)

```sql
CREATE INDEX idx_orders_user_status ON orders(user_id, status);
```

Such an index is efficient for queries by `user_id` alone and by the combination `(user_id, status)`, but is **not** efficient for searching by `status` alone — a composite B-Tree index works like a phone book: first sorted by last name (the first column), and only within one last name — by first name (the second column); you can't directly find all the "Alexanders" in such a book without knowing the last name.

The rule for choosing the column order: a column with higher selectivity (the share of unique values out of the total number of rows; the higher it is, the more the column narrows down the result) that's used for an exact match usually comes first; a column used for a range/sorting comes last.

**Partial index** — an index only on the subset of rows satisfying a condition; it saves disk space and speeds up typical queries with a characteristic filter:

```sql
CREATE INDEX idx_orders_pending ON orders(created_at) WHERE status = 'pending';
```

**Covering index (via `INCLUDE`)** — stores in the index itself additional columns that aren't part of the search condition but are needed for the query result, which lets you get the answer **from the index alone**, without going to the table itself (a so-called index-only scan):

```sql
CREATE INDEX idx_orders_user_covering ON orders(user_id) INCLUDE (total, status);
SELECT total, status FROM orders WHERE user_id = 1;  -- all the needed data is already in the index
```

## EXPLAIN / EXPLAIN ANALYZE (commands for analyzing a query's execution plan)

```sql
EXPLAIN ANALYZE
SELECT * FROM orders WHERE user_id = 42 AND status = 'completed';
```

```
Index Scan using idx_orders_user_status on orders  (cost=0.42..8.44 rows=3 width=120) (actual time=0.025..0.028 rows=3 loops=1)
  Index Cond: ((user_id = 42) AND (status = 'completed'))
Planning Time: 0.112 ms
Execution Time: 0.045 ms
```

The difference between `EXPLAIN` and `EXPLAIN ANALYZE`:
- `EXPLAIN` — shows the execution **plan** (the sequence of operations the query planner built) with **estimated** (based on table statistics) values of cost (`cost`) and row count (`rows`), but doesn't actually execute the query.
- `EXPLAIN ANALYZE` — **actually executes** the query and additionally shows the actual (`actual`) time and row count — lets you compare how well the planner's assumptions match reality.

Key plan nodes:
- **Seq Scan (sequential scan)** — reading the whole table row by row, without using an index. Fine for small tables, but for large tables in frequently executed queries it signals the absence of a suitable index.
- **Index Scan** — reading via the index, followed by a separate trip to the table itself for the row's remaining columns (those not in the index).
- **Index Only Scan** — all the needed data is taken directly from the index, without going to the table at all (the fastest option, see covering index above).
- **Bitmap Heap Scan / Bitmap Index Scan** — used when the index selects many rows scattered across different places in the table: first a bitmap is built (an array of bits marking the needed data pages), then these pages are read sequentially in blocks — this is more efficient than reading scattered rows one at a time (random disk access is more expensive than sequential).

**The main sign of a problem** is a large discrepancy between the estimated `rows` and the actual `actual rows`: it means the table statistics (collected by the `ANALYZE` process, which estimates the distribution of values in columns) are out of date, and because of this the planner chooses a suboptimal plan (for example, a Nested Loop where a Hash Join would be more efficient). It's fixed with the `ANALYZE table_name;` command or by tuning the automatic statistics collector, `autovacuum`.

```sql
EXPLAIN (ANALYZE, BUFFERS) SELECT ...;
```

`BUFFERS` adds information about where the data was actually read from: `shared hit` (the data page was already in the buffer cache — the area of RAM where Postgres caches recently used disk pages) versus `read` (the page had to be read from disk, which is much slower). This helps explain the situation "there's an index, the plan is good, but it's still slow" — often the cause is that the working set of data doesn't fit in the memory cache and is read from disk every time.

## Transactions, ACID, Isolation levels

### ACID — the four properties a transactional DB guarantees

- **Atomicity** — a transaction is executed completely or not at all: `COMMIT` (confirm and save all changes) or `ROLLBACK` (roll back everything as if nothing had happened).
- **Consistency** — a transaction moves the DB from one valid state to another without violating integrity constraints.
- **Isolation** — concurrent (simultaneously executing) transactions don't see each other's intermediate, not yet committed changes — the degree of this "invisibility" is configured by the isolation level (see below).
- **Durability** — after `COMMIT`, the data is guaranteed to be saved even in case of a power failure/server crash, thanks to the WAL (Write-Ahead Log: before a change is applied to the data itself, a record of the change is first saved to a separate log on disk).

```sql
BEGIN;
UPDATE accounts SET balance = balance - 100 WHERE id = 1;
UPDATE accounts SET balance = balance + 100 WHERE id = 2;
COMMIT;  -- both operations are applied atomically together, or (on ROLLBACK/error) both are rolled back
```

### MVCC (Multi-Version Concurrency Control)

The mechanism thanks to which PostgreSQL **doesn't block** reading transactions with writing ones (and vice versa). Each row stores hidden system columns `xmin`/`xmax` (the identifiers of the transaction that created this version of the row and, if applicable, of the one that deleted/replaced it). On `UPDATE`, a **new version of the row** with a new `xmin` is physically created, while the old version is marked as invalid for new transactions but isn't physically deleted right away — that's why the `VACUUM` process exists (an automatic "garbage collection" that physically frees the space occupied by obsolete row versions and updates statistics for the planner). Depending on the isolation level, each transaction sees its own "snapshot" of the data.

### Isolation levels and concurrent access anomalies

| Level | Dirty Read | Non-repeatable Read | Phantom Read | Serialization Anomaly |
|---|---|---|---|---|
| Read Uncommitted* | — | possible | possible | possible |
| Read Committed (default) | impossible | possible | possible | possible |
| Repeatable Read | impossible | impossible | impossible (in PG) | possible |
| Serializable | impossible | impossible | impossible | impossible |

\* In PostgreSQL, the `Read Uncommitted` level actually works like `Read Committed` — a "dirty read" (reading another transaction's uncommitted data) isn't implemented in Postgres at all, even if you explicitly request it.

```sql
BEGIN ISOLATION LEVEL REPEATABLE READ;
SELECT balance FROM accounts WHERE id = 1;  -- say it returned 500
-- meanwhile ANOTHER transaction updates and commits balance = 600
SELECT balance FROM accounts WHERE id = 1;  -- still 500 — the same "photograph" of the data for the whole transaction
COMMIT;
```

Explanation of the terms from the table:
- **Non-repeatable read** — a repeated `SELECT` of the same row within one transaction returns a different value because another transaction managed to change and commit this row between the two reads (possible under `Read Committed`, since there each individual `SELECT` sees the freshest snapshot as of that particular query, not of the whole transaction).
- **Phantom read** — a repeated query with a condition (`WHERE status = 'pending'`) returns a different **set of rows** altogether (new ones appeared/old ones disappeared), not just a different value of an already existing row.
- **Serialization anomaly** — the result of executing several concurrent transactions logically can't be obtained by executing the same transactions one after another sequentially **in any order**. That is, even without "dirty" effects, the final data ends up in a state that couldn't have arisen from any sequential (non-parallel) order of execution. Only the `Serializable` level is guaranteed to exclude such an anomaly — by tracking read/write dependencies between transactions and forcibly rolling back (with an error) one of the conflicting transactions; the application must be ready to retry such a transaction.

### Locks and deadlocks

```sql
BEGIN;
SELECT * FROM accounts WHERE id = 1 FOR UPDATE;  -- locks the row until the end of the transaction
UPDATE accounts SET balance = balance - 100 WHERE id = 1;
COMMIT;
```

`SELECT ... FOR UPDATE` — an explicit lock on specific rows for the duration of the transaction, critical for the "read a value → compute a new one → write it" pattern (for example, debiting funds). Without such an explicit lock, two concurrent transactions can both read the same old balance value and both independently apply the subtraction — as a result, one of the changes is lost (this effect is called a **lost update**: the final value in the DB doesn't reflect both changes, although logically it should).

**Deadlock** — a situation in which two transactions block each other, each waiting for a resource held by the other:

```sql
-- Transaction 1:                         -- Transaction 2:
BEGIN;                                    BEGIN;
UPDATE accounts SET ... WHERE id=1;       UPDATE accounts SET ... WHERE id=2;
UPDATE accounts SET ... WHERE id=2;       UPDATE accounts SET ... WHERE id=1;  -- waits for transaction 1's lock
-- transaction 1 now also waits for the lock on id=2 held by transaction 2 -- DEADLOCK: both wait for each other
```

PostgreSQL automatically detects a deadlock (by building a lock wait graph and finding a cycle in it) and aborts one of the transactions with a `deadlock detected` error, letting the other continue. **Prevention**: always lock resources in the same order in all parts of the code (for example, always the row with the smaller `id` first), so that a circular wait can't arise in principle.

## Constraints and Foreign Keys

```sql
CREATE TABLE orders (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    total NUMERIC(10, 2) NOT NULL CHECK (total >= 0),
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    UNIQUE (user_id, external_order_id)
);
```

- **PRIMARY KEY** — guarantees uniqueness + presence (`NOT NULL`) of the value, and automatically creates a B-Tree index on this column.
- **FOREIGN KEY** — guarantees that the column's value exists as a primary key in another (parent) table. `ON DELETE CASCADE` (when the parent is deleted — delete the dependent rows too) / `SET NULL` (null out the reference) / `RESTRICT` (forbid deleting the parent if there are dependent rows — the default behavior) determine what happens to dependent rows when the parent row is deleted.
- **CHECK** — an arbitrary logical condition that must hold for every row (here: the order total can't be negative).
- **UNIQUE** on several columns at once — it's the **combination** of values that must be unique, not each column individually (the same `user_id` can repeat in different rows, but not with the same `external_order_id`).

An important practical point: in PostgreSQL a foreign key **doesn't automatically create an index** on the referencing table's side (here — on `orders.user_id`). Without an explicitly created index, every deletion of a row from `users` requires a full scan of `orders` (to check whether there are dependent rows that need to be handled according to the `ON DELETE` rule) — an index on the FK column has to be created manually with a separate `CREATE INDEX` command.

## Database normalization

Normalization is the process of structuring tables so as to minimize data redundancy (duplication) and the risk of inconsistency on updates.

- **1NF (first normal form)** — every value in a column is atomic (a single value, not a list or a composite structure in one cell).
- **2NF (second normal form)** — partial dependencies are eliminated: if the primary key is composite (made of several columns), each non-key column must depend on the **whole** primary key, not just part of it.
- **3NF (third normal form)** — transitive dependencies are eliminated: a non-key column must not depend on **another non-key** column (only directly on the primary key).

```sql
-- A 3NF violation: city_population depends on city, not directly on the order's id (a transitive dependency)
CREATE TABLE orders_bad (
    id BIGINT PRIMARY KEY,
    city VARCHAR(100),
    city_population BIGINT  -- id -> city -> city_population: a dependency "through" another non-key column
);

-- The normalized version: the city is moved to a separate table
CREATE TABLE cities (
    id BIGINT PRIMARY KEY,
    name VARCHAR(100),
    population BIGINT
);
CREATE TABLE orders_good (
    id BIGINT PRIMARY KEY,
    city_id BIGINT REFERENCES cities(id)
);
```

**Denormalization** — a conscious, deliberate departure from strict normalization for the sake of read performance: data is duplicated to avoid expensive `JOIN`s on the frequently executed ("hot") query path. A Middle should understand that this is a deliberate trade-off — we pay with memory for the duplication and with the complexity of keeping these duplicated copies consistent on changes, in exchange for read speed — rather than consider denormalization "wrong" design by default.

## Query optimization

A typical process for diagnosing a slow query:
1. `EXPLAIN ANALYZE` — find the plan node with the largest actual (`actual time`) execution time.
2. Check whether there's a suitable index for the conditions in `WHERE`/`JOIN`/`ORDER BY`.
3. Check whether the table statistics are up to date (the `ANALYZE table_name` command) if the row count estimate differs greatly from reality.
4. Check whether the query selects unnecessary columns (`SELECT *` instead of only the needed ones) — especially important for `TEXT`/`JSONB` fields, which, when they exceed a certain size, are stored not in the table row itself but in a separate mechanism, **TOAST** (The Oversized-Attribute Storage Technique — a technique for storing "too large" values separately), which requires an additional read.
5. For heavy aggregations over large tables — consider a **materialized view** (`MATERIALIZED VIEW`) — a query result physically stored on disk and refreshed on demand, rather than recomputed on every access.

```sql
CREATE MATERIALIZED VIEW user_stats AS
SELECT user_id, COUNT(*) AS orders_count, SUM(total) AS total_spent
FROM orders
GROUP BY user_id;

REFRESH MATERIALIZED VIEW CONCURRENTLY user_stats;  -- CONCURRENTLY: refresh without blocking reads during recomputation
```

## Migrations (DB schema migrations)

Migrations are versioned, reproducible changes to the DB structure (in SQLAlchemy projects usually via the Alembic library, which stores the history of schema changes as a sequence of Python scripts). Critical rules for production:

- **Avoid blocking operations on large tables**: before PostgreSQL 11, adding a column with `NOT NULL` and a static default value required physically rewriting the **whole** table under an `ACCESS EXCLUSIVE` lock (nobody can work with the table all that time). Since version 11+, for simple static values this has become an instant metadata-level operation, without rewriting the data.
- **Creating an index without blocking writes**: the ordinary `CREATE INDEX` command blocks writes (but not reads) to the table for the whole time the index is being built. `CREATE INDEX CONCURRENTLY` builds the index without this write lock — at the cost of running in two passes and a slightly higher risk that, if the build fails, the index will have to be recreated.

```sql
CREATE INDEX CONCURRENTLY idx_orders_status ON orders(status);
```

- **Splitting "dangerous" migrations into stages**: for example, renaming an actively used column without service downtime (zero-downtime) is safer done as a sequence of steps: add a new column → the application temporarily writes to both columns → a background migration of data from the old to the new → the application switches to reading only the new one → drop the old column. A single direct `ALTER TABLE RENAME COLUMN` alongside old application code that expects the old name would cause queries to fail at the moment of deployment.

---

## ORM (Object-Relational Mapping): SQLAlchemy 2.x

An ORM is a library that presents DB table rows as programming language objects (and vice versa), so you don't have to write SQL by hand for every typical operation.

### Relationships

```python
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import ForeignKey

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    orders: Mapped[list["Order"]] = relationship(back_populates="user")

class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    user: Mapped["User"] = relationship(back_populates="orders")
```

`Mapped[...]`/`mapped_column(...)` — the modern (SQLAlchemy 2.x) way to describe that a Python class attribute corresponds to a table column, with the type specified via standard type hints. `back_populates` synchronizes both sides of the relationship **in the memory** of the Python objects: if you add an order to `user.orders`, this is automatically reflected in `order.user` — without any additional SQL queries; it's purely Python-level synchronization of object state within the current session.

### Lazy loading / Eager loading and the N+1 problem

**The N+1 problem** — a classic ORM performance problem: one query fetches N parent records, and then for each of them **another** query is executed separately for the related data — a total of N+1 queries to the DB instead of one or two, which sharply increases latency for large N:

```python
# N+1: a separate SQL query to orders for EACH user when accessing user.orders
users = session.execute(select(User)).scalars().all()
for user in users:
    print(user.orders)  # LAZY LOADING: a separate SELECT on every access inside the loop
```

**Lazy loading (the default behavior)** — related objects (for example, a `user`'s `orders`) are loaded with a separate SQL query only **at the moment of the first access** to that attribute, not immediately when the parent object is loaded.

**Eager loading** — related data is loaded in advance, with one additional query (or via a `JOIN`), which eliminates N+1:

```python
from sqlalchemy.orm import selectinload, joinedload

# selectinload: ONE additional query "SELECT ... WHERE user_id IN (...)" for ALL users at once
users = session.execute(
    select(User).options(selectinload(User.orders))
).scalars().all()
for user in users:
    print(user.orders)  # already loaded into memory, no new queries to the DB

# joinedload: one query with a LEFT JOIN — all the data arrives in one "wide" result row
users = session.execute(
    select(User).options(joinedload(User.orders))
).unique().scalars().all()  # .unique() is needed because the JOIN duplicates the parent row for each of its orders
```

The difference between the two eager loading options:
- `selectinload` — executes a **second, separate** query of the form `SELECT * FROM orders WHERE user_id IN (1, 2, 3, ...)`. Efficient for "one-to-many" relationships (doesn't bloat the result with duplicated parent rows), but requires a separate trip to the DB (a round-trip — the "send a query, receive a response" cycle).
- `joinedload` — one query via a `LEFT JOIN`, which returns a Cartesian product (the user's row is physically duplicated in the result for each of their orders). Efficient for "many-to-one"/"one-to-one" relationships, but can greatly increase the amount of data transferred for a "one-to-many" relationship with many records per parent.

### Identity Map

Within one session (`Session`), SQLAlchemy guarantees that **the same DB row** (by primary key value) is always represented by **the same** Python object in memory, regardless of which query it was obtained by:

```python
user1 = session.get(User, 1)
user2 = session.execute(select(User).where(User.id == 1)).scalar_one()
assert user1 is user2  # True — it's the same object in memory (that's exactly what `is` checks)
```

This prevents a situation where two different parts of the code would work with two different objects representing the same row, with potentially different (stale in one of them) state — and lets you change an object in one place in the code, knowing this will be reflected in all other places where the same row is already loaded within the same session.

### Unit of Work

`Session` implements the Unit of Work pattern: all changes to objects (added, modified, deleted) are accumulated **in memory** and applied to the DB **in one batch** when `commit()` is called (more precisely — on `flush()`, an intermediate step "send the accumulated changes to the DB, but don't end the transaction", which `commit()` calls automatically before actually confirming the transaction) — rather than as a separate SQL query for each attribute change as it happens in the code.

```python
user = session.get(User, 1)
user.name = "New Name"       # so far the change is only in the Python object's memory, no SQL sent yet
new_order = Order(user_id=1, total=100)
session.add(new_order)        # also only in memory so far
# at this step SQLAlchemy will generate UPDATE + INSERT in the right order (taking FK dependencies into account)
session.commit()              # flush + the actual COMMIT of the transaction in the DB
```

SQLAlchemy itself determines the correct order of SQL operations (for example, inserting the parent row must happen before inserting the child row that references it via a foreign key) through topological sorting (an algorithm for ordering the elements of a dependency graph so that each element comes after everything it depends on) — the developer doesn't need to keep track of the order of operations manually.

### Session lifecycle

```python
from sqlalchemy.orm import sessionmaker

SessionLocal = sessionmaker(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
```

The objects the ORM works with pass through states during their "life":
- **Transient** — the object has been created in Python code but isn't attached to any session and doesn't exist in the DB.
- **Pending** — the object has been added to the session (`session.add()`) but not yet sent to the DB (before `flush`).
- **Persistent** — the object exists both in the session and as the corresponding row in the DB (after `flush`/`commit`).
- **Detached** — the object was `Persistent`, but its session has been closed (`session.close()`) — any attempt to access one of its lazy (not yet loaded) attributes will raise a `DetachedInstanceError`, since there's no live session through which the SQL query needed for lazy loading could be executed.

```python
user = session.get(User, 1)
session.close()
print(user.orders)  # DetachedInstanceError if orders wasn't loaded in advance via eager loading
```

This is a common mistake when passing ORM objects between application layers after the session has been closed — one of the reasons why at the boundary of the API layer ORM objects are usually converted into Pydantic schemas (for example, `UserRead.model_validate(user)`) **before** the session is closed, rather than passing "raw" ORM objects further outward.

### Transaction management

```python
with session.begin():  # an explicit transaction boundary with automatic commit/rollback
    user = session.get(User, 1)
    user.balance -= 100
    other_user = session.get(User, 2)
    other_user.balance += 100
# the commit happens automatically on a successful exit from the block, a rollback — if there was an exception
```

**Nested transactions via Savepoints** — a savepoint is an "intermediate mark" inside a transaction to which you can partially roll back without rolling back the whole transaction:

```python
with session.begin():
    session.add(order)
    try:
        with session.begin_nested():  # creates a SAVEPOINT
            process_payment(order)     # if an error happens here — only the part up to this savepoint is rolled back
    except PaymentError:
        order.status = "payment_failed"  # the main transaction continues; the order will still be saved
```

### A Middle should be able to write complex SQL without an ORM

An ORM is great for typical CRUD operations (Create/Read/Update/Delete), but for analytical queries (window functions, complex CTEs, PostgreSQL-specific constructs like `LATERAL JOIN` — a join in which a subquery can refer to columns of the preceding tables in the same `FROM`) it's often simpler and more efficient to write "raw" SQL directly via `text()` than to try to express the same thing through the ORM's object API:

```python
from sqlalchemy import text

result = session.execute(text("""
    SELECT user_id, SUM(total) AS lifetime_value
    FROM orders
    WHERE created_at >= :since
    GROUP BY user_id
    HAVING SUM(total) > :threshold
"""), {"since": since_date, "threshold": 10000})
```

The ability to understand exactly what SQL the ORM generates "under the hood", and to write raw SQL (an unprocessed SQL query without an ORM wrapper) directly when needed, is what distinguishes a Middle who uses an ORM consciously from a developer who treats the ORM as a "black box" and can't figure out why a particular ORM query is slow.

---

## Redis (an in-memory data store — keeps data in RAM for speed)

Typical uses: a cache (with a TTL — Time To Live, the lifetime of an entry after which it's automatically deleted), a user session store, a rate limiter (using atomic counters), a message queue (via lists or the Pub/Sub mechanism — "publish/subscribe", a way of broadcasting messages to all subscribed recipients), distributed locks (locks visible to different processes/servers).

```python
import redis

r = redis.Redis()
r.set("user:1:profile", json.dumps(profile), ex=300)  # ex=300: the cache entry is automatically deleted after 300 seconds (TTL)

# An atomic (indivisible — executed as a single operation, with no way to "peek" at an intermediate state) rate limiter
pipe = r.pipeline()  # a pipeline groups several commands to send them in one batch
pipe.incr(f"rate:{user_id}")   # atomically increment the counter by 1
pipe.expire(f"rate:{user_id}", 60)  # set a TTL of 60 seconds on this key
count, _ = pipe.execute()
if count > 100:
    raise RateLimitExceeded()
```

Redis is single-threaded (one thread of execution) for executing the commands themselves (since Redis 6+, multithreading is used only for network I/O, not for command processing) — this guarantees the atomicity of individual commands without explicit locks, but means that one slow command (for example, `KEYS *` — finding all keys by a pattern, which requires a full scan) blocks the processing of all other requests while it runs. In production, `SCAN` is used instead of `KEYS` — a command that returns the result in portions (with a cursor), without blocking the whole server.

**A distributed lock (a simplified example)**:

```python
lock_acquired = r.set(f"lock:order:{order_id}", "1", nx=True, ex=10)  # nx (NX = "if Not eXists"): set only if the key doesn't exist yet
if lock_acquired:
    try:
        process_order(order_id)
    finally:
        r.delete(f"lock:order:{order_id}")
```

## NoSQL (not only SQL — databases that don't follow the classic relational model): MongoDB, ScyllaDB/Cassandra

**MongoDB** — a document store: a flexible schema, data stored as JSON-like documents in the BSON format (Binary JSON — a binary representation of JSON with additional data types). Convenient when the structure of data varies greatly between records or changes often, and strict normalization (see above) is excessive — for example, a product catalog where different product categories have different sets of attributes.

**Cassandra / ScyllaDB** — wide-column stores (a hybrid between a relational table and a dictionary, in which different rows may have different sets of columns), designed for writing huge volumes of data with horizontal scaling (adding new servers to increase total throughput) without a single point of failure (a masterless architecture — all nodes of the cluster are equal, unlike the classic scheme with one main server). By default they use the **eventual consistency** model (after a write, different nodes of the cluster may temporarily show different data, but over time — without new writes — they converge to one value), configurable via the consistency level parameter (specified per individual query). They're suitable for time-series data (data tied to timestamps — metrics, logs) with enormous write rates, where complex `JOIN`s or transactions across different records aren't required.

A Middle doesn't have to know the details of these systems' internals, but should understand the key trade-off: **relational DBs provide strong consistency and expressive queries (JOINs, transactions) at the cost of limited horizontal write scaling; NoSQL wide-column/document stores sacrifice part of consistency and query expressiveness for practically linear scaling of writes across many servers**.

## Database replication

Replication is copying data from one DB server to another (or others) for reliability and/or load distribution.

**Primary-Replica (formerly called master-slave)** — one server (the primary) accepts all write operations; one or more read replicas (read-only servers) receive changes via WAL streaming (streaming the write-ahead log — see ACID above) and serve read queries, taking load off the primary.

```
Primary (read+write) ---WAL streaming---> Replica 1 (read only)
                     ---WAL streaming---> Replica 2 (read only)
```

**Asynchronous replication** — the primary confirms (`COMMIT`s) a transaction to the client without waiting for confirmation from the replica that the data has reached it → higher write performance, but if the primary suddenly fails before the changes have been replicated, those latest transactions will be lost (this is related to **replication lag** — the gap in time/data volume between the primary and the replica).

**Synchronous replication** — the primary waits for confirmation from at least one replica before confirming the transaction to the client → guaranteed no data loss on an emergency switchover (**failover** — an automatic or manual switch of the "main" server role to a replica when the primary fails), but higher latency on every write operation.

The practical consequence for a backend developer: when using read replicas to scale reads, you need to account for replication lag — right after writing to the primary, when reading from a replica you may **not see** that very change (since asynchronous replication hasn't delivered it yet). For data where freshness right after a write is critical (for example, an "order confirmation" page right after the order is placed), you need to either explicitly read from the primary or design for this at the level of the application's architecture.

## Connection pooling

Establishing a new connection to PostgreSQL is a relatively expensive operation: the TCP handshake (the process of establishing a network connection), authentication, and in Postgres's case — creating a separate OS process to serve this particular connection (unlike many other DBs, where a connection is served by a thread rather than a whole process). A **connection pool** is a set of connections opened in advance that the application reuses on demand, instead of opening a new connection for every request.

```python
from sqlalchemy import create_engine

engine = create_engine(
    "postgresql://user:pass@host/db",
    pool_size=10,        # how many connections to keep open permanently
    max_overflow=20,     # how many ADDITIONAL connections can be opened above pool_size at peak load
    pool_timeout=30,     # how many seconds to wait for a free connection from the pool before raising an error
    pool_pre_ping=True,  # before handing out a connection from the pool — check that it's still alive (protection against "stale" connections)
)
```

**PgBouncer** — a separate external intermediary service (a connection pooler) at the infrastructure level that sits in front of PostgreSQL itself. It's critical when scaling the application horizontally (many independent instances/pods of the backend service, each with its own connection pool): without such an intermediary, the total number of real connections to Postgres equals (number of application instances) × (pool size of each instance), which easily exceeds Postgres's own `max_connections` limit (100 by default — since each connection, as noted above, is a separate, not-so-cheap OS process). PgBouncer in `transaction pooling` mode multiplexes (combines, routing them in turn through a shared, smaller set) many "logical" client connections onto a substantially smaller number of real connections to Postgres, reusing one physical connection between transactions of different clients.

**The pitfall of transaction pooling**: since the same physical connection goes to different clients between transactions, everything tied to the connection's **session** breaks: `SET` of session parameters, advisory locks (held at the session level), `LISTEN/NOTIFY`, and historically — prepared statements (queries parsed in advance and saved on the server). The `asyncpg` driver actively uses prepared statements by default, so with PgBouncer in transaction mode their cache used to have to be disabled (`statement_cache_size=0`). PgBouncer 1.21+ added support for prepared statements in this mode (`max_prepared_statements`), but it needs to be explicitly enabled and verified.

---

## Additionally: what else a Middle should know

### Optimistic locking

`SELECT ... FOR UPDATE` (see above) is **pessimistic** locking: "a conflict is likely, so we lock in advance". **Optimistic** locking assumes conflicts are rare: nothing is locked, but on write we check that the data hasn't changed since it was read — via a version column:

```sql
-- we read the row: version = 5
UPDATE products
SET stock = 9, version = version + 1
WHERE id = 42 AND version = 5;   -- it will update only if the version is still 5
-- if 0 rows were affected — someone changed the row first: a conflict, we need to re-read and retry
```

```python
class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(nullable=False)
    __mapper_args__ = {"version_id_col": version}  # SQLAlchemy itself adds the version check; on a conflict — StaleDataError
```

Optimistic locking doesn't hold locks (doesn't suffer from deadlocks and long waits) and works well when a user edits data for a long time (a form is open for minutes — you can't hold `FOR UPDATE` that long). Pessimistic locking is better with frequent conflicts over the same rows (with optimistic locking, retries would be constant).

### `FOR UPDATE SKIP LOCKED` — a task queue on PostgreSQL

```sql
BEGIN;
SELECT id, payload FROM jobs
WHERE status = 'pending'
ORDER BY created_at
LIMIT 10
FOR UPDATE SKIP LOCKED;   -- skip rows already locked by other workers instead of waiting for them
-- process, then UPDATE jobs SET status = 'done' ...
COMMIT;
```

Several workers pick up **different** tasks in parallel without conflicts. A simple and reliable task queue without a separate broker (see [[distributed-systems]]), transactionally consistent with the rest of the data — often enough for moderate load.

### Primary keys: integers vs UUID

- **`BIGINT GENERATED ALWAYS AS IDENTITY`** — the modern SQL standard instead of `BIGSERIAL` (the same autoincrement, but with stricter rules). Compact (8 bytes), a fast B-Tree index (new values always go at the end). Downsides: it reveals the number of records (`/orders/1042` — "they only have ~1000 orders"), and values can't be generated on the client before insertion.
- **UUIDv4** — fully random (16 bytes): can be generated anywhere, doesn't reveal volumes. The downside is insertion into **random places** of the B-Tree index: index pages constantly split, the cache works worse, the index grows faster.
- **UUIDv7** — a UUID that starts with a timestamp: globally unique, but new values increase monotonically — inserts again go "to the end" of the index, as with integers. PostgreSQL 18 added a built-in `uuidv7()` function. A good default choice when you need a UUID.

### Partitioning

Splitting one large logical table into several physical parts (partitions) by key value:

```sql
CREATE TABLE events (
    id BIGINT GENERATED ALWAYS AS IDENTITY,
    created_at TIMESTAMPTZ NOT NULL,
    payload JSONB
) PARTITION BY RANGE (created_at);

CREATE TABLE events_2026_11 PARTITION OF events
    FOR VALUES FROM ('2026-11-01') TO ('2026-12-01');
```

- **Partition pruning** — a query with the condition `WHERE created_at >= '2026-11-15'` reads only the necessary partitions, not the whole table.
- Deleting old data — `DROP TABLE events_2025_01` (instant) instead of a huge `DELETE` (slow, creates many "dead" row versions for VACUUM).
- Kinds: `RANGE` (by range — dates), `LIST` (by a list of values — region), `HASH` (even distribution).

Don't confuse it with **sharding** — distributing data across **different servers**. Partitioning happens within one PostgreSQL server.

### JSONB — when it's appropriate

`JSONB` fits well for truly flexible data: attributes of products in different categories, metadata, raw webhook payloads. It's a bad idea to store in JSONB something that has a stable structure and takes part in relationships/filters: you lose constraints, foreign keys, and proper planner statistics (see EXPLAIN above). Index it via GIN (see indexes above) or with an expression index for a particular key:

```sql
CREATE INDEX idx_products_brand ON products ((data->>'brand'));
```

### Full-text search

```sql
ALTER TABLE articles ADD COLUMN search tsvector
    GENERATED ALWAYS AS (to_tsvector('english', title || ' ' || body)) STORED;
CREATE INDEX idx_articles_search ON articles USING GIN (search);

SELECT * FROM articles WHERE search @@ to_tsquery('english', 'database & index');
```

`tsvector` — a document broken down into normalized word forms (lexemes: "databases", "database" → "databas"), `tsquery` — a search query. PostgreSQL's built-in search is enough for many tasks; people move to Elasticsearch/OpenSearch for complex ranking, fuzzy search (typos), facets and large volumes — at the cost of a separate system and eventual consistency between the DB and the search index (see [[distributed-systems]]).

### Soft delete and auditing

```sql
ALTER TABLE users ADD COLUMN deleted_at TIMESTAMPTZ;
-- email uniqueness only among NON-deleted users — a partial unique index
CREATE UNIQUE INDEX uq_users_email_active ON users(email) WHERE deleted_at IS NULL;
```

Soft delete (marking `deleted_at` instead of a physical `DELETE`) lets you restore data and keep history, but every query now has to filter `deleted_at IS NULL` (easy to forget — data "comes back to life" in results), and the table grows. An alternative for change history is a separate audit table (who changed what and when), filled from the application or by a trigger. Also remember the requirements of personal data laws: "delete at the user's request" may mean precisely physical deletion or anonymization.

### Data types: money and time

- Money — `NUMERIC(precision, scale)`, never `REAL`/`DOUBLE PRECISION` (see [[python]] on float).
- Time — `TIMESTAMPTZ`, not `TIMESTAMP` (without a time zone): PostgreSQL stores the moment in time in UTC and converts it correctly on read.

### VACUUM, bloat and long transactions

Because of MVCC (see above), every `UPDATE`/`DELETE` leaves "dead" row versions behind. If autovacuum can't keep up with removing them, tables and indexes swell up (**bloat**) — they grow on disk and slow down queries. VACUUM's main enemy is **long open transactions**: while a transaction is open, VACUUM can't remove row versions that it could theoretically see. The `idle in transaction` state is especially dangerous (a connection has opened a transaction and is doing nothing — for example, the application started a transaction and went off to wait for an external HTTP request):

```sql
SELECT pid, state, now() - xact_start AS duration, query
FROM pg_stat_activity
WHERE state = 'idle in transaction'
ORDER BY duration DESC;
```

The rule for code: don't keep a transaction open during network calls to external services. Protection at the DB level — `idle_in_transaction_session_timeout`.

### Backups and recovery

- **Logical backup** — `pg_dump`/`pg_restore`: an SQL description of the schema and data. Convenient for small databases and for moving between versions, slow for large ones.
- **Physical backup** — a copy of the data files (`pg_basebackup`) + continuous WAL archiving (see ACID above). It gives **PITR (Point-In-Time Recovery)**: "restore the database to its state at 14:32, a minute before the erroneous `DELETE`". Tools: pgBackRest, WAL-G; in the cloud, managed services (RDS, Cloud SQL) do this.
- The main rule: **a backup that has never been tested by restoring from it is not a backup**. Test restores regularly. A replica (see replication above) is not a backup: an erroneous `DELETE` is instantly replicated there too.

### Why there's an index but it's not used

A common situation: an index has been created, but `EXPLAIN` shows a Seq Scan. Typical causes:

- **A function over the column**: `WHERE lower(email) = 'a@b.com'` can't use an index on `email` — you need an expression index: `CREATE INDEX ON users (lower(email));`.
- **A leading wildcard in LIKE**: `WHERE name LIKE '%alex%'` — a B-Tree is useless (it's unclear which "letter" to start the search from). For substring search — the `pg_trgm` extension and a GIN index on trigrams (triples of characters).
- **Type mismatch**: comparing a `bigint` column with a `text` parameter, or a `varchar` with a `numeric` — an implicit type cast over the column "breaks" the index.
- **Low selectivity**: if, say, 40% of the table's rows match the condition, a sequential read really is faster than thousands of random accesses via the index — the planner is right; it's not a bug.
- **A small table**: a table of a couple of pages is faster to read in full.
- **`OR` across different columns** — sometimes a `BitmapOr` of two indexes helps, sometimes rewriting the query with `UNION`.
- **The column order of a composite index** (see above).
- **Stale statistics** — `ANALYZE` (see above).

### SQLAlchemy async: pitfalls

```python
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

engine = create_async_engine("postgresql+asyncpg://user:pass@host/db", pool_size=10)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def get_user_with_orders(session: AsyncSession, user_id: int) -> User | None:
    result = await session.execute(
        select(User).where(User.id == user_id).options(selectinload(User.orders))  # eager loading is MANDATORY
    )
    return result.scalar_one_or_none()
```

- **Lazy loading doesn't work in async**: accessing an unloaded `user.orders` would require hidden synchronous I/O — SQLAlchemy raises `MissingGreenlet`. All relationships must be loaded explicitly (`selectinload`/`joinedload`). A useful practice is `relationship(..., lazy="raise")`: any attempt at lazy loading (that is, a potential N+1) fails with an error right away during development rather than quietly slowing down production.
- **`expire_on_commit=False`**: by default, after `commit()` all object attributes are marked as expired and reloaded from the DB on the next access — in async that's implicit I/O again and the same error. That's why async sessions usually set it to `False`.
- **One `AsyncSession` — one task**: a session isn't thread-safe and isn't designed for concurrent use. You can't `asyncio.gather` several queries through **the same** session — parallel queries need different sessions (and different connections).

### Alembic in practice

```bash
alembic revision --autogenerate -m "add orders.status index"   # generate a migration from the difference between the models and the DB
alembic upgrade head                                           # apply all migrations
alembic downgrade -1                                           # roll back the last one
```

- **Autogenerate is a draft, not a finished migration.** It doesn't recognize renames (it sees "drop a column + add a column" — that's **data loss**), and it misses some changes to types, server defaults and constraints. Every generated migration must be read.
- **Schema migrations and data migrations** are better kept separate: moving data in a large table is a separate step, done in portions (batches), so as not to hold a long transaction and locks (see VACUUM and long transactions above).
- **Multiple heads** — two branches created migrations from the same parent: `alembic merge` creates a merging migration.
- **Where to run them**: migrations are a separate deployment step (a job in CI/CD or in Kubernetes), not code executed at the startup of **every** application replica: when several replicas start simultaneously, they'll start applying migrations in parallel. And remember compatibility with the old version of the code (expand/contract, see [[devops]]).

### Redis in more depth

**Data structures** — Redis isn't just "key → string":

| Type | What it's for |
|---|---|
| String | caching values, counters (`INCR`) |
| Hash | an object with fields (a user profile) — individual fields can be changed |
| List | simple queues (`LPUSH` / `BRPOP`) |
| Set | unique elements, intersections ("mutual friends") |
| Sorted Set (ZSET) | elements with a numeric score, ordered: leaderboards, priority queues, the sliding window of a rate limiter |
| Stream | an event log with consumer groups — a "lightweight Kafka" (see [[distributed-systems]]) |

```python
import time

def sliding_window_allowed(r, user_id: str, limit: int = 100, window: int = 60) -> bool:
    key = f"rl:{user_id}"
    now = time.time()
    pipe = r.pipeline()
    pipe.zremrangebyscore(key, 0, now - window)  # remove requests older than the window
    pipe.zadd(key, {str(now): now})              # add the current request (score = time)
    pipe.zcard(key)                              # how many requests are in the window
    pipe.expire(key, window)
    _, _, count, _ = pipe.execute()
    return count <= limit
```

(A sliding window is more precise than a fixed one, see [[api]] on rate limiting algorithms. For strict atomicity, such multi-step operations are written as a Lua script: Redis executes the script as a whole, without interruption by other commands.)

- **Persistence**: RDB (periodic snapshots — on a failure, the data since the last snapshot is lost) and AOF (a log of all write operations — more reliable, but more overhead). When using Redis as a cache, assume that the data **may disappear**.
- **Eviction policy** (`maxmemory-policy`): when memory fills up, Redis either evicts keys (`allkeys-lru` — good for a cache) or refuses writes (`noeviction`). If Celery queues or locks live in the same Redis, eviction will **silently delete tasks**. It's better to keep the cache and queues in different Redis instances with different policies.
- **Big keys / hot keys**: a huge key (a list of millions of elements) blocks single-threaded Redis during operations on it; one "hot" key that all requests go to is limited by a single core. Design keys so that the load is distributed.
