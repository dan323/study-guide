# Kafka Internals: Partitions, Offsets, Consumer Groups, Replication

## Motivation

Chapter 1 introduced log-structured brokers at a conceptual level. This
chapter goes underneath the concept to the mechanics that make Kafka (and
brokers built on the same model) actually deliver durability, ordering,
and horizontal scalability simultaneously — because Staff-level interviews
about "design a system using Kafka" routinely probe whether you understand
what a partition actually is, how consumer group rebalancing works and
what breaks during one, and how replication provides durability without
requiring every write to touch every replica synchronously (a direct,
concrete application of section 01's replication and consensus chapters
to a specific, widely-deployed piece of infrastructure).

## Intuition

A Kafka topic is not one queue — it's a fixed number of independent,
ordered ledgers (partitions) that together make up the topic. Think of a
large restaurant with several service lines at the counter, each with its
own queue of tickets in strict arrival order. Orders are routed to a
specific line based on some rule (say, table number), so any two orders
from the same table always come out in order — but there's no guarantee
about the relative order of tickets from *different* tables across
different lines. Adding more lines lets more cooks work in parallel;
routing consistently by table number is what keeps each table's own
sequence intact.

## Deep explanation

### Partitions: the unit of parallelism and ordering

A Kafka topic is divided into a fixed number of **partitions**, each an
independent, append-only, strictly ordered log. Kafka guarantees ordering
*within* a partition (message N is always read after message N-1 within
that partition) but makes no ordering guarantee *across* partitions of the
same topic.

<a id="fig-topic-partitions-layout"></a>
**Figure 2.2.1: a topic split into three independent, strictly-ordered partitions**

```mermaid
flowchart TD
    subgraph "Topic: order-events (3 partitions)"
        P0["Partition 0<br/>msg: 0,1,2,3,..."]
        P1["Partition 1<br/>msg: 0,1,2,3,..."]
        P2["Partition 2<br/>msg: 0,1,2,3,..."]
    end
```

A producer decides which partition a given message goes to, typically by
hashing a **partition key** (e.g., an order ID or a customer ID) —
conceptually `partition = hash(key) mod num_partitions` (the Java client
hashes the serialized key with murmur2; records without a key are instead
batched onto one "sticky" partition at a time, and other client libraries
may default to a different hash), directly reusing section 01's
hash-partitioning mechanics, including the same hot-spot risks if the key
distribution is skewed (chapter 8 of section 01), and the same resharding
cost problem if the partition count changes later (Kafka does not use
consistent hashing for this by default — increasing partition count
changes the modulo result for most keys, which is why partition count is
typically chosen conservatively upfront and increased rarely, and why
doing so requires careful handling to avoid breaking the "same key always
lands in the same partition" assumption downstream consumers may depend
on). Changing the partitioner, or moving to a client with a different
default hash, breaks the same assumption even if the count stays the same.

Choosing a good partition key is the single most consequential design
decision when using Kafka, because it determines both **parallelism**
(more partitions = more consumers can work in parallel) and **ordering
scope** (all messages with the same key land in the same partition and are
therefore strictly ordered relative to each other — this is exactly what
lets, say, all events for a single order ID be processed in the order they
occurred, even though events for different orders may be processed out of
relative order across partitions). Chapter 3 of this section covers the
ordering implications in depth.

### Offsets: how consumers track position

Each message within a partition has a monotonically increasing **offset**
— its position in that partition's log, assigned by the broker at write
time and never changed thereafter. A consumer's entire "where am I in this
stream" state is just an offset per partition it's reading — nothing more.

Consumers periodically **commit** their current offset (the offset of the
*next* message to read — the last successfully processed offset plus one) to
a durable location — historically ZooKeeper, in modern Kafka a special
internal Kafka topic (`__consumer_offsets`) itself, meaning offset
tracking piggybacks on the exact same durable, replicated log mechanism
used for regular data. If a consumer crashes and restarts (or a different
consumer in the same group takes over that partition after a rebalance),
it resumes from the last **committed** offset — not from wherever it
happened to be when it crashed.

This single fact is the root of one of Kafka's most important and most
frequently misunderstood properties: **the gap between "processed" and
"committed" is where at-least-once vs. at-most-once delivery semantics
actually get decided** (developed fully in chapter 3 of this section). If
a consumer processes a message (with a real side effect — say, charging a
credit card) and crashes *before* committing the offset, the message will
be redelivered to whichever consumer picks up that partition next — the
side effect can happen twice unless the consumer's processing logic is
idempotent. If a consumer commits the offset *before* fully processing the
message and then crashes, that message is effectively lost — it will never
be redelivered, because the broker now believes it's been handled. Getting
the order of "process" vs. "commit" right, and understanding exactly which
failure mode each ordering exposes you to, is table-stakes Kafka
knowledge for a Staff-level conversation.

<a id="fig-commit-before-vs-after-process"></a>
**Figure 2.2.2: committing before vs. after processing yields message loss vs. redelivery**

```mermaid
sequenceDiagram
    participant B as Broker (partition log)
    participant C as Consumer

    B->>C: deliver message at offset 42
    Note over C: Option A: commit offset 43 first, then process<br/>-> if crash during processing, message is LOST<br/>(broker thinks it's handled)
    Note over C: Option B: process first, then commit offset 43<br/>-> if crash after processing but before commit,<br/>message is REDELIVERED (must be idempotent)
```

### Consumer groups and rebalancing

A **consumer group** is a set of consumers that collectively and
exclusively divide up the partitions of one or more topics — each
partition is assigned to exactly one consumer within the group at a time,
so the group as a whole processes the full topic in parallel. This is a
rule about assignment, not a guarantee about processing: a consumer evicted
as dead may still be working on a batch after its partitions have moved, and
a consumer that hands records to a thread pool can finish them out of order
unless it preserves per-key order itself. A *different* consumer group reading the same topic gets
its own completely independent set of offsets and its own independent
partition assignment — this is precisely the mechanism that lets, for
example, a real-time fraud-detection consumer group and a
once-a-day batch analytics consumer group both read the exact same
`order-events` topic, at wildly different paces, without interfering with
each other at all.

<a id="fig-consumer-group-partition-assignment"></a>
**Figure 2.2.3: two independent consumer groups assigned the same topic's partitions differently**

```mermaid
flowchart TD
    subgraph "Topic: order-events (4 partitions)"
        P0[Partition 0]
        P1[Partition 1]
        P2[Partition 2]
        P3[Partition 3]
    end
    subgraph "Consumer Group A (fraud detection, 2 consumers)"
        CA1[Consumer A1] 
        CA2[Consumer A2]
    end
    subgraph "Consumer Group B (analytics, 1 consumer)"
        CB1[Consumer B1]
    end
    P0 --> CA1
    P1 --> CA1
    P2 --> CA2
    P3 --> CA2
    P0 --> CB1
    P1 --> CB1
    P2 --> CB1
    P3 --> CB1
```

**Rebalancing** occurs whenever group membership changes (a consumer
joins, leaves, crashes, or is deemed dead by a failure detector similar in
spirit to section 01 chapter 10's heartbeat mechanisms) or when the topic's
partition count changes. During a rebalance, partition assignments across
the group are recomputed and reassigned — and in the classic ("eager")
rebalancing protocol, **every consumer in the group stops processing
during the rebalance**, even ones whose partition assignment doesn't
actually change, because the protocol revokes all partitions from all
consumers before reassigning. This is a direct, practical cost: a group
that rebalances frequently (because consumers are slow, crash often, or
scale up/down aggressively) pays a "stop the world" processing pause each
time. Newer **incremental cooperative rebalancing** protocols reduce this
cost by only reassigning the specific partitions that actually need to
move, letting unaffected consumers keep processing throughout — this is
the kind of operational detail a Staff Engineer who has actually operated
Kafka at scale is expected to know, versus one who has only read the
conceptual model. Kafka 4.0 also made a new consumer group protocol
(KIP-848) generally available: the broker's group coordinator computes
assignments and applies them incrementally, with no group-wide pause.
Consumers opt in with `group.protocol=consumer`.

A subtle and consequential failure mode: if a consumer takes too long to
process a batch of messages (longer than the configured `max.poll.interval`
between polls), the broker assumes it's dead, evicts it from the group, and
triggers a rebalance — even though the consumer might still be alive and
simply slow. This is precisely chapter 3 of section 01's "can't tell slow
from dead" problem, instantiated concretely: a consumer stuck in a slow
downstream call can trigger unnecessary rebalances, which stall processing
(the whole group under eager rebalancing, the moved partitions under
incremental protocols) and can cascade into a vicious cycle (rebalance causes a processing
backlog, backlog causes slower polling, slower polling causes another
rebalance).

### Replication and the in-sync replica set (ISR)

Each partition is replicated across multiple brokers for durability
(directly, this is section 01 chapter 7's single-leader replication,
applied per-partition): one broker is the partition's **leader** and
handles all writes and, by default, all reads for it (since Kafka 2.4,
consumers can be configured to fetch from a nearby follower, KIP-392); the
rest are **followers** that replicate the leader's log.

The **in-sync replica set (ISR)** is the set of replicas (including the
leader) that are currently caught up closely enough with the leader to be
considered eligible to take over as leader without data loss if the
current leader fails. A replica falls out of the ISR if it lags behind
too far or too long (configurable thresholds) — meaning replication lag,
not just outright failure, can shrink the ISR.

A producer's durability guarantee is controlled by the `acks` setting,
which is a direct, explicit instance of section 01 chapter 7's
synchronous-vs-asynchronous replication tradeoff:

| `acks` setting | Behavior | Durability | Latency |
|---|---|---|---|
| `acks=0` | Producer doesn't wait for any acknowledgment | Weakest — message can be lost with no producer-visible error | Lowest |
| `acks=1` | Producer waits for the partition leader only | Message is lost if the leader fails before followers replicate it | Moderate |
| `acks=all` (or `-1`) | Producer waits for all current ISR members to acknowledge | Strongest — message survives leader failure as long as at least one ISR member survives | Highest — waits on a round trip to the ISR |

If the ISR shrinks to just the leader (all followers have fallen behind or
failed), `acks=all` degrades to behaving like `acks=1` for practical
durability purposes — a detail worth surfacing explicitly, since it's a
common source of "we had acks=all configured and still lost data" incidents
when the ISR had silently shrunk before a leader failure.

The fix is `min.insync.replicas`, which defaults to 1. A common setup is
replication factor 3, `min.insync.replicas=2`, `acks=all`, and
`unclean.leader.election.enable=false` (the default): when fewer than two
replicas are in sync, writes are rejected with an error instead of being
accepted by a lone leader, and an out-of-sync replica is never promoted.

### Controller election and metadata

One node in the cluster acts as the active **controller**, responsible for
detecting broker failures, electing new partition leaders when the current
leader fails, and propagating metadata changes to the rest of the cluster.
Historically, controller election was coordinated through ZooKeeper (using
ZooKeeper's own Zab protocol, in the same family as section 01 chapter 6's
Raft/Paxos). Kafka 4.0 removed ZooKeeper entirely: a quorum of controller
nodes now runs **KRaft**, an internal Raft-based (chapter 6, section 01,
directly) consensus mechanism that holds the cluster metadata and decides
controller leadership. This is a clean, concrete real-world example of
exactly the consensus mechanics from chapter 6 being applied to solve the
"who's in charge of cluster metadata" problem — worth being able to name
explicitly if a Staff interview asks how Kafka avoids needing an external
coordination service.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| More partitions per topic | More parallelism (more consumers can work concurrently) | More open file handles/replication overhead per broker; slower to rebalance; harder to increase partition count later without breaking key-to-partition mapping assumptions |
| `acks=all` | Strongest durability guarantee | Highest producer-side latency (waits on ISR round trip) |
| `acks=1` | Lower latency | Risk of data loss if leader fails before replicating to followers |
| Eager rebalancing | Simpler protocol | Full group processing pause on every membership change |
| Incremental cooperative rebalancing | Only affected partitions pause | More complex protocol to reason about and debug |

## When you would NOT reach for a huge partition count "just in case"

Over-provisioning partition count preemptively (choosing thousands of
partitions "for future scale") has real, ongoing costs: more replication
traffic and file handles per broker, slower consumer group rebalances
(more partitions to reassign), and — because partition count is expensive
to change later without breaking key-to-partition assumptions — a design
mistake that's costly to walk back. The right approach is to size
partition count based on the actual target throughput and consumer
parallelism you need now, with a documented, deliberate plan for how
you'd handle a future increase, rather than guessing high upfront.

## Common Interview Questions

- What does Kafka guarantee about ordering, precisely — within a
  partition, and across partitions of the same topic?
- Walk through what happens when a consumer commits its offset before
  fully processing a message, versus after.
- What is a consumer group, and how is it different from a plain set of
  independent consumers reading the same topic?
- What triggers a rebalance, and what's the operational cost of one?
- What does the in-sync replica set (ISR) represent, and how does it
  interact with the `acks` producer setting?
- Why did Kafka move from ZooKeeper-based controller election to KRaft?

## Staff-level Follow-ups

- "A consumer group processing payment events is rebalancing every few
  minutes, causing a visible backlog. Walk me through your debugging
  process." (Expected: check for slow consumers hitting `max.poll.interval`,
  connect it back to the 'can't tell slow from dead' failure-detection
  problem.)
- "You're told `acks=all` is configured, but the team just lost data during
  a leader failure. What's your hypothesis, and how would you confirm it?"
  (Expected: check whether the ISR had shrunk to just the leader before
  the failure.)
- "How would you choose the partition key for an `order-events` topic
  where downstream consumers need strict per-order ordering but you also
  want to scale to many parallel consumers?"
- "Explain, concretely, how KRaft removes Kafka's dependency on an
  external coordination service, tying it back to the consensus mechanics
  from earlier in this book."

## Common Mistakes

- Assuming Kafka guarantees global ordering across an entire topic, not
  just within a partition.
- Committing offsets before processing completes, without recognizing the
  silent-message-loss risk this introduces.
- Treating `acks=all` as an unconditional durability guarantee without
  accounting for ISR shrinkage.
- Over-provisioning partition count without considering rebalance and
  replication overhead, or the difficulty of changing it later.

## Key Takeaways

- A Kafka topic is divided into partitions, each an independently ordered
  log; ordering is guaranteed within a partition, not across partitions —
  partition key choice determines both parallelism and ordering scope.
- Offsets are a consumer's entire position-tracking state; the relative
  order of "process" versus "commit" determines whether a crash produces
  message loss or redelivery (at-most-once vs. at-least-once, developed
  fully in chapter 3).
- Consumer groups divide a topic's partitions exclusively among their
  members; different groups reading the same topic are fully independent,
  which is how multiple downstream systems can consume the same stream at
  different paces.
- Rebalancing reassigns partitions on group membership change and, in the
  classic protocol, pauses the entire group's processing — a real
  operational cost that incremental cooperative rebalancing reduces.
- Replication durability is governed by `acks` and the in-sync replica
  set; `acks=all` only provides its full guarantee while the ISR contains
  more than just the leader, which `min.insync.replicas=2` (with replication
  factor 3) enforces by rejecting writes otherwise.
- Kafka's move to KRaft is a direct, real-world application of the Raft
  consensus mechanics from section 01 to eliminate an external
  coordination dependency.
