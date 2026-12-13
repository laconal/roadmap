# System Architecture — Middle–Senior Level

A file about the architect's work: not "which patterns exist" (that's in [[architecture]]) and not "how to pass a system design interview" (that's in [[system-design]]), but **how to make, document and defend architectural decisions** in a real company with several teams, constraints and legacy systems. Related topics: [[distributed-systems]], [[database]], [[api]], [[devops-sre]], [[cybersecurity]]. Each term is explained in parentheses at first use.

## Architect roles

- **Software Architect** — the architecture of one system or product: components, their boundaries, technologies, qualities (performance, reliability). Often a strong Senior/Staff developer who keeps writing code.
- **Solution Architect** — designs the solution to a specific business problem, often at the junction of several systems and external products; a lot of work with requirements and integrations.
- **Enterprise Architect** — the level of the whole organization: the landscape of systems, standards, technology strategy, the link between IT and business goals.

### Middle vs Senior (and the path to architect)

| Area | Middle | Senior / Architect |
|---|---|---|
| Scope | a component or service | a system of many services, several teams |
| Requirements | implements given non-functional requirements | uncovers and formulates them, negotiates trade-offs with the business |
| Decisions | chooses an approach within a service and justifies it | makes decisions with long-term consequences: architectural style, service boundaries, data platforms |
| Documentation | writes a design doc for their task | maintains architecture documentation and ADRs, sets the decision-making process |
| Risks | sees the technical risks of their task | manages the system's risks: failures, security, cost, vendor dependence |
| Influence | through code and reviews | through agreements, standards and persuasion without formal authority |

The main difference: a Middle solves a task well; an architect is responsible for ensuring that **the system as a whole** keeps solving the business's problems a year and five years from now, as load, teams and requirements grow.

---

## 1. Quality attributes (non-functional requirements)

Functional requirements say **what** the system does. But architecture is mostly determined by **quality attributes** — **how** it does it: two solutions with identical functionality can be radically different architecturally because of availability or latency requirements.

The main attributes (the ISO/IEC 25010 standard gives a full classification):

| Attribute | Question | Example of a measurable requirement |
|---|---|---|
| Availability | what share of the time does the system work? | 99.95% successful requests per month |
| Performance | how fast? | API p99 response < 300 ms at 2,000 RPS |
| Scalability | how does it behave as it grows? | 10× load growth without changing the architecture |
| Reliability, resilience | how does it survive failures? | the failure of one zone doesn't cause downtime |
| Security | how is it protected? | card data doesn't leave an isolated perimeter |
| Maintainability | is it easy to change? | a new payment method is added in a week by one team |
| Observability | can you understand what's happening? | any request can be traced by trace ID |
| Cost | how much does it cost? | infrastructure < 5% of the product's revenue |
| Compliance | laws, standards | personal data is stored in the user's country |

### Quality attribute scenarios

The requirement "the system must be fast" is useless: it can't be verified. It's turned into a **quality attribute scenario**:

| Element | Example |
|---|---|
| Source | a mobile app user |
| Stimulus | opens the order feed |
| Environment | peak load (Friday evening, 3× the average) |
| Artifact | the order feed API |
| Response | returns the first page |
| Response measure | p99 < 300 ms |

Scenarios make requirements verifiable, let you set priorities, and become the basis for tests and monitoring (SLO, see [[devops-sre]]).

### Trade-offs between attributes

Attributes conflict, and that's the essence of architectural work:
- Availability versus consistency (CAP, PACELC — see [[distributed-systems]]).
- Performance versus maintainability (denormalization, caches, see [[database]], [[architecture]]).
- Security versus usability.
- Everything versus cost: each "nine" of availability costs several times more than the previous one.

An architect's answer to any question is "it depends on...", **but with a continuation**: on what exactly, and what we choose in this case. A formal method for analyzing trade-offs is **ATAM** (Architecture Tradeoff Analysis Method, developed at SEI): the architecture is run through priority scenarios to identify **sensitivity points** (decisions that strongly affect an attribute), **trade-off points** (decisions that affect several attributes in different directions) and risks. In practice, lightweight variants of it in the form of an architecture review are used more often.

---

## 2. Documenting architecture

### The C4 model

Simon Brown's model: architecture is described at four levels of detail — like a map you can zoom:

1. **Context** — the system as one block, its users and external systems. Understandable to non-technical people.
2. **Container** — the deployable/runnable parts: a web application, an API, a database, a queue, a mobile app. ("Container" here isn't a Docker container but a separately running unit.)
3. **Component** — large modules inside one container.
4. **Code** — classes; drawn rarely, usually generated from code.

Describing diagrams as code — stored in git, reviewed, and doesn't go out of date as quickly as pictures:

```mermaid
C4Container
    title Billing — container level
    Person(customer, "Customer")
    System_Ext(psp, "Payment provider")
    Container(web, "Web App", "React", "Customer account")
    Container(api, "Billing API", "Python, FastAPI", "Subscriptions, invoices")
    Container(worker, "Billing Worker", "Python, Celery", "Renewals, charges")
    ContainerDb(db, "Billing DB", "PostgreSQL", "Subscriptions, invoices, outbox")
    ContainerQueue(bus, "Event Bus", "Kafka", "Billing events")

    Rel(customer, web, "Uses", "HTTPS")
    Rel(web, api, "Calls", "JSON/HTTPS")
    Rel(api, db, "Reads and writes", "SQL")
    Rel(worker, db, "Reads and writes", "SQL")
    Rel(worker, psp, "Charges money", "HTTPS")
    Rel(psp, api, "Webhooks", "HTTPS")
    Rel(worker, bus, "Publishes events", "Kafka")
```

Tools: Structurizr (a DSL, by the creator of C4), PlantUML C4, Mermaid.

### arc42

A template for an architecture document with 12 sections: goals and constraints, context, solution strategy, building block view (close to C4), runtime view (key interaction scenarios), deployment, crosscutting concepts (security, logging, error handling), architecture decisions (ADRs), quality requirements, risks and technical debt, glossary. Useful as a checklist of "what not to forget to describe", even if you don't fill in everything.

### ADR and RFC

- **ADR** (Architecture Decision Record, see [[soft-skills]]) — a short record of one decision: context, decision, consequences. Stored next to the code. ADRs aren't edited retroactively: if a decision changes, a new ADR is written that "supersedes" the old one — this preserves the history of the reasoning.
- **The RFC process** — significant proposals (a new service, a technology change) are written up as a document that's open for comments from all interested parties for a set period, after which a decision is made. It creates transparency and lets you take into account the opinions of the teams the change will affect.

**Good architecture documentation** is minimally sufficient and up to date. A huge document nobody updates is worse than a short, truthful one: it misleads.

---

## 3. Architectural styles: when to use what

The main styles are introduced in [[architecture]]. The architect's view — **through quality attributes**:

| Style | Strengths | Weaknesses | When it fits |
|---|---|---|---|
| Layered monolith | simplicity, fast start, cheap | coupling grows over time, shared deployment | a small product, one team, an unclear domain |
| Modular monolith | clear boundaries without distribution | boundary discipline rests on agreements and checks | most medium-sized products |
| Service-based (a few large services) | independence of large parts, often a shared DB | a compromise between a monolith and microservices | a large system, several teams, no need for dozens of services |
| Microservices | independent deployment and scaling, team autonomy | operational complexity, distributed data, network failures | many teams, different scaling requirements for parts, a mature platform |
| Event-driven | loose coupling, scalability, asynchrony | harder debugging, eventual consistency | reacting to events, integrations, high data flow |
| Serverless | zero administration, pay-per-use | cold starts, limits, vendor lock-in | uneven event-driven load, small functions |
| Microkernel (core + plugins) | extensibility | complexity of plugin contracts | products with many behavior variants (IDEs, rules for different clients) |

### Choreography versus orchestration

In event-driven systems (see [[distributed-systems]] on Saga), interaction between services is built in two ways:
- **Choreography** — there's no center: each service reacts to other services' events and publishes its own. Loose coupling, but the overall process isn't visible anywhere, and complex processes turn into "event spaghetti".
- **Orchestration** — a central orchestrator (a process service, Temporal, Camunda) explicitly calls the steps and handles errors. The process is visible and manageable, but the orchestrator is a point of coupling.

Practice: choreography for simple reactions ("order created → send an email"), orchestration for complex business processes with branching and compensations ("processing a mortgage application").

### Cell-based architecture

The system is split into **cells** — complete independent copies of the stack (services + data), each serving its own part of the customers (for example, by tenant hash, see [[architecture]] on multi-tenancy). A thin routing layer directs a request to the right cell. A failure, a configuration error or a failed release affects only one cell — **limiting the blast radius**. Used by large cloud providers and SaaS; requires mature automation.

---

## 4. Decomposition: where to draw boundaries

The most expensive and hardest to fix architectural decision is the **boundaries** of modules and services. Poor boundaries produce a "distributed monolith": services that can't be changed and deployed independently, but with all the costs of a distributed system.

### Boundaries by business capability, not by technology

Bad: services "by layer" (a DB service, a validation service, a notifications-for-everything service). Good: services around **business capabilities** and **bounded contexts** (see [[architecture]] on DDD): "Catalog", "Orders", "Billing", "Delivery". Changing a business rule should affect one service, not five.

### Context mapping — relationships between contexts

DDD patterns for describing how contexts and teams are related:
- **Customer–Supplier** — the downstream team depends on the upstream one, and its needs are taken into account in the supplier's plans.
- **Conformist** — the downstream team simply accepts the upstream model as is (for example, an external API it can't influence).
- **Anti-Corruption Layer** (see [[architecture]]) — a translation layer protecting its own model from someone else's.
- **Open Host Service + Published Language** — the supplier publishes a stable, documented protocol for many consumers (a public API, an event schema).
- **Shared Kernel** — a small shared model that two teams change jointly; requires close coordination, use with care.
- **Separate Ways** — no integration; the contexts solve problems independently (sometimes it's cheaper to duplicate than to integrate).

### Event Storming

A practice of collaborative domain modeling: developers and business experts lay out **domain events** ("Order placed", "Payment declined") in chronological order on a large board (physical or virtual), then add commands, aggregates, policies and external systems. Clusters of events around the same concepts hint at context boundaries. The main value is a shared understanding of the domain that no one has individually.

### Team Topologies and Conway's law

Conway's law (see [[architecture]]) works both ways: the **inverse Conway maneuver** — first organize the teams the way the architecture should look, and the architecture will follow.

The **Team Topologies** model (Skelton and Pais) identifies four types of teams:
- **Stream-aligned** — a product team responsible for the flow of changes for one business area, from idea to production. The main type.
- **Platform** — provides the others with a self-service platform (see [[devops-sre]] on platform engineering).
- **Enabling** — helps other teams adopt new practices and technologies, temporarily.
- **Complicated-subsystem** — owns a component that requires rare expertise (a recommendation engine, a video codec).

Good architecture reduces the teams' **cognitive load**: a team should be able to fully understand and own its part of the system.

### Kinds of coupling

Coupling isn't only "one module imports another":
- **Data coupling** — several services read and write the same table. The schema of that table can no longer be changed without coordinating everyone. Hence the **database per service** principle — each service owns its data; the others get it through an API or events.
- **Temporal coupling** — service A works only if service B is available at that moment (a synchronous call). A chain of 5 synchronous calls with 99.9% availability each gives ~99.5% for the whole chain: availabilities multiply.
- **Deployment coupling** — a change requires deploying several services simultaneously. A strong sign of a distributed monolith.
- **Semantic coupling** — services understand the meaning of data in the same way (what an "active customer" is): changing the meaning breaks consumers even if the format didn't change.

**Afferent coupling** (how many modules depend on a given one) and **efferent coupling** (how many modules a given one depends on) help find "dangerous" modules: many depend on a module with high afferent coupling; changing it is risky, and it should be stable.

---

## 5. Integration and data

### Synchronous vs asynchronous interaction

| | Synchronous (HTTP/gRPC) | Asynchronous (events, queues) |
|---|---|---|
| Simplicity | easier to understand and debug | harder: eventual consistency, ordering, duplicates |
| Coupling | temporal: the receiver must be available | decoupled in time |
| Response | immediately | later or never (error handling is needed separately) |
| When | you need the answer to proceed (check stock) | the fact has already happened, others need to react |

### Patterns for integrating data between services

- **An API request on demand** — simple, but temporal coupling and load on the owning service.
- **Event-carried state transfer** — events contain enough data for the consumer to keep a **local copy** of the part it needs (the delivery service stores customer addresses from "customer changed" events). The consumer is autonomous, but the data is eventually consistent and duplicated.
- **CDC (Change Data Capture)** — a stream of changes from the service's DB (see [[distributed-systems]] on Outbox and Debezium).
- **Read models / CQRS** (see [[architecture]]) — separate read models built from the events of several services (for example, for search or reports).
- **Data mesh** — for analytical data: product teams publish their data as a "data product" with an owner, a schema and quality guarantees, rather than dumping it into a shared store owned by a separate team.

### Contract management

As the number of services grows, contracts (APIs and events) become the main point of breakage:
- Schemas are described formally (OpenAPI, Protobuf, AsyncAPI for events, Avro/Protobuf with a **schema registry** — a registry of schemas that checks the compatibility of a new schema version with the old ones at publication time).
- Compatibility rules (see [[api]] on API evolution): backward compatibility by default, breaking changes only via a new version.
- Contract tests (see [[testing]]).
- **A catalog of APIs and events**: who publishes, who consumes, who the owner is. Without it, nobody knows what a change will break.

---

## 6. Reliability as an architectural property

### Multiplying availabilities

If a request passes through N components sequentially, the overall availability is the product of their availabilities:

```
3 services at 99.9%:  0.999³ ≈ 99.7%   (~2.2 hours of downtime per month instead of 43 minutes)
10 services:          0.999¹⁰ ≈ 99.0%  (~7.3 hours per month)
```

Redundancy, on the contrary, increases availability: two independent instances at 99% each give `1 − 0.01² = 99.99%` (if the failures really are independent — that's the key "if": a shared power supply, a shared dependency or a shared configuration bug make them dependent).

Architectural conclusions follow: fewer synchronous dependencies on the critical path; redundancy for every link; degradation instead of complete failure.

### Techniques

- **Failure domains and blast radius** — design so that any failure affects as small a part of the system as possible: availability zones, cells, separate resource pools (bulkhead, see [[distributed-systems]]).
- **Graceful degradation** — when a secondary dependency fails, keep working with reduced functionality: recommendations unavailable → show popular products; the reviews service is unavailable → a product card without reviews, but with a "Buy" button.
- **Load shedding** — under overload, deliberately reject some requests (less important ones first) to serve the rest, rather than "dying" entirely. An overloaded service that accepts everything responds slowly to **everyone**.
- **Backpressure** — signal the source to slow down (bounded queues, `429`), rather than accumulating an infinite buffer.
- **Retry budget** — limit the share of retries (for example, no more than 10% of the main traffic). Otherwise, during a failure each layer retries a request 3 times: with 4 layers, one user request turns into 3⁴ = 81 requests to the bottom layer — a **retry storm** that keeps the system from recovering.
- **Static stability** — the system keeps working when control components fail: if the configuration service or the control plane is unavailable, the working instances continue with the last known configuration rather than stopping.

### Multi-region

- **Active-passive** — one region serves traffic; the second is a hot or warm standby with data replication. Simpler; on failover, data loss within the replication lag is possible (RPO > 0).
- **Active-active** — both regions accept writes. The main difficulty is **write conflicts**: the same object is changed in two regions simultaneously. Strategies:
  - **Partitioning ownership** — each user "lives" in one region (the home region), and writes go only there. The most practical option.
  - **Last-write-wins (LWW)** — the latest write by time wins. Simple, but silently loses data and depends on clock synchronization.
  - **CRDTs (Conflict-free Replicated Data Types)** — data structures that are mathematically guaranteed to converge when merged in any order (counters, sets). Suitable for a limited class of problems (collaborative editing, like counters).
  - **Globally consistent DBs** (Spanner, CockroachDB, YugabyteDB) — consensus between regions at the cost of write latency (a cross-region round trip on every write).

---

## 7. Performance and capacity: a bit of queueing theory

### Little's law

```
L = λ × W
```

**L** — the average number of requests in the system at the same time, **λ** — throughput (requests per second), **W** — the average time a request spends in the system. The law holds for any stable system and is very practical:

- A service handles 1,000 RPS with an average latency of 50 ms → on average 1,000 × 0.05 = **50 requests** are in progress at once. So you need at least ~50 "slots" of concurrency (workers, connections).
- A DB connection pool: 2,000 requests per second to the DB at 5 ms each → 2,000 × 0.005 = **10** connections busy at once on average. A pool of 100 connections is excessive, and a large pool harms the DB itself (see [[dba]]).
- If the latency of a dependency grew from 50 ms to 2 seconds, at the same load the number of simultaneously "hanging" requests grows 40-fold — and the thread and connection pools run out. That's how a slow dependency takes down the calling service (why timeouts matter, see [[distributed-systems]]).

### Utilization and latency

In the simplest queueing model, waiting time grows in proportion to `ρ / (1 − ρ)`, where **ρ** is the utilization (load) of the resource:

| Utilization | Relative waiting time |
|---|---|
| 50% | 1× |
| 80% | 4× |
| 90% | 9× |
| 95% | 19× |
| 99% | 99× |

The conclusion: a system loaded to 90–95% loses latency **sharply** with a small increase in load. That's why for latency-sensitive services the target utilization is kept noticeably below 100% (often 50–70%), and alerts fire not only at 100%.

### The Universal Scalability Law

Adding resources (servers, threads) doesn't give linear performance growth because of two effects (Neil Gunther's model):
- **Contention** — waiting for a shared resource (a lock, a single DB, a single queue). It limits growth (Amdahl's law: if 5% of the work is sequential, the speedup won't exceed 20× with any number of cores).
- **Coherence** — the cost of keeping state consistent between participants (cache synchronization, node coordination). It grows faster than the number of nodes and past a certain point makes adding nodes **harmful**: performance starts to drop.

The practical meaning: load testing with different numbers of instances shows the real scaling curve. If it has stopped growing — look for a shared resource (contention) or excessive coordination (coherence).

---

## 8. Security as an architectural property

In detail — in [[cybersecurity]]. At the architectural level:
- **Defense in depth** — several independent layers: the network, authentication, object-level authorization, RLS in the DB (see [[architecture]]), encryption, monitoring. Breaching one layer doesn't mean compromise.
- **Zero trust** — there's no "trusted internal network": every request between services is authenticated and authorized (mTLS, service tokens); people get access through verification of identity and device, not through a VPN "into the network".
- **Threat modeling** at the design stage, not after the release.
- **Isolating sensitive data** — card data, medical data — in a separate small perimeter with a minimal number of services and people who have access. This reduces both the risk and the scope of audits under standards (for example, PCI DSS).
- **Identity at the center** — a single identity system (SSO, OIDC, see [[api]]) rather than logins and passwords in every service.

---

## 9. Evolutionary architecture

Architecture isn't designed once — it has to change along with the requirements without gradually degrading.

### Fitness functions

Automated checks that the architecture keeps the required properties. Like tests, but for architecture:
- The `billing` module doesn't import the internals of the `orders` module (the boundaries of a modular monolith).
- The p99 of a key endpoint in a load test is < 300 ms.
- No service accesses another service's DB.
- All public APIs conform to the guidelines (an OpenAPI schema linter).

```ini
# .importlinter — checking the module boundaries of a Python monolith in CI (the import-linter library)
[importlinter]
root_package = app

[importlinter:contract:modules-independent]
name = Modules communicate only through public APIs
type = independence
modules =
    app.modules.orders
    app.modules.billing
    app.modules.catalog

[importlinter:contract:layers]
name = Layers
type = layers
layers =
    app.api
    app.services
    app.repositories
```

Without automated checks, the boundaries of a modular monolith (see [[architecture]]) erode within a few months: "one import for an urgent release" is repeated hundreds of times.

### Reversible and irreversible decisions

- **Reversible decisions** (two-way doors) — easy to undo: a library inside a service, an internal log format. Make them quickly, without spending weeks on analysis.
- **Irreversible decisions** (one-way doors) — expensive or impossible to undo: choosing the main DB holding years of data, a public API used by thousands of clients, the data model and service boundaries, a vendor with strong lock-in. Here deep analysis, prototypes and RFCs are appropriate.

The architect's job is to recognize which type a decision belongs to and to **make irreversible decisions reversible** where it's cheap: an abstraction over an external provider (see [[architecture]] on Anti-Corruption Layer), feature flags, API versioning, compatible migrations.

### Technical debt at the architecture level

- Keep a **register of architectural debt**: what, why it arose, what its impact is (on the speed of change, reliability, cost), how much fixing it costs.
- Justify paying it down through business metrics (see [[soft-skills]]): "each integration of a new payment provider takes 6 weeks instead of 1".
- Pay it down gradually (the Strangler Fig pattern, see [[architecture]]), building it into regular work rather than as "a separate six-month project" that will be canceled at the business's first priority request.

---

## 10. Decisions an architect makes

### Build vs Buy

| Factor | In favor of "build it ourselves" | In favor of "buy / take a ready-made one" |
|---|---|---|
| Link to competitive advantage | the core of the business, differentiates from competitors | a typical function (authentication, mailings, billing "like everyone else's") |
| Cost of ownership | licenses get more expensive as you grow | your own development + support + on-call for years |
| Speed | — | ready immediately |
| Control and flexibility | full | limited by the product's capabilities |
| Risks | your own team must be the expert | dependence on the vendor, its prices and its fate |

You need to calculate the **total cost of ownership** (TCO) over 3–5 years, including people, operations and the cost of migrating if the solution has to be replaced.

### Vendor lock-in

Lock-in isn't always bad: cloud managed services save an enormous amount of effort. Questions for evaluation: how hard is it to leave (standard protocols — PostgreSQL, S3 API, Kubernetes — or unique APIs)? What happens if the price triples? Is it worth paying the complexity of "multi-cloud" now for a hypothetical migration in the future? Often the sensible answer is to use managed services with standard interfaces and isolate vendor-specific APIs behind adapters.

### Choosing a technology

A checklist: does the technology solve a real problem the current stack doesn't; maturity and community; is there expertise on the team (and willingness to acquire it); the operational cost (who will be on call for this new database at 3 a.m.?); the license; the exit path. The concept of **"innovation tokens"**: a company has a limited number of "tokens" for new, unproven technologies — they're worth spending only where they give a competitive advantage, and otherwise choose "boring", proven technologies.

---

## 11. Architecture review: a checklist

When reviewing a new project or a major change:

**Requirements**
- [ ] The business goals and measurable quality attributes are clear (SLO, load, growth, RPO/RTO)
- [ ] What's out of scope is defined

**Structure**
- [ ] Component boundaries match business capabilities; every component and every piece of data has an owner
- [ ] No shared tables between services; contracts are formally described and versioned
- [ ] The choice of synchronous/asynchronous interaction is justified

**Reliability**
- [ ] What happens when each dependency fails? Where is degradation, where is failure?
- [ ] Timeouts, retries with a budget, idempotency, overload protection
- [ ] No single points of failure on the critical path; availability zones are accounted for
- [ ] The backup and recovery plan has been tested

**Data**
- [ ] The consistency model is explicitly chosen and explained to the business
- [ ] Data volume growth, schema migrations, retention and deletion (personal data laws) are accounted for

**Security**
- [ ] A threat model; authentication and authorization at every level; encryption; secrets; auditing

**Operations**
- [ ] Observability: metrics, logs, traces, SLO-based alerts
- [ ] Zero-downtime deployment, rollback, feature flags
- [ ] Capacity and cost are calculated; there's a scaling plan

**Evolution**
- [ ] Which decisions are irreversible, and why were they made this way? There are ADRs
- [ ] How will the system change in a year? What will become the bottleneck first?

---

## 12. An architect's skills beyond technology

- **Influence without formal authority** — an architect can rarely give orders; they persuade through data, prototypes, clear trade-offs and trust earned by past decisions.
- **Communicating at different levels** — the same architecture is explained to developers (through components and contracts), to the product manager (through capabilities and timelines) and to management (through risks, cost and business impact). A Context-level diagram is for management, a Component-level one for the teams.
- **Writing** — design docs, ADRs, RFCs (see [[soft-skills]]): clear written text scales influence to dozens of people.
- **Staying close to the code** — an architect who hasn't written production code for a long time loses an understanding of the real cost of their decisions (the "ivory tower architect"). Prototypes, reviews, participation in incident analysis.
- **Making decisions under uncertainty** — there will never be enough information; what matters is understanding the cost of a mistake, making a decision reversible if possible, and explicitly recording assumptions so the decision can be revisited if they turn out to be wrong.

---

## Interview questions

**Middle / Senior developer with an architectural focus:**
1. How would you decide whether to extract part of a monolith into a separate service? What are the signs for and against?
2. What is a distributed monolith and how do you recognize one?
3. How would you organize the interaction of the "Orders", "Warehouse" and "Payment" services when placing an order? Choreography or orchestration?
4. How does the delivery service get a customer's address if the customer service owns that data?
5. How do you document architecture? What is an ADR?
6. A service must handle 5,000 RPS with an average latency of 40 ms. How many workers and DB connections are needed? (Little's law.)

**Senior / Architect:**
1. Which quality attributes would you find out first for a new payment system, and why?
2. A company is moving from a monolith to services: 8 teams, 600 thousand lines of code. A 2-year plan, with success metrics.
3. How would you make sure module boundaries don't erode over time?
4. Active-active in two regions is required for user data. What are the options, what would you propose, and what will it cost?
5. How would you decide "build our own notification service or buy one"?
6. Tell us about an architectural decision that turned out badly. How did you realize it and what did you do?
7. Two teams can't agree on a contract format. What do you do?

## Practical assignments

1. Describe the subscription system from [[practice]] in C4 (context, containers, billing components) and write 3–5 ADRs on the key decisions.
2. For the same system, write 5 quality attribute scenarios and check the architecture against them.
3. Run an Event Storming session (even alone) for an "online store" domain and identify the bounded contexts; draw a context map.
4. Take an open-source monolith (for example, a Django one) and design its decomposition into a modular monolith; write import-linter contracts.
5. Calculate the availability and latency of the chain of synchronous calls in your project; propose changes that increase availability.
6. Prepare a two-page RFC for a significant change (a new DB, a move to events) with alternatives, risks and a migration plan.

## Learning order

1. A strong foundation in backend and distributed systems: [[architecture]], [[distributed-systems]], [[database]], [[system-design]].
2. Quality attributes and trade-offs, documentation (C4, ADR).
3. Strategic DDD: bounded contexts, context mapping, Event Storming.
4. Team Topologies and the organizational aspect of architecture.
5. Reliability and capacity: queueing theory, fault tolerance, multi-region.
6. Evolutionary architecture and legacy migrations.
7. Security ([[cybersecurity]]) and operations ([[devops-sre]]) at a level sufficient for design.

Reading: "Fundamentals of Software Architecture" (Richards, Ford), "Software Architecture: The Hard Parts", "Designing Data-Intensive Applications" (Kleppmann) — a must, "Building Evolutionary Architectures", "Team Topologies", "Domain-Driven Design" (Evans) and "Implementing Domain-Driven Design" (Vernon), "Release It!" (Nygard) — on reliability in practice.
