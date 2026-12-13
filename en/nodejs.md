# Node.js — How It Works (In Depth)

An additional file to the roadmap. Even if your main stack is Python, a Middle Backend Engineer often runs into Node.js (BFF services, SSR frontends, build tools, neighboring microservices). Besides, comparing it with asyncio (see [[python]]) helps you understand the event loop model in general more deeply. Each term is explained in parentheses at first use.

## What Node.js is

Node.js is a **runtime** for JavaScript outside the browser. It is neither a language nor a framework, but a set of components:

```
┌──────────────────────────────────────────────┐
│  Your JS code + npm packages                   │
├──────────────────────────────────────────────┤
│  Core modules (fs, http, net, crypto, stream)  │  ← Node's standard library, partly in JS
├──────────────────────────────────────────────┤
│  Node bindings (C++)                           │  ← the "bridge" between JS and C/C++ code
├───────────────────────┬──────────────────────┤
│  V8                   │  libuv               │
│  (executes JS)        │  (event loop, I/O,   │
│                       │   thread pool)       │
└───────────────────────┴──────────────────────┘
```

- **V8** — Google's JavaScript engine (the same one as in Chrome): compiles and executes JS code, manages memory (the heap — the memory area for objects) and garbage collection.
- **libuv** — a cross-platform C library implementing the event loop and asynchronous I/O on top of OS mechanisms (`epoll` on Linux, `kqueue` on macOS, IOCP on Windows — see [[python]] on I/O multiplexing). An interesting fact: `uvloop` for Python (see [[fastapi]]) is built on the very same libuv.

## V8: how JavaScript is executed

### JIT compilation (Just-In-Time)

V8 doesn't interpret code line by line all the time; it uses a multi-tier pipeline (tiered compilation):

1. **Parser** → AST (abstract syntax tree, see [[python]] on the analogous CPython pipeline).
2. **Ignition** — an interpreter that turns the AST into bytecode and executes it. Fast startup, but not the fastest execution. In parallel it collects **type feedback** (information about which types actually occur in each operation).
3. **Sparkplug / Maglev** — fast intermediate compilers for "warm" code.
4. **TurboFan** — an optimizing compiler for "hot" (frequently executed) code: based on the collected type feedback, it generates highly optimized machine code, making **speculative assumptions** (for example, "this function always receives integers").

**Deoptimization** — if a speculative assumption is violated (a string suddenly arrives in a function optimized for numbers), V8 throws away the optimized machine code and goes back to bytecode. Frequent deoptimizations are a hidden cause of performance drops. This is close in spirit to PEP 659 in CPython (see [[python]]), but V8 goes much further — all the way to generating native machine code.

### Hidden classes and inline caches

JS objects are dynamic (fields can be added at any time), which in theory requires a slow dictionary lookup for a property. V8 solves this with **hidden classes** (internal "shapes" of objects): objects with the same set of fields added in the same order get the same hidden class with fixed field offsets in memory.

```javascript
// Good: both objects get the same hidden class
function Point(x, y) { this.x = x; this.y = y; }
const a = new Point(1, 2);
const b = new Point(3, 4);

// Bad: different field insertion order → different hidden classes → slower
const c = {}; c.x = 1; c.y = 2;
const d = {}; d.y = 2; d.x = 1;
```

**Inline cache** — remembering at the call site (for example, `obj.x`) which hidden class the object had and at which offset the field was located — the next access to an object of the same class is almost instant. If objects of many different shapes arrive at the same place in the code (a megamorphic call), the cache stops working. The practical takeaway: initialize all object fields in the constructor in the same order, and don't add/remove fields (`delete obj.x`) dynamically in hot code.

### Garbage collection in V8

Unlike CPython (reference counting + generational GC, see [[python]]), V8 uses **only a tracing** (traversing the graph of reachable objects from the "roots") generational collector:

- **Young generation** — a small area for new objects, collected by the **Scavenge** algorithm (copies surviving objects to the other half of the area; everything else is freed at once) — very fast, since most objects die young.
- **Old generation** — objects that have survived several collections are collected by **Mark-Sweep-Compact** (mark reachable → delete unreachable → compact memory, eliminating fragmentation).
- **Orinoco** — the project that made most GC work parallel/concurrent (running in background threads simultaneously with JS code) and incremental, to reduce "stop-the-world" pauses (a complete halt of JS execution during collection).

An important practical detail: the size of the old generation is limited (by default it depends on the version and available memory). When it's exceeded, the process crashes with `FATAL ERROR: Reached heap limit — JavaScript heap out of memory`. The limit is configured with the flag `--max-old-space-size=4096` (in MB) — often necessary in containers (see [[devops]]), where Node doesn't always correctly "see" the container's memory limit.

## Single-threadedness and the event loop

### "Node is single-threaded" — what it really means

Your JavaScript code runs in **one thread** (the main thread). But the Node process itself is multi-threaded:
- **Network I/O** (HTTP, TCP, sockets) — handled without additional threads, via `epoll`/`kqueue` right in the event loop.
- **libuv thread pool** (**4 threads** by default, configurable via the `UV_THREADPOOL_SIZE` variable) — for operations that have no convenient non-blocking API at the OS level: the file system (`fs.*`), `dns.lookup`, part of `crypto` (`pbkdf2`, `scrypt`, `randomBytes`), `zlib` (compression).
- V8 threads for GC and compilation.

**A classic trap**: 5 concurrent calls to `crypto.pbkdf2` (password hashing — see [[fastapi]]) with a pool of 4 threads → the fifth waits for a thread to free up. And slow file system operations can unexpectedly slow down `dns.lookup` — they share the same small pool. An analog of the thread pool problem for synchronous handlers in FastAPI (see [[fastapi]]).

### Event loop phases

The event loop in libuv is not a single queue but a cycle of several **phases**, each with its own callback queue:

```
   ┌───────────────────────────┐
┌─>│           timers          │  ← setTimeout / setInterval callbacks whose time has expired
│  └─────────────┬─────────────┘
│  ┌─────────────┴─────────────┐
│  │     pending callbacks     │  ← deferred system callbacks (e.g., some TCP errors)
│  └─────────────┬─────────────┘
│  ┌─────────────┴─────────────┐
│  │       idle, prepare       │  ← internal libuv use
│  └─────────────┬─────────────┘
│  ┌─────────────┴─────────────┐
│  │           poll            │  ← waiting for new I/O events and running their callbacks
│  └─────────────┬─────────────┘
│  ┌─────────────┴─────────────┐
│  │           check           │  ← setImmediate callbacks
│  └─────────────┬─────────────┘
│  ┌─────────────┴─────────────┐
└──┤      close callbacks      │  ← close events (socket.on('close'))
   └───────────────────────────┘
```

- **poll** — the central phase: here the loop waits for I/O (blocks in `epoll_wait` if there's nothing else to do) and runs callbacks of completed operations.
- `setImmediate` runs in the **check** phase, right after poll; `setTimeout(fn, 0)` — in the **timers** phase of the next iteration. Inside an I/O callback, `setImmediate` will always run before `setTimeout(..., 0)`.

### Microtasks vs macrotasks

Besides the libuv phases, there are two highest-priority queues that are **fully drained** after each callback (since Node 11+ — after each individual macrotask, as in the browser):

1. **The `process.nextTick` queue** — the highest priority.
2. **The Promise microtask queue** — `.then()` callbacks/`await` continuations.

```javascript
console.log("1: sync");
setTimeout(() => console.log("5: timeout"), 0);
setImmediate(() => console.log("6: immediate"));
Promise.resolve().then(() => console.log("4: promise"));
process.nextTick(() => console.log("3: nextTick"));
console.log("2: sync");

// Output: 1, 2, 3, 4, 5, 6
// (the order of 5 and 6 outside an I/O callback is formally not guaranteed; it depends on the loop start time)
```

**The danger**: a recursive `process.nextTick` (or an endless chain of promises) can block the event loop through starvation (a situation where tasks never get time to run) — the I/O phases will simply never come, because the microtask queue never empties.

### Comparison with Python asyncio

| | Node.js | Python asyncio |
|---|---|---|
| Event loop | libuv, always present, starts automatically | the `asyncio` event loop, started explicitly (`asyncio.run`) |
| Ecosystem asynchrony | almost all I/O is asynchronous by default from the very beginning | mixed: many synchronous libraries (requests, psycopg2), you need to choose async counterparts |
| CPU parallelism | one JS thread per process (no GIL needed, but no JS threads either) | GIL (in the standard build), see [[python]] |
| Coroutine execution | a Promise starts executing **immediately** on creation (eager) | a coroutine doesn't run until `await`/`create_task` (lazy, see [[python]]) |

The last point is a common source of errors when switching between languages: in JS `const p = fetchUser()` has already started the request; in Python `coro = fetch_user()` has not yet.

### Blocking the event loop

As in asyncio (see [[python]] and [[fastapi]] on `time.sleep` in `async def`), any long synchronous code blocks **all** requests of the process:

- Heavy computations in a request handler.
- `JSON.parse`/`JSON.stringify` of huge payloads (fully synchronous operations).
- Synchronous APIs: `fs.readFileSync`, `crypto.pbkdf2Sync`.
- **ReDoS (Regular expression Denial of Service)** — a regular expression with catastrophic backtracking on a specially crafted string can take seconds/minutes of CPU (see [[security]]).

Monitoring: the **event loop lag/delay** metric (how late callbacks run relative to their scheduled time) is the key health metric of a Node service:

```javascript
const { monitorEventLoopDelay } = require("node:perf_hooks");
const h = monitorEventLoopDelay({ resolution: 20 });
h.enable();
setInterval(() => console.log("p99 loop delay ms:", h.percentile(99) / 1e6), 5000);
```

## Parallelism: cluster, worker_threads, child_process

Since JS runs in one thread, there are three mechanisms for using several CPU cores:

- **`cluster`** — starts several Node processes (one per core) that **share the same port** (the primary process distributes incoming connections). A direct analog of several Uvicorn workers under Gunicorn (see [[fastapi]]) — with the same consequences: no shared memory, state must live in external storage (Redis). In practice it's often replaced by PM2 (a process manager) or simply by several replicas in Kubernetes (see [[devops]]).
- **`worker_threads`** — real OS threads, each with its own separate V8 instance (an isolate — an isolated JS "universe" with its own heap). Communication is via message passing (`postMessage`, data is copied via structured clone) or via shared memory `SharedArrayBuffer` + `Atomics` (atomic operations). Suitable for CPU-bound tasks (image processing, parsing, cryptography) within one service — an analog of `ProcessPoolExecutor` in Python (see [[python]]), but lighter, since these are threads, not processes.
- **`child_process`** — running separate external programs/scripts (`spawn`, `exec`, `fork`).

```javascript
// main.js
const { Worker } = require("node:worker_threads");
const worker = new Worker("./heavy-task.js", { workerData: { n: 40 } });
worker.on("message", (result) => console.log("result:", result));

// heavy-task.js
const { parentPort, workerData } = require("node:worker_threads");
const fib = (n) => (n < 2 ? n : fib(n - 1) + fib(n - 2));
parentPort.postMessage(fib(workerData.n));  // the heavy computation doesn't block the main event loop
```

## Modules: CommonJS vs ES Modules

### CommonJS (CJS) — Node's historical format

```javascript
const express = require("express");   // synchronous loading
module.exports = { createUser };
```

- `require` is **synchronous** and runs while the code is running (it can be called inside an `if`, and the path can be computed dynamically).
- Modules are cached in `require.cache` after the first load — an analog of `sys.modules` in Python (see [[python]]): a repeated `require` returns the same object, and the module's side effects run once.

### ES Modules (ESM) — the language standard

```javascript
import express from "express";
export function createUser() { ... }
const config = await loadConfig();  // top-level await — allowed only in ESM
```

- Imports are **static** (analyzed before the code runs) — this lets tools do tree-shaking (removing unused code) and find errors earlier.
- Loading is asynchronous.
- Enabled via `"type": "module"` in `package.json` or the `.mjs` extension.

Interoperability between CJS and ESM is a common source of problems: ESM can import CJS, but for a long time CJS couldn't synchronously `require()` an ESM module (newer Node versions have partly fixed this). New projects should start with ESM.

## npm and dependency management

```json
{
  "name": "my-service",
  "type": "module",
  "scripts": { "start": "node src/index.js", "test": "vitest" },
  "dependencies": { "fastify": "^5.0.0" },
  "devDependencies": { "vitest": "^2.0.0" }
}
```

- **`package.json`** — the project description and dependency version ranges (by SemVer, see [[git]]): `^5.0.0` — any compatible minor/patch, `~5.0.0` — patch only.
- **`package-lock.json`** — exact versions of the whole tree (an analog of `uv.lock`/`poetry.lock`, see [[python]]).
- **`npm ci`** (not `npm install`) — in CI and Docker: installs strictly from the lock file and fails if they're out of sync — a reproducible build.
- **Module resolution**: `require("x")` looks for `node_modules/x` in the current directory, then in the parent, and so on up the tree.
- **npm alternatives**: `pnpm` (a shared content-addressable store — storage where files are addressed by a hash of their content — with hard links, similar to uv's approach; a strict `node_modules` that doesn't let you import undeclared dependencies), `yarn`.

**Supply chain risk**: npm packages can execute arbitrary code on installation via `postinstall` scripts, and the dependency tree of a typical project is hundreds/thousands of packages. Measures: a lock file, `npm audit`, restricting install scripts (`--ignore-scripts`), Dependabot/Renovate (see [[security]]).

## Buffers and Streams

### Buffer

`Buffer` — a fixed-size chunk of binary (raw bytes) memory allocated **outside the V8 heap** (not counted in `--max-old-space-size`). Used for working with files, the network, cryptography — an analog of `bytes`/`bytearray` in Python.

### Streams

An abstraction for processing data **in parts** (chunks) without loading everything into memory at once — critical for large files and proxying:

- **Readable** — a data source (reading a file, an incoming HTTP request).
- **Writable** — a sink (writing a file, an HTTP response).
- **Duplex** — both (a TCP socket).
- **Transform** — a Duplex that transforms data on the fly (gzip compression, encryption).

```javascript
import { pipeline } from "node:stream/promises";
import { createReadStream, createWriteStream } from "node:fs";
import { createGzip } from "node:zlib";

await pipeline(
  createReadStream("huge.log"),     // read the file in chunks
  createGzip(),                     // compress on the fly
  createWriteStream("huge.log.gz"), // write in chunks
);  // memory is constant regardless of file size
```

**Backpressure** — a mechanism by which a fast source slows down if a slow sink can't keep up with processing data (the sink's internal buffer is filled up to the `highWaterMark` threshold). Without taking backpressure into account (for example, with a manual `readable.on('data', chunk => writable.write(chunk))` without checking the return value of `write()`), data accumulates in memory, and the process can crash with OOM (Out Of Memory). `pipeline()` handles backpressure and errors/resource cleanup automatically — use it instead of manual `.pipe()`.

## The evolution of asynchronous code

```javascript
// 1. Callbacks (error-first: the first argument is an error or null)
fs.readFile("a.txt", (err, data) => {
  if (err) return handle(err);
  fs.readFile("b.txt", (err2, data2) => { /* "callback hell" — nesting grows */ });
});

// 2. Promises
readFile("a.txt").then((data) => readFile("b.txt")).catch(handle);

// 3. async/await — syntactic sugar over Promises
const a = await readFile("a.txt");
const b = await readFile("b.txt");
```

Promise combinators (analogs of `asyncio.gather` etc. from [[python]]):
- `Promise.all([...])` — wait for all; fails on the first error (the other operations **keep running**, their result is simply ignored — unlike `TaskGroup`, which cancels the other tasks).
- `Promise.allSettled([...])` — wait for all, return the status of each (success/error).
- `Promise.race([...])` — the first to complete (success or error) — used for timeouts.
- `Promise.any([...])` — the first **successful** one.

**Cancellation**: promises have no built-in cancellation — the standard mechanism is `AbortController`/`AbortSignal`, passed to APIs that support cancellation (`fetch`, many `fs` functions, timers):

```javascript
const controller = new AbortController();
setTimeout(() => controller.abort(), 5000);  // 5-second timeout
const res = await fetch(url, { signal: controller.signal });
```

## Error handling

- Synchronous error → `try/catch`. Rejected promise → `try/catch` around `await` or `.catch()`.
- **`unhandledRejection`** — a promise was rejected, but nobody handled the error. Since Node 15+, this **terminates the process** by default (previously it was only a warning) — a common cause of unexpected service crashes.
- **`uncaughtException`** — an unhandled synchronous exception. The correct reaction in the handler is to log it and **terminate the process** (`process.exit(1)`), letting the process manager (systemd, Kubernetes — see [[devops]]) restart it: after an unhandled exception, the process state may be corrupted (unclosed resources, partially modified data), and continuing to run is unsafe.
- **EventEmitter** — the basic event pattern in Node (an analog of Observer, see [[architecture]]). An `'error'` event with no subscriber **throws an exception** and crashes the process — streams, sockets and servers must have an `'error'` handler.

```javascript
process.on("unhandledRejection", (reason) => {
  logger.error({ reason }, "unhandled rejection");
  process.exit(1);
});
```

## Graceful shutdown

Similar to what's described in [[fastapi]]:

```javascript
const server = app.listen(3000);

process.on("SIGTERM", async () => {
  server.close(async () => {   // stop accepting new connections, wait for current requests to finish
    await db.end();              // close the DB connection pool
    process.exit(0);
  });
  setTimeout(() => process.exit(1), 10_000).unref();  // a safety timeout in case something hangs
});
```

## Memory leaks — typical causes

- Global caches (`Map`/object) without a size limit and TTL (see [[python]] on `WeakValueDictionary` — JS has analogs `WeakMap`/`WeakRef`).
- `EventEmitter` subscribers that are added on every request and never removed (Node warns with `MaxListenersExceededWarning` at > 10 subscribers to one event — a common sign of a leak).
- Closures (functions that "capture" variables from an outer scope) holding references to large objects longer than necessary.
- `setInterval` timers that are never cleared (`clearInterval`).

Diagnostics: heap snapshots via `node --inspect` + Chrome DevTools; comparing two snapshots taken some time apart under load — objects whose count keeps growing are the leak.

## Frameworks and ecosystem — mapping to the Python world

| Task | Node.js | Python analog |
|---|---|---|
| Minimalist web framework | **Express** — a middleware chain `(req, res, next)` | Flask |
| Fast framework with schemas | **Fastify** — JSON Schema for validation and fast serialization, plugins, lifecycle hooks | FastAPI |
| "Heavy" framework with structure | **NestJS** — modules, DI container, decorators, guards/interceptors/pipes | Django + DRF / FastAPI with a DI container |
| Runtime validation | **zod**, TypeBox | Pydantic |
| ORM / query builder | **Prisma**, Drizzle, TypeORM, Knex | SQLAlchemy, Django ORM |
| Task queues | **BullMQ** (on Redis) | Celery, RQ |
| Tests | **Vitest**, Jest, `node:test` | pytest |

```javascript
// Express: a middleware chain
app.use(express.json());
app.use((req, res, next) => {   // middleware: can modify req/res or break the chain
  req.startTime = Date.now();
  next();                         // pass control to the next middleware
});
app.get("/users/:id", async (req, res) => {
  const user = await db.findUser(req.params.id);
  res.json(user);
});
```

**TypeScript on the backend**: TS types are completely **erased at compile time** (type erasure) — they don't exist at runtime. So data from the outside world (an HTTP request, a message from a queue) still has to be validated at runtime via zod/TypeBox; otherwise the `User` type in the code may not match the data that actually arrived. Exactly the same logic as in Python: type hints don't validate data; Pydantic does (see [[python]] on TypedDict vs Pydantic).

## When Node.js and when Python

- **Node.js**: I/O-heavy services with a large number of concurrent connections (WebSockets, real-time, API gateways, BFF — Backend For Frontend, see [[architecture]]), teams where frontend and backend are written in the same language (shared types and validation code), SSR (server-side rendering) of frontend frameworks.
- **Python**: services closely tied to data, ML, analytics (the huge numpy/pandas/ML library ecosystem), complex business logic where language expressiveness and mature ORMs/tools (Django, SQLAlchemy) are valued.
- For CPU-heavy tasks neither is ideal — both require moving heavy work into separate processes/workers or into services in compiled languages (Go, Rust).
