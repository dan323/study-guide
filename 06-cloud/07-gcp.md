# GCP: Equivalents and Differences

## Motivation

Section 01 through section 05 of this handbook are cloud-agnostic by
design: consensus, replication, partitioning, and caching don't change
because a company runs on Google Cloud instead of AWS. Most of what
section 06 covered so far transfers to GCP the same way — same
underlying concept, different name on the product. That transfer is
exactly the trap worth naming precisely: some GCP services really are
"the same car, different badge," and swapping names is all an interview
answer needs. A handful of others are genuinely different designs
wearing a name that sounds like a straightforward AWS equivalent, and
treating them as interchangeable produces a wrong answer, not just an
imprecise one. This chapter's job is to draw that line explicitly,
service by service.

## Intuition

Most of this mapping is a rental-car counter: same car, a different
manufacturer's badge on the hood — an EC2 instance and a Compute Engine
instance are, for the purposes of this handbook's reasoning, the same
thing with a different name. But a few of GCP's services are a
genuinely different vehicle sold from a counter with a familiar-sounding
name: Cloud Spanner sounds like "GCP's Aurora," but it's built on a
different foundation entirely (a globally-distributed, externally
consistent database using synchronized atomic clocks, not a
single-region, quorum-replicated storage layer), and treating the two
as interchangeable in a design discussion is the specific mistake this
chapter is written to prevent.

## Service equivalents at a glance

| AWS (this section) | GCP equivalent | Same model, or different? |
|---|---|---|
| IAM (ch. 1) | Cloud IAM | **Different** — hierarchy-based inheritance is the default mechanism, not a bolt-on |
| EC2 / EBS (ch. 2) | Compute Engine / Persistent Disk | Same model |
| S3 (ch. 2) | Cloud Storage | **Different** — consistency history and cold-tier retrieval mechanics |
| RDS (ch. 2) | Cloud SQL | Same model |
| Aurora (ch. 2) | No direct equivalent; closest is Spanner | **Different** — Spanner is a distinct architecture, not an Aurora clone (its nearest AWS analogue is Aurora DSQL) |
| Lambda (ch. 3) | Cloud Run functions, formerly Cloud Functions (+ Cloud Run) | Same model, plus a distinct container-native option with no AWS 1:1 match |
| SQS + SNS + Kinesis (ch. 4) | Pub/Sub | **Different** — one unified service covers what AWS splits across three |
| CloudFront (ch. 5) | Cloud CDN | **Different** — bound to a global-by-default load balancer, not a standalone distribution |
| ECS (ch. 6) | Cloud Run | **Different** — no cluster or task-definition concept; deploy a container directly |
| EKS (ch. 6) | GKE (+ Autopilot) | Same model; Autopilot, like EKS Auto Mode, fully manages nodes |

## Deep explanation

### IAM: hierarchy-based inheritance is the default, not a bolt-on

Section 06 chapter 1 covers AWS IAM as fundamentally account-scoped,
with Service Control Policies added on top, at the AWS Organizations
level, purely as a restriction-only guardrail layered over otherwise
per-account IAM policies. GCP's **resource hierarchy** — Organization,
then Folders, then Projects, then individual resources — is not a
bolt-on layer; IAM policy bindings (a role granted to a member) are
attached directly at any level of that hierarchy and **inherit
downward automatically** to everything beneath it. A role granted at
the Organization level applies to every folder, project, and resource
under it, by default, without a separate mechanism analogous to an SCP
being involved (an SCP never grants anything).

<a id="fig-gcp-iam-hierarchy"></a>
**Figure 6.7.1: GCP's IAM bindings inherit down the resource hierarchy by default; deny policies cap access, Organization Policies constrain resource configuration**

```mermaid
flowchart TD
    Org["Organization<br/>(IAM bindings here inherit everywhere below)"] --> F["Folder"]
    F --> P["Project"]
    P --> R["Resource"]
    Deny["IAM deny policy /<br/>principal access boundary"] -.->|"caps access,<br/>doesn't grant"| Org
    OrgPolicy["Organization Policy"] -.->|"constrains how resources<br/>can be configured"| Org
```

For SCP-shaped guardrails, GCP splits the job. **IAM deny policies**
(a deny overrides any role grant) and **principal access boundary**
policies (which limit the resources a set of principals is eligible to
reach, but only for the permissions their enforcement version supports) cap
access, mirroring section 06 chapter 1's explicit-deny-always-wins and
SCP-caps-the-maximum reasoning. **Organization Policies** (constraints) are
a separate mechanism that restricts how resources may be configured, not
which permissions a principal holds. An SCP covers ground that both of these
cover on GCP. The point worth being precise about in an interview: GCP's
default granting mechanism is inherently hierarchical, where AWS's is
fundamentally flat-per-account with hierarchy-wide restriction bolted on
separately — the two models get to a similar end state, but starting from
opposite defaults.

### Storage and databases: consistency history, cold-tier retrieval, and Spanner

**Cloud Storage** (GCS) provides strong consistency for object reads
after writes and deletes, and for listings. Its history differs from
S3's (section 06 chapter 2): read-after-write was strong early on, while
listings were eventually consistent until Google moved the metadata to
Spanner, still years before S3's 2020 change. One caveat remains:
publicly readable objects that are cached can be served stale until the
cache lifetime expires. GCS's cold storage tiers (Nearline, Coldline,
Archive) also differ from S3's Glacier tiers in a specific, concrete
way: all of them remain **millisecond-latency accessible** — cheaper
cold tiers affect cost (a per-GB retrieval fee, a minimum storage
duration) but never introduce the minutes-to-hours **retrieval delay**
S3 Glacier's colder tiers impose. Treating GCS Archive as if it needed
the same "restore before you can read it" step as Glacier is a concrete,
checkable mistake.

**Cloud SQL** is a direct RDS equivalent — the same managed, single-node
relational engine model. **Cloud Spanner** is not "Aurora but on GCP";
the closest AWS analogue is **Aurora DSQL**, not classic Aurora, and the
two differ in SQL compatibility and design. Spanner is a
globally-distributed relational database that achieves external
consistency (linearizable transactions, even across regions) using
**TrueTime**, an API exposing a bounded clock-uncertainty interval
backed by atomic clocks and GPS receivers in Google's data centers,
letting Spanner assign externally consistent commit timestamps without a
central timestamp service. It does not remove coordination: writes are
still replicated with Paxos, read-write transactions spanning several
splits use two-phase commit, and a commit also waits out the clock uncertainty. Aurora scales a single region's
storage layer via quorum replication (section 06 chapter 2); Spanner
solves a different, harder problem — synchronous, linearizable writes
across multiple regions — via a different mechanism entirely. Neither
is "better" in the abstract; they answer different questions, and
conflating them is exactly the kind of imprecision a Staff-level
interviewer will probe.

### Messaging: one unified service instead of three

Section 06 chapter 4 covers AWS's three-way split: SQS for point-to-
point work distribution, SNS for transient fan-out, and Kinesis for a
durable, replayable, sharded log. **Pub/Sub** is GCP's single unified
messaging primitive spanning most of that space in one service: a topic
fans out to multiple independent **subscriptions**, and — unlike plain
SNS — each subscription natively behaves like its own durable, at-
least-once queue (with an acknowledgment deadline directly analogous to
SQS's visibility timeout), retaining unacknowledged messages without
needing a second service paired alongside it the way SNS needs SQS.

<a id="fig-pubsub-unified-vs-sns-sqs"></a>
**Figure 6.7.2: GCP Pub/Sub's native per-subscription durability vs. AWS's SNS+SQS composition for the same durable fan-out**

```mermaid
flowchart TD
    subgraph "AWS: two services composed"
        Topic1["SNS topic"] --> Q1["SQS queue A"]
        Topic1 --> Q2["SQS queue B"]
    end
    subgraph "GCP: one service"
        Topic2["Pub/Sub topic"] --> Sub1["Subscription A<br/>(durable, ack deadline, own DLQ)"]
        Topic2 --> Sub2["Subscription B<br/>(durable, ack deadline, own DLQ)"]
    end
```

What Pub/Sub is **not** is Kinesis's specific shape — a strictly-ordered,
explicitly-sharded log built for high-throughput, multi-consumer-group
replay in the Kafka-like sense section 02 chapter 1 describes. Pub/Sub
supports ordering keys and replay, but a workload genuinely needing
Kafka-style partitioned-log semantics on GCP should use **Google Cloud
Managed Service for Apache Kafka** (or run Kafka itself) rather than
treat Pub/Sub as a drop-in Kinesis equivalent.

### Networking: global-by-default, and what that means for CDN

AWS's Application Load Balancer is fundamentally regional, which is
exactly why CloudFront exists as a separate, standalone global
distribution resource layered on top (section 06 chapter 5). GCP's
external HTTP(S) load balancer is **global by default** — a single
anycast IP in front of backends across multiple regions — and **Cloud
CDN** is simply a caching layer enabled directly on that same global
load balancer, not an independent resource you provision and configure
separately. This is a real, structural difference in each platform's
networking philosophy, not just a naming difference: AWS is
region-centric with global reach bolted on (CloudFront, Global
Accelerator); GCP's network is global by design, with CDN as a
property of the load balancer rather than a distinct product sitting in
front of it.

### Containers: Cloud Run and GKE Autopilot push further toward serverless

**GKE** (Google Kubernetes Engine — the platform Kubernetes itself
originated from) is a direct EKS equivalent: a managed control plane,
with worker nodes from standard node pools. **GKE Autopilot** goes a
step further than standard node pools by managing node provisioning,
sizing, and patching entirely, typically billing per-Pod resource
request rather than per-node — comparable in what it manages to EKS Auto
Mode (which bills for the underlying instances). **Cloud Run**
fills the role ECS fills relative to EKS — a simpler container platform
for teams that don't need Kubernetes's full object model — but with a
distinct shape of its own: there's no cluster or task-definition
concept at all; you deploy a container image directly, Cloud Run scales
it (including to zero) based on incoming HTTP request concurrency, with
no AWS service mapping onto it quite as directly as GKE maps onto EKS
(Amazon ECS Express Mode is the closest analog; AWS App Runner, which
used to fill this slot, is closed to new customers).

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Treating "same name category, different cloud" as identical | Faster to reason about, transfers most of section 06's material directly | Wrong for IAM's hierarchy model, S3-vs-GCS consistency/retrieval, Aurora-vs-Spanner, and the messaging split |
| Learning GCP's actual distinguishing mechanics (TrueTime, hierarchy inheritance, unified Pub/Sub) | Correct, defensible answers on the genuinely different services | More to learn than a pure name-substitution mental model |
| Assuming Pub/Sub is GCP's Kinesis | None — the two have different shapes | Misses partitioned-log semantics; use Managed Service for Apache Kafka when you need them |

## When you would NOT need this chapter's distinctions at all

If the actual task is reasoning about a system's core distributed-
systems properties — replication, consistency, partitioning — section
01 through section 05 already give you a vendor-neutral vocabulary that
doesn't need translating per cloud at all. This chapter's distinctions
matter specifically when the question is "name the concrete service and
its concrete constraints on this platform" — for the purely conceptual
half of a system design discussion, which cloud is running underneath
is often beside the point, and reaching for a cloud-specific
service name where a general property ("synchronous quorum replication,"
"strongly consistent object storage") would answer the question just as
well is unnecessary specificity.

## Common Interview Questions

- How does GCP's IAM resource hierarchy differ structurally from AWS's
  account-plus-SCP model?
- Why is Cloud Spanner not simply "Aurora on GCP"? What does TrueTime
  actually solve?
- Why doesn't GCP need a separate SNS-equivalent alongside Pub/Sub the
  way AWS pairs SNS with SQS for durable fan-out?
- Which of AWS's messaging services has a shape Pub/Sub does not match,
  and what would you actually reach for instead?
- Why is Cloud CDN "part of the load balancer" on GCP rather than a
  standalone product the way CloudFront is on AWS?

## Staff-level Follow-ups

- "A team assumes migrating from Aurora to Spanner is a drop-in
  replacement because 'they're both AWS/GCP's managed relational
  database.' Correct this, concretely."
- "Design a globally-consistent, multi-region financial ledger. Would
  Spanner's model or a quorum-replicated single-region design (Aurora's
  shape) actually satisfy the requirement, and why?"
- "Explain why an AWS engineer moving to a GCP-based team might
  mistakenly leave out IAM deny policies and Organization Policies,
  assuming IAM role bindings alone provide the guardrail an SCP would."
- "A workload needs Kafka-style ordered, replayable, multi-consumer-
  group streaming on GCP. Walk through why Pub/Sub alone doesn't fully
  cover this and what you'd actually deploy."

## Common Mistakes

- Assuming Cloud Spanner is a straightforward Aurora equivalent rather
  than a structurally different, globally-consistent design.
- Assuming GCS's cold storage tiers require a Glacier-style retrieval
  delay when they remain millisecond-accessible.
- Missing that GCP IAM policy bindings inherit down the resource
  hierarchy by default, unlike AWS's flatter per-account model.
- Treating Pub/Sub as a one-to-one Kinesis equivalent.
- Treating Cloud CDN as an independently provisioned resource rather
  than a property of GCP's global load balancer.

## Red Flags

- Cannot explain what TrueTime actually does or why Spanner needs it.
- Believes every AWS service in this section has an exact one-to-one
  GCP counterpart.
- Cannot explain why GCP's IAM inheritance model differs from AWS's
  SCP-as-bolt-on model.
- Proposes Pub/Sub for partitioned-log semantics without noting how it
  differs, or without knowing GCP offers managed Kafka.

## Key Takeaways

- Most of section 06's AWS material transfers to GCP as a direct name
  substitution (EC2↔Compute Engine, RDS↔Cloud SQL, Lambda↔Cloud Run
  functions, EKS↔GKE) — but not all of it.
- GCP IAM's resource hierarchy inherits policy bindings downward by
  default; SCP-shaped guardrails are split between IAM deny and
  principal access boundary policies (access) and Organization Policies
  (resource configuration).
- Cloud Spanner is a distinct, globally-consistent architecture built
  on TrueTime, not an Aurora equivalent — the closest AWS analogue is
  Aurora DSQL.
- Pub/Sub unifies what AWS splits across SNS and SQS (each subscription
  is natively durable), but is not a sharded, ordered log like Kinesis;
  for that, GCP offers Managed Service for Apache Kafka.
- GCP's networking (and by extension Cloud CDN) is global by default;
  AWS's is regional by default with global reach added via a separate
  service (CloudFront) — a real philosophical difference, not just a
  naming one.
