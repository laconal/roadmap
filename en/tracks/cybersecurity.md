# Cybersecurity — Middle–Senior Level

A file for those who want to work in security professionally: protect applications and infrastructure, find vulnerabilities, detect attacks and respond to incidents. The basic vulnerabilities of web applications from a backend developer's point of view (injections, XSS, CSRF, SSRF, access control, secrets, headers) are in [[security]]: here it's assumed they're familiar. Related topics: cloud security — [[cloud]], Kubernetes and CI/CD — [[devops-sre]], the OS — [[sysadmin]], DBs — [[dba]], architecture — [[system-architecture]]. Each term is explained in parentheses at first use.

**Important note on ethics and the law**: any offensive techniques from this file are applied **only** to systems whose owner has given explicit written permission to test them (a pentest contract, a bug bounty program and its rules, your own lab, a CTF). Unauthorized access to other people's systems is a criminal offense in most countries, regardless of intent.

## Areas of cybersecurity

| Area | What it does |
|---|---|
| **AppSec** (Application Security) | application security: code and architecture review, threat modeling, scanners in CI, developer training |
| **Cloud / Infrastructure Security** | security of the cloud, networks, Kubernetes, IAM, hardening |
| **SecOps / SOC** (Security Operations Center, the "blue team") | monitoring, attack detection, incident response |
| **Pentest / Red Team** | penetration testing, imitating real attackers |
| **GRC** (Governance, Risk, Compliance) | policies, risk management, compliance with standards and audit |
| **DevSecOps / Product Security** | building security into the development process and the platform |

For someone with backend or DevOps experience, the natural entry points are **AppSec**, **Cloud Security** and **DevSecOps**: development experience is the main advantage there.

### Middle vs Senior

| Area | Middle | Senior |
|---|---|---|
| Vulnerabilities | finds and explains typical vulnerabilities, proposes fixes | finds complex ones (logical flaws, chains of vulnerabilities), assesses the real risk and priority |
| Architecture | checks the security of specific changes | conducts threat modeling of systems, sets architectural requirements |
| Tools | configures and maintains scanners, triages their results | builds the security program: what is checked, where and how, how to reduce false positives |
| Incidents | takes part in investigations | leads the response, makes containment decisions, communicates with management |
| Influence | works with individual teams | changes the company's processes and culture, balances risk and business speed |

---

## 1. Foundations

### Core concepts

- **The CIA triad** — the three properties security protects: **Confidentiality** (data is accessible only to those who should have it), **Integrity** (data isn't changed unnoticed), **Availability** (the system and data are available when needed).
- **Asset** — something of value: customer data, money, reputation, service availability.
- **Threat** — a potential event capable of harming an asset (theft of the customer database).
- **Vulnerability** — a weakness through which a threat can be realized (an SQL injection).
- **Risk** — a combination of likelihood and impact: `risk ≈ likelihood × impact`. The goal of security isn't to eliminate all vulnerabilities (impossible) but to **reduce risk to an acceptable level** at a reasonable cost.
- **Attack surface** — all the points through which an attack can be attempted: open ports, API endpoints, forms, dependencies, employees, integrations. Reducing the attack surface is one of the most effective measures (turning off something unnecessary doesn't mean protecting it, it means removing it).

### Principles

- **Defense in depth** and **zero trust** — see [[system-architecture]].
- **Least privilege** — see [[security]].
- **Secure by default** — the secure configuration should be the default configuration; insecure behavior requires an explicit action.
- **Fail securely** — on an error, the system denies access rather than granting it (the authorization service is unavailable → deny, not allow).
- **Don't rely on secrecy of design** (security through obscurity) — a non-standard port or a hidden URL isn't protection; protection must work even if the attacker knows how the system is built.

---

## 2. Cryptography for engineers

The goal isn't to invent algorithms (never write your own cryptography) but to **choose and apply** ready-made ones **correctly**.

### What to use for what

| Task | Tool | Examples |
|---|---|---|
| Encrypt data with a shared key | symmetric **authenticated** encryption | AES-256-GCM, ChaCha20-Poly1305 |
| Encrypt for a recipient / exchange keys | asymmetric cryptography | ECDH (X25519), RSA-OAEP |
| Prove authorship, integrity (anyone can verify) | digital signature | Ed25519, ECDSA, RSA-PSS |
| Verify integrity and authenticity with a shared secret | MAC (Message Authentication Code) | HMAC-SHA256 |
| A fingerprint of data, a checksum | cryptographic hash | SHA-256, SHA-3, BLAKE2 |
| Store passwords | a slow password hashing function (KDF) | Argon2id, bcrypt, scrypt |
| Random tokens, keys | a cryptographically secure generator | `secrets` in Python, `/dev/urandom` |

### Key distinctions

- **Hash ≠ encryption**: a hash is irreversible and has no key. "We encrypted passwords with SHA-256" is a wrong formulation and a wrong approach (a fast hash can be brute-forced at billions of guesses per second on a GPU; you need Argon2/bcrypt — see [[fastapi]]).
- **MAC vs signature**: an HMAC is verified by someone who has **the same** secret (both sides can create the MAC); a signature can be created only by the owner of the **private** key, while anyone with the public key can verify it. Webhooks are usually signed with HMAC (a shared secret), JWTs from an external provider — with an asymmetric signature (see [[api]]).
- **Authenticated encryption (AEAD)** — encryption that simultaneously guarantees confidentiality **and** integrity: a modified ciphertext won't decrypt, rather than turning into "garbage" the application will try to process. Ordinary encryption without authentication (AES-CBC without a MAC) is vulnerable to ciphertext modification attacks.

### Correct usage in Python

```python
import os
import secrets
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature

# --- random values for security: only secrets, NOT random ---
api_token = secrets.token_urlsafe(32)        # random is predictable: the generator state can be recovered from a few outputs

# --- symmetric authenticated encryption ---
key = AESGCM.generate_key(bit_length=256)    # store it in KMS / Vault, not next to the data
aesgcm = AESGCM(key)
nonce = os.urandom(12)                        # UNIQUE for each encryption with this key
ciphertext = aesgcm.encrypt(nonce, b"passport: 4500 123456", b"user:42")  # the last argument is associated data (AAD)
plaintext = aesgcm.decrypt(nonce, ciphertext, b"user:42")  # tampering with the ciphertext or AAD → an InvalidTag exception

# --- digital signature ---
private_key = Ed25519PrivateKey.generate()
signature = private_key.sign(b"release-1.4.2.tar.gz digest")
try:
    private_key.public_key().verify(signature, b"release-1.4.2.tar.gz digest")
except InvalidSignature:
    ...
```

**AAD (Associated Data)** — data that isn't encrypted but is protected against tampering together with the ciphertext. In the example above, the passport ciphertext is bound to `user:42`, and an attacker with access to the DB can't "move" the encrypted field into another user's record.

### Typical mistakes

- **Reusing a nonce in AES-GCM** with the same key is a catastrophe: it reveals the XOR of the plaintexts and allows forging messages. The nonce is random (96 bits) or a counter, but never repeated.
- **ECB mode** — identical plaintext blocks produce identical ciphertext blocks (the outlines are visible in an encrypted image). Don't use it.
- **A key in code or next to the data** — encryption becomes pointless. Keys belong in KMS/Vault, with **envelope encryption** (see [[cloud]]) and rotation.
- **Comparing MACs/tokens with `==`** — a timing attack (see [[security]]): use `hmac.compare_digest`.
- **Disabling TLS certificate verification** (see [[networking]]).
- **Homemade schemes** ("XOR with a key", "base64 as encryption", a self-written protocol) — always worse than standard ones and almost always breakable.

### TLS and PKI

- **Forward secrecy** — key exchange via ephemeral (one-time) ECDHE: even if the server's private key is stolen in the future, previously recorded traffic can't be decrypted. Always on in TLS 1.3.
- **PKI (Public Key Infrastructure)** — certificate authorities, chains of trust, certificate revocation (see [[networking]]). A company's internal PKI issues certificates for mTLS between services (see [[system-architecture]] on zero trust); short-lived certificates (hours to days) with automatic reissuance are simpler and more reliable than revocation.
- **Post-quantum cryptography** — algorithms resistant to future quantum computers. NIST standardized them in 2024 (ML-KEM for key exchange, ML-DSA for signatures), and browsers already use hybrid key exchange (classic X25519 + ML-KEM) in TLS. The "harvest now, decrypt later" threat makes the transition relevant for long-lived secrets today.

---

## 3. Threat modeling

A systematic search for **what can go wrong**, at the design stage — when fixing it is cheapest. Four questions (per Adam Shostack): What are we working on? What can go wrong? What are we going to do about it? Did we do a good job?

### Step 1: a data flow diagram with trust boundaries

```
                 trust boundary: internet | our network
 [Client] ──HTTPS──▶ [API Gateway] ──▶ [Billing API] ──▶ (Billing DB)
                                            │
[Payment provider] ──webhooks──▶────────────┘
                                            │
                                            ▼
                                     [Event Bus] ──▶ [Notification Service]
```

A **trust boundary** is a place where data passes between zones with different levels of trust (internet → your network, service → DB, your code → a third-party provider). Most threats are concentrated at trust boundaries.

### Step 2: STRIDE — threat categories for each element

| Threat | Property violated | Example for the subscription system (see [[practice]]) | Protection |
|---|---|---|---|
| **S**poofing (impersonation) | authentication | a forged "payment succeeded" webhook | HMAC verification of the webhook signature |
| **T**ampering (modifying data) | integrity | the client changes `amount` in the request | the price is taken from the server, not from the client |
| **R**epudiation (denying authorship) | non-repudiation | "I didn't cancel the subscription" | an audit log of actions |
| **I**nformation disclosure | confidentiality | other people's invoices by guessing `invoice_id` (IDOR) | checking resource ownership |
| **D**enial of service | availability | bots creating subscriptions en masse | rate limiting, CAPTCHA, limits |
| **E**levation of privilege | authorization | an ordinary user calls the admin refund endpoint | permission checks on every endpoint |

### Step 3: prioritization and actions

For each threat: assess the risk (likelihood × impact), decide — **mitigate**, **accept** (with an explicit decision by the responsible person), **transfer** (insurance, a vendor) or **avoid** (don't build the functionality). The result is backlog tasks and tests.

When to do it: when designing a new system, and on a significant change (a new integration, a new trust boundary, new sensitive data). A lightweight format is a 1-hour discussion with the team over the diagram, not a multi-week document.

Additional methods: **attack trees** (the attacker's goal at the root, the ways to achieve it as branches), **LINDDUN** (privacy threats), **PASTA** (a risk-centric methodology).

---

## 4. An application security (AppSec) program

### Secure SDLC — security at every stage of development

| Stage | Activities |
|---|---|
| Requirements | security and privacy requirements, data classification |
| Design | threat modeling, architecture review |
| Development | secure libraries and templates (secure by default), training, pre-commit with secret scanning (see [[git]]) |
| Verification | SAST, SCA, scanning of secrets and IaC in CI; DAST; security-focused code review |
| Release | artifact signing, configuration checks, a pentest for significant changes |
| Operations | monitoring, vulnerability management, bug bounty, incident response |

### Automated checking tools

- **SAST (Static Application Security Testing)** — analysis of source code without running it: **Semgrep** (rules that look like code; easy to write your own), **Bandit** (Python), **CodeQL**. Finds dangerous patterns: f-strings in SQL, `pickle.loads`, `subprocess(..., shell=True)` with user input.

```yaml
# a custom Semgrep rule: forbid raw SQL via an f-string
rules:
  - id: sqlalchemy-text-fstring
    pattern: sqlalchemy.text(f"...")
    message: "SQL via an f-string — injection risk. Use :name parameters"
    languages: [python]
    severity: ERROR
```

- **SCA (Software Composition Analysis)** — known vulnerabilities in dependencies: `pip-audit`, Dependabot, Snyk, Trivy (see [[security]]).
- **Secret scanning** — gitleaks, trufflehog: in PRs, in the repository history, in images.
- **IaC and configuration scanning** — Checkov, Trivy, kube-score (see [[devops-sre]]).
- **DAST (Dynamic Application Security Testing)** — testing a running application "from the outside": **OWASP ZAP**, Burp Suite (scanner), Nuclei (templates for checking known problems).

**The main problem with scanners is noise.** Hundreds of false or irrelevant findings lead developers to stop looking at the results. A Senior AppSec engineer tunes the tools: disables irrelevant rules, writes precise custom ones, blocks the build only on high-precision rules, and sends the rest for triage.

### Vulnerability management

- **CVSS (Common Vulnerability Scoring System)** — a score of a vulnerability's technical severity from 0 to 10 (the current version is 4.0). It doesn't take your context into account: a critical CVSS score in a library whose affected function you never call may pose no risk.
- **EPSS (Exploit Prediction Scoring System)** — the probability that a vulnerability will be exploited in real attacks in the next 30 days.
- **CISA KEV (Known Exploited Vulnerabilities)** — a catalog of vulnerabilities that are **already** being exploited in real attacks. These come first.
- **Priority = severity × likelihood of exploitation × context** (whether the vulnerable component is reachable from the internet, whether it affects sensitive data, whether there are compensating controls).
- **Remediation SLAs** by level (for example, critical and exploited — 7 days, high — 30, medium — 90) and tracking compliance with them.

### Security champions

Employees in product teams who are interested in security and whom the AppSec team trains and supports. They scale security: in a company with 300 developers and three AppSec engineers, it's otherwise impossible to take part in every decision.

---

## 5. Attacks on web applications and APIs — in more depth

The basic vulnerabilities are in [[security]]. Here — more complex classes that a Middle/Senior is expected to know.

### OWASP API Security Top 10 (2023)

A separate list for APIs, because their problems differ from those of classic web applications:

1. **Broken Object Level Authorization (BOLA)** — missing access checks for a specific object (the same as IDOR, see [[security]]). The most common API vulnerability.
2. **Broken Authentication** — weak authentication: unlimited password guessing, weak tokens, mistakes in JWT verification.
3. **Broken Object Property Level Authorization** — access to individual **fields**: the API returns extra fields (`password_hash`, internal flags) or allows changing fields that must not be changed (mass assignment, see [[security]]).
4. **Unrestricted Resource Consumption** — no limits on request size, number of items, frequency (DoS, huge cloud bills, SMS sent at your expense).
5. **Broken Function Level Authorization (BFLA)** — an ordinary user can call an administrative **function** (`POST /admin/users/42/role`).
6. **Unrestricted Access to Sensitive Business Flows** — automating a business process to cause harm: bots buying up all the tickets, mass registration to collect bonuses.
7. **Server Side Request Forgery (SSRF)** — see [[security]].
8. **Security Misconfiguration** — debug mode, verbose errors, unnecessary HTTP methods, incorrect CORS (see [[api]]).
9. **Improper Inventory Management** — forgotten old API versions (`/api/v1`, without the new security checks), test environments with real data.
10. **Unsafe Consumption of APIs** — blindly trusting data from third-party APIs (their responses also need validation — an integrated service may be compromised).

### Attacks on JWT

- **`alg: none`** — a token without a signature that a misconfigured library accepts.
- **Algorithm confusion (RS256 → HS256)**: the server expects tokens signed asymmetrically (RS256) and verifies them with the **public** key. The attacker takes this public key (it's public!) and signs their own token with symmetric HS256, using the public key as the HMAC secret. If the library chooses the algorithm based on the token's header, the signature will "check out". The protection is to **explicitly** set the expected algorithm during verification (`algorithms=["RS256"]`, see [[api]]).
- **Injection into `kid`/`jku`** — token headers that indicate which key to verify it with. If the server takes the key from a path in `kid` or from a URL in `jku` without restrictions, the attacker will substitute their own key.
- A weak HMAC secret can be brute-forced offline (hashcat) from any single intercepted token.

### OAuth 2.0 mistakes

- **Imprecise `redirect_uri` validation** — if the authorization server allows redirection to any path of a domain or to a subdomain, the authorization code leaks to the attacker (via an open redirect on a legitimate site).
- **A missing `state` parameter** — CSRF on login: the attacker makes the victim link **the attacker's account** to the victim's profile.
- No PKCE for public clients (see [[api]]).

### Race conditions in business logic

**Limit overrun**: a promo code is single-use, but checking "has it been used?" and marking it "used" are two separate operations. 20 parallel requests sent at the same moment (the **single-packet attack** technique — sending several HTTP/2 requests so that they arrive at the server in a single network packet and start being processed practically simultaneously) all pass the check before any of them manages to write the result — the promo code is applied 20 times. The same goes for withdrawing funds beyond the balance, bonuses, voting.

This is **TOCTOU** (Time-Of-Check to Time-Of-Use — the gap between the check and the use). The protection is atomicity at the DB level (see [[database]]): unique constraints, `UPDATE ... WHERE used = false` with a check of the number of affected rows, `SELECT ... FOR UPDATE`, optimistic locking.

```python
# Vulnerable: the check and the change are separated in time
promo = db.get(Promo, code)
if not promo.used:
    apply_discount(order, promo)
    promo.used = True

# Safe: an atomic operation — exactly one of the parallel requests wins
result = db.execute(
    update(Promo).where(Promo.code == code, Promo.used.is_(False)).values(used=True)
)
if result.rowcount == 1:
    apply_discount(order, promo)
```

### Business logic flaws

They aren't detected by scanners, because each individual request is "correct":
- A negative quantity of an item in the cart → a negative total → a refund.
- Skipping a process step: calling `POST /orders/42/confirm` directly, bypassing the payment step.
- Trusting a price, discount or role that came from the client.
- Reusing a one-time action (a confirmation, a refund) — see idempotency in [[api]].

The protection is threat modeling and review of **business processes** (a state machine with explicit allowed transitions — see [[practice]]), not only of code.

### Server-Side Template Injection (SSTI)

User input becomes **part of the template** rather than data for it:

```python
from jinja2 import Template

# DANGEROUS: the user's string is compiled as a template
Template(f"Hello, {user_input}!").render()
# user_input = "{{ 7*7 }}" → "Hello, 49!" — the expression was executed.
# Via access to Python's internal objects, this is escalated to executing commands on the server.

# Safe: the template is fixed, the user input is only a variable
Template("Hello, {{ name }}!").render(name=user_input)
```

It occurs in "user-customizable" emails and notifications. If users really must edit templates — use `jinja2.sandbox.SandboxedEnvironment` and a minimal context.

### HTTP request smuggling

It arises when the **proxy** (see [[reverse-proxy]]) and the **backend** determine differently where one HTTP request ends and the next begins in a shared keep-alive connection. The classic case is a discrepancy between the `Content-Length` and `Transfer-Encoding: chunked` headers: the proxy calculates the body from one header, the backend from the other, and the "tail" of the attacker's request becomes **the beginning of the next request** of another user. Consequences: bypassing checks on the proxy, stealing other people's requests (with cookies), cache poisoning.

Protection: use modern versions of proxies and servers that normalize requests and reject ambiguous ones; HTTP/2 all the way to the backend where possible; don't disable strict header parsing.

### Web cache poisoning

The attacker gets a cache (CDN, reverse proxy) to store a **malicious** response that all users will then receive. Often via headers that **affect the response but aren't part of the cache key** (for example, the application builds absolute links from `X-Forwarded-Host`, but the cache doesn't take this header into account). Protection: the cache key includes everything that affects the response; don't trust "unkeyed" headers; cache only what's explicitly intended for a shared cache (see [[reverse-proxy]]).

### Other classes

- **XXE (XML External Entity)** — an XML parser that processes external entities reads local files or makes requests (SSRF). In Python — use `defusedxml`.
- **Insecure deserialization** — see [[security]] (`pickle`, `yaml.load`).
- **Prototype pollution** (JavaScript/Node.js, see [[nodejs]]) — modifying `Object.prototype` by merging objects from user JSON, which affects the behavior of the whole application.
- **GraphQL-specific** — introspection in production, overly deep/expensive queries, batched queries to bypass rate limiting (see [[api]]).

---

## 6. Infrastructure and cloud security

### Cloud

The basics are in [[cloud]]. What matters for a security specialist:
- **Privilege escalation paths via IAM**: permissions that look harmless but let you obtain more. The AWS classic is `iam:PassRole` + the right to create compute resources (`lambda:CreateFunction`, `ec2:RunInstances`): the attacker creates a resource with a **more powerful** role and acts on its behalf. Permissions to change policies (`iam:PutUserPolicy`, `iam:AttachRolePolicy`) are effectively administrative.
- **The activity log** — CloudTrail (AWS) and its equivalents: who did what to resources, when and from where. Enabled in all regions, stored in a separate account protected from deletion — it's the first thing an attacker will try to disable.
- **CSPM (Cloud Security Posture Management)** — continuous automated checking of the cloud configuration for dangerous settings (public buckets, open database ports, missing encryption, excessive permissions): Prowler, ScoutSuite, the providers' built-in services (AWS Security Hub).
- **Separate accounts/projects** for production, staging, security, logs — a boundary with hard isolation (Organizations + SCPs — policies that restrict even the account's administrators).

### Containers and Kubernetes

The basics are in [[devops-sre]]. A checklist for a pod:

```yaml
securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  allowPrivilegeEscalation: false        # the process can't gain more privileges than its parent (setuid)
  readOnlyRootFilesystem: true           # writes only to explicitly mounted volumes
  capabilities:
    drop: ["ALL"]                        # drop all kernel capabilities (see [[sysadmin]])
  seccompProfile:
    type: RuntimeDefault                 # a system call filter: rare and dangerous ones are forbidden
```

- **A privileged container**, mounting `/var/run/docker.sock` or host directories (`hostPath: /`) = effectively root on the node: a container escape is trivial.
- **Service account tokens**: a pod with permission to read secrets across the whole cluster exposes all the secrets if compromised. Minimal permissions and disabling automatic token mounting.
- **A "deny all by default" NetworkPolicy** — limits the attacker's lateral movement after one pod is compromised.
- **Admission policies** (Kyverno, Gatekeeper): forbid privileged containers, require `runAsNonRoot`, allow images only from your own registry and only signed ones.
- **Runtime detection** — **Falco**: rules on system calls ("a shell started in a container", "a process writes to `/etc`", "an unexpected network connection") — a signal of compromise.

### Server hardening

See [[sysadmin]]: SSH, sudo, firewall, SELinux/AppArmor, updates, auditing, CIS Benchmarks.

### Network segmentation

Dividing the network into zones (public, applications, data, management) with explicitly allowed traffic between them. The goal is that compromising one component (a web server) doesn't give access to everything (the payments database). In the cloud — subnets and security groups (see [[cloud]]), in Kubernetes — NetworkPolicy, at the application level — mTLS and service authorization (zero trust).

### Secrets management

**HashiCorp Vault** (and its cloud equivalents) offers more than a "password store":
- **Dynamic secrets** — Vault creates a **temporary** DB account for each service (or even each instance) with a short lifetime and deletes it itself. A stolen password stops working within an hour; each instance has its own credentials — it's visible who exactly did what.
- **Authenticating services** by their identity (a cloud role, a Kubernetes service account), without a "secret for getting secrets".
- **Transit encryption** — encryption as a service: the application sends data to be encrypted and never sees the key.
- An audit of all access to secrets.

---

## 7. Identity and access

- **SSO (Single Sign-On)** through an identity provider (IdP: Okta, Keycloak, Microsoft Entra ID, Google Workspace) for all internal systems. Offboarding an employee = disabling one account, not going through 40 systems.
- **SAML** — an old XML-based SSO protocol, widespread in enterprise systems; **OIDC** — a modern one, based on OAuth 2.0 and JWT (see [[api]]). Mistakes in verifying SAML responses (signatures) have historically produced many critical authentication bypass vulnerabilities.
- **MFA (multi-factor authentication)**:
  - SMS — a weak factor (interception, SIM swapping).
  - TOTP (one-time codes from an app) — better, but vulnerable to phishing: the user enters the code on a fake site, and the attacker uses it immediately.
  - **WebAuthn / passkeys / hardware keys (FIDO2)** — **phishing-resistant**: the cryptographic response is bound to the site's domain, and a fake domain simply won't get a valid response. The standard for administrators and production access.
- **Privileged Access Management (PAM)**: administrative rights aren't permanent but are granted **for a limited time** on request with a justification (just-in-time access), and actions are recorded. Permanent production access for dozens of engineers is one of the main risks.
- **Session management** — short sessions for sensitive actions, re-authentication before critical operations (changing email, withdrawing funds), revoking sessions on password change, a list of active sessions for the user.

---

## 8. Attack detection and response (Blue Team)

### What to log for security

- Authentication: successful and failed logins, password resets, MFA changes, token creation.
- Authorization: access denials (a stream of 403s from one user is a sign of enumerating other people's objects).
- Administrative actions, changes to permissions and configuration.
- Access to sensitive data (exports, mass reads).
- Infrastructure: cloud logs, the Kubernetes audit log, the OS's auditd (see [[sysadmin]]).

Security logs are stored centrally, protected from modification and deletion, with synchronized time.

### SIEM and detection rules

**SIEM (Security Information and Event Management)** — a system that collects security events from all sources, normalizes them and applies **detection rules**: Splunk, Elastic Security, Microsoft Sentinel, Wazuh (open source).

**Sigma** — an open format for detection rules that doesn't depend on a specific SIEM (a rule is written once and converted into the query language of the target system):

```yaml
title: Many failed logins followed by a successful one — possible password guessing
logsource:
  product: orders-api
  category: authentication
detection:
  failures:
    event: login_failed
  success:
    event: login_succeeded
  # correlation (simplified): ≥ 20 failures for one user within 10 minutes, then a success
  condition: failures and success
level: high
```

A good detection rule is precise (few false alarms), comes with a description of what to do when it fires, and is **tested**: its firing is reproduced in a test environment.

### MITRE ATT&CK

A knowledge base of **tactics** (the attacker's goals at different stages: initial access, persistence, privilege escalation, defense evasion, credential access, lateral movement, exfiltration — getting data out) and **techniques** (specific ways of achieving these goals), based on real attacks. It's used as a common language: "which techniques can we detect and which can't we" — a map of detection coverage.

### Incident response

The classic cycle (NIST SP 800-61):

1. **Preparation** — a response plan, roles, contacts, playbooks (action scenarios by incident type), access and tools arranged in advance, drills.
2. **Detection and analysis** — confirm that it's an incident, assess the scope and severity.
3. **Containment** — stop the spread: isolate compromised hosts, revoke credentials, block IPs. A balance: acting too early alerts the attacker and destroys evidence; acting too late increases the damage.
4. **Eradication and recovery** — remove the attacker's presence (including persistence mechanisms they may have left), restore systems from trusted sources, increase monitoring.
5. **Post-incident review** — timeline, root cause, improvements (like a blameless postmortem, see [[soft-skills]]), legal obligations (notifying the regulator and those affected in a personal data breach — often within strict deadlines).

**An example playbook: a cloud access key found in a public repository**

1. **Immediately revoke/deactivate the key** — before any analysis: bots scanning GitHub need only minutes to use leaked keys.
2. Use the cloud log (CloudTrail) to check all actions taken with this key since the leak: which resources were created (cryptocurrency miners in "unused" regions), which data was read, whether new users, keys or roles were created (persistence).
3. Delete what the attacker created, revoke the credentials they created.
4. Assess whether data was affected — if so, it's a breach with legal consequences.
5. Eliminate the cause: secret scanning in pre-commit and CI (see [[git]]), switching from long-lived keys to roles and OIDC (see [[devops-sre]]).

### Forensics basics

- **Preserve evidence before making changes**: a disk snapshot and, if possible, a memory dump of the compromised machine — before it's shut down or "cleaned up". Isolate it with network rules rather than by shutting it down (the memory contents are lost).
- Record a timeline with exact times (UTC) and sources.
- Work with copies, not originals; document every action.

### Deception

**Honeytokens / canary tokens** — "bait" whose use unambiguously means compromise: a fake cloud key in a configuration file, a fake record in the customer database, a "passwords.xlsx" document with a beacon. Legitimate users never touch them, so such signals have almost no false positives.

---

## 9. The offensive side — for defenders

Understanding how an attacker operates makes defense more precise. A typical external testing chain (against an authorized target):

1. **Reconnaissance** — subdomains (Certificate Transparency logs, DNS brute-forcing), exposed services, technologies, leaked credentials, the company's public repositories.
2. **Enumeration** — endpoints, parameters, versions, roles.
3. **Finding and exploiting vulnerabilities**, chaining several "medium" vulnerabilities into one critical one.
4. **Post-exploitation** — what's accessible after initial access: secrets, lateral movement, privilege escalation.
5. **The report** — a reproducible description, a risk assessment, recommendations for fixing. A good report matters more for a pentester than a spectacular hack.

Basic tools: **nmap** (port and service scanning), **Burp Suite** (an intercepting proxy for analyzing and modifying web traffic — the main tool for testing web applications), **ffuf** (brute-forcing paths and parameters), **sqlmap** (automating SQL injection), **Nuclei** (check templates).

**Bug bounty** — reward programs for found vulnerabilities (HackerOne, Bugcrowd, Standoff 365): a legal way to practice on real systems, **strictly within the program's rules** (the scope — which systems may be tested, which methods are forbidden).

**Where to practice legally:** PortSwigger Web Security Academy (free labs on every class of web vulnerability — the best AppSec resource), HackTheBox, TryHackMe, OWASP Juice Shop and DVWA (deliberately vulnerable applications to run locally), CTF competitions.

---

## 10. Software supply chain security

Attacks through dependencies and build tools are one of the most dangerous modern vectors: compromising one popular package or CI tool affects thousands of companies.

- **Typosquatting** — a malicious package with a name similar to a popular one (`reqeusts` instead of `requests`).
- **Dependency confusion** — a company has an internal package `company-utils` in an internal registry; the attacker publishes a package with the same name and a **higher version** to the public PyPI/npm, and a misconfigured package manager installs the public one. Protection: an explicit index for internal packages, reserving the names in public registries, scoped packages in npm.
- **Maintainer compromise** — taking over the account of a popular package's author and publishing a malicious version. Protection: lock files with hashes (see [[python]]), delaying automatic updates (don't install a version released an hour ago), monitoring changes.
- **CI/CD as a target** — the pipeline has secrets and permission to deploy to production:
  - pin third-party GitHub Actions to the **full commit SHA**, not to a tag;
  - minimal `GITHUB_TOKEN` permissions (`permissions:` in every workflow);
  - **`pull_request_target`** runs with the secrets and permissions of the **base** repository — if it executes code from an external contributor's PR (checking out the PR branch), the attacker gets the secrets. A well-known and regularly exploited class of vulnerabilities;
  - OIDC instead of long-lived cloud keys (see [[devops-sre]]);
  - don't run builds from forks on runners with access to the internal network.
- **SLSA, artifact signing (Sigstore/cosign), SBOM** — see [[devops-sre]], [[security]].

---

## 11. GRC: standards and compliance

It's important for an engineer to understand what the standards require — auditors will come to them for evidence.

- **ISO/IEC 27001** — the international standard for an information security management system: risk management processes, policies, a set of controls.
- **SOC 2** — an American standard for an auditor's report on a SaaS company's controls (security, availability, confidentiality...). Often mandatory for selling to enterprise customers.
- **PCI DSS** — the standard for everyone who processes payment card data. The main architectural rule is to minimize the set of systems that "see" card data (tokenization at the provider, see [[practice]]).
- **GDPR** (EU), **152-FZ** (Russia) and similar laws on personal data: lawful bases for processing, data minimization, data subjects' rights (access, deletion), breach notification within short deadlines, requirements on where data is stored.
- **A risk register**, policies (access, passwords, incident response, data classification), regular access reviews (who has access to what and whether they still need it).

What an engineer does for an audit: automates evidence collection (configurations, access logs, scan results, change records via PRs), so that compliance is a property of the system rather than a yearly manual campaign.

---

## Interview questions

**Middle:**
1. How does hashing differ from encryption? How should passwords be stored, and why not with SHA-256?
2. How does HMAC differ from a digital signature? Where is each used?
3. Explain IDOR/BOLA with an example, and how to prevent it systematically rather than case by case.
4. How does CSRF work, and why isn't an API with a Bearer token in a header susceptible to it?
5. What is SSRF, and why is it especially dangerous in the cloud?
6. Which JWT checks are mandatory on the server?
7. What are SAST, DAST and SCA? How do they differ, and what does each one fail to find?
8. How would you check the security of a pod in Kubernetes?
9. What should you do if a secret has ended up in git history?

**Senior:**
1. Do a threat model (using STRIDE) for a system that accepts payments via webhooks.
2. How do you find and prevent a race condition when bonuses are debited? Why won't a scanner find it?
3. How would you build an AppSec program in a company with 200 developers and one security specialist?
4. How do you prioritize 3,000 vulnerabilities from a dependency scanner?
5. Explain HTTP request smuggling and how to prevent it in an architecture with a CDN, a load balancer and Nginx.
6. You discover that a cloud service account's key was used from an unknown IP. What do you do in the first hour?
7. How would you organize engineers' access to production so that it's minimal, temporary and auditable?
8. How do you protect CI/CD from compromise via dependencies and external PRs?

## Practical assignments

1. Complete the PortSwigger Web Security Academy labs on: access control, authentication, JWT, OAuth, SSRF, race conditions, request smuggling.
2. Run OWASP Juice Shop locally and find 20+ vulnerabilities with Burp Suite; for each one, explain the fix in code.
3. Do a threat model of the subscription system from [[practice]] and turn the result into tasks and tests.
4. Add Semgrep (with a custom rule), pip-audit, gitleaks, Trivy for the image and Checkov for Terraform to your project's CI; get rid of false blocks.
5. Harden a pod in Kubernetes using the checklist, enable Pod Security Admission `restricted` and check that the application works; install Falco and trigger an alert (a shell in a container).
6. Build a mini SIEM (Wazuh or Elastic) for your test bed, write 3 detection rules and test them by simulating attacks.
7. Run a drill of the "leaked cloud key" playbook on a test account: from detection to revocation and log analysis.

## Learning order

1. Foundations: networking ([[networking]]), Linux ([[sysadmin]]), the web and HTTP ([[api]]), basic application security ([[security]]).
2. Applied cryptography.
3. Web and API vulnerabilities in depth — with practice in the labs.
4. Threat modeling and secure architecture ([[system-architecture]]).
5. Cloud, containers, Kubernetes ([[cloud]], [[devops-sre]]).
6. AppSec tools and processes, vulnerability management, the supply chain.
7. Detection and response: logs, SIEM, ATT&CK, playbooks.
8. GRC — at the level of understanding the requirements.

Reading: "The Web Application Hacker's Handbook" (a classic, partly outdated, but the fundamentals still hold), "Real-World Bug Hunting" (Peter Yaworski), "Threat Modeling: Designing for Security" (Adam Shostack), "Serious Cryptography" (Jean-Philippe Aumasson), "Security Engineering" (Ross Anderson, freely available online), "Alice and Bob Learn Application Security" (Tanya Janca). Certifications by area: CompTIA Security+ (the basics), OSCP (practical pentesting), OSWE / BSCP from PortSwigger (web application testing), CKS (Kubernetes security), cloud security certifications, CISSP (for Senior and leadership roles; requires experience).
