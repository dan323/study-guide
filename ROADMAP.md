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

**Section 01 — Distributed Systems is complete.**

## 02 — Messaging

- ⬜ Queues vs pub/sub vs log-structured brokers
- ⬜ Kafka internals (partitions, offsets, consumer groups, replication)
- ⬜ RabbitMQ vs Kafka vs SQS
- ⬜ Delivery semantics: at-most-once, at-least-once, exactly-once
- ⬜ Ordering guarantees and partition keys
- ⬜ Dead letter queues, retry queues, poison messages
- ⬜ Idempotency, outbox pattern, inbox pattern
- ⬜ Saga pattern, CQRS, event sourcing

## 03 — Databases

- ⬜ ACID vs BASE
- ⬜ MVCC and isolation levels
- ⬜ Optimistic vs pessimistic locking
- ⬜ Indexing internals (B-tree, LSM tree)
- ⬜ Replication and partitioning strategies
- ⬜ PostgreSQL deep dive
- ⬜ Redis deep dive
- ⬜ Elasticsearch deep dive
- ⬜ MongoDB deep dive
- ⬜ Cassandra deep dive
- ⬜ ClickHouse deep dive

## 04 — Networking

- ⬜ TCP vs UDP, congestion control
- ⬜ TLS handshake and mTLS
- ⬜ HTTP/1.1 vs HTTP/2 vs HTTP/3
- ⬜ gRPC vs REST
- ⬜ DNS resolution and failure modes
- ⬜ CDNs
- ⬜ Load balancers and reverse proxies (L4 vs L7)
- ⬜ Connection pooling and keep-alive

## 05 — System Design

- ⬜ Interview methodology (how to run the 45 minutes)
- ⬜ Capacity estimation
- ⬜ API design
- ⬜ Caching strategies (cache-aside, write-through, write-back)
- ⬜ Bloom filters
- ⬜ Rate limiting algorithms
- ⬜ Circuit breakers, bulkheads, retries, backoff
- ⬜ Feature flags
- ⬜ Deployment strategies (blue-green, canary, rolling)
- ⬜ Autoscaling and cost optimization

## 06 — Cloud

- ⬜ IAM
- ⬜ EC2, S3, RDS, Aurora
- ⬜ Lambda
- ⬜ SQS, SNS, Kinesis
- ⬜ CloudFront
- ⬜ ECS vs EKS

## 07 — Kubernetes

- ⬜ Pods, Deployments, Services
- ⬜ Ingress
- ⬜ StatefulSets, DaemonSets
- ⬜ Jobs, CronJobs
- ⬜ Volumes
- ⬜ Autoscaling (HPA/VPA/cluster autoscaler)
- ⬜ Kubernetes networking (CNI, service mesh)

## 08 — Observability

- ⬜ Logging
- ⬜ Metrics
- ⬜ Tracing
- ⬜ Prometheus, Grafana
- ⬜ OpenTelemetry, Jaeger
- ⬜ Alerting
- ⬜ SLIs, SLOs, SLAs

## 09 — Security

- ⬜ OAuth, OIDC, JWT
- ⬜ mTLS
- ⬜ Secrets management
- ⬜ Encryption at rest and in transit
- ⬜ PCI, GDPR
- ⬜ Rate limiting for abuse prevention
- ⬜ Authentication vs authorization

## 10 — Case Studies

- ⬜ Design a microblogging / social feed platform
- ⬜ Design a mobile messaging platform
- ⬜ Design a ride-hailing platform
- ⬜ Design a video-sharing platform
- ⬜ Design a cloud file storage/sync platform
- ⬜ Design an Expense Management platform
- ⬜ Design a Payment Processing system
- ⬜ Design an Ad Platform
- ⬜ Design a Notification System
- ⬜ Design a Metrics Platform
- ⬜ Design a Feature Flag Platform

## 11 — Staff Interview

- ⬜ How Staff interviews differ from Senior interviews
- ⬜ Technical leadership and architecture reviews
- ⬜ Driving consensus without authority
- ⬜ Communicating tradeoffs
- ⬜ Migration strategies and legacy systems
- ⬜ Incident response and postmortems
- ⬜ Organizational design and technical vision
