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
- **FLP impossibility result** — proof that no algorithm in a purely
  asynchronous system can guarantee safety, liveness, and fault tolerance
  simultaneously; real consensus systems relax liveness under worst-case
  conditions. See `01-distributed-systems/03-failure-models.md`.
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
- **Quorum** — a subset of nodes (commonly a majority) whose agreement is
  required for an operation; any two quorums satisfying R + W > N are
  guaranteed to overlap. See `01-distributed-systems/06-consensus-raft-paxos.md`.
- **Single-leader replication** — one replica accepts all writes and
  streams a replication log to followers. See
  `01-distributed-systems/07-replication.md`.
- **Multi-leader replication** — multiple nodes accept writes
  independently (typically one per region) and replicate to each other,
  requiring conflict resolution. See `01-distributed-systems/07-replication.md`.
- **Leaderless replication** — no designated leader; correctness provided
  by quorum reads/writes (R + W > N), read repair, and anti-entropy. See
  `01-distributed-systems/07-replication.md`.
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
