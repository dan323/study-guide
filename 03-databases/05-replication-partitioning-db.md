# Replication and Partitioning Strategies in Real Databases

## Motivation

Section 01 built the general theory of replication (chapter 7) and
partitioning (chapter 8) as abstract distributed-systems mechanisms. This
chapter grounds that theory in how actual relational and NoSQL database
products implement it, because a Staff interview asking "how would you
scale this database" expects you to reason about the *specific* mechanisms
a real engine gives you — streaming replication, logical replication,
table partitioning, sharding middleware — not just restate the abstract
concepts a second time.

## Intuition

Section 01 already gave you the mental models (single-leader replication,
consistent hashing, range vs. hash partitioning). This chapter is about
translating those models into "what do I actually configure, and what
actually breaks, in a real PostgreSQL or Cassandra deployment" — the gap
between understanding a concept and being able to operate it.

## Deep explanation

### Physical (streaming) vs. logical replication

Relational databases typically offer two distinct replication mechanisms,
and conflating them is a common mistake:

**Physical (streaming) replication** ships the database's low-level
write-ahead log (the same WAL from chapter 1 of this section) byte-for-
byte to replicas, which replay it to reconstruct an exact, block-level
copy of the primary. This is fast and simple to reason about but is
inherently all-or-nothing: a physical replica is a copy of the *entire*
database instance, at the *same major version*, and cannot selectively
replicate just some tables or transform data in flight.

**Logical replication** decodes the WAL into a stream of logical row-level
changes (insert/update/delete events on specific rows) and applies them
individually to the target, which can be a different database version,
a different table structure, or even a different downstream system
entirely (a search index, a cache, a message broker — this is exactly the
mechanism underlying change-data-capture tools mentioned in section 02
chapter 5's outbox pattern discussion). Logical replication is more
flexible (selective table replication, cross-version replication,
feeding non-database consumers) at the cost of higher overhead per change
and less than physical replication's exact fidelity: PostgreSQL's built-in
logical replication applies changes in transactional order, but it does
not replicate schema changes (DDL) or keep sequence values continuously up
to date.

<a id="fig-physical-vs-logical-replication"></a>
**Figure 3.5.1: physical replication ships WAL bytes; logical replication decodes row-level changes**

```mermaid
flowchart LR
    subgraph Physical replication
        WAL1["WAL (binary)"] -->|"byte-for-byte<br/>shipping + replay"| Replica1["Exact block-level<br/>copy, same version"]
    end
    subgraph Logical replication
        WAL2["WAL (binary)"] -->|"decode into row-level<br/>logical changes"| Stream["Insert/update/delete<br/>events"]
        Stream --> Target1["Different DB version"]
        Stream --> Target2["Search index / CDC consumer"]
        Stream --> Target3["Selected tables only"]
    end
```

This maps directly onto section 01 chapter 7's synchronous/asynchronous
distinction: streaming replication can run synchronously (the primary
waits for a replica's WAL acknowledgment before confirming a commit — in
PostgreSQL this is enabled by naming standbys in
`synchronous_standby_names`, and `synchronous_commit` then chooses how far
the standby must get: `remote_write`, `on`, or `remote_apply`) or
asynchronously (the default, prioritizing lower write
latency at the cost of a small window of potential data loss on primary
failure, precisely chapter 7's tradeoff, now named as a specific,
configurable setting).

### Read replicas and the read-your-writes problem, concretely

The most common reason to add streaming replicas isn't disaster recovery
alone — it's **read scaling**: routing read-only queries to replicas to
offload the primary. This immediately reintroduces section 01 chapter 5's
consistency spectrum in a very concrete form: replicas apply the WAL
asynchronously (in the common configuration), so a read against a replica
can return data that's milliseconds (or, under replication lag, much
longer) behind the primary. The classic user-visible symptom — "I just
updated my profile and refreshing shows the old data" — is precisely
section 01 chapter 5's read-your-writes failure, and the standard fixes
are the same ones named there: route a user's own immediately-following
read to the primary (or to a replica confirmed caught up past the write's
WAL position), or accept the staleness for data where it doesn't matter.

Monitoring **replication lag** (the gap between the primary's current WAL
position and a replica's applied position, usually measured in bytes or
seconds) is a standard, concrete operational practice directly downstream
of this: a replica serving reads with unbounded lag can silently violate
whatever staleness tolerance the application assumed, and alerting on lag
exceeding a defined threshold is how teams catch this before it becomes a
customer-visible incident.

### Failover mechanics, concretely

Section 01 chapter 7 described failover abstractly: detect the leader is
gone, promote a replica, redirect clients. In a real PostgreSQL
deployment, this is implemented by external tools rather than the database
engine handling failover natively. Patroni sits on top of a distributed
consensus store (etcd, Consul, or ZooKeeper — directly, section 01 chapter
6's consensus mechanisms, used here specifically to agree on "who is the
current primary" without split-brain); pg_auto_failover instead relies on
a dedicated monitor node to make that decision.
PostgreSQL itself provides the replication primitives (streaming WAL,
promotable replicas) but deliberately does not include a built-in
consensus-based failover manager, leaving that orchestration to purpose-
built tooling. Being able to name this division of responsibility
precisely — "the database gives you replication; a separate failover tool
gives you safe automatic failover" — is a concrete,
practical instance of connecting section 01's abstract consensus chapter
to how production Postgres clusters are actually operated.

### Partitioning in a real relational database

PostgreSQL's native **table partitioning** (declarative partitioning by
range, list, or hash) splits one logical table into multiple physical
child tables, each holding a subset of rows, transparently to most
queries (the query planner automatically restricts a query to only the
relevant partitions when the partition key appears in the query's filter
— **partition pruning**, directly analogous to avoiding a scatter-gather
query in section 01 chapter 8's local-secondary-index discussion, here
applied to the primary partitioning key itself). This is single-node
partitioning — it improves query performance and manageability (e.g.,
dropping an entire old time-range partition instantly instead of
deleting rows one at a time) but does not, by itself, distribute data
across multiple machines the way section 01 chapter 8's sharding does.

**Sharding** — partitioning data across multiple separate database
instances/machines, each an independent primary for its own shard — is
what actually applies section 01 chapter 8's mechanics for horizontal
scale-out, and for relational databases it's typically implemented either
by application-level routing logic (the application itself decides, via a
hash or range on the shard key, which physical database instance to
query) or via dedicated sharding middleware/extensions that provide this
routing transparently. This is precisely where section 01 chapter 8's
"resharding cost" concern becomes an operational reality: adding a new
shard to a hash-sharded relational deployment without consistent hashing's
mitigation can require an expensive, carefully-orchestrated data migration
across shards, exactly as that chapter warned.

### Partitioning and replication together in a NoSQL system

Cassandra (covered in depth in chapter 10 of this section) is the clean,
canonical illustration of section 01's partitioning and replication
chapters operating *together*, natively, inside one system rather than
as separately bolted-on relational-database features: data is partitioned
via consistent hashing (section 01 chapter 8, applied directly, including
virtual nodes) onto a ring of nodes, and each partition is additionally
replicated to N nodes (a configurable replication factor) walking forward
around the same ring from the partition's primary position — meaning
partitioning and replication in Cassandra are two views of the exact same
underlying ring structure, not two independently-configured subsystems as
they typically are in a relational database (where table partitioning and
streaming replication are unrelated features).

<a id="fig-hash-ring-replication-factor"></a>
**Figure 3.5.2: a consistent-hash ring where a key's partition owner replicates to the next N nodes**

```mermaid
flowchart TD
    subgraph "Hash ring with replication factor = 3"
        direction LR
        N1["Node A<br/>(partition owner)"] --> N2["Node B<br/>(replica)"]
        N2 --> N3["Node C<br/>(replica)"]
        N3 --> N1
    end
    Note["A key hashing to Node A's range is<br/>stored on A, and replicated to the next<br/>2 nodes clockwise (B, C) - partitioning<br/>and replication share one mechanism."]
```

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Physical (streaming) replication | Exact, low-overhead, simple-to-reason-about replica; ideal for failover and read scaling | All-or-nothing (whole instance); same major version required |
| Logical replication | Selective, cross-version, can feed non-database consumers (CDC) | Higher per-change overhead; DDL and ongoing sequence values are not replicated |
| Synchronous replication commit | No data loss when failing over to a synchronous standby that has flushed the commit | Added write latency (waits for replica ack) |
| Single-node table partitioning | Query performance and manageability gains (partition pruning, fast bulk drops) without distributing across machines | Doesn't solve a single-node throughput or storage ceiling |
| True sharding across instances | Solves single-node throughput/storage ceilings | Resharding cost (mitigated by consistent hashing), cross-shard query/transaction complexity |
| External failover tooling (Patroni, etc.) | Safe, automatic primary promotion without split-brain | Additional operational component and dependency to run and understand |

## When you would NOT reach for sharding

Single-node table partitioning and read replicas solve a large fraction of
real scaling problems — query performance, manageability, and read
throughput — without the cross-shard complexity sharding introduces
(distributed transactions across shards, join queries that now need
application-level fan-out, resharding operations). Reach for true sharding
only once a single, well-tuned primary's write throughput or total data
size genuinely can't be addressed by partitioning and read replicas alone
— exactly the same discipline section 01 chapter 8 recommended, restated
here in terms of concrete relational-database tooling rather than
abstract partitioning theory.

## Common Interview Questions

- What's the difference between physical and logical replication in a
  relational database, and when would you choose each?
- Why does adding read replicas reintroduce the read-your-writes problem,
  and how would you fix it for a specific user-facing symptom?
- How does a tool like Patroni provide safe automatic failover, and why
  doesn't PostgreSQL provide this natively?
- What's the difference between single-node table partitioning and true
  sharding across multiple database instances?
- How does Cassandra combine partitioning and replication into a single
  mechanism, and how is that different from how a relational database
  typically handles the two separately?

## Staff-level Follow-ups

- "Your read replicas are lagging significantly behind the primary during
  peak traffic, and customers are reporting stale data after checkout.
  Walk me through your diagnosis and fix."
- "You need to migrate a single-primary relational database, currently
  hash-sharded naively across 4 instances, to 6 instances. What's the
  cost of this migration, and how would consistent hashing have avoided
  it if it had been used from the start?"
- "Explain, concretely, why PostgreSQL doesn't include built-in automatic
  failover, and what specific problem tools like Patroni solve on top of
  it, tying back to the consensus mechanics from section 01."
- "A team wants to feed order events into a search index in near-real
  time from their PostgreSQL primary. Would you use physical or logical
  replication, and why?"

## Common Mistakes

- Conflating physical and logical replication, or assuming one can do
  what only the other actually supports.
- Assuming single-node table partitioning solves a throughput or storage
  scaling problem that actually requires true sharding across instances.
- Believing PostgreSQL provides safe automatic failover natively, without a
  separate orchestration layer.
- Reaching for sharding before exhausting simpler options (partitioning,
  read replicas, vertical scaling) that solve the same symptom at lower
  complexity cost.

## Red Flags

- Cannot distinguish physical from logical replication.
- Cannot explain why adding read replicas can cause a user to see stale
  data immediately after their own write.
- Unaware that automatic failover in most relational database deployments
  requires an external failover tool, not a built-in feature.
- Cannot explain how Cassandra unifies partitioning and replication
  through its ring structure.

## Key Takeaways

- Physical (streaming) replication ships the WAL byte-for-byte for an
  exact, low-overhead replica of the whole instance; logical replication
  decodes row-level changes for selective, cross-version, or
  non-database-consumer replication (including CDC pipelines feeding the
  outbox pattern from section 02).
- Adding read replicas for read scaling reintroduces the read-your-writes
  problem from section 01 chapter 5 in a very concrete, commonly
  encountered form, and is fixed the same way: route the affected reads to
  the primary or to a confirmed-caught-up replica.
- Safe automatic failover in PostgreSQL deployments is provided by a
  separate tool, not by the database engine itself; Patroni, built on a
  distributed consensus store, is a direct, real-world application of
  section 01 chapter 6's consensus mechanics.
- Single-node table partitioning improves query performance and
  manageability but does not distribute data across machines; true
  sharding is what actually applies section 01 chapter 8's partitioning
  mechanics for horizontal scale-out, with the same resharding-cost
  considerations.
- Cassandra unifies partitioning and replication into one ring-based
  mechanism, in contrast to relational databases where partitioning and
  replication are typically separate, independently-configured features.
