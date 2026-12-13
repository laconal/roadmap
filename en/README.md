# Roadmap: Middle Python Backend Engineer

A breakdown of Middle Backend Engineer competencies: what each item means, how it works "under the hood", and what to pay attention to in practice. Terms are explained in parentheses at first mention; files link to each other via `[[file-name]]`.

Русская версия: [../README.md](../README.md)

## Main sections

| # | File | Topics |
|---|---|---|
| 1 | [python.md](python.md) | Python Core, OOP, MRO, descriptors, metaclasses, decorators, typing, asyncio, GIL, memory, runtime, dependencies |
| 2 | [fastapi.md](fastapi.md) | DI, middleware, ASGI, request lifecycle, Pydantic v2, auth, async handlers, OpenAPI, application layers |
| 3 | [database.md](database.md) | PostgreSQL (SQL, indexes, EXPLAIN, transactions, MVCC, locks, migrations), SQLAlchemy, Redis, NoSQL, replication, connection pools |
| 4 | [architecture.md](architecture.md) | SOLID, Clean/Hexagonal, DDD, patterns, monolith vs microservices, CQRS, multi-tenancy, caching |
| 5 | [api.md](api.md) | REST, HTTP, pagination, versioning, rate limiting, webhooks, idempotency, OAuth2/OIDC, gRPC, GraphQL |
| 6 | [distributed-systems.md](distributed-systems.md) | Brokers, delivery guarantees, retry, DLQ, Saga, Outbox, Circuit Breaker, Celery/Kafka/RabbitMQ |
| 7 | [testing.md](testing.md) | Unit/Integration/E2E, mocks and fakes, pytest, Testcontainers, property-based, contract, load tests |
| 8 | [devops.md](devops.md) | Linux, Docker, CI/CD, Kubernetes, deployment strategies, Nginx, monitoring, tracing, diagnostics |
| 9 | [security.md](security.md) | OWASP, injections, XSS, CSRF, SSRF, access control, RBAC in the DB, secrets, headers, dependencies |
| 10 | [git.md](git.md) | Branching, merge/rebase, code review, Conventional Commits, SemVer, bisect, reflog, pre-commit |
| 11 | [soft-skills.md](soft-skills.md) | Decomposition, estimation, decisions, tech debt, root cause, design docs/ADR, incidents, legacy |
| — | [process.md](process.md) | Agile and Lean, Scrum (roles, events, artifacts, Definition of Done), Kanban and WIP limits, XP, estimation (story points, planning poker, forecasting), user stories and task splitting, metrics, scaling, antipatterns |
| 12–13 | [practice.md](practice.md) | Middle-level practical tasks, end-to-end example "subscription system", Middle vs Senior |

## Related topics and interview preparation

| File | Topics |
|---|---|
| [networking.md](networking.md) | OSI/TCP-IP, TCP/UDP, DNS, TLS, load balancing, "what happens when you type a URL", network diagnostics, common problems |
| [reverse-proxy.md](reverse-proxy.md) | Reverse proxy: Nginx architecture and configuration (location, proxy_pass, buffering, cache, rate limit, 502/504/499 codes), Traefik, Caddy, comparison and choice |
| [cloud.md](cloud.md) | Regions/AZ, IAM, compute, VPC, S3, managed databases, SQS/SNS, secrets, Terraform, cost, AWS / GCP / Yandex Cloud mapping |
| [algorithms.md](algorithms.md) | Big-O, Python data structures, problem patterns (hashes, two pointers, sliding window, binary search, graphs, DP), LRU, rate limiter, how to solve problems in an interview |
| [system-design.md](system-design.md) | Plan for a system design interview answer, scale estimation, scaling and sharding, walkthroughs: URL shortener, rate limiter, news feed, chat |

## Additional frameworks

| File | Topics |
|---|---|
| [django.md](django.md) | Django ORM, DRF, Channels, background tasks, transactions, QuerySet optimization |
| [nodejs.md](nodejs.md) | How Node.js works: V8, libuv, event loop phases, microtasks, threads, streams, modules, comparison with asyncio |

## Adjacent directions (Middle–Senior level)

Separate tracks for those who want to go beyond backend development. Each file starts with the difference between Middle and Senior expectations and ends with interview questions, practical assignments and a learning order. They build on the main sections above and link to them rather than repeating them.

| File | Topics |
|---|---|
| [tracks/devops-sre.md](tracks/devops-sre.md) | Containers from the inside (namespaces, cgroups), Kubernetes in depth, GitOps, CI/CD and supply chain, Terraform at scale, Prometheus/PromQL, SLO and burn rate, incidents, DR, platform engineering, FinOps |
| [tracks/system-architecture.md](tracks/system-architecture.md) | Quality attributes and trade-offs, C4/arc42/ADR, styles and system boundaries, context mapping, Team Topologies, data integration, reliability, queueing theory (Little's law), evolutionary architecture, build vs buy |
| [tracks/sysadmin.md](tracks/sysadmin.md) | Boot, systemd, processes, memory, CPU, disks (LVM, RAID, filesystems), networking and netfilter, hardening, SELinux, backups, Ansible, diagnostic methodology (USE, 60 seconds) |
| [tracks/dba.md](tracks/dba.md) | PostgreSQL from the inside: configuration, WAL, VACUUM and wraparound, locks, pg_stat_statements, monitoring, replication and Patroni, pooling, safe migrations, backups/PITR, upgrades; MySQL and OLAP |
| [tracks/cybersecurity.md](tracks/cybersecurity.md) | Cryptography for engineers, threat modeling (STRIDE), AppSec program, attacks on API/JWT/OAuth, race conditions, smuggling, cloud and Kubernetes, IAM and MFA, SIEM and incident response, supply chain, GRC |

## How to study

1. **Foundation**: python → database → networking → fastapi. Without solid Python, SQL, understanding of networking and asyncio, everything else is built on sand.
2. **Design**: api → architecture → security.
3. **System level**: distributed-systems → testing → devops → cloud.
4. **Teamwork**: git → soft-skills.
5. **Self-check**: practice. Go through the "subscription system" example and try to design a similar system on your own (for example, booking with payment and cancellations), answering the same questions at each step.
6. **Interview preparation**: system-design — after architecture and distributed-systems; algorithms — **in parallel with everything else**, 1–2 problems a day: this skill is trained by regularity, not by reading.

Django and Node.js — as needed: if you encounter them on a project or want to compare approaches.
