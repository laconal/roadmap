# DevOps / SRE / Platform Engineering — Middle–Senior Level

A file for those who want to work not only as a backend developer but also as a DevOps engineer, an SRE or a platform engineer. The basics (Docker, CI/CD, Kubernetes fundamentals, monitoring, deployment strategies) are already covered from a developer's perspective in [[devops]], cloud services — in [[cloud]], reverse proxies — in [[reverse-proxy]], networking — in [[networking]]. Here is the next level: how it works inside, how to operate it in production and how to make Senior-level decisions. Linux administration in detail — in [[sysadmin]]. Each term is explained in parentheses at first use.

## Roles: DevOps, SRE, Platform Engineer

- **DevOps** — originally a culture and a set of practices: development and operations work together, delivery of changes is automated, feedback is fast. On the job market, a "DevOps engineer" usually means someone who builds CI/CD, infrastructure as code, container platforms and monitoring.
- **SRE (Site Reliability Engineering)** — Google's approach: operations as an engineering problem. Reliability is measured (SLO), routine manual work (toil) is automated and allotted no more than ~50% of the time; the rest is engineering work that improves reliability.
- **Platform Engineer** — builds an **internal platform** (Internal Developer Platform): ready-made "golden paths" (standard, supported ways of doing a typical thing: create a service, deploy, connect a DB), so that product teams don't each solve infrastructure problems in their own way.

### Middle vs Senior

| Area | Middle | Senior |
|---|---|---|
| Kubernetes | deploys and debugs applications, writes manifests and Helm charts, deals with crashed pods | designs clusters: networking, security, multi-tenancy, upgrades, control plane fault tolerance |
| CI/CD | builds and maintains service pipelines | designs the delivery standard for the whole company: templates, supply chain security, progressive delivery |
| IaC | writes and maintains Terraform modules | designs the structure of infrastructure code, state, environments, policies, the change process |
| Observability | sets up metrics, dashboards and alerts for services | builds the observability platform, introduces SLOs, fights alert noise and storage costs |
| Incidents | takes part in on-call, fixes things, writes postmortems | leads major incidents (incident commander), changes processes based on their outcomes |
| Cost | knows how much their service costs | manages infrastructure cost as a metric, makes "build vs buy" decisions |
| Influence | solves the team's tasks | sets technical standards and direction for several teams |

---

## 1. Containers from the inside

A container isn't a virtual machine but **an ordinary Linux process** isolated by kernel mechanisms. Understanding this explains most of the oddities of containers in production.

### Namespaces — what a process sees

Each namespace gives a process its own "view" of part of the system:

| Namespace | Isolates |
|---|---|
| `pid` | the process tree: inside the container, the application is PID 1 |
| `net` | network interfaces, IP addresses, routing tables, ports |
| `mnt` | mount points (its own file system) |
| `uts` | the hostname |
| `ipc` | inter-process communication (shared memory, queues) |
| `user` | users and groups: root inside can be an ordinary user outside (rootless containers) |
| `cgroup` | the visible cgroup tree |

### Cgroups (control groups) — how many resources a process may use

Cgroups (on modern systems — **cgroups v2**) limit and account for the CPU, memory, I/O and number of processes of a group of processes. Container limits (`--memory=512m`, `resources.limits` in Kubernetes) are implemented precisely with them.

**Important consequences:**
- Exceeding the memory limit → the kernel kills the process (**OOMKilled**, exit code 137 = 128 + signal 9). Not "the application crashed" but "the kernel killed it".
- The CPU limit is implemented via the **CFS quota** (Completely Fair Scheduler — the Linux scheduler): the process is allotted, for example, 50 ms of CPU time for every 100 ms. If it uses up the quota early, it's **throttled** (forcibly paused) until the end of the period, **even if the server's cores are idle**. A multithreaded application can "eat" the quota in the first milliseconds of the period and then wait — hence inexplicable p99 latency spikes (see [[devops]]). The metric: `container_cpu_cfs_throttled_periods_total`.
- Old versions of language runtimes didn't see cgroup limits and assumed all of the host's memory and cores were available to them. Modern versions of Python/Java/Go/Node mostly take cgroups into account, but the number of workers (Gunicorn, Uvicorn) is better set explicitly.

### Images: layers and overlayfs

A container image (per the **OCI — Open Container Initiative** standard) is a set of **layers**: each Dockerfile instruction that changes files creates a layer — an archive of the changes. At startup the layers are "stacked" on top of each other by the **overlayfs** file system, and a thin writable container layer is added on top.

Consequences:
- Deleting a file in a later layer **doesn't shrink the image**: the file remains in the earlier layer. `RUN apt-get install ... && rm -rf /var/lib/apt/lists/*` — in one instruction, not two.
- A secret copied into the image and deleted by the next instruction **remains in the image** and is available to anyone who downloads it. For secrets during the build — `RUN --mount=type=secret`.
- Identical layers of different images are stored and downloaded once.

### Build optimization (BuildKit)

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.12-slim AS builder
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    pip install uv && uv sync --frozen --no-dev        # the package cache survives rebuilds but doesn't end up in the image

FROM gcr.io/distroless/python3-debian12                  # distroless: no shell and no package manager
COPY --from=builder /app/.venv /app/.venv
COPY src /app/src
USER nonroot
ENTRYPOINT ["/app/.venv/bin/python", "-m", "uvicorn", "src.main:app", "--host", "0.0.0.0"]
```

- **Cache mounts** (`--mount=type=cache`) — the package manager's cache between builds, which doesn't end up in the final image.
- **Distroless images** — only the application and its dependencies, without a shell, `apt` or utilities: smaller size and fewer vulnerabilities, but debugging is harder — for that, `kubectl debug` with a separate container is used.
- **Multi-arch images** (`docker buildx build --platform linux/amd64,linux/arm64`) — one tag for different CPU architectures (ARM servers are noticeably cheaper).

### Runtimes

Docker is only one of the tools. In Kubernetes, containers are run by **containerd** (or CRI-O) via the **CRI** (Container Runtime Interface), and the process itself is created by the low-level runtime **runc** — which is what sets up the namespaces and cgroups. Docker is no longer used on Kubernetes nodes (dockershim support was removed in version 1.24), but images built by Docker work everywhere — they conform to the OCI standard.

---

## 2. Kubernetes in more depth

### Cluster architecture

```
Control plane                                    Worker node (×N)
┌──────────────────────────────┐                 ┌──────────────────────────────┐
│ kube-apiserver  ◄────────────┼─────────────────┤ kubelet (runs pods)          │
│   │  (the only component      │                 │ kube-proxy / CNI (network)   │
│   │   that writes to etcd)    │                 │ container runtime (containerd)│
│   ▼                            │                 └──────────────────────────────┘
│ etcd (state store)             │
│ kube-scheduler (where to place)│
│ controller-manager (controllers)│
└──────────────────────────────┘
```

- **kube-apiserver** — the single entry point: all components and `kubectl` work only through its API. It checks authentication and authorization (RBAC) and runs admission controllers (see below).
- **etcd** — a distributed key-value store with strong consistency (the Raft consensus algorithm). **All** of the cluster's state lives here. Losing etcd without a backup means losing the cluster. A quorum (a majority) is needed for writes, so there's an odd number of etcd nodes: 3 survive the failure of 1, 5 — the failure of 2.
- **kube-scheduler** — chooses a node for a new pod: filters the suitable ones (are there enough resources by requests, do taints/affinity fit), then ranks them.
- **controller-manager** — a set of **controllers**, each of which, in an infinite loop, brings the actual state to the desired one.
- **kubelet** — the agent on every node: receives the list of pods, starts containers via the CRI, runs probes, reports status.
- **CNI (Container Network Interface)** — the pod networking plugin (Calico, Cilium, Flannel): each pod gets an IP address, and pods on different nodes see each other directly.
- **CSI (Container Storage Interface)** — storage plugins (cloud disks, Ceph, etc.).

### The main idea: declarativeness and the reconciliation loop

You describe the **desired state** ("3 replicas of image X"), and controllers constantly compare it with the actual state and eliminate the differences (reconciliation). A pod was deleted — the Deployment controller (via a ReplicaSet) creates a new one. A node died — the pods are recreated on other nodes. This also explains why **manual changes in the cluster "roll back"**: the controller returns the state to what's described.

**Operator** — your own controller for a complex application: for example, a PostgreSQL operator (CloudNativePG, see [[dba]]) takes the description "a 3-node cluster with backups to S3" and itself creates replicas, sets up replication, performs failover and backups. It's an administrator's knowledge codified.

### Requests, limits and QoS classes

- **requests** — how many resources a pod **is guaranteed** to need. Used by the scheduler: a pod is placed only on a node where the sum of requests fits. Actual consumption may be higher.
- **limits** — the ceiling: for memory — OOMKill, for CPU — throttling (see cgroups above).

Based on the ratio of requests to limits, a pod gets a **QoS class** (Quality of Service), which determines whom the kernel and kubelet kill first when a node runs out of memory:

| Class | Condition | When the node runs out of memory |
|---|---|---|
| **Guaranteed** | all containers have requests = limits for CPU and memory | killed last |
| **Burstable** | requests are set but lower than limits | in the middle |
| **BestEffort** | neither requests nor limits are set | killed first |

Practices that are debated and worth understanding:
- **Memory**: the limit is usually set equal to the request — memory consumption can't be "compressed", and overcommitting a node's memory leads to unpredictable OOMs.
- **CPU**: many teams **don't set a CPU limit** (only a request): the request already guarantees a share of the CPU under contention, while a limit causes throttling even on an idle node. Others set a limit for predictability and to protect neighbors. A Senior should be able to explain both options and measure throttling.
- Requests should be set by **real** consumption (by p95–p99 metrics), not "by eye": inflated requests mean paid-for but idle nodes (see FinOps below); understated ones mean overcommitted nodes and OOMs.

### Pod placement

```yaml
spec:
  topologySpreadConstraints:              # spread replicas evenly across availability zones
    - maxSkew: 1
      topologyKey: topology.kubernetes.io/zone
      whenUnsatisfiable: DoNotSchedule
      labelSelector:
        matchLabels: { app: orders-api }
  affinity:
    podAntiAffinity:                      # if possible, don't put two replicas on the same node
      preferredDuringSchedulingIgnoredDuringExecution:
        - weight: 100
          podAffinityTerm:
            topologyKey: kubernetes.io/hostname
            labelSelector:
              matchLabels: { app: orders-api }
  tolerations:                            # allow placement on nodes with the taint "dedicated=batch"
    - key: dedicated
      operator: Equal
      value: batch
      effect: NoSchedule
```

- **Taints and tolerations** — a node with a taint doesn't accept pods without the matching toleration. Used for dedicated nodes (GPUs, heavy batch jobs).
- **Node affinity** — a requirement or preference to place a pod on nodes with certain labels.
- **Pod anti-affinity / topology spread** — don't put all your eggs in one basket: if all three replicas ended up on one node, a node failure = a service failure.

### PodDisruptionBudget

```yaml
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: orders-api
spec:
  minAvailable: 2                # during planned maintenance (node drain, upgrade), don't let the number of ready pods drop below 2
  selector:
    matchLabels: { app: orders-api }
```

A PDB protects against **voluntary** disruptions (node upgrades, scaling the cluster down): without it, a node upgrade can evict all of a service's replicas at once. A PDB doesn't protect against a node crashing.

### Rolling update: parameters

```yaml
strategy:
  type: RollingUpdate
  rollingUpdate:
    maxSurge: 25%          # how many pods can be created above the desired number during the update
    maxUnavailable: 0      # how many pods may be unavailable — 0: first bring up a new one, then remove an old one
```

A rolling update waits for the new pod's **readiness** before removing an old one (see [[devops]] on probes). A wrong readiness probe (always "ready") — and the update rolls a broken version out to all pods. `minReadySeconds` additionally requires the pod to stay ready for some time.

### Graceful shutdown in Kubernetes: the race with Endpoints

When a pod is deleted, two things happen simultaneously: the kubelet sends `SIGTERM` to the container, and controllers remove the pod from the Service's address list. The latter propagates through the cluster (to kube-proxy, Ingress, load balancers) **not instantly**. As a result, the application may start shutting down while traffic is still coming to it, and some requests fail on every deployment. The typical solution is a short pause before stopping:

```yaml
lifecycle:
  preStop:
    exec:
      command: ["sleep", "10"]   # give time for the pod to be removed from load balancing; then SIGTERM arrives
terminationGracePeriodSeconds: 40   # the total time: preStop + the application's graceful shutdown
```

### Scaling

- **HPA (Horizontal Pod Autoscaler)** — changes the number of replicas based on metrics (CPU, memory, custom metrics: RPS, queue length). CPU utilization is calculated **relative to requests**, so wrong requests break autoscaling.
- **VPA (Vertical Pod Autoscaler)** — picks requests/limits based on actual consumption (often used only in recommendation mode).
- **KEDA (Kubernetes Event-Driven Autoscaling)** — scaling based on external events: RabbitMQ/SQS queue length, Kafka lag (see [[distributed-systems]]), all the way down to zero replicas when there's no work.
- **Cluster Autoscaler / Karpenter** — add and remove cluster **nodes**: if pods don't fit (Pending), order new machines; if nodes are underloaded, release them. Karpenter picks the machine type for the specific pending pods and can make heavy use of spot instances (see [[cloud]]).

### Other workload types

- **StatefulSet** — for stateful applications: stable pod names (`db-0`, `db-1`), each replica's own persistent disk, ordered startup and shutdown. Databases in Kubernetes are usually run via operators that use StatefulSets internally.
- **DaemonSet** — one pod on every node: log and metrics agents, network plugins.
- **Job / CronJob** — one-off and periodic tasks (DB migrations, reports). A CronJob has `concurrencyPolicy: Forbid` so as not to start a second copy while the first is running (see [[distributed-systems]] on cron in a distributed system).

### Configuration and secrets

A Secret in Kubernetes is base64 by default, not encryption: anyone with permission to read secrets in a namespace sees their values. What's done in production:
- **Encrypting secrets in etcd** (encryption at rest) via a KMS provider.
- **External Secrets Operator** — secrets are stored in Vault / AWS Secrets Manager (see [[cloud]]) and synchronized into Kubernetes automatically.
- **Sealed Secrets / SOPS** — secrets are stored in git **encrypted** and decrypted only inside the cluster or during deployment — suitable for GitOps.
- RBAC: read access to secrets — for the smallest possible set of subjects.

### Cluster security

- **RBAC** — roles (`Role`/`ClusterRole`) and bindings (`RoleBinding`). The principle of least privilege for people and for service accounts (the accounts of pods). Services that don't need the Kubernetes API — `automountServiceAccountToken: false`.
- **NetworkPolicy** — a firewall between pods. By default in Kubernetes, **all pods can reach all pods**. A good practice is a "deny all ingress" policy by default plus explicit allowances (works only if the CNI plugin supports policies: Calico, Cilium).
- **Pod Security Standards** (the levels `privileged`, `baseline`, `restricted`) via the built-in Pod Security Admission: forbidding privileged containers, running as root, mounting host directories.
- **Admission controllers / policy engines** (Kyverno, OPA Gatekeeper) — checking and mutating objects at creation: "images only from our registry", "every pod must have requests", "the latest tag is forbidden". More in [[cybersecurity]].

### Helm and Kustomize

- **Helm** — a package manager: a **chart** is manifest templates + a `values.yaml` with parameters. Convenient for distributing applications and complex parameterization; the downside is that YAML templates in Go templates quickly become hard to read.
- **Kustomize** — no templates: base manifests + **overlays** for environments that change the necessary fields with patches. Built into `kubectl` (`kubectl apply -k`).
- A common combination: third-party applications via Helm, your own services via Kustomize or via a single internal Helm chart for all of the company's services (a golden path).

### Debugging in Kubernetes

```bash
kubectl get pods -o wide                         # status, node, restarts
kubectl describe pod <pod>                       # events: why Pending, why restarting, OOMKilled
kubectl logs <pod> --previous                    # the logs of the PREVIOUS (crashed) container
kubectl get events --sort-by=.lastTimestamp      # the namespace's events by time
kubectl top pods                                 # actual CPU/memory consumption
kubectl debug -it <pod> --image=busybox --target=app   # a debug container next to the application (for distroless)
kubectl exec -it <pod> -- sh
kubectl port-forward svc/orders-api 8000:8000    # local access to a service inside the cluster
```

Typical statuses:
- **Pending** — no node was found: not enough resources by requests, taints/affinity don't fit, a volume (PVC) wasn't created.
- **CrashLoopBackOff** — the container starts and crashes, and Kubernetes restarts it with a growing pause. Look at `logs --previous` and the exit code.
- **ImagePullBackOff** — the image can't be downloaded: a typo in the tag, no access to the registry.
- **OOMKilled** — the memory limit was exceeded.
- **Running but not Ready** — the readiness probe isn't passing.

---

## 3. GitOps

**GitOps** — a git repository is the **single source of truth** about the desired state of infrastructure and applications, and a special agent inside the cluster constantly brings the cluster into line with it.

```
Developer → PR to the configuration repository → review → merge
                                                        │
Argo CD / Flux in the cluster ── watches the repository ┘
        │
        └──> applies changes to the cluster, shows discrepancies (drift)
```

- **The pull model**: the agent itself pulls changes from git, rather than a CI system "pushing" changes into the cluster with administrative rights. CI no longer has keys to the production cluster — a smaller attack surface.
- **Audit and rollback**: the history of changes = git history; rollback = reverting a commit (see [[git]]).
- **Drift detection**: a manual change in the cluster shows up as a discrepancy with git and can be rolled back automatically (self-heal).
- **Promotion between environments**: the same image version passes through dev → staging → production in sequence by changing the tag in each environment's configuration.

Tools: **Argo CD** (with a web UI and the "app of apps" pattern for managing many applications), **Flux**.

Separation of responsibilities: CI builds, tests and publishes the image, and then updates the tag in the configuration repository; the deployment is performed by the GitOps agent.

---

## 4. CI/CD in more depth

### Principles

- **Build once, deploy many** — an artifact (image) is built **once** and promoted through environments unchanged. Rebuilding for production means that what goes to production isn't what was tested.
- **Immutable artifacts** — an image is identified by a version or a commit SHA (`orders-api:3f1c9e2`), not a floating `latest` tag. Better — by digest (`@sha256:...`), which can't be overwritten.
- Environment configuration lives **outside the image** (environment variables, ConfigMaps, secrets), see [[devops]] on the 12 factors.
- **Fast feedback**: quick checks (linter, unit tests) first and in parallel; long ones (integration, E2E) later. People start bypassing a pipeline that takes 40 minutes.

### Pipeline optimization

- Caching dependencies and Docker layers (`cache-from`/`cache-to` in BuildKit, package manager caches).
- In a monorepo (see [[git]]) — build and test **only the affected** services (path filters, tools like Nx, Bazel, Pants).
- Running tests in parallel (`pytest-xdist`, see [[testing]]), splitting tests into shards.
- Separate quick checks on PRs and the full set on merge into the main branch.

### Secrets in CI: OIDC instead of long-lived keys

Long-lived cloud keys in CI settings are a frequent source of leaks. The modern way is **OIDC federation**: the CI system (GitHub Actions, GitLab CI) issues a short-lived signed token stating which repository and which branch is running the job, and the cloud exchanges it for temporary credentials of a pre-configured role (see [[cloud]] on IAM roles):

```yaml
# GitHub Actions
permissions:
  id-token: write          # allow requesting an OIDC token
  contents: read           # minimal GITHUB_TOKEN permissions
jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: arn:aws:iam::123456789012:role/ci-deploy-orders   # the role trusts only main of this repository
          aws-region: eu-central-1
```

The cloud role trusts only tokens from a specific repository and branch — even a leaked workflow file from a fork won't get access.

### Supply chain security

- **Image signing** (cosign / Sigstore) and verifying the signature at deployment via an admission policy: only images built by your CI get into the cluster.
- **SBOM** — a list of the image's components (see [[security]]), generated during the build.
- **SLSA (Supply-chain Levels for Software Artifacts)** — a framework of build security levels: from "the build is automated" to "the build is isolated, reproducible, and its provenance is signed".
- Pin third-party GitHub Actions by **commit SHA**, not by tag (a tag can be rewritten to point at malicious code). More in [[cybersecurity]].

### Progressive delivery

An evolution of canary releases (see [[devops]]) — **automated analysis** during the rollout:

```yaml
# Argo Rollouts (simplified)
strategy:
  canary:
    steps:
      - setWeight: 5                # 5% of traffic to the new version
      - analysis:                   # automated metrics check
          templates:
            - templateName: error-rate-below-1-percent
      - setWeight: 25
      - pause: { duration: 10m }
      - setWeight: 100
```

If the new version's error rate or latency is worse than the threshold, the rollout is rolled back automatically, without a human. Tools: Argo Rollouts, Flagger.

### DB migrations in the pipeline

Migrations are a separate step (a Job in Kubernetes or a pipeline stage) **before** rolling out the new code, compatible with the old version of the code (expand/contract — see [[devops]], [[database]]). Blocking migrations on large tables — with `lock_timeout` and retries (see [[dba]]).

---

## 5. Infrastructure as Code in more depth

### Structure of Terraform code

```
infra/
├── modules/                       # reusable modules
│   ├── service/                   # a "service": a queue, a bucket, an IAM role, a DNS record
│   └── postgres/
└── live/                          # specific environments
    ├── staging/
    │   ├── network/               # a separate state for each layer
    │   ├── databases/
    │   └── services/
    └── production/
        ├── network/
        ├── databases/
        └── services/
```

- **Modules** — reusable blocks with input variables and output values. A good module hides complexity and sets safe defaults (encryption on, public access off).
- **Splitting state** by environment and layer: one huge state means a slow `plan`, a large blast radius on a mistake, and locking between teams. The network changes rarely, services often; they don't need a shared state.
- **Environments as separate directories**, rather than one set of workspaces with conditionals inside: that way production code is explicitly visible and harder to change accidentally along with staging.
- **Terragrunt** — a wrapper for reducing configuration duplication across many environments and states.

### The change process

- `terraform plan` runs automatically in the PR, the result is posted in a comment, and the reviewer looks at the **plan**, not only the code (tools: Atlantis, Spacelift, Terraform Cloud, your own pipeline).
- `apply` — only from CI after merge, not from an engineer's laptop.
- **Policy as code** — automated checks of the plan: Checkov, tfsec/Trivy (typical security mistakes — a public bucket, a DB without encryption), OPA/Conftest (the company's own rules).
- **Drift detection** — a regular scheduled `plan`: a discrepancy means someone changed the infrastructure manually.

### Refactoring without recreating resources

Renaming a resource or moving it into a module looks to Terraform, by default, like "delete the old one, create a new one" — for a database that's a catastrophe. Solutions:

```hcl
moved {
  from = aws_s3_bucket.invoices
  to   = module.billing.aws_s3_bucket.invoices    # the same resource, a new address — without recreating it
}

import {
  to = aws_sqs_queue.legacy_orders                 # bring a manually created resource under management
  id = "https://sqs.eu-central-1.amazonaws.com/123456789012/legacy-orders"
}
```

Plus protection against accidental deletion of critical resources: `lifecycle { prevent_destroy = true }` and deletion protection on the cloud side (for databases).

### Configuration management: Ansible

Terraform creates resources; **Ansible** configures what's inside the machines (packages, configuration files, services) — in detail in [[sysadmin]]. In the world of containers and Kubernetes, Ansible's role shrinks (configuration is "baked" into the image), but for virtual machines, databases and network equipment it's still the standard.

**Immutable infrastructure** — instead of modifying running servers, new ones are created from a ready-made image (a VM image via Packer, or a container), and the old ones are deleted. No configuration drift and no "unique servers everyone is afraid to touch".

---

## 6. Observability in more depth

### Prometheus: the data model

A metric is a time series identified by a **name and a set of labels**:

```
http_requests_total{service="orders", method="POST", status="500"}  1027
```

**Metric types:**
- **Counter** — only increases (reset on restart): the number of requests, errors. You should look not at the value but at the **rate of growth**: `rate()`.
- **Gauge** — the current value, goes up and down: memory, queue length, number of connections.
- **Histogram** — the distribution of values across buckets: latencies, sizes. Lets you calculate percentiles **on the server side across all instances**.
- **Summary** — percentiles calculated on the client side. They **can't be aggregated** across instances (an average of percentiles isn't a percentile), so in distributed systems histograms are preferred.

**PromQL — basic queries:**

```promql
# the service's RPS over the last 5 minutes
sum(rate(http_requests_total{service="orders"}[5m]))

# the share of 5xx errors
sum(rate(http_requests_total{service="orders", status=~"5.."}[5m]))
  / sum(rate(http_requests_total{service="orders"}[5m]))

# p99 latency from a histogram, aggregated across all pods
histogram_quantile(0.99, sum by (le) (rate(http_request_duration_seconds_bucket{service="orders"}[5m])))

# pods being throttled on CPU
sum by (pod) (rate(container_cpu_cfs_throttled_periods_total[5m]))
  / sum by (pod) (rate(container_cpu_cfs_periods_total[5m])) > 0.25
```

**Cardinality is Prometheus's main problem.** Each unique combination of labels is a separate time series kept in memory. A `user_id` label, an `order_id`, a full URL with identifiers (`/orders/18273`) or the error text create millions of series and bring Prometheus down. The rule: label values come from a **small, bounded** set (method, response code, route template `/orders/{id}`). Identifiers of specific objects go into logs and traces, not metrics.

**Recording rules** — heavy queries computed in advance (for dashboards and alerts). **Long-term storage and scaling** — Thanos, Grafana Mimir, VictoriaMetrics (a single Prometheus stores data locally and is limited to one machine).

### Alertmanager

Prometheus evaluates the alert rules, and **Alertmanager** decides whom to notify and how:
- **Grouping** — 50 alerts from 50 pods of one service arrive as one notification.
- **Inhibition** — if the "data center unavailable" alert fired, don't send hundreds of alerts about the services in it.
- **Silences** — for the duration of planned maintenance.
- **Routing** — critical alerts go to the on-call engineer's phone, warnings to the work chat, by owning team.

Every alert that wakes a person up must be **actionable** (require action) and have a link to a **runbook** (instructions: what to check and what to do).

### Logs

- **Loki** — indexes only labels (service, pod, level) and stores the text itself compressed in object storage: cheap, but searching arbitrary text is slower. **Elasticsearch/OpenSearch** — a full-text index: powerful search, but more expensive to store and operate.
- The cost of logs is a frequent expense item: logging levels, sampling of debug logs, different retention periods for different kinds of logs.

### Traces

- **OpenTelemetry Collector** — an intermediary service: it receives telemetry from applications, processes it (filtering, enrichment, sampling) and sends it to storage backends. Applications aren't tied to a specific vendor.
- **Sampling** — storing traces of all requests is too expensive. **Head sampling** — the "keep or not" decision is made at the start of the request (for example, 1%): simple, but rare errors may be lost. **Tail sampling** — the decision after the trace completes: keep all slow and erroneous ones + a percentage of normal ones. More precise, but the collector has to buffer entire traces.
- **Exemplars** — a link from a point on a metric graph (for example, a latency spike) to a specific request trace that produced that spike. Connects metrics and traces.

### The Four Golden Signals

From Google's SRE book — the minimal set for any user-facing service: **Latency** (separately for successful and failed requests), **Traffic** (load), **Errors**, **Saturation** (how "full" the service is: queues, resource usage). Close to the RED method (see [[devops]]).

---

## 7. SRE practices

### SLOs and burn rate alerts

SLI, SLO and error budget are introduced in [[devops]]. How to alert on SLOs properly:

Suppose the SLO is 99.9% successful requests over 30 days. The error budget is 0.1%. **Burn rate** — how many times the current error rate exceeds the allowed one: an error rate of 1.44% with 0.1% allowed is a burn rate of 14.4, and at that pace the monthly budget will run out in ~2 days.

The recommended scheme (from the Google SRE Workbook) is **multiwindow, multi-burn-rate** alerts:

| Severity | Burn rate | Long window | Short window | What it means |
|---|---|---|---|---|
| Page the on-call | 14.4 | 1 hour | 5 minutes | 2% of the monthly budget burned in an hour |
| Page the on-call | 6 | 6 hours | 30 minutes | 5% of the budget in 6 hours |
| Ticket | 1 | 3 days | 6 hours | 10% of the budget in 3 days |

The long window provides significance (don't react to a one-second spike), the short one makes the alert "close" quickly once the problem is fixed. Such alerts fire on what really threatens the promise made to users, not on every CPU spike.

**Error budget policy**: if the budget is exhausted, the team's priority switches from new features to reliability (a freeze on risky releases). This turns the "speed versus stability" argument into a measurable rule agreed with the business in advance.

### Toil

**Toil** — manual, repetitive, automatable work that provides no lasting value and grows along with the service (manual restarts, manually creating access, manual rollouts). SRE measures its share and systematically automates it. Not all operational work is toil: analyzing a new incident isn't.

### On-call and incident management

- **An on-call rotation** with primary and secondary on-call, clear escalation, compensation for on-call duty. Load: if the on-call engineer is woken up several times a night, the problem is in the alerts or the reliability, not the engineer.
- **Runbooks** — instructions for alerts; a good runbook lets someone unfamiliar with the service act.
- **Roles in a major incident**: **Incident Commander** (coordinates, makes decisions, doesn't fix things themselves), **Operations** (fix things), **Communications** (report status to users and management), **Scribe** (keeps the timeline). Without assigned roles, ten people fix the same thing at once and get in each other's way.
- **Severity levels** (SEV1–SEV4) with predefined criteria and actions.
- **A postmortem** in the blameless format (see [[soft-skills]]) with tracked follow-up tasks.

### Fault tolerance and disaster recovery

- **RPO (Recovery Point Objective)** — how much data may be lost (in time): an RPO of 5 minutes means that after a disaster you can lose at most the last 5 minutes of writes. It determines the frequency of backups and the type of replication.
- **RTO (Recovery Time Objective)** — how quickly service must be restored. It determines whether you need a hot standby or can restore from a backup.
- **DR (Disaster Recovery) strategies** in increasing order of cost: backups in another region (recovery in hours) → pilot light (a minimal copy of the infrastructure in another region, with data replicated) → warm standby (a scaled-down running copy) → active-active (both regions serve traffic — the most expensive and complex because of data consistency, see [[system-architecture]]).
- **DR drills** — regularly actually fail over to the standby. A recovery plan that has never been executed doesn't work.

### Chaos engineering

Deliberately injecting failures under controlled conditions to check that the system survives them: kill a random pod, add network latency to the DB, "turn off" an availability zone. Start with staging and **game days** (planned drills with the team), not with production. The goal is to find weak spots before a real outage does. Tools: Chaos Mesh, LitmusChaos, AWS Fault Injection Service.

### Capacity planning

Forecasting the growth of load and resources: current utilization + the trend + headroom for peaks and for the failure of one zone (with three zones, each must be able to handle ~50% of the load to survive losing one). Load tests (see [[testing]]) give the real capacity of one instance. Little's law and queueing theory — in [[system-architecture]].

---

## 8. Platform engineering

When there are many teams, each starts inventing its own pipelines, monitoring and deployment methods. A platform team builds an **internal product** for developers:
- Service templates (create a new service with everything it needs with one command).
- A unified CI/CD, a unified Helm chart, standard dashboards and alerts out of the box.
- Self-service: get a database, a queue, a bucket via a PR or a portal, not via a ticket and a week of waiting.
- **A developer portal** (Backstage) — a catalog of services, owners, documentation and templates.

The key difference from "a department that does everything for everyone": the platform is a product with users (developers). Its success is measured by how quickly and safely teams deliver changes, not by the number of tools created. For measurement, the **DORA metrics** are used: deployment frequency, lead time from commit to production, change failure rate, time to restore service after a failure.

## 9. FinOps — cost management

- **Visibility**: cost by service and team (tags and labels, see [[cloud]]; in Kubernetes — Kubecost/OpenCost for allocating node costs to pods).
- **Rightsizing** — pod requests and machine types based on real consumption; the biggest losses are inflated requests and idle environments.
- **Pricing models**: on-demand, reservations and savings plans (a discount for a 1–3 year commitment for a stable baseline load), spot (for interruptible workloads).
- **Scheduled shutdown** of dev/staging environments at night and on weekends.
- **The cost of data**: cross-zone and egress traffic, storing logs and metrics, snapshots (see [[cloud]]).
- Cost is as much a metric of an engineering decision as latency and reliability: a Senior can calculate how much a proposed architecture costs.

---

## Interview questions

**Middle:**
1. How does a container differ from a virtual machine? Which kernel mechanisms are used?
2. A pod is in CrashLoopBackOff — what do you do, step by step? And if it's Pending?
3. How do requests and limits differ? What happens when the memory limit and the CPU limit are exceeded?
4. Liveness and readiness — what's the difference, and why shouldn't liveness check the DB?
5. How does a rolling update work, and what guarantees zero downtime?
6. Why is the `latest` tag a bad practice?
7. How do you pass secrets to an application in Kubernetes, and why isn't an ordinary Secret protected enough?
8. What is state in Terraform, and why is it stored remotely with locking?
9. Counter or gauge for the number of active connections? How do you calculate p99 latency across all pods?
10. Why can't you use `user_id` as a Prometheus label?

**Senior:**
1. A service periodically shows high p99 latency while the node's average CPU load is low. Hypotheses and how to test them.
2. How do you ensure zero downtime during a deployment, taking into account the race of removing a pod from Endpoints?
3. Design CI/CD for 50 services in a monorepo. How do you ensure supply chain security?
4. How would you build SLO-based alerting so as not to wake the on-call over trifles and not miss real problems?
5. How would you organize Terraform for several teams and environments? How do you avoid deleting the production database during a refactoring?
6. RPO of 1 minute, RTO of 15 minutes for the main DB. What architecture, and how much does it cost?
7. Cloud spending grew by 40% over a quarter. Your investigation plan.
8. How would you introduce GitOps in a company that currently deploys manually? Where would you start, and how would you convince the teams?

## Practical assignments

1. Bring up a local cluster (kind or k3d) and deploy the FastAPI service from [[practice]] with Postgres, Redis, Ingress, HPA and PDB.
2. Set up a correct graceful shutdown and verify with a load test (k6/Locust) that there's not a single error during a rolling update.
3. Build an observability stack: Prometheus + Grafana + Loki + Tempo via the OpenTelemetry Collector; build a dashboard for the four golden signals and SLO alerts with burn rate.
4. Describe the infrastructure in Terraform (network, managed Postgres, bucket, queue) with modules, remote state and Checkov checks in CI.
5. Set up GitOps with Argo CD: two environments, version promotion via PR, automatic drift rollback.
6. Set up a canary release with Argo Rollouts and automatic rollback based on the error rate; deliberately roll out a "broken" version.
7. Run a game day: kill a node, restrict the network to the DB, fill up the disk — and describe what went wrong.

## Learning order

1. Linux and networking at an administrator's level ([[sysadmin]], [[networking]]).
2. Containers from the inside and Docker.
3. Kubernetes: first as a user (deployment, debugging), then architecture and operations.
4. CI/CD and GitOps.
5. Terraform and the cloud ([[cloud]]).
6. Observability: Prometheus, logs, traces.
7. SRE practices: SLOs, incidents, DR.
8. Platform security ([[cybersecurity]]) and cost.

Reading: "Site Reliability Engineering" and "The Site Reliability Workbook" (Google, freely available online), "Kubernetes in Action", "Terraform: Up & Running", "Accelerate" (on the DORA metrics).
