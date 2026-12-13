# 11. Soft Skills and Engineering Thinking

These skills are often underestimated, although they are exactly what distinguishes a good Middle from a developer who simply knows a lot of technologies. Unlike the previous files, there are fewer technical terms here and more concrete thinking practices — but where terms do appear, they are explained in parentheses at first use.

## 1. Decompose a technical task on your own

**Decomposition** — breaking a large, vague task into smaller, concrete and verifiable steps. A Junior often gets stuck in front of a big task, not knowing where to start; a Middle can find the first step on their own.

Example: the task "add a subscription system with payments" (from the roadmap's final example) decomposes roughly like this:
1. Design the DB schema for subscriptions (relationship user → subscription → payment_history).
2. Define the API contract (create subscription, cancel, webhook from the payment provider — see [[api]]).
3. Implement the business logic (calculating the renewal date, handling failed payments).
4. Integrate with the payment provider.
5. Handle edge cases (what happens if a payment fails; what happens on cancellation in the middle of a period).
6. Tests (unit for date/amount calculations, integration for the API, see [[testing]]).

Good decomposition makes each step **independently estimable and verifiable** — rather than "do everything and see whether it works".

## 2. Estimate complexity and implementation time

Time estimation is a skill that requires both technical expertise and honesty with yourself and the team. Typical Junior mistakes: estimating only the "happy path" (the scenario without errors and exceptions), not accounting for time spent on edge cases, writing tests, code review (see [[git]]) and the inevitable rework after it.

A practical technique is to decompose the task (see above) before estimating: estimating the sum of small, understandable steps is more reliable than estimating one large task "by eye". Estimation methods (story points, planning poker, forecasting from historical data) and working in Scrum/Kanban are covered in [[process]]. It is also useful to explicitly record the assumptions on which the estimate is based ("I assume the DB schema does not require migrating existing data") — if an assumption turns out to be wrong, it explains the deviation from the original estimate instead of looking like "just guessed wrong".

## 3. Identify potential problems before writing code

The ability, at the design stage (before the first line of code is written), to ask yourself:
- What happens under a load 100 times higher than today? (see [[database]] on scaling, [[architecture]] on monolith vs microservices)
- What happens if the external service this feature depends on is temporarily unavailable? (see [[distributed-systems]] on retry/circuit breaker)
- Is there a race condition in this solution under parallel execution? (see [[database]], [[distributed-systems]])
- Does this solution violate idempotency where it is expected? (see [[api]])

This is not a theoretical box-ticking exercise — a question missed at this stage usually turns into a production incident months later, costing far more than 10 minutes of thinking at the design stage.

## 4. Make technical decisions and explain them

A Middle should be able not just to choose a technology/approach, but to justify the choice with concrete criteria relevant to the task: performance, ease of maintenance, fit with the team's experience, cost of ownership (including operational burden — see [[devops]]).

An example of poor justification: "I took Kafka because it's trendy and used at big companies" (see [[distributed-systems]] — a choice made without considering the real throughput/replay requirements).

An example of good justification: "I chose RabbitMQ over Kafka because the task doesn't need replay of event history; it needs a simple queue with guaranteed delivery and a DLQ — Kafka would add operational complexity with no benefit for this particular case" (see [[distributed-systems]]).

Being able to explain a decision with arguments is both what is checked in code review (see [[git]]) and what distinguishes a decision made deliberately from one made "because it was the first thing I found in the docs".

## 5. Understand technical debt

**Technical debt** — a metaphor describing compromises in code/architecture quality made for the sake of development speed now, which over time increase the cost of further changes (an analogy with financial debt — the "interest" accrues as slower development).

An important nuance a Middle should understand: technical debt is not always a mistake; sometimes it is a deliberate, reasonable decision (for example, hardcoding logic for one big client to quickly close an important deal instead of immediately building a universal configuration system — see YAGNI in [[architecture]]). The problem is not the debt itself but **unconscious** debt (when the compromise was made accidentally, without understanding the consequences) and debt that is never "paid back" (postponed indefinitely until it becomes a blocker for further development).

Working with tech debt in practice: explicitly document the compromises you made (for example, with a comment `# TODO: this hardcodes client X's logic, needs generalization if we onboard client Y` or a separate ticket in the task tracker), so the decision is visible and can be revisited deliberately rather than forgotten.

## 6. Conduct code review

Covered in detail in [[git]] — here it is worth highlighting the soft-skill aspect: phrasing comments constructively (focusing on the code and its consequences, not on the author), being able to distinguish "this is objectively wrong" from "I would have done it differently, but both options are acceptable", and being ready to explain *why* a change is proposed, not just *what* to change.

## 7. Read documentation and figure out unfamiliar technologies

The ability to quickly (in hours, not days) understand a new library/service the team hasn't used before, via the official documentation, rather than only through random blog posts or borrowing code without understanding what it does. A practical technique: first understand the **data model and lifecycle** of the new technology (which entities it introduces, how they interact, when they are created/deleted) before copying specific code examples from the docs — this lets you adapt the example to the real task rather than copying it "as is" and running into problems at the first deviation from the example.

## 8. Find the causes of errors, not just eliminate symptoms

**Root cause analysis** — the practice of finding the *real, underlying* cause of a problem rather than only removing its visible manifestation (the symptom).

Example: an endpoint sometimes returns `500` under high load.
- **Treating the symptom**: add a `try/except` around the problematic place so the error doesn't "leak" outward (this may even hide the problem from monitoring, making it less visible but not solved).
- **Finding the root cause**: check logs/traces (see [[devops]] on distributed tracing) → discover the error is a DB connection timeout → check the connection pool (see [[database]]) → discover that `pool_size` is too small for the current load and requests wait in the queue longer than `pool_timeout` → the real fix is to increase `pool_size`/optimize slow queries that hold connections longer than necessary.

The **"5 Whys"** technique — repeatedly ask "why did this happen?" of each answer you find (usually 4–5 times) until you reach a root cause that can actually be eliminated, rather than a superficial explanation.

## 9. Understand trade-offs between performance, complexity and maintainability

Practically no architectural/technical decision is free — performance optimization almost always costs additional code complexity (see [[database]] on denormalization, [[architecture]] on CQRS), and maximum code simplicity sometimes means not the most optimal performance. A Middle should be able to explicitly state this trade-off when making a decision, rather than optimizing thoughtlessly ("premature optimization" is a classic mistake: complicating code for performance in a place that in practice is not a bottleneck) and not ignore performance where it is truly critical (the hot path — frequently executed code where even a small inefficiency is multiplied by a huge number of calls).

A practical indicator: optimize only what has been confirmed by measurement (profiling, see [[python]]/[[database]] on `EXPLAIN ANALYZE`) to be a real problem, not what "seems" slow based on intuition.

## 10. Take a task to a production-ready state

**Production-ready** — not just "the code works on my machine", but the full set of properties needed for safe, reliable operation in a real environment:
- Handling of errors and edge cases (not only the "happy path").
- Tests covering critical logic (see [[testing]]).
- Logging and metrics for diagnosing problems after deployment (see [[devops]]).
- DB migrations, if the schema changed (see [[database]]), that are safe for production (without downtime — zero-downtime, see [[database]] on migrations).
- Documentation (at least minimal — what this feature does, what its limitations are) for colleagues who will maintain the code after you.
- Security review (see [[security]]) — are there any obvious vulnerabilities in the new code.

The difference between "code that technically works" and "production-ready code" is exactly the line that separates a Junior implementation from a Middle implementation of the same task. The ability to independently, without reminders, take a task through all these points is a key practical criterion of a mature Middle Backend Engineer (see the practical tasks table and the end-to-end "subscription system" example in [[practice]]).

---

## Additionally: what else a Middle should know

### Design doc / RFC — written design

For a non-trivial task (a new service, a data schema change, an integration), a Middle writes a short document **before** implementation:
- **Context and problem** — what we are solving and why now.
- **Goals and non-goals** (non-goals — what we deliberately do **not** solve in this task; protects against scope creep).
- **Proposed solution** — data schema, API, component interaction.
- **Alternatives considered** and why they were rejected.
- **Risks, migration, rollback, monitoring** — how we will know something broke, and what to do.

Written text forces you to think through what seemed obvious "in your head", and lets the team find problems while changing the decision is still cheap (see point 3 above). A 1–2 page document discussed in an hour saves weeks of rework.

### ADR (Architecture Decision Record)

A short record of one significant decision, stored in the repository next to the code (`docs/adr/0007-use-outbox-for-order-events.md`):

```markdown
# 7. Publish order events via Transactional Outbox

Status: accepted (2026-11-03)
Context: OrderPlaced events were lost when the process crashed between commit and publish.
Decision: an outbox table + a relay process (see distributed-systems).
Consequences: at-least-once delivery → consumers must be idempotent;
              an additional table and process to maintain.
```

A year later, a new team member will see not only **what** was chosen but also **why** — and won't suggest "simplifying" it, bringing back the original problem.

### Incidents and on-call

When production is broken, the priorities are:
1. **Restore the service first (mitigation)** — roll back the release (see [[git]] on revert, [[devops]] on deployment strategies), turn off a feature flag, switch traffic. Finding the root cause can wait while users are suffering.
2. **Communication** — tell those affected (support, management) what is known and when the next update will be, even if the answer is "still investigating".
3. **Then — the root cause** (see point 8 above).
4. **Postmortem** in a **blameless** format: timeline, root cause, what helped, what got in the way, and concrete actions so this class of problems doesn't recur (an alert, a test, a limit, a process change). The goal is to improve the system, not to punish a person: if one person could take down production with one command, the problem is the system that allowed it.

### Communication with the business and the team

- **Explain technical things through business consequences**: not "we need to refactor the payments module", but "right now adding a new payment method takes 3 weeks and often breaks existing ones; after the rework — 3 days".
- **Report risks early**: if an estimate is slipping, say so as soon as it becomes clear, with the reason and options (cut scope, move the deadline, add resources), not on the day of the deadline.
- **Be able to say "no" or "not like this"** with arguments — offer an alternative that meets the real need at a lower cost.
- **Ask questions** when a requirement is ambiguous, instead of silently implementing your own interpretation.

### Working with legacy code

- **Characterization tests** — before changing incomprehensible old code without tests, write tests that capture its **current** behavior (even if it looks strange) — then refactoring won't change behavior unnoticed.
- **The Boy Scout rule** — leave the code a little cleaner than you found it, within the scope of the current task (rename an unclear variable, extract a function), but don't do a large-scale refactoring "while you're at it" in a feature PR (see [[git]] on small PRs).
- **Chesterton's fence** — before deleting strange code "that is obviously not needed", find out why it appeared (see [[git]] on `git blame`): often it handles a rare but real case.
- Large rewrites — gradually, via the **Strangler Fig** pattern (see [[architecture]]), rather than "rewrite everything from scratch", which almost always takes several times longer than planned.

### Growth: from Middle to Senior

The boundary with Senior (see the "Middle vs Senior" table in [[practice]]) lies in the scope of responsibility: from "my component works" to "the system and the team work". Practical steps in that direction: take on tasks with an unclear statement and bring them to clarity; help colleagues (reviews, mentoring juniors); notice systemic problems (slow CI, frequent incidents of the same kind) and propose solutions; think about the cost of owning the system a year from now, not only about delivering the current task.
