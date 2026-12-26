# Azure: Equivalents and Differences

## Motivation

Azure completes the same exercise section 06 chapter 7 ran for GCP: most
of this section's AWS material maps onto a direct Azure equivalent, and
the underlying distributed-systems reasoning from section 01 through
section 05 doesn't change at all based on which cloud is running
underneath. Azure's own genuine departures from the AWS model are
different from GCP's, though, and cluster around two specific areas
worth knowing precisely: identity is architected as a genuinely separate
directory service rather than living inside IAM as AWS users and roles
do, and Azure's messaging story is split across four services by feature
richness rather than AWS's three-way split by delivery model — neither
is a naming difference, both are structural ones.

## Intuition

Continuing section 06 chapter 7's rental-car framing: most of Azure's
lineup is the same car with Microsoft's badge on the hood. But identity
is the clearest place the framing breaks down — AWS IAM can keep the car
keys (identity) and the parking permit (permissions) in the same
glovebox; Azure, much as GCP does with Cloud Identity and Cloud IAM,
keeps them in two separate offices: **Microsoft Entra ID** (formerly
Azure AD) is the directory of who exists at all, and **Azure RBAC** is
the separate system deciding what an already-identified principal can do
to a specific resource — a genuinely different filing system, not just a
different label on the same drawer.

## Service equivalents at a glance

| AWS (this section) | Azure equivalent | Same model, or different? |
|---|---|---|
| IAM (ch. 1) | Microsoft Entra ID + Azure RBAC | **Different** — identity and permissions are two separate services |
| EC2 / EBS (ch. 2) | Virtual Machines / Managed Disks | Same model |
| S3 (ch. 2) | Blob Storage | Mostly same — Archive tier *does* have a Glacier-like retrieval delay |
| RDS (ch. 2) | Azure SQL Database / Azure Database for PostgreSQL/MySQL | Same model |
| Aurora (ch. 2) | Cosmos DB (partially) | **Different** — Cosmos DB's distinctiveness is tunable per-read consistency, not Aurora's quorum storage model |
| Lambda (ch. 3) | Azure Functions (+ Container Apps) | Same model, plus a distinct container-native option |
| SQS + SNS + Kinesis (ch. 4) | Queue Storage + Service Bus + Event Grid + Event Hubs | **Different** — Azure splits the space across four services by feature richness |
| CloudFront (ch. 5) | Azure Front Door | **Different** — global load balancing, CDN, and WAF converged into one service |
| ECS (ch. 6) | Container Apps | **Different** — an abstraction over AKS/KEDA under the hood, not a standalone orchestrator |
| EKS (ch. 6) | Azure Kubernetes Service (AKS) | Same model |

## Deep explanation

### Identity: a separate directory service, not part of IAM

Section 06 chapter 1 covers AWS IAM as one system: it identifies
principals *and* decides what they can do, in the same service (though
many organizations federate people in from an external directory through
IAM Identity Center). Azure makes the split explicit, as GCP does between
Cloud Identity and Cloud IAM. **Microsoft Entra ID** is the directory —
users, groups, service principals, and the trust relationships between
organizations — entirely separate from **Azure RBAC**, which handles
authorization: a **role assignment** binds a security principal (from
Entra ID) to a role (built-in or custom) at a specific **scope**
(Management Group, Subscription, Resource Group, or an individual
resource), inheriting downward the same way GCP's IAM bindings do
(section 06 chapter 7).

<a id="fig-azure-identity-vs-rbac"></a>
**Figure 6.8.1: Entra ID (who exists) is a separate service from Azure RBAC (what they can do)**

```mermaid
flowchart TD
    Entra["Microsoft Entra ID<br/>(identity: users, groups,<br/>service principals)"] -->|"principal referenced by"| Assign["Role assignment<br/>(principal + role + scope)"]
    Assign --> MG["Management Group"]
    MG --> Sub["Subscription"]
    Sub --> RG["Resource Group"]
    RG --> Res["Resource"]
    Policy["Azure Policy"] -.->|"constrains resource state<br/>and changes, doesn't grant"| MG
```

The organization-wide guardrail here is **Azure Policy**, applied at a
Management Group or Subscription. It never grants anything, but it is not
a full SCP equivalent: it governs resource properties and changes to
resources (and can block some actions, such as deletes), much like GCP's
Organization Policies, and it cannot deny a data read the way an SCP can.
The genuinely distinctive point, worth stating precisely: an AWS
engineer's instinct is to look for "the IAM service" as one system to
reason about; on Azure, identity and authorization are two
separate services with two separate consoles and APIs, and conflating
them (assuming a Conditional Access policy in Entra ID and an RBAC role
assignment are the same kind of control) is a specific, checkable
mistake.

### Storage and databases: Blob Storage's Archive tier, and Cosmos DB's tunable consistency

**Blob Storage** covers the same ground as S3, with access tiers (Hot,
Cool, Cold, Archive) — and unlike GCS's cold tiers (section 06 chapter
7), Blob Storage's **Archive** tier genuinely does impose an
hours-long **rehydration delay** before a blob becomes readable again,
the same shape of tradeoff as AWS Glacier, not GCS's always-millisecond-
accessible cold tiers. This produces a real three-way split worth
knowing precisely rather than assuming all three clouds' cold storage
behaves identically: AWS Glacier and Azure Archive both impose a
retrieval delay; GCS's cold tiers do not.

**Azure SQL Database** and the managed PostgreSQL/MySQL offerings are
direct RDS equivalents. **Cosmos DB** is Azure's most distinctive
database offering, and its distinctiveness is a different axis from
Spanner's (section 06 chapter 7): rather than picking one fixed global-
consistency guarantee, Cosmos DB exposes **five explicit, selectable
consistency levels** — strong, bounded staleness, session, consistent
prefix, and eventual. The default is set per account, and a client or
request can override it (normally only to a weaker level); it is not a
per-container setting. Strong consistency is unavailable on accounts
with multi-region writes. This lets an application pick its point on
section 01 chapter 5's consistency spectrum explicitly, rather than the
database picking one point for every workload the way Aurora (a fixed
quorum-replicated model) or Spanner (a fixed externally-consistent
model) each do. This is worth naming as its own, third kind of design
decision: Cosmos DB's contribution isn't "yet another globally
distributed database," it's making the consistency-vs-latency tradeoff
an explicit dial rather than a single architectural commitment baked
into the service.

### Messaging: four services split by feature richness, not by delivery model

Section 06 chapter 4 splits AWS's messaging space by delivery model —
queue, transient pub/sub, durable log — and section 06 chapter 7 shows
GCP largely unifying that into one service (Pub/Sub). Azure instead
splits the same space across **four** services, differentiated
primarily by how much broker sophistication each one carries:

<a id="fig-azure-messaging-four-services"></a>
**Figure 6.8.2: Azure's messaging split — four services differentiated by broker feature richness, not by delivery model alone**

```mermaid
flowchart LR
    QS["Queue Storage<br/>(simple, SQS-like)"]
    SB["Service Bus<br/>(topics/subscriptions,<br/>sessions, transactions —<br/>SQS+SNS richness in one)"]
    EG["Event Grid<br/>(reactive event routing,<br/>closest to EventBridge)"]
    EH["Event Hubs<br/>(partitioned log,<br/>Kinesis/Kafka-equivalent)"]
```

**Queue Storage** is the simplest option, directly SQS-like.
**Service Bus** is a considerably richer broker — native topics and
subscriptions (SNS-style fan-out, but each subscription is natively
durable the way GCP Pub/Sub's subscriptions are), plus sessions
(ordered, stateful message groups) and transactional operations across
multiple messages, closer in spirit to RabbitMQ's routing sophistication
(section 02 chapter 1) than to SQS's simplicity. **Event Grid** is
built for reactive, event-driven routing between services and Azure
resources reacting to state changes — the closest Azure analog to
EventBridge. **Event Hubs** is Azure's actual Kinesis/Kafka equivalent:
a partitioned, high-throughput, retained log with independent consumer
groups reading at their own offsets — where GCP's answer is its managed
Kafka service rather than Pub/Sub (section 06 chapter 7), Azure's Event
Hubs covers that shape directly.

### Networking and containers: Front Door's convergence, and Container Apps' abstraction

**Azure Front Door** converges global HTTP(S) load balancing, CDN, and
WAF into a single service with a global anycast entry point — the same
global-by-default philosophy section 06 chapter 7 attributes to GCP's
load balancer plus Cloud CDN, and a genuine point of convergence between
GCP and Azure against AWS's regional-ALB-plus-separate-CloudFront model.

**Azure Kubernetes Service (AKS)** is a direct EKS/GKE equivalent: a
managed control plane, standard node pools. **Container Apps** fills
ECS's simpler-alternative role, but with its own distinctive
implementation detail worth knowing: under the hood, Container Apps
actually runs on a managed Kubernetes (with KEDA and Dapr) that you
never see or interact with directly — an abstraction *over*
Kubernetes primitives, exposed as a simpler serverless-container
surface, rather than an entirely separate proprietary orchestrator the
way ECS is. Knowing this matters for exactly one practical reason: some
Kubernetes-ecosystem concepts (KEDA-based autoscaling triggers, in
particular) surface directly in Container Apps' own configuration
model, unlike ECS, which shares no underlying implementation with
Kubernetes at all.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Treating Entra ID and Azure RBAC as one system | Faster mental model matching AWS IAM | Misses that identity and authorization are genuinely separate services with separate consoles/APIs |
| Choosing Queue Storage over Service Bus | Simpler, cheaper for pure point-to-point work distribution | No native topics/subscriptions, sessions, or transactional messaging |
| Choosing Service Bus over Queue Storage | Native fan-out with per-subscription durability, sessions, transactions | More expensive, more configuration surface than a plain queue |
| Cosmos DB's tunable consistency | Lets each account, client or request pick a consistency/latency point explicitly | Requires understanding all five levels correctly rather than one fixed guarantee |
| Container Apps over AKS directly | Simpler surface, no cluster to manage | Less direct control than operating AKS yourself; still inherits some Kubernetes-ecosystem concepts (KEDA) in its configuration |

## When you would NOT need this chapter's distinctions at all

As with GCP, the vendor-neutral reasoning from section 01 through
section 05 answers most of the conceptual half of a design discussion
regardless of which cloud is underneath — replication, partitioning,
and consistency tradeoffs don't change because the specific service is
Cosmos DB instead of Aurora. This chapter's distinctions earn their
keep specifically when the question demands a concrete service name and
its concrete constraints on Azure — reaching for Azure-specific
vocabulary when a platform-neutral answer would do (e.g., "a strongly
consistent, quorum-replicated relational store" instead of insisting on
naming a specific Azure product) is unnecessary specificity the
question didn't ask for.

## Common Interview Questions

- Why are identity and authorization two separate services on Azure,
  and what's the practical consequence of that split?
- What makes Cosmos DB distinctive, and how does that differ from what
  makes Spanner distinctive?
- Walk through Azure's four messaging services and what differentiates
  each from the others.
- Why does Azure's Blob Storage Archive tier behave differently from
  GCS's cold tiers, despite both sounding like "the cold storage
  option"?
- What does Azure Front Door converge into one service that AWS splits
  across two?

## Staff-level Follow-ups

- "A security review flags that a team granted broad permissions via
  Azure RBAC but didn't realize Conditional Access policies in Entra ID
  are a separate control plane entirely. Explain the gap and how you'd
  close it."
- "Design a multi-region application needing tunable consistency per
  data type — some data needs strong consistency, most doesn't. Would
  Cosmos DB's model or a fixed-consistency store (Aurora or Spanner)
  fit better, and why?"
- "A team needs ordered, replayable, high-throughput streaming on
  Azure, analogous to what they'd use Kinesis for on AWS. Which of
  Azure's four messaging services actually matches that requirement?"
- "Explain why choosing Container Apps over AKS directly doesn't mean
  escaping every Kubernetes-ecosystem concept."

## Common Mistakes

- Assuming Azure has one unified IAM service the way AWS IAM can be
  used, rather than a separate identity directory (Entra ID) and
  authorization layer (RBAC).
- Assuming Blob Storage's Archive tier behaves like GCS's cold tiers
  (no retrieval delay) rather than like AWS Glacier (hours-long
  rehydration).
- Reaching for Service Bus (or Queue Storage) without checking whether
  the workload actually needs topics/subscriptions/sessions, or reaching
  for Queue Storage when it does.
- Describing Cosmos DB as "Azure's Aurora" instead of correctly
  identifying its distinctive tunable-consistency model.
- Assuming Container Apps is a fully independent orchestrator unrelated
  to Kubernetes, rather than an abstraction built on top of it.

## Red Flags

- Cannot explain the split between Entra ID and Azure RBAC.
- Believes all three major clouds' "cold storage" tiers behave
  identically with respect to retrieval delay.
- Cannot name which of Azure's four messaging services maps onto
  Kinesis's shape.
- Describes Cosmos DB and Spanner as solving the same problem the same
  way.

## Key Takeaways

- Azure separates identity (Microsoft Entra ID) from authorization
  (Azure RBAC) into two distinct services, as GCP does with Cloud
  Identity and Cloud IAM and unlike AWS IAM's own users and roles; Azure
  Policy is a never-grants guardrail on resource configuration and
  changes, closer to GCP's Organization Policies than to a full SCP.
- Blob Storage's Archive tier imposes a Glacier-like retrieval delay,
  unlike GCS's cold tiers — cold storage retrieval behavior is not
  uniform across the three clouds.
- Cosmos DB's distinctiveness is its five explicit consistency levels
  (set per account, overridable per request), making the
  consistency-vs-latency tradeoff an application-level choice rather
  than a single fixed architectural commitment.
- Azure splits AWS's three-way messaging model across four services
  differentiated by broker feature richness (Queue Storage, Service
  Bus, Event Grid, Event Hubs) — with Event Hubs as its native
  Kinesis/Kafka-shaped log.
- Azure Front Door converges global load balancing, CDN, and WAF into
  one service, echoing GCP's global-by-default networking philosophy
  against AWS's regional-plus-CloudFront model; Container Apps is an
  abstraction built on managed Kubernetes, not an independent
  proprietary orchestrator the way ECS is.
