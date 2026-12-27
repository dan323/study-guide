# Partitioning and Sharding

## Motivation

Replication (chapter 7) solves durability and read scaling by keeping
multiple full copies of the same data. It does nothing for **write
scaling** or for datasets too large to fit on one machine — every replica
still holds the entire dataset. Partitioning (also called sharding) solves
the complementary problem: splitting the dataset itself across multiple
nodes, so that no single node needs to hold, or handle write traffic for,
all of it. Real systems combine both: partition the data for scale, then
replicate each partition for durability and read throughput.

Staff-level interviews use partitioning questions to test whether you can
reason about the two failure modes that dominate real partitioned
systems: **hot spots** (an uneven key distribution overloading one
partition while others sit idle) and **resharding** (what happens when you
need to change the partitioning scheme on a live system with zero, or
minimal, downtime). Both come up in essentially every "design a system
that needs to scale writes" interview question.

## Intuition

Partitioning is the difference between one librarian trying to personally
handle every book in a library system, versus splitting the collection
across multiple branch libraries, each with its own librarian, so requests
for different books can be handled in parallel by different people. The
hard part isn't splitting the books up once — it's deciding *which* books
go to *which* branch such that no single branch ends up handling
disproportionately more traffic than the others (a hot spot), and figuring
out how to move books between branches later, when you open a new branch,
without making the whole library unusable during the move.

## Deep explanation

### Partitions and replicas

Each partition owns a different subset of the data, and its replicas are
copies of that subset only. The diagram shows leader-based replication;
leaderless stores such as Cassandra also keep several copies of each
partition, with no leader among them (chapter 7).

<a id="fig-partitions-and-replicas"></a>
**Figure 1.8.1: partitioning splits the data, replication copies each part**

```mermaid
flowchart TD
    D["Dataset"] --> A["Partition A leader"]
    D --> B["Partition B leader"]
    D --> C["Partition C leader"]
    A --> A1["Follower of A"]
    A --> A2["Follower of A"]
    B --> B1["Follower of B"]
    B --> B2["Follower of B"]
    C --> C1["Follower of C"]
    C --> C2["Follower of C"]
```

### Data skew and access skew

A partition can be overloaded in two independent ways. With **data skew** it
holds more records or bytes than the others: far more surnames start with S
than with X. With **access skew** it receives more reads or writes: one
celebrity's account draws a large share of all requests. A partitioning
scheme can balance keys well and still leave requests badly unbalanced.

### Partitioning strategies

**Range partitioning** assigns contiguous ranges of the key space to each
partition (e.g., usernames A–F to partition 1, G–M to partition 2, and so
on). This preserves the ability to do efficient range scans (fetch all
keys between X and Y from a small number of partitions), which is valuable
for time-series data and sorted access patterns. Its weakness is both kinds
of skew: unevenly filled ranges, such as alphabetic names, cause data skew,
and uneven traffic, such as new timestamps all landing in the range that
represents "now," causes access skew. Stores that split and move ranges can
correct much of the first, but not a moving hot end.

**Hash partitioning** applies a hash function to the key and assigns the
partition based on the hash value (typically `hash(key) mod N` or a range
over the hash output space). This spreads distinct keys near-uniformly
across partitions regardless of their natural distribution, which removes
hot spots caused by clustered key values but not those caused by heavily
requested keys. The cost is locality for range scans over the partition key,
since adjacent values are now scattered across partitions. Range queries on
other attributes, or on a sort key within one partition, can still be
efficient if suitable indexes exist.

<a id="fig-range-vs-hash-partitioning"></a>
**Figure 1.8.2: range partitioning by key vs. hash partitioning by hash(key) mod 3**

```mermaid
flowchart TD
    subgraph Range Partitioning
        RA["Keys A-F"] --> RP1[Partition 1]
        RB["Keys G-M"] --> RP2[Partition 2]
        RC["Keys N-Z"] --> RP3[Partition 3]
        RNote["Efficient range scans,<br/>but prone to data and<br/>access skew"]
    end
    subgraph Hash Partitioning
        HA["hash(key) mod 3 = 0"] --> HP1[Partition 1]
        HB["hash(key) mod 3 = 1"] --> HP2[Partition 2]
        HC["hash(key) mod 3 = 2"] --> HP3[Partition 3]
        HNote["Even key distribution,<br/>but no range locality<br/>on the partition key"]
    end
```

**Directory-based / dynamic partitioning** maintains an explicit lookup
table (often itself stored in a strongly consistent coordination service —
tying back to chapter 6) mapping key ranges or hash buckets to specific
nodes. This adds a layer of indirection but makes rebalancing far more
flexible — you update the directory rather than re-deriving every key's
location from a formula, which matters enormously for resharding, covered
below.

### The naive `mod N` scheme, and why it breaks on resharding

The simplest hash partitioning scheme — `partition = hash(key) mod N` —
has a serious flaw that only shows up when N changes. Adding or removing a
single node changes `N`, and because the modulo operation depends on the
exact value of `N`, changing `N` reshuffles the partition assignment for
*almost every key in the dataset*, not just a proportional fraction of
them.

```
N = 4:  hash(key) mod 4
N = 5:  hash(key) mod 5    <- adding one node

For a given hash value, going from mod 4 to mod 5 changes the result
for the overwhelming majority of keys, not just ~20% of them.
```

This means adding one node to a 4-node cluster using naive `mod N`
partitioning forces you to move nearly the entire dataset around to
re-establish correct partition assignment — a catastrophic amount of
unnecessary data movement for a routine capacity change.

### Consistent hashing

**Consistent hashing** (Karger et al., 1997) solves exactly this problem.
Both nodes and keys are hashed onto the same circular hash space (a
"ring"); each key is assigned to the first node encountered walking
clockwise from the key's position on the ring.

<a id="fig-consistent-hashing-ring"></a>
**Figure 1.8.3: nodes placed on a consistent-hashing ring, keys owned by the next node clockwise**

```mermaid
flowchart TD
    subgraph "Hash ring (0 to 2^32-1, wrapping)"
        direction LR
        N1["Node A<br/>(hash position)"] --> N2["Node B<br/>(hash position)"]
        N2 --> N3["Node C<br/>(hash position)"]
        N3 --> N1
    end
```

Adding a new node inserts it at one position on the ring; only the keys
that fall between the previous node (counter-clockwise) and the new node's
position need to move, from the next node clockwise to the new one —
everything else on the ring is unaffected. Removing
a node similarly only affects the keys that were assigned to it, which
now fall to the next node clockwise. With `N` equal nodes and evenly spread
positions and keys, adding one moves about `1/(N+1)` of the data and removing
one moves about `1/N`, instead of "almost everything," which is the entire reason consistent hashing is the standard
technique underlying distributed caches, distributed hash tables, and
many distributed databases' partitioning layers.

A refinement worth knowing: naive consistent hashing with one ring
position per node can still produce uneven load if nodes land unluckily
close together on the ring. The standard fix is **virtual nodes**: each
physical node is assigned many positions on the ring (dozens to hundreds),
so load imbalance from any individual unlucky placement averages out, and
when a physical node is added or removed, its many small virtual-node
slices are spread across many other nodes rather than dumping/absorbing
one large contiguous chunk to/from a single neighbor.

<a id="fig-virtual-nodes-comparison"></a>
**Figure 1.8.4: uneven arcs without virtual nodes vs. smoothed-out load with them**

```mermaid
flowchart LR
    subgraph "Without virtual nodes"
        A1["Node A"] -->|"large arc,<br/>uneven"| A2["Node B"]
    end
    subgraph "With virtual nodes"
        B1["A-1"] --> B2["B-1"] --> B3["A-2"] --> B4["C-1"] --> B5["B-2"] --> B6["A-3"]
        BNote["Each physical node owns many<br/>small, scattered arcs — load and<br/>rebalancing cost both smooth out"]
    end
```

**Rendezvous (highest-random-weight) hashing** reaches the same goal without
a ring: hash each key together with each node's ID, and give the key to the
node with the highest score. Removing a node moves only its keys, and a
weighted scoring formula handles unequal capacity. The simple form computes a
score for every node on each lookup, which is fine for tens of nodes and
less so for thousands.

### Hot spots beyond key distribution

Even with perfectly even hash-based key distribution, hot spots can still
occur at the *access pattern* level rather than the storage level: a single
extremely popular key (a viral post, a celebrity's account, a
flash-sale product) can receive disproportionate read or write traffic
regardless of how evenly keys are distributed across partitions, because
the problem isn't which partition the key lives on — it's that one
specific key is simply far hotter than the rest. Mitigations include:

- **Caching** the hot key aggressively in front of the partitioned store
  (covered in depth in the system design chapters).
- **Splitting a hot key's writes** across multiple sub-keys (e.g.,
  appending a random suffix to spread a single logical counter's
  increments across several physical keys, then summing them on read) —
  directly trading read simplicity for write scalability.
- **Application-level detection and special-casing** of known hot keys
  (celebrity accounts, trending products) with dedicated capacity or
  caching strategies, rather than assuming uniform hashing alone will
  handle every workload's actual access skew.

### Generating IDs

In a single database, an auto-incrementing column is enough. After
partitioning, independent sequences that start at the same value collide, so
each partition needs a disjoint space of IDs: its own offset and step, a
partition number inside the ID, or one of the schemes below. A central
sequence also works, but if called per insert it adds a network round trip
and a dependency to every write. The ID also usually becomes a key, so its
shape decides where each write lands.

The common options:

- **Allocated ranges.** A central service hands each node a block, say
  1,000 numbers, which the node uses up locally. IDs are unique and compact,
  but gaps are normal and numeric order is not creation order.
- **UUIDv4.** 122 random bits, generated anywhere with no coordination, with
  a collision probability small enough to ignore given a good random source.
  It takes 128 bits and carries no order.
- **UUIDv7** (RFC 9562). Starts with a 48-bit Unix timestamp in
  milliseconds; apart from the version and variant bits, the rest is random
  or an optional counter. It needs no coordination and sorts roughly by
  creation time. ULID follows the same idea.
- **Snowflake-style.** A 64-bit integer, classically one unused sign bit, 41
  bits of milliseconds since a chosen epoch (about 69 years), 10 bits of
  worker ID and 12 bits of sequence (4,096 IDs per worker per millisecond).

Snowflake's compactness has a price. Two live workers must never share a
worker ID, so assigning them needs coordination, such as a lease (chapter
6). A clock stepping backwards can repeat IDs, so a generator has to wait,
refuse or switch worker ID when it sees one (chapter 9).

#### Effect on indexes

A B-tree (section 03 chapter 4) keeps keys sorted. Random keys insert all
over the tree. Once the index outgrows memory this causes more cache misses
and random page reads, how many depending on the buffer pool and workload,
and page splits leave pages partly empty. Time-ordered keys insert near the
right-hand edge, which stays cached, but at very high insert concurrency
that edge becomes a point of latch contention. The
cost is highest where the table itself is stored in primary-key order, as in
MySQL's InnoDB, where every secondary index entry also carries the primary
key, so a wide key is paid for repeatedly. LSM trees buffer and sort writes
in memory, so insertion order matters much less to them.

#### Effect on partitions

The property that helps one B-tree hurts a range-partitioned cluster. If the
partition key starts with a timestamp, every new row belongs to the last
range, and one node takes all the inserts while the others idle. Adding
nodes does not help. Hashing the ID spreads the writes, but then a query for
"the latest rows" must ask every partition.

The usual answer is to separate the two jobs: partition by something with
many values and even traffic, such as a user or tenant ID, and order by a
time-based ID within it. One user's recent items are then a short range scan
on one partition. A query across all users still fans out.

<a id="fig-id-placement"></a>
**Figure 1.8.5: where new writes land depends on what leads the partition key**

```mermaid
flowchart TD
    W["New rows with time-ordered IDs"] --> R["Range partition by ID"]
    W --> H["Hash partition by ID"]
    W --> C["Partition by user, sort by ID"]
    R --> R1["All inserts hit the newest range"]
    H --> H1["Writes spread, recent-row queries fan out"]
    C --> C1["Writes spread across users, one user's history stays together"]
```

#### What the order does not promise

Time-ordered IDs from different machines follow their clocks, so they give
an approximate order, not a causal one. Nor do they follow commit order: a
transaction holding an earlier ID can commit after one holding a later ID.
A consumer that polls for "IDs greater than the last one I saw" can then
skip a row for good. Read the database's change log instead, or accept
overlap by rereading a window and discarding duplicates, knowing that a
transaction slower than the window is still missed.

These IDs also reveal when a record was created, and sequential ones invite
guessing its neighbors. Neither kind of ID replaces an authorization check.

### Secondary indexes across partitions

Partitioning primary data by a key is straightforward; supporting queries
on *other* attributes (secondary indexes) across a partitioned dataset is
not, and there are two standard approaches with a direct tradeoff:

- **Local (document-partitioned) secondary indexes**: each partition
  maintains an index only over its own local data. A query on the
  secondary attribute must be broadcast to every partition (scatter-
  gather), since the matching rows could be on any of them. Writes are
  cheap (only touch the local partition), reads are expensive (fan out
  everywhere) — and note this directly reintroduces chapter 2's tail
  latency amplification problem: a scatter-gather query's latency is
  gated by the slowest partition it touches.
- **Global (term-partitioned) secondary indexes**: the index itself is
  partitioned by the indexed attribute (not by the primary key), so a
  query on that attribute hits only the relevant index partition(s)
  directly. Reads are cheap (no fan-out), but a single write may now need
  to update an index partition different from the one holding the primary
  data. Depending on the implementation this takes synchronous coordination,
  which slows writes, or asynchronous propagation, which lets the index lag
  behind the primary data (the consistency tradeoffs of chapter 5).

### Rebalancing operationally

Beyond the choice of scheme, real resharding operations need to satisfy
three practical constraints simultaneously: the cluster should stay
available and correct throughout the move (no window where a key is
unreachable or has two disagreeing owners), the move should be automatable
rather than requiring manual intervention for each partition, and the
system shouldn't move dramatically more data than the minimum required by
the capacity change. This is why "resharding strategy," not just
"partitioning scheme," is a distinct, explicit design question in a Staff
interview — consistent hashing addresses the *how much data moves*
question, but the operational sequencing (dual-write during migration,
cutover coordination, verifying the new partition owns a fully consistent
copy before removing the old one) is a separate and equally important
design discussion.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Range partitioning | Efficient range scans, simple to reason about | Prone to data skew and access skew |
| Hash partitioning | Spreads keys evenly, avoiding hot spots from clustered key values | No range locality on the partition key; hot keys remain |
| Naive `hash mod N` | Simplest to implement | Reshuffles nearly the entire dataset when N changes |
| Consistent hashing (+ virtual nodes) | Bounded (~1/N) data movement on resharding, smoother key distribution | More complex to implement and reason about than naive modulo |
| Random IDs (UUIDv4) | No coordination, writes spread by key | Poor B-tree locality, no order |
| Time-ordered IDs | B-tree locality, rough creation order | Hot last range if it leads a range partition key; reveals creation time |
| Local secondary indexes | Cheap writes | Expensive, fan-out reads with tail-latency exposure |
| Global secondary indexes | Cheap, targeted reads | More complex writes: coordinated, or async and eventually consistent |

## When you would NOT reach for partitioning

Partitioning adds real complexity: cross-partition queries become harder
or impossible without fan-out, transactions spanning multiple partitions
lose the simplicity of a single-node transaction and need either
distributed coordination, such as two-phase commit, or an
application-level workflow such as a saga (section 02 chapter 5), which
suits long-running work across services but gives up isolation and true
rollback, and operational surface area (rebalancing, hot-spot
monitoring, index lag) grows substantially. If your dataset and write
throughput comfortably fit on a single well-provisioned node with room
to grow, partitioning is solving a problem you don't have yet, at a cost
you didn't need to pay yet. The right trigger for partitioning is a
concrete, measured constraint — data no longer fits on one node, or
write throughput has hit a ceiling a single leader can't clear — not a
default architectural posture adopted preemptively.

## Common Interview Questions

- What's the difference between range and hash partitioning, and what does
  each cost you?
- Why does naive `hash(key) mod N` partitioning make resharding expensive,
  and how does consistent hashing fix it?
- What are virtual nodes, and what problem do they solve on top of basic
  consistent hashing?
- How would you handle a single extremely hot key in a hash-partitioned
  system, given that hashing alone can't fix single-key hot spots?
- What's the difference between local and global secondary indexes across
  partitions, and what does each cost on reads vs. writes?
- How would you generate unique IDs across shards, and what changes if they
  must sort by creation time?

## Staff-level Follow-ups

- "You need to add 3 nodes to an 8-node hash-partitioned cluster with
  naive `mod N` partitioning. Walk me through why this is a bad idea
  operationally, and what you'd do instead."
- "A specific product's inventory counter is hit by a disproportionate
  fraction of write traffic during a flash sale, even though your key
  hashing is uniform. Why doesn't consistent hashing help here, and what
  would you actually do?"
- "You're adding a 'search by email' feature to a system partitioned by
  user ID. Walk me through the tradeoff between a local and a global
  secondary index for this specific case."
- "Describe your resharding runbook: how do you move a set of keys from
  one partition to another live, without any window of unavailability or
  incorrect ownership."
- "Inserts slowed down as the table outgrew memory, and the primary key is a
  random UUID. Explain why, and how you would change it on a live system."
- "You switched to time-ordered IDs and one shard is now overloaded. What
  happened?"

## Common Mistakes

- Using naive `hash(key) mod N` partitioning in a design where the node
  count is expected to change, without recognizing the resharding cost.
- Assuming hash partitioning alone solves all hot-spot problems, ignoring
  single-key access skew.
- Choosing range partitioning for a workload with non-uniform key access
  without acknowledging the hot-spot risk.
- Treating secondary index design as an afterthought rather than an
  explicit read/write tradeoff decision.
- Proposing partitioning before establishing that a single, well-scaled
  node genuinely can't handle the workload.
- Range-partitioning on a timestamp or time-ordered ID and expecting new
  writes to spread.
- Treating ID order as the order in which events happened or committed.

## Red Flags

- Cannot explain why changing N in `hash(key) mod N` reshuffles nearly the
  whole dataset.
- Unfamiliar with consistent hashing or virtual nodes when discussing
  resharding.
- Cannot describe at least one concrete mitigation for a single hot key
  beyond "the hashing distributes load evenly."
- Proposes a single central counter for every insert without discussing its
  cost or failure.
- Cannot articulate the tradeoff between local and global secondary
  indexes across partitions.

## Key Takeaways

- Partitioning splits a dataset across nodes to scale writes and total data
  size, complementing (not replacing) replication, which copies the same
  data for durability and read scaling.
- Range partitioning preserves efficient range scans but risks hot spots
  from data and access skew; hash partitioning spreads keys evenly, not
  necessarily requests, and loses range locality on the partition key.
- Naive `hash(key) mod N` partitioning makes resharding catastrophically
  expensive because changing N reshuffles nearly every key's assignment;
  consistent hashing bounds data movement to roughly 1/N per node added or
  removed.
- Virtual nodes smooth out load imbalance and rebalancing cost on top of
  basic consistent hashing by giving each physical node many scattered
  positions on the ring.
- Hashing solves distributional hot spots but not single-key hot spots —
  those require caching, key-splitting, or explicit application-level
  handling.
- Local secondary indexes make writes cheap and reads expensive
  (scatter-gather with tail-latency exposure); global secondary indexes
  invert that tradeoff, usually at the cost of index staleness.
- An ID's shape affects write placement: time order helps B-tree locality
  and creates a hot spot when it leads a range partition key.
