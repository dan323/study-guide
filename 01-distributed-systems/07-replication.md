# Replication

## Motivation

Chapter 6 covered consensus as the expensive, strong-consistency mechanism
you reach for when you have a small amount of critical coordination data.
But the overwhelming majority of data in a real system — user records,
orders, events, documents — is replicated using cheaper mechanisms that
make different tradeoffs. This chapter is about *why* you replicate data at
all, the three structural approaches to doing it (single-leader,
multi-leader, leaderless), and the very specific new class of bugs each
approach introduces.

Replication exists to solve two problems that have nothing to do with each
other, and conflating them is a common mistake: **durability/availability**
(don't lose data or go down if one machine dies) and **read scaling**
(serve more read traffic than one machine can handle by spreading reads
across copies). A design that only needs the first doesn't necessarily need
the complexity that comes with optimizing for the second, and vice versa.

## Intuition

Replication is keeping multiple copies of the same notebook so that if one
copy is destroyed, the information survives, and so that more than one
person can read from a copy at once without waiting in line. The entire
difficulty of replication is not making copies — copying is trivial — it's
keeping the copies in agreement about what the "current" content is, given
that updates happen continuously and copies can't be updated everywhere
simultaneously.

## Deep explanation

### Single-leader replication

One replica is designated the leader; all writes go through it. The leader
appends each write to a **replication log** and streams that log to
follower replicas, which apply the writes in the same order. Reads can be
served from the leader (freshest) or from followers (cheaper, but
potentially stale, per chapter 5's read-your-writes discussion). A leader
read is not automatically linearizable: a leader cut off from the majority
may not know it has been replaced, and will serve stale data. It has to
confirm it is still leader before answering (Raft's ReadIndex), or hold a
time-bounded lease that relies on bounded clock drift.

<a id="fig-single-leader-topology"></a>
**Figure 1.7.1: single-leader topology with writes through the leader, reads from followers**

```mermaid
flowchart LR
    Client -->|writes| Leader
    Leader -->|replicates| F1[Follower 1]
    Leader -->|replicates| F2[Follower 2]
    Client2[Client] -->|reads, tolerant of staleness| F1
    Client2 -->|reads, tolerant of staleness| F2
```

This is by far the most common replication topology in production
relational databases. Its central design decision is **synchronous vs.
asynchronous replication**:

- **Synchronous**: the leader waits for at least one follower to
  acknowledge before confirming the write to the client. Guarantees the
  follower has an up-to-date copy (useful for failover — promoting that
  follower loses no data), but the client-visible write latency now
  includes a round trip to that follower — the EL cost from PACELC again.
- **Asynchronous**: the leader confirms the write to the client
  immediately, and streams to followers in the background. Lower latency,
  but if the leader crashes before a follower catches up, those last few
  writes are lost — permanently, because the client already believes they
  succeeded.
- **Semi-synchronous** (the common real-world compromise): one follower is
  synchronous (so while that follower is healthy, a second durable,
  up-to-date copy exists), the rest are asynchronous (avoiding the cost of
  waiting on every replica). If the synchronous follower is lost, the system
  must block writes, make another follower synchronous, or degrade to
  asynchronous. MySQL's semisynchronous replication degrades after
  `rpl_semi_sync_source_timeout` (10 seconds by default) with no
  acknowledgment, and writes confirmed while degraded can be lost on
  failover.

**Failover.** When the leader dies, the system must detect the failure
(chapter 3's undecidable "dead or slow" problem, mitigated but never fully
solved by a failure detector), elect a new leader (often via the consensus
mechanisms in chapter 6 — this is precisely where Raft/Paxos-style
consensus and application-level replication meet), and redirect clients.
The dangerous case: if the old leader had accepted writes that hadn't yet
replicated to the newly promoted follower, and the old leader later
recovers and rejoins, you have two divergent histories to reconcile — the
same split-brain risk from chapter 3, and the reason a demoted former
leader must be forced to discard any unreplicated writes it made (or the
new leader's log must be treated as authoritative, with the old leader's
extra entries discarded) rather than trying to merge both.

### Multi-leader replication

Multiple nodes each accept writes independently and replicate to each
other — typically one leader per data center or region, so local writes
avoid a cross-region round trip.

<a id="fig-multi-leader-topology"></a>
**Figure 1.7.2: two regional leaders accepting local writes and replicating bidirectionally**

```mermaid
flowchart LR
    subgraph Region A
        C1[Client] --> LA[Leader A]
    end
    subgraph Region B
        C2[Client] --> LB[Leader B]
    end
    LA <-->|async replication,<br/>bidirectional| LB
```

This directly optimizes for write latency in a geographically distributed
user base (writes never have to leave the region, satisfying PACELC's
"EL" preference for local writes), but it introduces a problem
single-leader replication structurally cannot have: **write conflicts**.
If a user in region A and a user in region B concurrently update the same
record, both leaders accept the write locally, and only later — when they
exchange logs — does the conflict surface. Someone (or something) has to
decide which write wins, or how to merge them.

Conflict resolution strategies, roughly from simplest to most
sophisticated:

- **Last-write-wins (LWW)**: attach a timestamp to each write, keep the one
  with the later timestamp, silently discard the other. Simple, but
  clock skew (chapter 9 will make this precise) can cause a causally later
  write to lose to an earlier one that happened to get a higher clock
  reading, and the losing write is gone with no record it ever happened.
- **Application-level merge**: expose both conflicting versions to the
  application (or the end user) and let domain-specific logic decide —
  e.g., a shopping cart merges to the union of both versions' items rather
  than picking one arbitrarily.
- **Conflict-free replicated data types (CRDTs)**: data structures
  specifically designed so that concurrent updates can always be merged
  automatically into a well-defined result without conflicts or coordination
  — e.g., a grow-only counter that merges by taking the max per-replica
  count, or a set that merges by union. CRDTs trade generality (they only
  work for operations that fit their specific merge semantics) for the
  ability to guarantee automatic, conflict-free convergence with zero
  coordination.

### Leaderless replication

No node is designated as the authoritative leader; a client's write goes to
multiple replicas directly (or via a coordinator with no special
persistent status), and reads similarly query multiple replicas. Correctness
is provided by **quorums**: a write is considered successful once W
replicas acknowledge it, and a read queries R replicas and uses the most
recent version among their responses, with R + W > N guaranteeing overlap
(exactly the quorum mathematics introduced in chapter 6). Overlap alone is
not linearizability: sloppy quorums, concurrent writes, and partially failed
writes can still produce stale or inconsistent reads.

<a id="fig-leaderless-quorum-write"></a>
**Figure 1.7.3: a leaderless write succeeding once W=2 of 3 nodes acknowledge**

```mermaid
sequenceDiagram
    participant C as Client
    participant N1 as Node 1
    participant N2 as Node 2
    participant N3 as Node 3

    Note over C,N3: N=3, W=2, R=2
    par write to all reachable nodes
        C->>N1: write(x=5, version=7)
        C->>N2: write(x=5, version=7)
        C->>N3: write(x=5, version=7)
    end
    N1-->>C: ack
    N2-->>C: ack
    Note over C: W=2 acks received - write succeeds<br/>(N3's ack not required, may arrive later)
```

Leaderless systems must handle **read repair** (when a read discovers
replicas disagree, it writes the most recent version back to the stale
replicas) and **anti-entropy** (background processes that proactively
compare and reconcile replicas' data, independent of client reads, so that
even rarely-read keys eventually converge — this is precisely the
mechanism that makes the "eventual" in eventual consistency actually
happen, rather than staying stale forever if nobody happens to read it).

Because there's no single leader imposing a total write order, leaderless
systems face the same conflict problem as multi-leader replication and
resolve it the same ways (LWW, vector clocks to detect true concurrency
rather than guessing from timestamps — chapter 9 covers exactly this,
application-level merge, CRDTs).

### Choosing among the three

| Topology | Write scalability | Write latency (geo-distributed) | Conflict handling needed? | Typical use |
|---|---|---|---|---|
| Single-leader | Limited by one node's write throughput | High for clients far from the leader | No (single leader imposes total order) | Most relational databases; systems where a natural single source of truth exists |
| Multi-leader | Higher (writes split across leaders) | Low (writes local to region) | Yes — required | Multi-region systems prioritizing local write latency over conflict avoidance |
| Leaderless | Highest (any sufficient subset of replicas can serve a write) | Low (client can write to nearest replicas) | Yes — required | High-availability, high-throughput systems tolerant of tunable consistency |

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Synchronous replication to at least one follower | No data loss on failover to that follower, provided replication has not fallen back to async | Added write latency (one round trip) |
| Fully asynchronous replication | Lowest write latency | Risk of data loss on leader crash before replication catches up |
| Multi-leader / leaderless | Low write latency across regions, higher availability | Must design and test conflict resolution; without it, silent data loss or corruption is likely |
| Last-write-wins conflict resolution | Simple to implement | Silently discards a concurrent write with no record it happened; vulnerable to clock skew |
| CRDTs | Automatic, coordination-free, provably conflict-free merges | Only applies to operations with well-defined CRDT semantics; not a general-purpose solution |

## When you would NOT reach for multi-leader or leaderless replication

Single-leader replication is the right default for the majority of
systems: it's simpler to reason about, has no conflict-resolution burden,
and its main weakness (write latency for geographically distant clients,
and a single point of write-throughput scaling) only matters once you
actually have a geographically distributed write-heavy workload or you've
hit a measured single-node write throughput ceiling. Reaching for
multi-leader or leaderless replication before you have that specific
problem imports a hard, easy-to-get-wrong problem (conflict resolution)
that your system may not need at all. This is a common over-engineering
trap: choosing an eventually-consistent, leaderless architecture for a
system that's actually single-region and would have been simpler, safer,
and just as fast with a single leader.

## Common Interview Questions

- What is the difference between synchronous and asynchronous replication,
  and what does each risk?
- Why does multi-leader replication require conflict resolution while
  single-leader replication does not?
- Explain read repair and anti-entropy, and why leaderless systems need
  both.
- What is last-write-wins, and what's its main danger?
- When would you choose multi-leader or leaderless replication over
  single-leader?

## Staff-level Follow-ups

- "Your single-leader database's leader just failed over to a follower
  that was replicating asynchronously. What data might be missing, and how
  would you detect and communicate that to affected clients?"
- "A multi-region product wants sub-50ms write latency in every region.
  Walk me through why this pushes you toward multi-leader replication, and
  what you'd need to design before shipping it."
- "Two regions concurrently updated the same shopping cart while
  partitioned from each other. The partition heals. Walk me through exactly
  what your system does next."
- "Why might CRDTs be the right choice for a specific feature (e.g., a
  collaborative counter) but the wrong choice for another (e.g., a bank
  balance)?"

## Common Mistakes

- Assuming replication solves durability and read-scaling identically,
  without recognizing they're separate goals with separate design
  implications.
- Choosing multi-leader or leaderless replication without a concrete plan
  for conflict resolution, leading to silent data loss.
- Assuming asynchronous replication is "basically safe" without
  quantifying the replication lag and its data-loss-on-failover
  implications.
- Treating last-write-wins as a neutral default without acknowledging it
  silently discards concurrent writes.

## Red Flags

- Cannot explain why multi-leader replication introduces conflicts that
  single-leader replication structurally avoids.
- Proposes leaderless or multi-leader replication as a default without
  being asked about geographic distribution or write throughput
  requirements.
- Cannot describe what happens to unreplicated writes when an
  asynchronously-replicating leader crashes.
- Unfamiliar with read repair or anti-entropy as mechanisms that make
  eventual consistency actually converge.

## Key Takeaways

- Replication serves two distinct goals — durability/availability and read
  scaling — and the right topology depends on which one (or both) your
  system actually needs.
- Single-leader replication is the simplest and most common topology; its
  central tradeoff is synchronous (safer, slower) vs. asynchronous (faster,
  riskier) replication to followers.
- Multi-leader and leaderless replication reduce write latency for
  geographically distributed writers and increase availability, but
  introduce write conflicts that single-leader replication cannot have,
  and that must be explicitly resolved (LWW, application-level merge, or
  CRDTs).
- Leaderless systems rely on quorum overlap (R + W > N), read repair, and
  anti-entropy to eventually converge — without anti-entropy, rarely-read
  stale data may never converge at all.
- Default to single-leader replication unless a specific, measured
  requirement (geo-distributed low-latency writes, single-node write
  throughput ceiling) justifies the added complexity of multi-leader or
  leaderless topologies.
