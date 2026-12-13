# Cloud Infrastructure

Most backend services today run in the cloud, and Middle job postings often mention "experience with AWS / GCP / Yandex Cloud". You don't need to be a DevOps engineer for this, but you do need to understand the basic services your application runs on, be able to work with them from code, and avoid typical expensive and dangerous mistakes. The examples below use **AWS** (the most widespread and best documented); at the end there is a mapping table for GCP and Yandex Cloud services: the concepts are almost identical across providers. Each term is explained in parentheses at first use.

## Basic concepts

### Regions and availability zones

- **Region** — the geographic location of a group of data centers (`eu-central-1` — Frankfurt). By default, data doesn't leave the region; the choice of region affects latency for users and data residency law requirements.
- **Availability Zone (AZ)** — an isolated data center (or group of them) within a region, with independent power and networking. The failure of one AZ should not affect the others.

A practical rule: a production service is deployed in **at least two AZs** (application instances, DB replica) to survive the failure of one data center.

### Service models

- **IaaS (Infrastructure as a Service)** — you rent virtual machines, networks, disks; the OS and everything above is your concern.
- **PaaS / managed services** — the provider manages the platform: managed PostgreSQL does backups, updates, failover itself.
- **Serverless** — you provide only the function code; the provider runs it on events and scales it; you pay for actual execution.

### Shared Responsibility Model

The provider is responsible for security **of the cloud** (physical data centers, hypervisors, network); you are responsible for security **in the cloud**: access rights, open ports, public exposure of storage, OS updates on your virtual machines, data encryption. Most high-profile cloud leaks are not hacks of the provider but a publicly open bucket or a leaked access key.

---

## IAM (Identity and Access Management)

The central service: **who** (user, service) can do **what** (action) with **which** (resource).

- **User** — a person or (an outdated approach) an application with long-lived keys.
- **Role** — a set of permissions that is **temporarily assumed** (assume role) by a service or a person. An application on a virtual machine / in a container / in a function gets permissions through a role — **without long-lived keys in code or configuration**: the SDK automatically obtains temporary credentials that refresh themselves.
- **Policy** — a JSON document with permissions:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject"],
      "Resource": "arn:aws:s3:::orders-invoices/*"
    }
  ]
}
```

Here the service can only read and write objects in **one** specific bucket — and nothing else (the principle of least privilege, see [[security]]). `"Action": "*"` and `"Resource": "*"` in production policies are a red flag.

**ARN (Amazon Resource Name)** — the unique identifier of any AWS resource (`arn:aws:s3:::orders-invoices`).

**Dangers you need to know about:**
- Long-lived access keys (access key + secret key) in code, a `.env` in the repository, a Docker image — a frequent cause of compromise: a stolen key is used, for example, for cryptocurrency mining on your bill (see [[security]] on secrets).
- **Instance Metadata Service** — an internal address (`169.254.169.254`) from which a virtual machine obtains its role's temporary credentials. Through an SSRF vulnerability (see [[security]]), an attacker can make the application request them. The protection in AWS is **IMDSv2**: access to metadata requires first obtaining a token via a `PUT` request with a special header, which an ordinary SSRF vulnerability can't do. It must be enabled.

---

## Compute

### Virtual machines — EC2

**EC2 (Elastic Compute Cloud)** — virtual servers. The instance type determines the CPU/memory ratio (families "general purpose", "compute optimized", "memory optimized"). **Auto Scaling Group** — a group of identical machines whose number changes automatically based on metrics (analogous to HPA in Kubernetes, see [[devops]]). **Spot instances** — spare capacity at a discount of up to ~90%, but the provider can reclaim them with short notice — suitable for background task workers that survive interruption (idempotent tasks, see [[distributed-systems]]).

### Containers — ECS / Fargate / EKS

- **ECS (Elastic Container Service)** — AWS's own container orchestrator, simpler than Kubernetes.
- **Fargate** — a mode for running containers without managing servers: you specify the container's CPU/memory; the machines are the provider's concern.
- **EKS (Elastic Kubernetes Service)** — managed Kubernetes (see [[devops]]): the provider manages the control plane (the cluster's management components).

### Serverless — Lambda

```python
# handler.py — the function is invoked by an event (HTTP request via API Gateway, a message from a queue, a file upload to S3)
def handler(event, context):
    order_id = event["detail"]["order_id"]
    ...
    return {"statusCode": 200}
```

Things you need to know:
- **Cold start** — the first invocation after idle time requires bringing up the environment and importing the code: hundreds of milliseconds to seconds. Heavy imports (pandas, large SDKs) increase it.
- **Limits**: maximum execution time — 15 minutes; limited memory; no persistent local state between invocations.
- **DB connections**: each concurrently running function instance opens its own connection. A burst to 1,000 concurrent invocations means 1,000 connections to PostgreSQL, exceeding `max_connections` (see [[database]]). The solution is **RDS Proxy** (a managed connection pool, analogous to PgBouncer) or limiting the function's concurrency.
- Well suited to event-driven processing with uneven load (processing uploaded files, webhooks, periodic tasks); poorly suited to constant high load (more expensive than containers) and latency-sensitive tasks.

---

## Network: VPC

**VPC (Virtual Private Cloud)** — your isolated virtual network inside the cloud.

```
VPC 10.0.0.0/16
├── Public subnet  10.0.1.0/24 (AZ-a)   ← load balancer, NAT Gateway
├── Public subnet  10.0.2.0/24 (AZ-b)
├── Private subnet 10.0.11.0/24 (AZ-a)  ← application containers
├── Private subnet 10.0.12.0/24 (AZ-b)
├── Private subnet 10.0.21.0/24 (AZ-a)  ← database (no internet access at all)
└── Private subnet 10.0.22.0/24 (AZ-b)
```

- **Subnet** — an address range within the VPC, bound to one AZ. The notation `10.0.1.0/24` is CIDR (see [[networking]]).
- **Public subnet** — has a route to the internet through an **Internet Gateway**. **Private subnet** — no direct access from the internet; outbound access (for example, to an external payment API) goes through a **NAT Gateway** (translates addresses so that outbound connections are possible but inbound ones from outside are not).
- **Security Group** — a firewall at the level of an individual resource, **stateful** (if an outbound connection is allowed, the response to it is let through automatically). A good practice is to allow access not by IP ranges but by **another security group**: "only the `app` group may connect to the DB on port 5432".
- **Network ACL** — a stateless filter at the subnet level (usually used less often, as an additional layer).

A typical layout: internet → load balancer in a public subnet → application in a private one → DB in a private subnet, open only to the application. **A DB with a public IP address and an open port 5432 is one of the most common and dangerous mistakes.**

### Load balancers and DNS

- **ALB (Application Load Balancer)** — an L7 (HTTP) load balancer: routing by path and headers, TLS termination, health checks (see [[devops]], [[networking]]).
- **NLB (Network Load Balancer)** — L4 (TCP/UDP): faster, for non-HTTP protocols and extreme load.
- **Route 53** — AWS's DNS service (see [[networking]]).

---

## Storage

### S3 — object storage

**S3 (Simple Storage Service)** — storage of **objects** (file + metadata) addressed by a key within a **bucket** (a top-level container with a globally unique name). It is **not a file system**: there are no real directories (`invoices/2026/11/a.pdf` is just a key with slashes), and you can't append to the end of a file — only overwrite the whole object.

- Durability — 99.999999999% ("eleven nines"): data is replicated across several AZs.
- **Storage classes** — standard, infrequent access, archive (Glacier — very cheap to store, slow and costly to retrieve). **Lifecycle rules** automatically move old objects to cheaper classes or delete them.
- **Versioning** — storing all versions of an object; protects against accidental overwriting and deletion.
- **Block Public Access** — must be enabled: public buckets are the main source of data leaks from the cloud.

**Presigned URL** — a temporary link for uploading or downloading a specific object without giving the client credentials. It lets the client upload files **directly to S3**, bypassing your backend — without loading it with the traffic of large files:

```python
import boto3

s3 = boto3.client("s3")  # credentials are taken from the role automatically, not from code

def get_upload_url(user_id: int) -> dict:
    key = f"avatars/{user_id}/{uuid.uuid4()}.png"            # we generate the name ourselves, see [[security]] on file uploads
    return s3.generate_presigned_post(
        Bucket="app-uploads",
        Key=key,
        Conditions=[["content-length-range", 0, 5 * 1024 * 1024]],  # size limit — up to 5 MB
        ExpiresIn=300,                                               # the link is valid for 5 minutes
    )

def get_download_url(key: str) -> str:
    return s3.generate_presigned_url("get_object", Params={"Bucket": "app-uploads", "Key": key}, ExpiresIn=600)
```

`boto3` is synchronous — in async code (see [[fastapi]]) use `aioboto3`/`aiobotocore` or move the calls into a thread (`asyncio.to_thread`, see [[python]]).

### Block and file storage

- **EBS (Elastic Block Store)** — a network disk for a virtual machine (like a hard drive, bound to one AZ).
- **EFS** — a network file system that can be mounted on several machines simultaneously.

For an application in containers, the local disk is temporary (see [[devops]] on container ephemerality): user files are stored in S3, not on disk.

---

## Databases

- **RDS (Relational Database Service)** — managed PostgreSQL/MySQL: automatic backups, PITR (see [[database]]), updates, monitoring. **Aurora** — an AWS DB compatible with PostgreSQL/MySQL, with its own distributed storage and fast replica creation.
- **Multi-AZ vs read replica — a frequent confusion:**
  - **Multi-AZ** — a synchronous copy in another AZ **for fault tolerance**: when the primary DB fails, an automatic switchover (failover) happens within tens of seconds to a couple of minutes. In the classic variant, this copy doesn't serve read queries.
  - **Read replica** — an asynchronous copy **for scaling reads** (see [[database]] on replication lag).
- **ElastiCache** — managed Redis/Memcached (see [[database]]).
- **DynamoDB** — AWS's managed key-value/document store with practically unlimited scaling. The key concept is the **partition key**: data is distributed by it, and queries are efficient only by key. The table schema is designed **from the queries** (which queries there will be), not from entities as in a relational DB.

In practice: a managed DB is almost always better than PostgreSQL installed manually on a virtual machine: backups, failover, updates and monitoring are already in place. You pay with money rather than engineers' time and risks.

---

## Queues and events

### SQS — message queue

**SQS (Simple Queue Service)** — a managed queue (see [[distributed-systems]] on queues):

```python
sqs = boto3.client("sqs")

sqs.send_message(QueueUrl=QUEUE_URL, MessageBody=json.dumps({"order_id": 42}))

while True:
    resp = sqs.receive_message(QueueUrl=QUEUE_URL, MaxNumberOfMessages=10, WaitTimeSeconds=20)  # long polling
    for msg in resp.get("Messages", []):
        process(json.loads(msg["Body"]))                                 # processing must be idempotent
        sqs.delete_message(QueueUrl=QUEUE_URL, ReceiptHandle=msg["ReceiptHandle"])  # delete = acknowledge processing
```

- **Standard queue** — at-least-once delivery, ordering not guaranteed, practically unlimited throughput.
- **FIFO queue** — strict ordering within a **message group** (`MessageGroupId`, analogous to a partition key in Kafka, see [[distributed-systems]]) and deduplication within a 5-minute window; throughput is limited.
- **Visibility timeout** — after being received, a message is hidden from other consumers for a given time; if it isn't deleted within that time, it becomes visible again and will be processed again. The same mechanism and the same trap as Celery with a Redis broker (see [[distributed-systems]]): the timeout must be greater than the maximum processing time.
- **DLQ** — after N failed receives, a message is automatically moved to a separate queue (redrive policy).
- **Long polling** (`WaitTimeSeconds=20`) — wait for messages for up to 20 seconds instead of constantly polling an empty queue (every SQS request costs money).

### SNS, EventBridge, Kinesis / MSK

- **SNS (Simple Notification Service)** — Pub/Sub: one message is delivered to all subscribers. The classic combination **SNS → several SQS** (fan-out): each subscriber service gets its own queue and processes events at its own pace.
- **EventBridge** — an event bus with rule-based routing (by event content) and a scheduler.
- **Kinesis / MSK (Managed Streaming for Kafka)** — stream processing; MSK is managed Kafka.

---

## Secrets and encryption

- **Secrets Manager / Parameter Store** — storing secrets (DB passwords, API keys) with access control via IAM, auditing and automatic rotation (see [[security]]). The application obtains the secret at startup through its role, not from a `.env` in the image.
- **KMS (Key Management Service)** — managing encryption keys. **Envelope encryption** is used: data is encrypted with a separate data key, and the data key itself is encrypted with a KMS master key that never leaves KMS. Most services (S3, RDS, EBS) enable "at rest" encryption via KMS with a single setting.

## Observability

- **CloudWatch** — AWS logs, metrics, alerts (alarms) and dashboards. Metrics of managed services (RDS CPU and connections, SQS queue length, load balancer errors) appear in it automatically.
- **X-Ray** — distributed tracing (see [[devops]]); with OpenTelemetry you can export traces both to it and to third-party systems.

---

## Infrastructure as Code

Creating production resources by clicking in the web console (ClickOps) is bad practice: no change history, no review, no reproducibility, and it's easy to forget what was created and why. Infrastructure is described in code:

```hcl
# Terraform: a queue with a DLQ
resource "aws_sqs_queue" "orders_dlq" {
  name = "orders-dlq"
}

resource "aws_sqs_queue" "orders" {
  name                       = "orders"
  visibility_timeout_seconds = 120
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.orders_dlq.arn
    maxReceiveCount     = 5          # after 5 failed receives — to the DLQ
  })
}
```

```bash
terraform plan    # show what will change — reviewed like a code diff
terraform apply   # apply
```

- **Terraform / OpenTofu** — the most widespread tool, works with any cloud. Alternatives: CloudFormation/CDK (AWS only), Pulumi (infrastructure in ordinary programming languages, including Python).
- **State** — Terraform stores the mapping "description in code ↔ real resources" in a state file. It is stored remotely (for example, in S3) with **locking** against simultaneous changes by two people, and it may contain secrets — access to it is restricted.
- Infrastructure changes go through PRs and code review (see [[git]]), just like application code.

A Middle usually doesn't write all the infrastructure from scratch, but should be able to read their service's Terraform code and add, for example, a new queue or bucket.

## Cost

The cloud can easily turn into an unexpectedly large bill. What to know:
- **Egress traffic** — transferring data **out of** the cloud to the internet (and between regions, sometimes between AZs) costs money; ingress is usually free. Serve large files to users through a CDN, not directly from the application.
- **NAT Gateway** charges for every gigabyte of traffic: a service in a private subnet that downloads a lot of data from the internet or from S3 via NAT can be unexpectedly expensive (for S3, a VPC endpoint is used — direct access to S3 from inside the VPC, bypassing NAT).
- **Forgotten resources**: test environments, old disk snapshots, unused IP addresses keep being billed.
- **Tags** on resources (`service=orders`, `env=prod`, `owner=team-billing`) — to understand who spends money on what.
- **Budgets and spending alerts** — to learn about a problem (a leaked key, an infinite loop of Lambda invocations) the same day, not at the end of the month.

## Local development and tests

- **LocalStack** — an emulator of AWS services (S3, SQS, SNS, DynamoDB, Lambda...) in a Docker container — for local development and integration tests (like Testcontainers for a DB, see [[testing]]).
- **moto** — a Python library that replaces `boto3` calls with an in-memory emulation for unit/integration tests.

```python
from moto import mock_aws

@mock_aws
def test_upload_invoice():
    s3 = boto3.client("s3", region_name="eu-central-1")
    s3.create_bucket(Bucket="invoices", CreateBucketConfiguration={"LocationConstraint": "eu-central-1"})
    upload_invoice(order_id=42)  # the code under test works with an in-memory "S3"
    assert s3.get_object(Bucket="invoices", Key="42.pdf")["ContentLength"] > 0
```

---

## Service mapping across clouds

| Purpose | AWS | Google Cloud | Yandex Cloud |
|---|---|---|---|
| Virtual machines | EC2 | Compute Engine | Compute Cloud |
| Managed Kubernetes | EKS | GKE | Managed Service for Kubernetes |
| Serverless functions | Lambda | Cloud Run functions | Cloud Functions |
| Serverless containers | Fargate / App Runner | Cloud Run | Serverless Containers |
| Object storage | S3 | Cloud Storage | Object Storage (S3-compatible API) |
| Managed PostgreSQL | RDS / Aurora | Cloud SQL / AlloyDB | Managed Service for PostgreSQL |
| Managed Redis | ElastiCache | Memorystore | Managed Service for Valkey/Redis |
| Message queue | SQS | Pub/Sub, Cloud Tasks | Message Queue (SQS-compatible API) |
| Managed Kafka | MSK | Managed Service for Apache Kafka | Managed Service for Apache Kafka |
| Secrets | Secrets Manager | Secret Manager | Lockbox |
| Encryption keys | KMS | Cloud KMS | Key Management Service |
| Monitoring | CloudWatch | Cloud Monitoring / Logging | Monitoring / Cloud Logging |
| DNS | Route 53 | Cloud DNS | Cloud DNS |
| Access management | IAM | IAM | IAM |

A practical bonus: S3-compatible storage (Yandex Object Storage, MinIO) and SQS-compatible queues work with the same `boto3` — just specify the provider's `endpoint_url`.

## What a Middle really needs from this

- Understand **where and how** your service runs: in which subnets, behind which load balancer, with which IAM role, where it writes logs.
- Be able to work with S3 and queues from code, correctly (through roles, without keys in code).
- Know the typical dangerous mistakes: public buckets, a DB in a public subnet, keys in the repository, `"*"` in IAM policies.
- Understand how managed services behave on failures (RDS failover, SQS redeliveries) — and write code that survives it (see [[distributed-systems]]).
- Be able to read and slightly modify your service's Terraform.
- Keep in mind the cost of the decisions you make.

A good way to get practice is to deploy a pet project (for example, from [[practice]]) on the free or trial tier of any cloud: the application in a container, managed PostgreSQL, S3 for files, a queue for background tasks, all described in Terraform.
