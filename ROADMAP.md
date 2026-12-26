# Roadmap

This tracks what exists, what is in progress, and what is planned. Chapters
are written one file at a time, each reviewed before the next begins — see
`README.md` for the reasoning behind that ordering.

Status legend: ✅ done · 🚧 in progress · ⬜ planned

## 01 — Distributed Systems

- ✅ `01-processes-threads-synchronization.md` — Processes, threads,
  synchronization primitives, why concurrency inside one machine is a
  different problem from concurrency across machines
- ✅ `02-networking-latency-bandwidth.md` — Networking fundamentals, latency
  vs bandwidth, why latency is the harder constraint at scale
- ✅ `03-failure-models.md` — Crash-stop, crash-recovery, omission,
  Byzantine failure; why "is it dead or just slow" is undecidable
- ✅ `04-cap-pacelc.md` — CAP theorem, why it is narrower than people think,
  PACELC as the more useful framing
- ✅ `05-consistency-models.md` — Linearizability, sequential consistency,
  causal consistency, eventual consistency
- ✅ `06-consensus-raft-paxos.md` — Why consensus is necessary, Paxos,
  Raft, leader election, quorums
- ✅ `07-replication.md` — Single-leader, multi-leader, leaderless
  replication; conflict resolution
- ✅ `08-partitioning-sharding.md` — Hash partitioning, range partitioning,
  consistent hashing, resharding without downtime
- ✅ `09-logical-clocks-vector-clocks.md` — Why wall clocks fail across
  machines, Lamport clocks, vector clocks, hybrid logical clocks
- ✅ `10-failure-detection-availability.md` — Heartbeats, phi-accrual
  failure detectors, SWIM, availability math
- ✅ `11-java-concurrency-in-practice.md` — Java Memory Model, volatile,
  synchronized vs. ReentrantLock, java.util.concurrent, ThreadLocal, and
  concrete JVM deadlock diagnosis

**Section 01 — Distributed Systems is complete.**

## 02 — Messaging

- ✅ `01-queues-pubsub-brokers.md` — Queues vs pub/sub vs log-structured
  brokers; Kafka, RabbitMQ, SQS positioned against each other; topics,
  producers, consumers
- ✅ `02-kafka-internals.md` — Partitions, offsets, consumer groups,
  replication, ISR, controller election
- ✅ `03-delivery-semantics-ordering.md` — At-most-once, at-least-once,
  exactly-once; ordering guarantees and partition keys; idempotency
- ✅ `04-dead-letter-retry-poison.md` — Dead letter queues, retry queues,
  poison messages, backoff strategies for consumers
- ✅ `05-outbox-inbox-saga.md` — The dual-write problem, transactional
  outbox, inbox pattern, saga pattern (choreography vs. orchestration)
- ✅ `06-cqrs-event-sourcing.md` — CQRS, event sourcing, and how they
  combine with the outbox/saga patterns

**Section 02 — Messaging is complete.**

## 03 — Databases

- ✅ `01-acid-base.md` — ACID vs BASE, transactions, why the tradeoff exists
- ✅ `02-mvcc-isolation-levels.md` — MVCC and SQL isolation levels, anomalies
- ✅ `03-locking-optimistic-pessimistic.md` — Optimistic vs pessimistic
  locking, deadlock handling in databases
- ✅ `04-indexing-btree-lsm.md` — Indexing internals: B-tree vs LSM tree
- ✅ `05-replication-partitioning-db.md` — Replication and partitioning
  strategies, applied concretely to real database engines
- ✅ `06-postgresql-deep-dive.md` — PostgreSQL deep dive
- ✅ `07-redis-deep-dive.md` — Redis deep dive
- ✅ `08-elasticsearch-deep-dive.md` — Elasticsearch deep dive
- ✅ `09-mongodb-deep-dive.md` — MongoDB deep dive
- ✅ `10-cassandra-deep-dive.md` — Cassandra deep dive
- ✅ `11-clickhouse-deep-dive.md` — ClickHouse deep dive

**Section 03 — Databases is complete.**

## 04 — Networking

- ✅ `01-tcp-udp-congestion-control.md` — TCP vs UDP, congestion control
- ✅ `02-tls-mtls.md` — TLS handshake and mTLS
- ✅ `03-http-versions.md` — HTTP/1.1 vs HTTP/2 vs HTTP/3
- ✅ `04-grpc-vs-rest.md` — gRPC vs REST
- ✅ `05-dns.md` — DNS resolution and failure modes
- ✅ `06-cdn.md` — CDNs
- ✅ `07-load-balancers-reverse-proxies.md` — Load balancers and reverse
  proxies (L4 vs L7)
- ✅ `08-connection-pooling-keepalive.md` — Connection pooling and
  keep-alive

**Section 04 — Networking is complete.**

## 05 — System Design

- ✅ `01-interview-methodology.md` — How to run the 45 minutes
- ✅ `02-capacity-estimation.md` — Back-of-envelope capacity estimation
- ✅ `03-api-design.md` — API design (REST resource modeling, pagination,
  versioning, idempotency at the API boundary)
- ✅ `04-caching-strategies.md` — Cache-aside, write-through, write-back,
  cache invalidation
- ✅ `05-bloom-filters.md` — Bloom filters
- ✅ `06-rate-limiting.md` — Rate limiting algorithms
- ✅ `07-circuit-breakers-bulkheads-retries.md` — Circuit breakers,
  bulkheads, retries, backoff
- ✅ `08-feature-flags.md` — Feature flags
- ✅ `09-deployment-strategies.md` — Blue-green, canary, rolling deployments
- ✅ `10-autoscaling-cost-optimization.md` — Autoscaling and cost
  optimization

**Section 05 — System Design is complete.**

## 06 — Cloud

- ✅ `01-iam.md` — IAM: users vs roles, identity-based vs resource-based
  policies, policy evaluation order, AssumeRole and trust policies,
  permission boundaries, Service Control Policies, workload identity
- ✅ `02-ec2-s3-rds-aurora.md` — EC2 instance types, EBS vs instance
  store, security groups; S3 object storage, durability vs
  availability, consistency history, storage classes; RDS Multi-AZ vs
  read replicas; Aurora's quorum-based distributed storage layer
- ✅ `03-lambda.md` — Invocation models (sync/async/poll-based), the
  execution environment lifecycle and cold starts, provisioned vs
  reserved concurrency, execution roles, and the cost crossover vs
  always-on compute
- ✅ `04-sqs-sns-kinesis.md` — SQS visibility timeout and FIFO vs
  standard; SNS transient fan-out and the SNS+SQS durable fan-out
  pattern; Kinesis shards, resharding, and enhanced fan-out
- ✅ `05-cloudfront.md` — Distributions, origins, and cache behaviors;
  the cache key as the main correctness/hit-rate lever; Origin Access
  Control; invalidation vs versioned URLs; CloudFront Functions vs
  Lambda@Edge
- ✅ `06-ecs-vs-eks.md` — ECS tasks/services/clusters, EC2 vs Fargate
  launch types, EKS's managed control plane, and the portability vs
  operational-simplicity tradeoff
- ✅ `07-gcp.md` — GCP equivalents for every AWS service above, with
  deep dives on the genuine structural differences: IAM's hierarchy-
  based inheritance, Spanner vs Aurora, Pub/Sub's unified messaging
  model, and global-by-default networking
- ✅ `08-azure.md` — Azure equivalents for every AWS service above,
  with deep dives on Entra ID/RBAC's separate identity model, Cosmos
  DB's tunable consistency, the four-way messaging split, and Front
  Door's convergence

**Section 06 — Cloud is complete.**

## 07 — Kubernetes

- ✅ `01-pods-deployments-services.md` — Pods as the disposable unit;
  the reconciliation-loop pattern; ReplicaSets vs Deployments and how
  rolling updates/rollback actually work; Services and label-selector
  routing
- ✅ `02-ingress.md` — Consolidating LoadBalancer Services into one L7
  entry point; the Ingress object vs the Ingress Controller;
  host/path routing; centralized TLS; annotation portability vs
  Gateway API
- ✅ `03-statefulsets-daemonsets.md` — Stable identity, per-replica
  storage and ordered rollout; what StatefulSets leave to Operators;
  the unreachable-node trap; DaemonSets as one Pod per node
- ✅ `04-jobs-cronjobs.md` — Run-to-completion semantics, retries and
  indexed parallelism; idempotency; CronJob concurrency policy and
  missed schedules
- ✅ `05-volumes.md` — Volume lifetimes; PV, PVC and StorageClass;
  access modes, zonal binding, reclaim policy and snapshots
- ✅ `06-autoscaling.md` — Requests and limits; HPA, VPA, Cluster
  Autoscaler and Karpenter; disruption budgets
- ✅ `07-networking.md` — The Pod network model and CNI; how Service
  IPs work; long-lived connection imbalance; DNS, NetworkPolicy and
  service mesh

**Section 07 — Kubernetes is complete.**

## 08 — Observability

- ✅ `01-logging.md` — Structured logging, correlation IDs, the log
  pipeline, indexing cost, sensitive data
- ✅ `02-metrics.md` — Metric types, cardinality, percentiles and
  histograms, RED/USE
- ✅ `03-tracing.md` — Spans, context propagation, head vs. tail sampling
- ✅ `04-prometheus-grafana.md` — Scraping, storage, PromQL, scaling,
  dashboards
- ✅ `05-opentelemetry-jaeger.md` — OpenTelemetry API, SDK and Collector;
  Jaeger as a trace backend
- ✅ `06-slis-slos-slas.md` — Indicators, objectives, agreements, error
  budgets, dependency arithmetic
- ✅ `07-alerting.md` — Symptom-based paging, burn-rate alerts, routing,
  detecting silence

**Section 08 — Observability is complete.**

## 09 — Security

- ✅ `01-authentication-authorization.md` — Authentication vs. Authorization
- ✅ `02-oauth-oidc-jwt.md` — OAuth, OIDC, and JWT
- ✅ `03-mtls-zero-trust.md` — mTLS and Workload Identity
- ✅ `04-secrets-management.md` — Secrets Management
- ✅ `05-encryption.md` — Encryption in Transit and at Rest
- ✅ `06-abuse-rate-limiting.md` — Rate Limiting for Abuse Prevention
- ✅ `07-pci-gdpr.md` — PCI DSS and GDPR

**Section 09 — Security is complete.**

## 10 — Case Studies

- ✅ `01-social-feed.md` — Design a Social Feed Platform
- ✅ `02-mobile-messaging.md` — Design a Mobile Messaging Platform
- ✅ `03-ride-hailing.md` — Design a Ride-Hailing Platform
- ✅ `04-video-sharing.md` — Design a Video-Sharing Platform
- ✅ `05-file-sync.md` — Design a Cloud File Storage and Sync Platform
- ✅ `06-expense-management.md` — Design an Expense Management Platform
- ✅ `07-payment-processing.md` — Design a Payment Processing System
- ✅ `08-ad-platform.md` — Design an Ad Platform
- ✅ `09-notification-system.md` — Design a Notification System
- ✅ `10-metrics-platform.md` — Design a Metrics Platform
- ✅ `11-feature-flags.md` — Design a Feature Flag Platform

**Section 10 — Case Studies is complete.**

## 11 — Staff Interview

- ✅ `01-staff-vs-senior.md` — Staff vs. Senior Interviews
- ✅ `02-technical-leadership-architecture-reviews.md` — Technical Leadership and Architecture Reviews
- ✅ `03-consensus-without-authority.md` — Driving Consensus Without Authority
- ✅ `04-communicating-tradeoffs.md` — Communicating Tradeoffs
- ✅ `05-migrations-legacy-systems.md` — Migrations and Legacy Systems
- ✅ `06-incident-response-postmortems.md` — Incident Response and Postmortems
- ✅ `07-organizational-design-technical-vision.md` — Organizational Design and Technical Vision

**Section 11 — Staff Interview is complete.**

## Planned

The book covers what it set out to cover. More can always be added, so an
addition has to pass all three tests:

1. A Staff interview is likely to ask about it.
2. No existing chapter explains it well enough to answer.
3. It teaches a way of reasoning, not one more product.

Extend an existing chapter before creating a new one.

In priority order:

- ⬜ **Model answers** — every chapter's interview questions and
  Staff-level follow-ups, collapsed so the reader can try first. Pilot on
  `03-databases/07-redis-deep-dive.md`.
- ⬜ **Disaster recovery and multi-region design** — new chapter in
  `05-system-design/`: RPO and RTO, active-passive vs active-active,
  failover and failback, the cost of each step.
- ⬜ **Behavioral round** — new chapter in `11-staff-interview/`: choosing
  stories, showing scope and influence, answering about failures.
- ⬜ **Overload** — extend
  `05-system-design/07-circuit-breakers-bulkheads-retries.md` with
  backpressure and load shedding.
- ⬜ **Stream processing** — new chapter in `02-messaging/`: windows, event
  time, watermarks, state and checkpoints.
- ⬜ **ID generation** — extend
  `01-distributed-systems/08-partitioning-sharding.md`: UUIDs, time-ordered
  IDs, and their effect on indexes and hot partitions.
- ⬜ **Job scheduler** — new case study: leases, fencing, retries and
  delayed work at scale.

Not planned: more database or cloud-provider deep dives, and more case
studies that only recombine patterns the existing ones already cover.
