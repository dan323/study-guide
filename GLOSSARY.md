# Glossary

Terms are added as chapters introduce them. Each entry links back to the
chapter that defines it in depth — this file gives you the short-form
definition and vocabulary, not the reasoning. Read the linked chapter for
the "why".

Entries are added incrementally as chapters are written; this glossary will
be sparse until more of `01-distributed-systems/` exists.

## Distributed Systems

- **Process** — an independently scheduled unit of execution with its own
  address space. See `01-distributed-systems/01-processes-threads-synchronization.md`.
- **Thread** — a schedulable unit of execution sharing an address space with
  other threads in the same process. See `01-distributed-systems/01-processes-threads-synchronization.md`.
- **Race condition** — an outcome that depends on the non-deterministic
  interleaving of concurrent operations on shared state. See
  `01-distributed-systems/01-processes-threads-synchronization.md`.
- **Critical section** — a region of code that accesses shared state and
  must not be concurrently entered by more than one thread. See
  `01-distributed-systems/01-processes-threads-synchronization.md`.
- **Mutex** — a lock granting exclusive access to a critical section to one
  thread at a time. See `01-distributed-systems/01-processes-threads-synchronization.md`.
- **Deadlock** — a state in which two or more threads are each waiting on a
  resource held by another, and none can proceed. See
  `01-distributed-systems/01-processes-threads-synchronization.md`.
- **Livelock** — a state in which threads actively change state in response
  to each other but make no forward progress. See
  `01-distributed-systems/01-processes-threads-synchronization.md`.
- **Starvation** — a state in which a thread is perpetually denied access to
  a resource it needs, even though the system as a whole is making
  progress. See `01-distributed-systems/01-processes-threads-synchronization.md`.
- **Latency** — the time for one unit of data to travel from sender to
  receiver; bounded by physical distance and the speed of light in fiber.
  See `01-distributed-systems/02-networking-latency-bandwidth.md`.
- **Bandwidth** — the rate at which a link can carry data, measured in bits
  per second. Independent of latency. See
  `01-distributed-systems/02-networking-latency-bandwidth.md`.
- **Bandwidth-delay product (BDP)** — bandwidth × round-trip-time; the
  amount of data that can be in flight on a link at once. Undersized
  windows relative to the BDP silently waste available bandwidth. See
  `01-distributed-systems/02-networking-latency-bandwidth.md`.
- **Tail latency amplification** — in a fan-out request touching many
  downstream dependencies, the probability that at least one dependency
  hits its tail latency grows quickly with fan-out width, making p99 (not
  average) the dominant latency for the aggregate request. See
  `01-distributed-systems/02-networking-latency-bandwidth.md`.
- **Hedged request** — sending a duplicate request to a second replica if
  the first hasn't responded within a threshold, to mitigate tail latency
  amplification. See `01-distributed-systems/02-networking-latency-bandwidth.md`.
- **Crash-stop** — a failure model where a node halts and never acts again.
  See `01-distributed-systems/03-failure-models.md`.
- **Crash-recovery** — a failure model where a node can crash and later
  restart, possibly having lost non-durable state. See
  `01-distributed-systems/03-failure-models.md`.
- **Omission failure** — a node is alive and correct but specific messages
  it should send or receive are silently dropped. See
  `01-distributed-systems/03-failure-models.md`.
- **Byzantine failure** — a failure model where a faulty node may behave
  arbitrarily, including lying or sending contradictory information to
  different peers. See `01-distributed-systems/03-failure-models.md`.
- **FLP impossibility result** — proof that no deterministic protocol
  in a purely asynchronous system can guarantee safety, liveness, and
  fault tolerance simultaneously; real consensus systems relax
  liveness under worst-case conditions. See
  `01-distributed-systems/03-failure-models.md`.
- **Failure detector** — a component providing a best-effort,
  imperfect-by-necessity answer to "is this node alive," tuned along a
  completeness/accuracy tradeoff. See `01-distributed-systems/03-failure-models.md`.
- **Partial failure** — the defining trait of distributed systems: some
  components fail while others keep working, often indistinguishably from
  the caller's perspective. See `01-distributed-systems/03-failure-models.md`.
- **Network partition** — a subset of nodes loses the ability to
  communicate with another subset while both remain internally healthy,
  forcing a consistency/availability tradeoff. See
  `01-distributed-systems/03-failure-models.md`.
- **Split-brain** — two or more nodes simultaneously believe they hold sole
  authority (e.g., leadership), typically caused by misclassifying a slow
  node as dead. See `01-distributed-systems/03-failure-models.md`.
- **CAP theorem** — during a network partition, a system must choose
  between consistency and availability; partition tolerance is not
  optional for a genuinely distributed system. See
  `01-distributed-systems/04-cap-pacelc.md`.
- **PACELC** — extends CAP: absent a partition, a system still trades
  latency against consistency on every operation. See
  `01-distributed-systems/04-cap-pacelc.md`.
- **Linearizability** — the strongest consistency model: the system
  behaves as if there were a single copy of the data, with operations
  taking effect atomically in an order consistent with real time. See
  `01-distributed-systems/05-consistency-models.md`.
- **Causal consistency** — operations that are causally related must be
  seen in the same order by everyone; concurrent, unrelated operations may
  be observed in different orders. See
  `01-distributed-systems/05-consistency-models.md`.
- **Read-your-writes consistency** — a client always sees its own prior
  writes on subsequent reads, even under a weaker global consistency
  model. See `01-distributed-systems/05-consistency-models.md`.
- **Eventual consistency** — the weakest useful guarantee: replicas
  converge to the same value if no new writes occur, with no bound on how
  long convergence takes. See `01-distributed-systems/05-consistency-models.md`.
- **Consensus** — the problem of multiple nodes agreeing on a single value
  or ordered log, satisfying agreement, validity, and termination. See
  `01-distributed-systems/06-consensus-raft-paxos.md`.
- **Raft** — a consensus protocol decomposing the problem into leader
  election, log replication, and safety, using a stable elected leader and
  majority-commit. See `01-distributed-systems/06-consensus-raft-paxos.md`.
- **Paxos** — an earlier consensus protocol using a two-phase
  prepare/accept structure with no inherent stable leader in its base
  form. See `01-distributed-systems/06-consensus-raft-paxos.md`.
- **Quorum** — a subset of nodes (commonly a majority) whose agreement
  is required for an operation; read and write quorums satisfying R +
  W > N are guaranteed to overlap, though overlap alone does not give
  linearizability. See
  `01-distributed-systems/06-consensus-raft-paxos.md`.
- **Single-leader replication** — one replica accepts all writes and
  streams a replication log to followers. See
  `01-distributed-systems/07-replication.md`.
- **Multi-leader replication** — multiple nodes accept writes
  independently (typically one per region) and replicate to each other,
  requiring conflict resolution. See `01-distributed-systems/07-replication.md`.
- **Leaderless replication** — no designated leader; uses quorum
  reads/writes (R + W > N), read repair, and anti-entropy to converge.
  See `01-distributed-systems/07-replication.md`.
- **Last-write-wins (LWW)** — a conflict resolution strategy that keeps
  the write with the later timestamp, silently discarding the other;
  vulnerable to clock skew. See `01-distributed-systems/07-replication.md`.
- **CRDT (conflict-free replicated data type)** — a data structure
  designed so concurrent updates always merge automatically into a
  well-defined result without coordination. See
  `01-distributed-systems/07-replication.md`.
- **Consistent hashing** — a partitioning scheme placing nodes and keys on
  a hash ring so that adding/removing a node only moves roughly 1/N of the
  keys, instead of reshuffling nearly everything. See
  `01-distributed-systems/08-partitioning-sharding.md`.
- **Virtual nodes** — assigning each physical node many positions on a
  consistent-hash ring to smooth load distribution and rebalancing cost.
  See `01-distributed-systems/08-partitioning-sharding.md`.
- **Hot spot** — a partition or key receiving disproportionate load
  relative to others, either from uneven key distribution or from a single
  extremely popular key. See `01-distributed-systems/08-partitioning-sharding.md`.
- **Happened-before relation** — a causal ordering between events defined
  without reference to physical time, via program order and message
  send/receive pairs. See `01-distributed-systems/09-logical-clocks-vector-clocks.md`.
- **Lamport clock** — a single per-process integer counter giving a total
  order consistent with causality, but unable to detect true concurrency.
  See `01-distributed-systems/09-logical-clocks-vector-clocks.md`.
- **Vector clock** — a per-process vector of counters enabling exact
  determination of happened-before versus concurrent for any pair of
  events, at a metadata cost that scales with system size. See
  `01-distributed-systems/09-logical-clocks-vector-clocks.md`.
- **Phi-accrual failure detector** — a failure detector producing a
  continuously valued suspicion level from historical heartbeat
  inter-arrival times, rather than a binary threshold. See
  `01-distributed-systems/10-failure-detection-availability.md`.
- **SWIM** — a scalable gossip-based membership/failure-detection protocol
  using random direct/indirect probing and piggybacked dissemination,
  avoiding O(N²) all-to-all heartbeating. See
  `01-distributed-systems/10-failure-detection-availability.md`.
- **SLI / SLO / SLA** — service level indicator (measured metric),
  objective (internal target), and agreement (external, often contractual
  commitment, typically looser than the SLO). See
  `01-distributed-systems/10-failure-detection-availability.md`.
- **Competing consumers** — a pattern where multiple consumers pull
  from the same queue, each message handled by one of them at a time
  (redelivered if not acknowledged). See
  `02-messaging/01-queues-pubsub-brokers.md`.
- **Log-structured broker** — a messaging model (Kafka) where the broker
  retains a durable, append-only, replayable log per partition, and
  consumers pull from whatever offset they choose rather than having
  messages pushed and removed. See `02-messaging/01-queues-pubsub-brokers.md`.
- **Consumer group** — a set of consumers that exclusively divide up a
  topic's partitions; different consumer groups reading the same topic are
  fully independent. See `02-messaging/02-kafka-internals.md`.
- **In-sync replica set (ISR)** — the set of a Kafka partition's
  replicas currently caught up enough to be eligible to become leader
  without data loss; `acks=all` waits for the current ISR, so pair it with
  `min.insync.replicas=2`, which fails those writes when the ISR has shrunk
  to the leader alone. See `02-messaging/02-kafka-internals.md`.
- **At-most-once / at-least-once / exactly-once** — delivery semantics;
  no mechanism can guarantee true exactly-once across an unreliable
  network — real "exactly-once" systems provide at-least-once delivery
  plus idempotent processing. See
  `02-messaging/03-delivery-semantics-ordering.md`.
- **Idempotency key** — a unique identifier attached to a logical
  operation (shared across retries of that same operation) letting a
  receiver detect and no-op on duplicates. See
  `02-messaging/03-delivery-semantics-ordering.md`.
- **Poison message** — a message that will never be processed
  successfully regardless of how many times it's retried, as opposed to a
  transient failure. See `02-messaging/04-dead-letter-retry-poison.md`.
- **Dead letter queue (DLQ)** — where messages go after exceeding a retry
  limit or failing unprocessably, unblocking the main pipeline while
  preserving the message for investigation. See
  `02-messaging/04-dead-letter-retry-poison.md`.
- **Dual-write problem** — the impossibility of atomically writing to a
  database and publishing a message to a separate broker as two
  independent operations. See `02-messaging/05-outbox-inbox-saga.md`.
- **Transactional outbox pattern** — writing an event to an outbox table
  in the same local database transaction as a business state change, with
  a separate relay reliably publishing it afterward. See
  `02-messaging/05-outbox-inbox-saga.md`.
- **Inbox pattern** — a consumer-side transactional table recording
  processed event IDs to detect and ignore duplicate deliveries before
  business logic executes twice. See `02-messaging/05-outbox-inbox-saga.md`.
- **Saga pattern** — coordinating a business operation across multiple
  independently-owned services via a sequence of local transactions and
  compensating transactions on failure, instead of a distributed
  transaction. See `02-messaging/05-outbox-inbox-saga.md`.
- **Compensating transaction** — a deliberately designed, business-
  meaningful operation that undoes the effect of an already-completed saga
  step; not an automatic rollback. See `02-messaging/05-outbox-inbox-saga.md`.
- **CQRS (Command Query Responsibility Segregation)** — separating the
  write model (validates and applies commands) from one or more read
  models (optimized per query), synchronized via events and therefore
  eventually consistent. See `02-messaging/06-cqrs-event-sourcing.md`.
- **Event sourcing** — storing the sequence of state-changing events as
  the source of truth and deriving current state by folding over them,
  rather than storing current state directly. See
  `02-messaging/06-cqrs-event-sourcing.md`.
- **Snapshotting (event sourcing)** — periodically persisting a
  precomputed, regenerable fold result so state reconstruction only
  replays events since the last snapshot. See
  `02-messaging/06-cqrs-event-sourcing.md`.
- **Write-ahead log (WAL)** — a durable, sequential log of intended
  changes written before they're applied, underlying atomicity,
  durability, and physical replication. See `03-databases/01-acid-base.md`.
- **ACID** — atomicity, consistency, isolation, durability; ACID's
  "consistency" (constraint satisfaction on one instance) is distinct from
  CAP's "consistency" (cross-replica recency agreement). See
  `03-databases/01-acid-base.md`.
- **BASE** — basically available, soft state, eventually consistent; the
  availability-favoring counterpart to ACID, sitting at the opposite end
  of the PACELC spectrum, not a competing standard. See
  `03-databases/01-acid-base.md`.
- **MVCC (multi-version concurrency control)** — storing multiple
  versions of a row so readers see a consistent snapshot without blocking
  writers, and vice versa; requires garbage collection (e.g., PostgreSQL's
  VACUUM) of old versions. See `03-databases/02-mvcc-isolation-levels.md`.
- **Write skew** — an isolation anomaly where two transactions each
  read overlapping data and write disjoint data such that neither
  write individually conflicts, but their combination violates an
  invariant; only prevented by true Serializable isolation (Oracle's
  `SERIALIZABLE` is snapshot isolation and still allows it) or
  explicit locks or constraints. See
  `03-databases/02-mvcc-isolation-levels.md`.
- **Serializable Snapshot Isolation (SSI)** — achieves full serializability
  under MVCC by detecting dangerous read/write dependency cycles among
  concurrent transactions and aborting one side, requiring
  application-level retry. See `03-databases/02-mvcc-isolation-levels.md`.
- **Pessimistic locking** — acquiring a lock before reading/modifying
  data, preventing conflicts up front at the cost of blocking and
  deadlock risk. See `03-databases/03-locking-optimistic-pessimistic.md`.
- **Optimistic locking** — proceeding without locking and checking a
  version marker at commit time, rejecting and retrying on conflict; best
  under low contention. See `03-databases/03-locking-optimistic-pessimistic.md`.
- **B-tree** — a balanced, in-place-sorted index structure giving
  predictable reads and range scans at the cost of random-I/O writes and
  page splits. See `03-databases/04-indexing-btree-lsm.md`.
- **LSM tree (log-structured merge-tree)** — an index/storage structure
  buffering writes in memory and flushing sorted, immutable SSTables via
  sequential I/O, trading read amplification (mitigated by bloom filters
  and compaction) for write throughput. See
  `03-databases/04-indexing-btree-lsm.md`.
- **Bloom filter** — a compact probabilistic structure that can definitely
  rule out (never definitely confirm) a key's presence, used to skip
  unnecessary SSTable reads. See `03-databases/04-indexing-btree-lsm.md`.
- **Physical vs. logical replication** — physical replication ships the
  WAL byte-for-byte for an exact same-version copy; logical replication
  decodes row-level changes for selective, cross-version, or non-database
  consumers (CDC). See `03-databases/05-replication-partitioning-db.md`.
- **Inverted index** — an index mapping terms to the documents containing
  them, the structural basis of full-text search engines like
  Elasticsearch. See `03-databases/08-elasticsearch-deep-dive.md`.
- **BM25** — the relevance-scoring algorithm balancing term frequency,
  inverse document frequency, and field-length normalization used to rank
  (not just filter) search results. See
  `03-databases/08-elasticsearch-deep-dive.md`.
- **Wide partition** — a Cassandra partition whose row count grows
  unboundedly under one partition key, concentrating load and degrading
  performance on its replica nodes. See `03-databases/10-cassandra-deep-dive.md`.
- **Merkle tree** — a tree of hashes letting two replicas efficiently
  identify which specific data ranges differ, without comparing full
  datasets; used in anti-entropy repair. See
  `03-databases/10-cassandra-deep-dive.md`.
- **Column-oriented storage** — storing each column's values contiguously
  rather than each row, dramatically reducing I/O and improving
  compression for aggregate queries touching few columns across many
  rows. See `03-databases/11-clickhouse-deep-dive.md`.
- **Vectorized query execution** — processing data in large batches
  rather than row-by-row, amortizing per-operation overhead; complements
  columnar storage. See `03-databases/11-clickhouse-deep-dive.md`.
- **Head-of-line blocking** — a structural consequence of TCP's in-order
  delivery guarantee: a single lost segment blocks delivery of every
  later segment already received, even if unrelated. See
  `04-networking/01-tcp-udp-congestion-control.md`.
- **Congestion window (cwnd)** — the amount of unacknowledged data a
  TCP sender may have in flight, grown via slow start and congestion
  avoidance; on loss it is roughly halved (duplicate ACKs) or reset to
  one segment (timeout). See
  `04-networking/01-tcp-udp-congestion-control.md`.
- **BBR** — a congestion control algorithm that models actual bottleneck
  bandwidth and RTT directly rather than treating all packet loss as a
  congestion signal. See `04-networking/01-tcp-udp-congestion-control.md`.
- **Perfect forward secrecy** — a property of ephemeral key exchange
  ensuring a future compromise of a server's long-term key cannot
  decrypt previously captured sessions; TLS 1.3 PSK-only resumption
  and 0-RTT data do not have it. See `04-networking/02-tls-mtls.md`.
- **mTLS (mutual TLS)** — extends TLS so the client also presents a
  certificate, giving the server cryptographic proof of client identity
  at the transport layer; standard for service-to-service auth. See
  `04-networking/02-tls-mtls.md`.
- **QUIC** — the transport protocol underlying HTTP/3, built on UDP,
  delivering data in order per stream rather than per connection
  (congestion control stays connection-wide) to eliminate
  transport-layer head-of-line blocking; also enables connection
  migration. See `04-networking/03-http-versions.md`.
- **Stream multiplexing (HTTP/2)** — interleaving multiple independent
  request/response streams over one TCP connection, solving
  application-layer head-of-line blocking (but not transport-layer). See
  `04-networking/03-http-versions.md`.
- **gRPC** — a schema-first RPC framework built on HTTP/2 using compact
  binary protobuf serialization and generated, compile-time-checked
  client/server code; best for internal service-to-service traffic. See
  `04-networking/04-grpc-vs-rest.md`.
- **TTL (DNS/cache)** — how long a resolver or cache may serve a value
  before re-fetching it from the source; not a hard upper bound for
  DNS, since open connections and some clients keep using old
  addresses. A direct freshness-vs-efficiency tradeoff, requiring
  advance lowering before a planned migration. See
  `04-networking/05-dns.md`.
- **Cache-busting via versioned URLs** — giving updated content a new URL
  (version/hash-based) rather than invalidating a cached object in place,
  sidestepping invalidation propagation timing. See `04-networking/06-cdn.md`.
- **L4 vs. L7 load balancing** — L4 routes on IP/port alone (fast,
  protocol-agnostic); L7 terminates the connection and routes on parsed
  application content (URL, headers), at higher per-request cost. See
  `04-networking/07-load-balancers-reverse-proxies.md`.
- **Connection pool exhaustion** — every pooled connection is checked out;
  distinguishable as genuine capacity shortfall (fixed by resizing) versus
  a connection leak (only delayed by resizing). See
  `04-networking/08-connection-pooling-keepalive.md`.
- **Half-open connection** — a kept-alive/pooled connection that has
  silently died (crash, dropped NAT state) while the holder still
  believes it's healthy; a concrete recurrence of the "dead or slow"
  undecidability problem. See `04-networking/08-connection-pooling-keepalive.md`.
- **Happens-before (Java Memory Model)** — the JMM's relation defining
  which writes are guaranteed visible, and in what order, to other
  threads; the real, complete guarantee behind `synchronized` and
  `volatile`. See `01-distributed-systems/11-java-concurrency-in-practice.md`.
- **`volatile` (Java)** — guarantees visibility and ordering for reads/
  writes of a single field, but never atomicity for compound operations
  like `x++`. See `01-distributed-systems/11-java-concurrency-in-practice.md`.
- **`ReentrantLock` (Java)** — an explicit lock offering `tryLock`,
  timeouts, interruptibility, and fairness beyond `synchronized`, at the
  cost of requiring manual, `finally`-guaranteed unlocking. See
  `01-distributed-systems/11-java-concurrency-in-practice.md`.
- **`ThreadLocal` (Java)** — gives each thread its own copy of a
  variable, sidestepping synchronization for per-thread state; must be
  explicitly cleared in pooled-thread executors to avoid leaking state
  across unrelated tasks. See `01-distributed-systems/11-java-concurrency-in-practice.md`.
- **Cursor-based (keyset) pagination** — paginating by encoding the
  last-seen item's unique sort key rather than an offset, avoiding
  expensive row-skip costs and staying stable under concurrent inserts
  and deletes. See `05-system-design/03-api-design.md`.
- **Idempotency key (API)** — a client-generated key, reused across
  retries of the same logical operation, letting a server detect and
  no-op on duplicate mutating requests. See `05-system-design/03-api-design.md`.
- **Cache-aside / write-through / write-back** — three
  cache-consistency strategies: cache-aside populates reactively on
  miss (safest default; set a TTL); write-through updates cache and
  store synchronously, though not atomically (read-after-write
  consistency, higher write latency); write-back acknowledges from the
  cache and flushes to the store asynchronously (lowest latency, real
  data-loss risk). See `05-system-design/04-caching-strategies.md`.
- **Thundering herd** — many concurrent requests missing a just-expired
  cache key simultaneously, all hitting the backing store at once. See
  `05-system-design/04-caching-strategies.md`.
- **Token bucket** — a rate-limiting algorithm with independent burst
  (bucket capacity) and sustained-rate (refill rate) parameters; the
  common default for API rate limiting. See `05-system-design/06-rate-limiting.md`.
- **Circuit breaker** — wraps calls to a dependency and fails fast once
  its failure rate crosses a threshold (closed/open/half-open states),
  protecting both caller and callee from cascading failure. See
  `05-system-design/07-circuit-breakers-bulkheads-retries.md`.
- **Bulkhead** — isolating resources (thread/connection pools) per
  dependency so one dependency's failure can only exhaust its own
  allocated capacity, not resources shared by unrelated work. See
  `05-system-design/07-circuit-breakers-bulkheads-retries.md`.
- **Deploy vs. release** — the core distinction feature flags formalize:
  shipping code (deploy) is independent of exposing its functionality to
  users (release), enabling fast, deploy-free rollback. See
  `05-system-design/08-feature-flags.md`.
- **Canary deployment** — routing a small, gradually increasing fraction
  of traffic to a new version first, bounding blast radius during the
  riskiest early phase, before full rollout. See
  `05-system-design/09-deployment-strategies.md`.
- **Blue-green deployment** — maintaining two full environments and
  switching traffic between them instantly, providing the fastest
  possible rollback at the cost of temporarily doubled infrastructure.
  See `05-system-design/09-deployment-strategies.md`.
- **IAM role** — an identity with no credentials of its own; a principal
  assumes it via STS and receives short-lived, auto-expiring temporary
  credentials scoped to the role's permission policy. See
  `06-cloud/01-iam.md`.
- **Identity-based vs. resource-based policy** — an identity-based
  policy attaches to a user/role/group and states what that principal
  can do; a resource-based policy attaches to a resource (e.g. an S3
  bucket) and states who can reach it, independent of the caller's own
  policy — the mechanism behind cross-account and public access. See
  `06-cloud/01-iam.md`.
- **Explicit deny (IAM)** — an explicit `Deny` statement in any
  applicable IAM policy overrides every `Allow`, anywhere in the
  evaluated policy set; the only reliable way to guarantee an action is
  blocked. See `06-cloud/01-iam.md`.
- **Trust policy vs. permission policy (IAM role)** — a role's trust
  policy specifies who can assume it; its permission policy specifies
  what it can do once assumed. See `06-cloud/01-iam.md`.
- **Permission boundary** — a policy capping the maximum permissions one
  IAM identity's own policies can ever grant, without granting anything
  itself. See `06-cloud/01-iam.md`.
- **Service Control Policy (SCP)** — an AWS Organizations-level policy
  capping the maximum permissions available to principals in member
  accounts of an organization or organizational unit, including their
  root users but not the management account or service-linked roles;
  never grants, only restricts. See `06-cloud/01-iam.md`.
- **EBS vs. instance store** — EBS is network-attached block storage,
  replicated within an AZ, persisting independent of instance
  lifecycle; instance store is physically local, faster, and lost on
  stop/terminate. See `06-cloud/02-ec2-s3-rds-aurora.md`.
- **Durability vs. availability (S3)** — durability is whether data is
  ever lost (S3: ~11 nines); availability is whether a request succeeds
  right now (S3 Standard: designed for 99.99%, SLA 99.9%) — a transient
  failure can reduce availability without any data loss. See
  `06-cloud/02-ec2-s3-rds-aurora.md`.
- **RDS Multi-AZ vs. read replica** — a Multi-AZ instance deployment
  keeps a synchronous, non-readable standby for automatic failover
  (Multi-AZ DB clusters instead have two readable standbys); a read replica is
  asynchronous, readable, and scales reads — neither substitutes for
  the other. See `06-cloud/02-ec2-s3-rds-aurora.md`.
- **Aurora storage quorum** — Aurora's storage layer replicates 6 ways
  across 3 AZs, acknowledging writes at a 4-of-6 quorum, with a 3-of-6
  read quorum used for recovery and repair (normal reads go to a single
  up-to-date node); since 4+3 > 6, any write and read quorum are
  guaranteed to overlap. See `06-cloud/02-ec2-s3-rds-aurora.md`.
- **Cold start (Lambda)** — the added Init-phase latency (runtime
  startup, module-level code execution) paid when an invocation has no
  already-warm, frozen execution environment to reuse. See
  `06-cloud/03-lambda.md`.
- **Reserved vs. provisioned concurrency (Lambda)** — reserved
  concurrency guarantees and caps one function's slice of an account's
  shared concurrency pool (a bulkhead); provisioned concurrency
  pre-warms execution environments to eliminate cold starts, billed
  continuously. See `06-cloud/03-lambda.md`.
- **Visibility timeout (SQS)** — the window after a consumer receives a
  message during which it's hidden from other consumers; if not deleted
  before the timeout elapses, it becomes visible again for redelivery —
  the actual at-least-once delivery mechanism, requiring idempotent
  consumers. See `06-cloud/04-sqs-sns-kinesis.md`.
- **SNS + SQS fan-out** — pairing an SNS topic with one dedicated SQS
  queue per subscriber, converting SNS's transient push-and-forget
  delivery into a durable, retryable, independently-paced buffer per
  downstream service. See `06-cloud/04-sqs-sns-kinesis.md`.
- **Kinesis shard** — a Kinesis Data Stream's explicitly provisioned
  partition, with a fixed throughput ceiling; scaling a stream in
  provisioned mode requires an explicit reshard (split/merge), unlike a
  self-managed Kafka cluster's more automatic rebalancing. See
  `06-cloud/04-sqs-sns-kinesis.md`.
- **CloudFront cache key** — the set of dimensions (path, plus any
  configured headers/cookies/query strings) that determine whether two
  requests hit the same cached object; too narrow risks serving stale
  or wrong content across users, too wide fragments the cache toward a
  near-zero hit rate. See `06-cloud/05-cloudfront.md`.
- **Origin Access Control (OAC)** — a CloudFront mechanism letting an S3
  origin's bucket policy allow requests only from a specific
  distribution, keeping the origin unreachable directly — effective
  only if the bucket isn't also left publicly readable. See
  `06-cloud/05-cloudfront.md`.
- **ECS vs. EKS** — ECS is AWS-proprietary and operationally simpler;
  EKS runs standard, portable Kubernetes at the cost of a larger
  operational surface even with a managed control plane. See
  `06-cloud/06-ecs-vs-eks.md`.
- **Fargate** — a launch type (ECS or EKS) that removes the underlying
  EC2 instance layer entirely, billing the vCPU and memory each task or
  Pod requests for as long as it runs, used or not.
  See `06-cloud/06-ecs-vs-eks.md`.
- **GCP IAM hierarchy inheritance** — GCP IAM policy bindings attach at
  any level of the Organization → Folder → Project → Resource hierarchy
  and inherit downward by default; IAM deny and principal access
  boundary policies cap access, while Organization Policies constrain
  resource configuration. See
  `06-cloud/07-gcp.md`.
- **Cloud Spanner** — a globally-distributed, externally consistent
  relational database using TrueTime (bounded clock uncertainty via
  atomic clocks/GPS) to order transactions across regions; a distinct
  architecture from Aurora's single-region quorum-replicated storage,
  not an equivalent (the closest AWS analogue is Aurora DSQL). See
  `06-cloud/07-gcp.md`.
- **Pub/Sub (GCP)** — a unified messaging service where each
  subscription to a topic is natively durable (an ack deadline analogous
  to SQS's visibility timeout), covering what AWS splits across SNS and
  SQS in one service; it is not a sharded, ordered log like Kinesis (GCP
  offers Managed Service for Apache Kafka for that). See
  `06-cloud/07-gcp.md`.
- **Entra ID vs. Azure RBAC** — Azure separates identity (Microsoft
  Entra ID: who exists) from authorization (Azure RBAC: role
  assignments at a scope) into two distinct services, as GCP does with
  Cloud Identity and Cloud IAM, and unlike AWS IAM's own users and
  roles. See `06-cloud/08-azure.md`.
- **Cosmos DB tunable consistency** — five explicit consistency levels,
  set per account and overridable per request (strong, bounded
  staleness, session, consistent prefix, eventual), making the
  consistency/latency tradeoff an application-level choice rather than
  one fixed architectural commitment. See `06-cloud/08-azure.md`.
- **Azure's four-way messaging split** — Queue Storage (SQS-like),
  Service Bus (topics/subscriptions/sessions, SQS+SNS richness in one),
  Event Grid (reactive routing, EventBridge-like), and Event Hubs
  (Kinesis/Kafka-equivalent partitioned log) — split by broker feature
  richness rather than AWS's delivery-model split. See
  `06-cloud/08-azure.md`.
- **Reconciliation loop** — the pattern behind every Kubernetes
  controller: continuously compare desired state (submitted spec) to
  actual cluster state and take corrective action to close any gap,
  rather than executing a one-time imperative command. See
  `07-kubernetes/01-pods-deployments-services.md`.
- **Pod** — Kubernetes's smallest deployable unit: one or more
  containers sharing a network namespace and storage volumes,
  scheduled and lifecycled together; disposable by design — containers
  can restart inside it, but a lost Pod is replaced by its controller,
  never resurrected. See
  `07-kubernetes/01-pods-deployments-services.md`.
- **ReplicaSet vs. Deployment** — a ReplicaSet ensures N replicas of a
  Pod template exist; a Deployment manages which ReplicaSet is
  currently live, implementing rolling updates by scaling a new
  ReplicaSet up as the old one scales down, gated by readiness probes.
  See `07-kubernetes/01-pods-deployments-services.md`.
- **Service (Kubernetes)** — a stable virtual IP/DNS name routing to
  whichever Pods currently match a label selector, rather than to any
  specific Pod identity — lets a rolling update shift live traffic
  without any change to the Service's own configuration. See
  `07-kubernetes/01-pods-deployments-services.md`.
- **Ingress vs. Ingress Controller** — an Ingress object declares
  host/path-to-Service routing rules and does nothing on its own; an
  Ingress Controller watches Ingress objects (the same reconciliation-
  loop pattern) and programs an actual proxy/load balancer to match.
  See `07-kubernetes/02-ingress.md`.
- **StatefulSet** — a controller giving each replica a stable ordinal
  name, DNS record and volume claim, with ordered rollout; it manages
  identity, not data replication or failover. See
  `07-kubernetes/03-statefulsets-daemonsets.md`.
- **DaemonSet** — a controller running one copy of a Pod on every
  matching node. See `07-kubernetes/03-statefulsets-daemonsets.md`.
- **Job / CronJob** — a Job runs Pods until the work completes; a
  CronJob creates Jobs on a schedule. Neither guarantees exactly-once
  execution. See `07-kubernetes/04-jobs-cronjobs.md`.
- **PersistentVolume, PersistentVolumeClaim, StorageClass** — a piece of
  storage, a request for storage, and the recipe for provisioning it on
  demand. See `07-kubernetes/05-volumes.md`.
- **HPA / VPA / Cluster Autoscaler** — respectively scale Pod count, Pod
  resource requests, and node count. See `07-kubernetes/06-autoscaling.md`.
- **PodDisruptionBudget** — a limit on how many of a workload's Pods
  voluntary disruptions may take down at once. See
  `07-kubernetes/06-autoscaling.md`.
- **CNI (Container Network Interface)** — the plugin interface through
  which the Kubernetes Pod network is implemented. See
  `07-kubernetes/07-networking.md`.
- **NetworkPolicy** — rules restricting which traffic may reach or leave
  selected Pods, effective only if the CNI plugin enforces them. See
  `07-kubernetes/07-networking.md`.
- **Service mesh** — a proxy data plane plus control plane providing
  mTLS, request-level balancing, retries and telemetry outside
  application code. See `07-kubernetes/07-networking.md`.
- **Observability** — the ability to explain a system's behavior from the logs, metrics and traces it emits. See
  `08-observability/01-logging.md`.
- **Cardinality** — the number of distinct series a metric produces, at most the product of its label cardinalities; the main driver of metrics cost. See
  `08-observability/02-metrics.md`.
- **Trace and span** — a span is one timed operation; a trace is the tree of spans sharing a trace ID. See
  `08-observability/03-tracing.md`.
- **Tail sampling** — deciding whether to keep a trace after it completes, so errors and slow requests can be retained. See
  `08-observability/03-tracing.md`.
- **PromQL** — the Prometheus query language. See
  `08-observability/04-prometheus-grafana.md`.
- **OpenTelemetry** — a vendor-neutral standard and tooling for producing and transporting telemetry; not a storage backend. See
  `08-observability/05-opentelemetry-jaeger.md`.
- **SLI / SLO / SLA** — a measurement of user experience, an internal target for it, and a contract with consequences. See
  `08-observability/06-slis-slos-slas.md`.
- **Error budget** — the amount of failure an SLO permits, 1 minus the target, over its window. See
  `08-observability/06-slis-slos-slas.md`.
- **Burn rate** — how fast an error budget is being spent relative to a rate that would use exactly all of it over the window. See
  `08-observability/07-alerting.md`.
- **Authentication vs. authorization** — establishing who is calling, and deciding what they may do. See
  `09-security/01-authentication-authorization.md`.
- **OAuth 2.0 and OIDC** — delegated access, and the login layer built on top of it. See
  `09-security/02-oauth-oidc-jwt.md`.
- **JWT** — a signed, readable token format carrying claims; signed is not encrypted. See
  `09-security/02-oauth-oidc-jwt.md`.
- **Zero trust** — authenticating and authorizing every call regardless of network location. See
  `09-security/03-mtls-zero-trust.md`.
- **Envelope encryption** — encrypting data with a data key that is itself encrypted by a key held in a KMS. See
  `09-security/05-encryption.md`.
- **Crypto-shredding** — making data unrecoverable by destroying its key. See
  `09-security/05-encryption.md`.
- **Credential stuffing** — trying leaked username and password pairs against another service. See
  `09-security/06-abuse-rate-limiting.md`.
- **Architecture decision record** — a short record of a decision, its context and consequences. See
  `11-staff-interview/02-technical-leadership-architecture-reviews.md`.
- **Strangler fig** — replacing a system incrementally behind a routing facade. See
  `11-staff-interview/05-migrations-legacy-systems.md`.
- **Conway's law** — system designs mirror the communication structure of their builders. See
  `11-staff-interview/07-organizational-design-technical-vision.md`.
- **Fan-out on write vs. on read** — building each reader's feed when a post is made, or assembling it when the feed is read. See
  `10-case-studies/01-social-feed.md`.
- **Geospatial cell index** — mapping coordinates to discrete cells so that nearby items can be found by key lookup. See
  `10-case-studies/03-ride-hailing.md`.
- **Adaptive bitrate streaming** — serving media as short segments in several qualities so the player can switch with network conditions. See
  `10-case-studies/04-video-sharing.md`.
- **Double-entry ledger** — recording every money movement as balancing debit and credit entries. See
  `10-case-studies/07-payment-processing.md`.
- **Reconciliation** — comparing internal records with an external source of truth and resolving the differences. See
  `10-case-studies/07-payment-processing.md`.
- **Budget pacing** — spreading an advertising budget over its period instead of spending it as fast as traffic allows. See
  `10-case-studies/08-ad-platform.md`.
- **Downsampling** — replacing old high-resolution samples with coarser aggregates to save storage and speed up long queries. See
  `10-case-studies/10-metrics-platform.md`.
- **Local flag evaluation** — evaluating feature flags inside the application from a cached copy of the rules. See
  `10-case-studies/11-feature-flags.md`.
