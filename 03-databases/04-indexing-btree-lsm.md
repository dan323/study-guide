# Indexing Internals: B-Trees vs. LSM Trees

## Motivation

Every earlier chapter in this section has talked about reading and writing
rows without addressing the actual data structure that makes those
operations fast rather than a full table scan. This chapter goes under
the query planner to the two dominant storage-engine data structures used
by production databases — the **B-tree** (used by PostgreSQL, MySQL/InnoDB,
and most traditional relational databases) and the **log-structured
merge-tree, or LSM tree** (used by Cassandra, RocksDB, LevelDB, and the
storage layer beneath many modern write-heavy systems) — because the
choice between them is one of the most consequential, if invisible,
architectural decisions a database makes, and it directly determines
whether a given database is a good fit for a read-heavy or a write-heavy
workload.

This matters at the Staff level because "why is Cassandra better for
write-heavy workloads than Postgres" has a precise, mechanical answer
rooted in these two data structures' fundamentally different write paths
— not a vague answer about "NoSQL databases scaling better."

## Intuition

A B-tree is a library that keeps every book on the shelf in exact
alphabetical order at all times: adding a new book means finding its exact
spot and inserting it there, possibly reshuffling neighboring books to make
room. Finding any book is fast and predictable because the shelf is always
fully sorted, but adding a book is comparatively expensive because you have
to do the sorting work at insert time, in place, on the shelf where the
book "belongs."

An LSM tree is a library that doesn't insert into the main sorted stacks
at all — instead, every new book gets tossed onto a small "just arrived"
cart near the front desk. Once the cart fills up, someone merges its
contents into the big sorted stacks in one efficient batch operation.
Finding a book might now require checking the cart *and* the big stacks
(the cart hasn't been merged in yet), but adding a book is nearly
instantaneous — just toss it on the cart, no reshuffling required.

## Deep explanation

### B-trees: optimized for balanced reads and writes, in place

A B-tree (specifically, the B+tree variant most databases actually use)
organizes data in a balanced tree of fixed-size pages (typically 4KB–16KB,
matching the underlying storage's natural block size), where each internal
page holds sorted keys pointing to child pages, and leaf pages hold the
actual data (or pointers to it), also kept in sorted order and typically
linked together for efficient range scans.

<a id="fig-btree-structure"></a>
**Figure 3.4.1: a B-tree's balanced page structure with sorted, linked leaf pages**

```mermaid
flowchart TD
    Root["Root page<br/>[keys: 50, 100]"]
    Root --> L1["Page: keys < 50"]
    Root --> L2["Page: 50 <= keys < 100"]
    Root --> L3["Page: keys >= 100"]
    L1 --> Leaf1["Leaf pages<br/>(sorted data,<br/>linked for range scans)"]
    L2 --> Leaf2["Leaf pages"]
    L3 --> Leaf3["Leaf pages"]
```

A lookup descends from the root to a leaf in O(log n) page reads,
comparing the sought key against each page's sorted keys to choose which
child to descend into — this is fast and highly predictable, and range
scans are efficient because leaf pages are linked in sorted order, letting
a scan walk sequentially rather than jumping around.

The cost is on the write side: inserting a new key means finding the
correct leaf page (a read, effectively) and writing the new key into it in
its correct sorted position — an operation that happens **in place**, on
whatever page the key belongs on, wherever that page happens to live on
disk. If the target leaf page is full, it must be **split** into two pages,
which in turn requires updating the parent page's pointers to reflect the
split — and if the parent page is also full, the split cascades upward.
This means a single insert can, in the worst case, touch several
non-contiguous pages scattered across the storage device, and because
these writes are scattered rather than sequential, they are dominated by
**random I/O** — historically the slowest operation a spinning disk could
perform, and still meaningfully slower than sequential I/O even on modern
SSDs, due to how storage controllers and their internal buffering work.

### LSM trees: optimized for high write throughput via sequential I/O

A log-structured merge-tree takes a fundamentally different approach: it
never modifies data in place. Writes are first appended to an in-memory
buffer (the **memtable**, typically implemented as a sorted structure like
a skip list or balanced tree, kept in memory for fast insertion) and,
simultaneously, appended to a **write-ahead log** on disk purely for crash
recovery (directly reusing chapter 1's WAL mechanism, applied here to
protect the memtable's contents rather than a whole transaction).

<a id="fig-lsm-tree-write-path"></a>
**Figure 3.4.2: an LSM tree's write path — WAL, memtable, SSTable flush, compaction**

```mermaid
flowchart TD
    W["Write request"] --> WAL["Write-ahead log<br/>(sequential append, for durability)"]
    W --> MT["Memtable<br/>(in-memory sorted buffer)"]
    MT -->|"memtable fills up"| Flush["Flush to disk as a new,<br/>immutable SSTable<br/>(Sorted String Table)"]
    Flush --> SST1["SSTable (oldest)"]
    Flush --> SST2["SSTable"]
    Flush --> SST3["SSTable (newest)"]
    SST1 -.->|"background compaction:<br/>merge overlapping SSTables,<br/>discard overwritten/deleted keys"| Merged["Compacted SSTable"]
```

Once the memtable reaches a size threshold, its entire sorted contents are
flushed to disk as a new **SSTable** (Sorted String Table) — an immutable,
already-sorted file, written in one efficient, purely sequential write.
Because SSTables are immutable once written, an update to an existing key
doesn't modify any existing file — it's simply written as a *new* entry
in the current memtable (and eventually a new SSTable), destined to be
recognized as "the newer version" during a subsequent read or compaction.
A delete is handled the same way, via a **tombstone** — a marker record
indicating the key should be treated as deleted, which itself must
eventually be compacted away along with the data it deletes.

This gives LSM trees a write path that is almost entirely **sequential
I/O** — appending to a log, appending to an in-memory structure, and
periodically writing a new file in one sequential pass — which is
dramatically faster than a B-tree's scattered, in-place random writes,
especially on spinning disks, and still meaningfully faster on SSDs due to
write amplification and garbage collection behavior at the storage-device
level.

### The cost: read amplification and compaction

The price for this write-optimized path is paid on reads. Because data for
a given key might exist in the memtable, or in any of several SSTables
(the newest update to a key isn't necessarily in the newest SSTable if
that specific key hasn't been touched recently), a read that doesn't find
the key in the memtable may need to check multiple SSTables, from newest
to oldest, until it finds a match or exhausts all of them — this is
**read amplification**, and it's the structural cost LSM trees pay for
their write efficiency.

Two mechanisms mitigate this:

- **Bloom filters** — a compact, probabilistic data structure maintained
  per SSTable that can quickly answer "is this key *definitely not* in
  this SSTable" (with zero false negatives, though a small, tunable rate
  of false positives) — letting a read skip SSTables that provably don't
  contain the key, without needing to actually read them from disk. This
  is precisely the same probabilistic-membership data structure covered
  in depth in section 05, chapter 5 (Bloom Filters); here it's applied to
  skip unnecessary SSTable reads specifically.
- **Compaction** — a background process that periodically merges multiple
  SSTables into fewer, larger ones, discarding obsolete versions of
  updated keys and applying tombstones (physically removing deleted data
  once it's no longer needed by any SSTable being merged). Compaction
  directly bounds how many SSTables a read might need to check, at the
  cost of significant background I/O and CPU — a real, ongoing operational
  cost that must be tuned (compaction strategy, frequency, and
  concurrency) to avoid either unbounded read amplification (too little
  compaction) or compaction work starving foreground read/write traffic of
  I/O bandwidth (too much, too aggressive compaction).

<a id="fig-lsm-tree-read-path"></a>
**Figure 3.4.3: an LSM tree read checking the memtable then each SSTable with bloom filters**

```mermaid
flowchart LR
    Read["Read request for key K"] --> MT["Check memtable"]
    MT -->|"not found"| SST_new["Check newest SSTable<br/>(bloom filter first)"]
    SST_new -->|"not found"| SST_mid["Check next SSTable<br/>(bloom filter first)"]
    SST_mid -->|"not found"| SST_old["Check oldest SSTable<br/>(bloom filter first)"]
    SST_old --> Result["Key not found, or found -<br/>worst case checks every SSTable"]
```

### Choosing between B-trees and LSM trees

| | B-tree | LSM tree |
|---|---|---|
| Write path | In-place, random I/O; page splits cascade | Sequential append (WAL + memtable); flush to immutable SSTables sequentially |
| Read path | Predictable O(log n) descent through sorted pages | May check memtable + multiple SSTables; mitigated by bloom filters, bounded by compaction |
| Best fit | Read-heavy or balanced workloads; workloads needing predictable read latency | Write-heavy workloads (high ingest rate: logging, time-series, event streams) |
| Background overhead | None beyond normal operation | Compaction — real, ongoing I/O/CPU cost that must be tuned |
| Space amplification | Low — data stored once, updated in place | Higher — multiple versions of a key may coexist until compacted |
| Representative systems | PostgreSQL, MySQL/InnoDB, most traditional RDBMSs | Cassandra, RocksDB, LevelDB, HBase, and the storage layer under many time-series/event-oriented systems |

The deciding question, precisely: **is this workload dominated by high-
volume writes/ingestion, or by reads (or a roughly balanced mix)?** A
system logging millions of events per second, or ingesting a continuous
stream of time-series metrics, benefits enormously from an LSM tree's
sequential-write path. A system serving a typical web application's mixed
read/write traffic, where read latency predictability matters and write
volume is comparatively modest, is usually better served by a B-tree's
balanced characteristics and simpler operational profile (no compaction
tuning required).

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| B-tree storage engine | Predictable read latency; simpler operational model (no compaction) | Writes require in-place random I/O and page splits — comparatively expensive at very high write volume |
| LSM tree storage engine | Very high write throughput via sequential I/O | Read amplification (mitigated by bloom filters); compaction is a real, ongoing operational cost requiring tuning |
| Aggressive compaction tuning | Bounds read amplification | Consumes I/O/CPU that competes with foreground traffic if not carefully scheduled |
| Bloom filters per SSTable | Cheaply skip SSTables that don't contain a sought key | Small, tunable false-positive rate; extra memory per SSTable |

## When you would NOT reach for an LSM-tree-based database

If a workload's actual bottleneck is read latency predictability, or write
volume is genuinely modest, choosing an LSM-tree-based database
specifically for its write throughput imports compaction tuning and read
amplification complexity you don't need, in exchange for a benefit
(extreme write throughput) the workload was never going to use. This is a
common mistake in the direction of "NoSQL sounds more scalable, so we
should use it" without checking whether the workload's actual
characteristics call for it — most CRUD applications with typical,
moderate write volumes are well served by a mature B-tree-based relational
database and gain nothing from an LSM tree's write-optimized tradeoffs.

## Common Interview Questions

- Why are B-tree writes dominated by random I/O, and why are LSM tree
  writes dominated by sequential I/O?
- What is an SSTable, and why is it immutable once written?
- What is read amplification in an LSM tree, and how do bloom filters and
  compaction mitigate it?
- Why would you choose Cassandra (LSM-based) over PostgreSQL (B-tree
  based) for a given workload, mechanically — not just "it scales better"?
- What operational cost does an LSM tree impose that a B-tree does not?

## Staff-level Follow-ups

- "Your team is ingesting 500,000 time-series data points per second and
  currently using a B-tree-based relational database, which is struggling
  under the write load. Diagnose why, mechanically, and propose an
  alternative."
- "A Cassandra cluster's read latency has degraded significantly over the
  past month even though write volume hasn't changed. What's your
  hypothesis, and how would you confirm it?" (Expected: check compaction
  backlog / SSTable count per read, and compaction strategy tuning.)
- "Explain why a bloom filter can definitively rule out a key's presence
  in an SSTable but can never definitively confirm it, and why that
  asymmetry is exactly what's needed here."
- "Make the case for choosing a B-tree-based database over an LSM-tree-
  based one for a workload with high write volume, if there is one."

## Common Mistakes

- Attributing the difference between B-tree and LSM-tree databases to
  vague notions of "NoSQL vs. SQL" rather than the actual write-path
  mechanics.
- Believing LSM trees have no downside relative to B-trees, ignoring read
  amplification and compaction overhead.
- Assuming bloom filters can confirm a key exists, rather than only ruling
  out its absence.
- Recommending an LSM-tree-based database for a workload with modest write
  volume, importing compaction complexity without a corresponding benefit.

## Red Flags

- Cannot explain why B-tree writes are random I/O and LSM tree writes are
  sequential I/O.
- Unfamiliar with SSTables, memtables, or compaction as concrete LSM tree
  mechanisms.
- Cannot describe what a bloom filter guarantees and does not guarantee.
- Recommends a storage engine choice without asking about the workload's
  actual read/write balance.

## Key Takeaways

- B-trees keep data sorted in place across fixed-size pages, giving
  predictable O(log n) reads and efficient range scans, at the cost of
  random I/O and cascading page splits on write.
- LSM trees buffer writes in memory (memtable) and a write-ahead log, then
  flush sorted, immutable SSTables to disk via sequential I/O, making
  writes dramatically cheaper at the cost of read amplification (a read
  may need to check the memtable and multiple SSTables).
- Bloom filters and compaction mitigate LSM tree read amplification —
  bloom filters cheaply rule out SSTables that provably don't contain a
  sought key, and compaction merges SSTables to bound how many a read must
  check, at real, ongoing I/O/CPU cost.
- The deciding factor for choosing between them is the workload's actual
  read/write balance: LSM trees for write-heavy ingestion workloads,
  B-trees for read-heavy or balanced workloads needing predictable read
  latency and simpler operations. These are rules of thumb: neither is
  better for every workload, and tuning and compaction strategy can move
  the answer, so measure.
- This distinction, not a vague "NoSQL vs. SQL" framing, is the mechanical
  reason systems like Cassandra outperform traditional relational
  databases specifically on write throughput, and underperform them on
  certain read patterns.
