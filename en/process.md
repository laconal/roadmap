# Development Processes: Agile, Scrum, Kanban and Others

How a team organizes its work affects the outcome no less than its technologies. A Middle developer doesn't have to be a Scrum Master, but should understand **why** each practice exists, be able to participate effectively in planning, estimation and retrospectives — and tell a living process from a ritual. A Senior additionally shapes the process itself: sees where it gets in the way and proposes changes. Related topics: [[soft-skills]] (decomposition, estimation, communication), [[git]] (small PRs, code review), [[devops]] and [[devops-sre]] (continuous delivery, DORA metrics). Each term is explained in parentheses at first use.

## Why processes are needed at all

Software development is work under **uncertainty**: requirements are incomplete and change, estimates are imprecise, technical problems are discovered along the way. A process is a way to:
- regularly get **feedback** (from users, from working code, from the team) and correct course;
- make work and problems **visible**;
- align priorities between the business and development;
- predict timelines as far as that's possible at all.

A bad process is one that exists for its own sake: reports nobody reads, meetings without decisions, metrics that get "improved" instead of the work.

---

## 1. Waterfall — what Agile pushes off from

**Waterfall** — sequential stages: requirements → design → implementation → testing → deployment. Each stage is completed before the next one starts.

The problem: feedback from real users appears only at the very end, months or years later. If the requirements were misunderstood (and they almost always are), this is discovered when fixing it is most expensive.

When a sequential approach is still appropriate: requirements are truly stable and well known, change is physically or legally expensive (embedded software for medical devices, avionics, strict regulatory contracts). And even there, iterative practices are usually used within the stages.

---

## 2. Agile

**Agile** is not a methodology but a **set of values and principles** formulated in 2001 in the Agile Manifesto. Specific methodologies (Scrum, Kanban, XP) are ways of implementing them.

### The manifesto's four values

1. **Individuals and interactions** over processes and tools.
2. **Working software** over comprehensive documentation.
3. **Customer collaboration** over contract negotiation.
4. **Responding to change** over following a plan.

An important caveat from the manifesto itself: there is value in the items on the right, but the items on the left are valued more. Agile does **not** mean "no documentation", "no plan" or "no processes" — a common and harmful distortion.

### Key principles (of the 12) in practical terms

- **Frequent delivery of working software** — weeks, not months. Hence small PRs, continuous integration and deployment (see [[devops]]).
- **Changing requirements are welcome**, even late in development — because this lets you build what's actually needed.
- **Business people and developers work together daily**.
- **Working software is the primary measure of progress**, not "80% of tasks completed" or "10,000 lines written".
- **Continuous attention to technical excellence and good design** — without it, the speed of change quickly drops (see [[soft-skills]] on technical debt).
- **Simplicity — the art of maximizing the amount of work not done** (see YAGNI in [[architecture]]).
- **Regular reflection** by the team and adjustment of its behavior — retrospectives.

### Lean

**Lean** — an approach that came from the Toyota Production System and strongly influenced Agile and Kanban. Its main ideas for development:
- **Eliminating waste**: partially done work, extra features, task switching, waiting (for review, for an answer, for an environment), handoffs between people, defects.
- **Optimizing the whole flow**, not its individual parts: fast development is useless if tasks wait a week for review or release.
- **Deferring irreversible decisions** until the last responsible moment (see [[system-architecture]] on reversible and irreversible decisions).

---

## 3. Scrum

**Scrum** is the most widespread Agile framework. Work proceeds in short fixed-length iterations — **sprints** (usually 1–4 weeks, most often 2), each ending with a usable result (an increment). The official description is the Scrum Guide (current edition from 2020), a very short document that's worth reading in full.

### The three pillars (empiricism)

Scrum is based on **empiricism** — decisions are made based on observed facts, not long-term forecasts:
- **Transparency** — work and problems are visible to everyone.
- **Inspection** — regular checking of results and progress.
- **Adaptation** — adjusting if something has deviated.

All Scrum events are opportunities for inspection and adaptation.

### Roles (in the 2020 Scrum Guide — "accountabilities")

A Scrum team — usually up to 10 people, with no hierarchy within:
- **Product Owner** — accountable for the product's **value**: shapes the product goal, maintains and orders the backlog, decides **what** to do and in which order. One person, not a committee; must have the authority to make decisions (rather than being a "relay" of requirements from the real stakeholders — a common problem).
- **Scrum Master** — accountable for the team's **effectiveness** and for Scrum working: removes impediments, helps the team improve its process, teaches. This is neither a project manager nor a "secretary who schedules meetings".
- **Developers** — everyone who creates the increment: programmers, testers, designers, analysts. They decide **how** to do the work and plan their own sprint.

### Events

| Event | Duration (for a 2-week sprint) | Purpose |
|---|---|---|
| **Sprint** | 2 weeks | the container for all other events |
| **Sprint Planning** | up to ~4 hours | why this sprint is valuable (the sprint goal), what can be done, how to do it |
| **Daily Scrum** | 15 minutes | check progress toward the sprint goal and adjust the plan for the next day |
| **Sprint Review** | up to ~2 hours | show the result to stakeholders, get feedback, update the backlog |
| **Sprint Retrospective** | up to ~1.5 hours | improve how the team works |

Plus **Backlog Refinement** — not a separate event but an ongoing activity: breaking down, clarifying and estimating future tasks so they are clear at planning.

### Artifacts and their "commitments"

| Artifact | What it is | Commitment |
|---|---|---|
| **Product Backlog** | an ordered list of everything that might be needed in the product | **Product Goal** — the long-term goal of the product |
| **Sprint Backlog** | the sprint goal + the selected items + the plan for delivering them | **Sprint Goal** — the goal of the sprint |
| **Increment** | a finished, verified result that can be released | **Definition of Done** — the criteria for done |

**The Sprint Goal** is the most underestimated concept in Scrum. It's not "do tasks 1–12" but **one clear goal**: "Users can pay for a subscription by card". The goal gives flexibility: if it turns out along the way that task 7 isn't needed for the goal or can be replaced with a simpler one — that's fine. Without a goal, a sprint turns into "complete a list of tasks", and with any deviation it's unclear what matters.

### Definition of Done

A team-wide list of what "the task is done" means. An example for a backend team:

- [ ] The code has passed code review (see [[git]])
- [ ] Unit and integration tests are written, CI is green (see [[testing]])
- [ ] DB migrations are backward compatible (see [[database]])
- [ ] Metrics, logs and alerts for the new functionality are added (see [[devops]])
- [ ] API documentation (OpenAPI) is updated
- [ ] Deployed to staging and checked; if there's a feature flag — enabled for a test group
- [ ] The Product Owner accepted the result against the acceptance criteria

Without an explicit DoD, everyone has their own "done": for one it's "the code is written", for another — "it works in production". That's where surprises come from, like "the task is done, we just need to write tests and deploy" — meaning it's not done.

### Daily Scrum — how to run it properly

The goal is not a report to a manager about who's doing what, but **team coordination** around the sprint goal. In the 2020 edition, the "three questions" (what I did yesterday, what I'll do today, what impediments there are) are no longer mandatory. A useful format is to **walk the board from right to left**: first the tasks that are almost done ("what's needed to finish this?"), then the rest. Technical discussions are moved to a separate meeting right after the daily — with those who need them.

### Retrospective

The most important meeting for improving the team. Formats:
- **Start / Stop / Continue** — what to start doing, what to stop, what to continue.
- **4L** — Liked, Learned, Lacked, Longed for.
- **Sailboat** — the wind (what helps), anchors (what slows us down), rocks (risks), the island (the goal).

The main rule: a retrospective ends with **1–3 concrete actions** with an owner and a deadline, and the next retrospective starts by checking whether they were done. A retro without actions is scheduled complaining; a retro where the same problems are discussed for the third month in a row is a sign that the team has stopped believing in change.

The atmosphere is like a blameless postmortem (see [[soft-skills]]): processes and systems are discussed, not people to blame.

---

## 4. Kanban

**Kanban** — a method for managing the flow of work, without fixed-length iterations. Tasks are pulled into work as capacity frees up.

### Core practices

1. **Visualization** — a board with columns for work stages: `Backlog → Analysis → Development → Review → Testing → Ready for release → In production`.
2. **Limiting work in progress (WIP limits, Work In Progress)** — a maximum number of tasks is set per column: for example, "no more than 3 in Review". If the limit is reached, you can't pull a new task into the column — you need to help finish what's already started.
3. **Managing flow** — measure how long tasks spend in each stage and eliminate bottlenecks.
4. **Explicit policies** — what each column means, when a task can be moved.
5. **Continuous improvement** based on measurements.

### Why WIP limits work

Intuitively it seems that the more tasks are in progress, the more gets done. In reality it's the opposite. **Little's law** (see [[system-architecture]]), applied to tasks:

```
Average task completion time = Number of tasks in progress / Throughput
```

A team completes 5 tasks a week. If 20 tasks are in progress at once, each one takes 4 weeks on average. If 5 — one week. Throughput didn't grow, but tasks started reaching users 4 times faster. Plus fewer context switches and less "almost done" work that brings no value.

The Kanban motto: **"Stop starting, start finishing"**.

### Flow metrics

- **Lead time** — from the moment a task is requested (enters the backlog) to delivery to the user. What the customer sees.
- **Cycle time** — from the **start of work** on a task to its completion. What the team influences directly.
- **Throughput** — how many tasks are completed per period.
- **Cumulative Flow Diagram** — a chart of the number of tasks in each column over time. A widening band for a column means work is piling up there — it's a bottleneck (for example, tasks get stuck in review).
- **Work item age** — a task that has been "hanging" in development longer than usual needs attention before it becomes a problem.

### Scrum or Kanban?

| | Scrum | Kanban |
|---|---|---|
| Rhythm | fixed sprints | continuous flow |
| Changing priorities | usually between sprints | at any time (a new task is pulled when capacity frees up) |
| Roles | Product Owner, Scrum Master, developers | not prescribed |
| Limiting work | by sprint scope | by WIP limits per column |
| Key metrics | velocity, sprint goal achievement | cycle time, throughput |
| Fits well | product development with planned goals | support, operations, platform teams, a flow of unpredictable requests |

In practice, many teams use a hybrid (sometimes called **Scrumban**): sprints and retrospectives from Scrum + a board with WIP limits and flow metrics from Kanban. The point is not the "purity" of the method, but that it helps.

---

## 5. Extreme Programming (XP) — engineering practices

**XP (Extreme Programming)** — an Agile methodology with a strong emphasis on **engineering practices**. Scrum says how to organize work but is silent on how to write code; XP fills this gap. Many XP practices have become industry standards:

- **Continuous integration** — changes are merged into a shared branch often, with automated tests (see [[devops]], [[git]] on trunk-based development).
- **TDD** — test-driven development (see [[testing]]).
- **Refactoring** — continuously improving code structure without changing behavior.
- **Pair programming** — two developers on one task: one writes the code, the other reviews and thinks about direction; roles switch regularly. Expensive in time, but gives fewer defects, knowledge sharing and instant review. **Mob programming** (ensemble programming) — the whole team on one task; useful for hard problems and learning.
- **Small, frequent releases**.
- **Collective code ownership** — anyone can change any part of the code (no "this is Pete's code, I won't touch it").
- **Simple design** and a **sustainable pace** (no chronic overtime, which lowers quality).

Agile without technical practices quickly degrades: you can run all the Scrum meetings perfectly, but without tests, CI and refactoring each next sprint will be slower than the previous one.

---

## 6. Estimating tasks

### Why estimates are always imprecise

- **The cone of uncertainty** — at the start of work on a task, the spread of actual time relative to the estimate is very large (several-fold) and narrows as details become clear.
- We estimate what we know about; the unknown ("it turned out the provider's API doesn't support refunds") doesn't make it into the estimate by definition.
- People systematically underestimate timelines (the planning fallacy), especially by leaving out the "boring" parts: tests, review, deployment, fixes after review (see [[soft-skills]]).

So the goal of an estimate is not an exact date but a **good enough understanding of size** for making decisions: is it worth doing, what goes into the sprint, does the task need to be split.

### Story points

A **relative** estimate: tasks are compared with each other by size ("this one is about twice as big as that one") rather than estimated in hours. Size accounts for amount of work, complexity and uncertainty. The scale is usually similar to the Fibonacci numbers: **1, 2, 3, 5, 8, 13** (the growing gaps reflect that large tasks can't be estimated precisely). A task of 13 or more is a signal to split it.

Why relative rather than in hours:
- people find it easier to compare than to estimate absolutely;
- the same task takes different amounts of time for different people, but its relative size is the same;
- it doesn't turn so easily into a commitment of "you said 6 hours, and it's been 9".

**Velocity** — how many points the team completes per sprint on average. Used **only** for the team's own planning ("on average we do ~30 points — so we should take about 30 into the sprint").

### Planning poker

A way of estimating collectively:
1. The Product Owner or the task's author explains it; the team asks questions.
2. Everyone shows their estimate **simultaneously** (with cards or in a tool) — so the first person's opinion doesn't influence the others (the anchoring effect).
3. If the estimates diverge a lot, the authors of the highest and lowest explain their reasoning.
4. Re-vote until they converge.

The main value is not the number but the **discussion of discrepancies**: a "3" from one person and a "13" from another means someone sees a complexity or a simplification the others don't know about ("do you remember that this needs a data migration over 200 million rows?").

### Other approaches

- **T-shirt sizes** — S, M, L, XL. Rough and fast; good for early estimation of a large backlog or epics.
- **Estimating in ideal days / hours** — more familiar to the business, but more easily perceived as a promise.
- **#NoEstimates and forecasting from history** — instead of estimating each task: split tasks into roughly equally small pieces and forecast based on actual throughput. "We consistently close 8–12 tasks a week; this epic has 40 tasks → 4–5 weeks". It can be refined with the **Monte Carlo method** (repeated simulation based on historical throughput data), which gives a probabilistic answer: "with 85% probability we'll make it in 6 weeks". Often more accurate and cheaper than estimating each task.

### How to give a good estimate (Middle practice)

- Break the task into steps before estimating (see [[soft-skills]]).
- Explicitly state assumptions and risks: "5 points if the provider supports idempotent refunds; if not, a spike is needed (see below)".
- For high uncertainty — a range, not a point ("3–5 days").
- If an estimate turns out to be badly wrong — say so **immediately**, as soon as it becomes clear, not at the end of the sprint.
- Don't "fit" the estimate to the manager's expectations: an understated estimate doesn't speed up the work, it only postpones the disappointment.

---

## 7. Working with requirements

### User stories

A short description of functionality **from the point of view of the user and their goal**:

> **As** a subscription owner, **I want** to receive an email 3 days before I'm charged, **so that** I can cancel the subscription if I no longer need it.

The format forces you to answer the question **why** (the "so that" part). A story is not a specification but a "reminder of a conversation": details are clarified in discussion and recorded in the acceptance criteria.

### Acceptance criteria

Concrete, verifiable conditions under which a story is considered done. A convenient format is **Given / When / Then**, from BDD (Behavior-Driven Development):

```gherkin
Scenario: Reminder before renewal
  Given an active monthly subscription with a renewal date of November 10
  When November 7 arrives
  Then the user is sent an email with the amount and date of the charge
  And the email contains a link to cancel the subscription

Scenario: Canceled subscription
  Given a subscription canceled with the period ending on November 10
  When November 7 arrives
  Then no renewal email is sent
```

Such scenarios translate directly into tests (see [[testing]]) and eliminate many "but we thought that..." moments before development even starts.

### INVEST — signs of a good story

- **I**ndependent — can be built and released separately from others.
- **N**egotiable — details are worked out together; it's not a contract.
- **V**aluable — brings value to the user or business on its own.
- **E**stimable — the team understands it well enough to estimate.
- **S**mall — fits into a sprint, better — into a few days.
- **T**estable — it's clear how to verify it's done.

### Splitting large tasks

A large task (an "epic" — a large piece of functionality made up of many stories) is split into stories, each of which delivers value. The key principle is **vertical slices**, not horizontal ones:

- **Horizontally (bad)**: "build the DB tables" → "build the API" → "build the UI". No part delivers value on its own, and integration problems are discovered at the very end.
- **Vertically (good)**: each story goes through all layers, but in a narrow scope: "paying for a subscription with one card, monthly plan only" → "annual plan" → "retry on decline" → "changing the card".

Splitting techniques:
- by steps of the business process;
- the "happy path" separately from error handling and edge cases;
- by data variants (one payment type, then the rest);
- by business rules (first without discounts, then with discounts);
- by operations (creating separately from editing and deleting);
- a simple implementation first, then performance optimization.

### Spike

If the uncertainty is too great to estimate ("it's unclear whether the payment provider supports the needed scenario"), a **spike** is created — a time-boxed research task (for example, "no more than 1 day"). The result of a spike is not finished functionality but **knowledge** sufficient for estimation and decision-making: a prototype, an answer to a question, a design doc (see [[soft-skills]]).

### Definition of Ready

A list of conditions under which a task can be taken into a sprint (the goal is clear, there are acceptance criteria, it's estimated, there are no blocking dependencies). Useful as a reminder, but controversial: turned into a strict "gate", it brings the process back to waterfall — "we won't start until we're given a complete specification". Good backlog refinement usually makes a formal DoR unnecessary.

---

## 8. Team metrics

### Velocity — how to use it and how not to

Velocity is useful **only** for planning within the team. Typical abuses:
- **Comparing teams by velocity** — meaningless: each team has its own point scale.
- **Velocity as a KPI** ("increase velocity by 20% next quarter") — **Goodhart's law** kicks in: *when a measure becomes a target, it ceases to be a good measure*. The team will start inflating estimates, and velocity will grow without any real speedup.
- **Estimates as commitments** with punishment for missing them — people will start building in huge buffers, and estimates will lose their meaning.

### What to measure instead

- **DORA metrics** (from the State of DevOps research, see [[devops-sre]]): deployment frequency, lead time from commit to production, change failure rate, time to restore service after a failure. They reflect well the team's real ability to deliver changes quickly and reliably.
- **Flow metrics** (Kanban): cycle time, throughput, work item age.
- **Achieving sprint goals and product outcomes**: not "how many tasks were done", but whether user behavior and the business metrics the work was done for have changed.
- **Team health**: satisfaction surveys, turnover, on-call load.

It's important to measure **outcomes**, not only **output** (the amount done): 20 shipped features that nobody uses are not a success.

---

## 9. Scaling Agile to many teams

When 5, 10 or 50 teams work on one product, coordination between them is needed. The main frameworks:

- **SAFe (Scaled Agile Framework)** — the most widespread in large corporations and the most heavyweight: the **Agile Release Train** (a group of 5–12 teams working in sync), **PI Planning** (joint planning of all the train's teams for a quarter — a "Program Increment"), many roles and levels. Criticism: lots of bureaucracy and roles; easily turns into waterfall with agile terminology.
- **LeSS (Large-Scale Scrum)** — a minimalist approach: **one** Product Owner and **one** shared backlog for the whole product across several teams, a shared sprint and a shared review. Requires serious organizational changes.
- **Nexus** — an extension of Scrum by its authors for 3–9 teams, with a dedicated integration team.
- **"The Spotify model"** — squads (teams), tribes (groups of teams by area), chapters (people of one specialty from different teams), guilds (communities of interest). It became very popular thanks to publications in 2012, but the company itself later said the model was a description of an experiment at that point in time, never fully worked that way and changed afterward. Copying it as a ready-made framework is a common mistake; individual ideas are more useful (autonomous product teams, horizontal communities of specialists).

The general principle: scaling starts with **reducing dependencies between teams** — through architecture and team structure (see [[system-architecture]] on Team Topologies and Conway's law). No coordination process will compensate for an architecture in which every feature requires changes in five teams.

---

## 10. Other approaches

- **Shape Up** (Basecamp's approach) — 6-week cycles followed by a 2-week "cool-down" for fixes and small things. Instead of estimating tasks — **appetite**: "how much time we're willing to spend on this problem" (for example, 2 or 6 weeks), and the solution is shaped to fit this budget. There's no endless backlog: ideas are pitched anew for each cycle. A useful idea for any team: **fix the time and vary the scope**, not the other way around.
- **OKR (Objectives and Key Results)** — a way of setting goals for a quarter/year: an objective (qualitative) + 2–4 measurable key results. It links teams' work to company goals; backlog tasks are a means of achieving key results.
- **Dual-track Agile** — two parallel tracks: **discovery** (researching what's worth doing: user interviews, prototypes, experiments) and **delivery** (building what has already been validated). Helps avoid spending sprints on functionality nobody needs.

---

## 11. Antipatterns: when the process doesn't work

| Antipattern | Signs | What to do |
|---|---|---|
| **Cargo cult Agile** | all the rituals are performed, but nothing changes; "we do Scrum because we have dailies" | go back to the purpose of each practice: why this meeting exists and what changes as a result of it |
| **The daily as a report to the boss** | everyone reports to the manager in turn, the others wait their turn | the daily is for the team, not the manager; "walk the board" format, focus on the sprint goal |
| **Mini-waterfall inside the sprint** | the first week is development, the second is "testing", on the last day everything lands on QA | small vertical tasks, testing and review along the way, WIP limits |
| **Chronic carryover** | half the sprint's tasks are carried over to the next one every time | take less, split tasks smaller, analyze honestly at the retro |
| **Proxy Product Owner** | the PO can't decide anything without approval "from above" | give the PO authority or involve the real decision-maker |
| **The backlog as a dump** | 800 tasks in the backlog, half of them two years old | clean it regularly: close everything that won't be done in the foreseeable future |
| **Tech debt outside the backlog** | refactoring is "done in spare time", which never exists | technical tasks go in the same backlog, justified through business impact (see [[soft-skills]]); often a fixed share of capacity is allocated (for example, 15–20%) |
| **Retros without consequences** | the same problems every time, actions aren't carried out | 1–3 actions with owners, checked at the start of the next retro |
| **Dark Scrum** | Scrum is used to apply pressure: "you promised a velocity of 40" | estimates are not commitments; metrics are for improvement, not control |

---

## 12. The developer's role in the process

### What is expected of a Middle

- **In refinement and planning**: ask questions before starting work, not after ("what should happen if the payment fails?"); propose how to split tasks; name technical risks and dependencies; take part in estimation and justify it.
- **During the sprint**: make work visible (an up-to-date task status, not "in progress" for three weeks without comments); report blockers immediately, not at the next daily; finish tasks according to the Definition of Done instead of starting new ones and leaving "almost done" ones behind.
- **Help finish**: if your task is waiting and others' are stuck in review — do the review (that's team work too, see [[git]]).
- **At the retrospective**: name problems constructively and propose concrete improvements; take on actions.
- **Keep the task tracker in order** (Jira, YouTrack, Linear): clear titles, a description of the problem and context, links to PRs and related tasks. Six months later, these records will be the only way to understand why something was done the way it was.

### What is additionally expected of a Senior

- See problems with the process as a whole and propose changes: "our cycle time is 3 weeks, of which tasks wait 10 days for review — let's introduce a WIP limit on the review column".
- Help the Product Owner with the technical aspects of the backlog: dependencies, risks, ordering, splitting epics, estimating technical debt.
- Protect a sustainable pace and quality from deadline pressure — with arguments, through consequences for the business.
- Help the team estimate large initiatives and forecast timelines, being honest about uncertainty.
- Run/facilitate meetings when needed; teach junior colleagues the process.

---

## Interview questions

1. How does Agile differ from Scrum?
2. What roles and events are there in Scrum? Why is a sprint goal needed?
3. What is a Definition of Done? Give an example for your team.
4. How does Scrum differ from Kanban? When would you choose Kanban?
5. Why are WIP limits needed if they "limit" work?
6. How do you estimate tasks? What are story points and why not hours?
7. Can teams be compared by velocity? Why?
8. A task you estimated at 2 days is now on its 5th day. What do you do?
9. How do you split a large task so that each part delivers value?
10. Tell us about a retrospective after which something really changed in the team.
11. How do you convince a Product Owner to allocate time for technical debt?
12. What process problems have you encountered and what did you do about them?

Process questions are often asked as **behavioral** ones ("tell us about a time when..."). It's convenient to answer using the **STAR** method: Situation, Task, Action (what **you** did), Result (preferably measurable).

## Practice

1. Read the 2020 Scrum Guide in full (about 15 pages) and the Agile Manifesto with its 12 principles.
2. For the pet project from [[practice]], put together a backlog: epics, user stories per INVEST with acceptance criteria in the Given/When/Then format; split the "subscription system" into vertical slices.
3. Run the project on a Kanban board with WIP limits (even alone) and track cycle time — see where work piles up.
4. Compare your estimates with the actuals over a month: by how much and in which direction are you systematically wrong?
5. Hold a retrospective on a finished project or sprint in one of the formats and formulate 3 actions.

Reading: the Scrum Guide (official, free), "Scrum: The Art of Doing Twice the Work in Half the Time" (Jeff Sutherland), "Kanban: Successful Evolutionary Change" (David Anderson), "Extreme Programming Explained" (Kent Beck), "User Story Mapping" (Jeff Patton), "Accelerate" (on DORA metrics), "Shape Up" (Basecamp, free online).
