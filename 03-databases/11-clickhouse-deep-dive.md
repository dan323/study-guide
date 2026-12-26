# ClickHouse Deep Dive

## Motivation

Every database covered so far in this section — PostgreSQL, Redis,
Elasticsearch, MongoDB, Cassandra — is optimized, in one way or another,
around efficiently retrieving or updating individual entities: a row, a
key, a document, a partition. None of them are built around the very
different access pattern that dominates analytical workloads: scanning
and aggregating a small number of columns across billions of rows (e.g.,
"average order value per region per day, for the last year") while
touching most of a table's rows but only a few of its columns. ClickHouse
is a **columnar** database purpose-built for exactly this pattern, and
its performance characteristics are best understood as the direct
consequence of a single structural decision: storing data by column
instead of by row.

## Intuition

A row-oriented database (everything covered earlier in this section) is a
filing cabinet where each folder is one complete record — a customer's
name, address, and order history all filed together in one folder.
Finding one customer's complete information is fast (grab one folder);
computing "the average order value across a million customers" is slow,
because you have to open a million folders and, from each one, extract
just the one number you actually need, discarding everything else in the
folder.

A column-oriented database instead files all customers' names together in
one drawer, all their addresses in a separate drawer, and all their order
values in yet another. Finding one customer's complete record now requires
checking multiple drawers (slower for that specific access pattern), but
computing "the average order value across a million customers" means
opening exactly one drawer — the order-value drawer — and reading through
it sequentially, never touching the name or address drawers at all.

## Deep explanation

### Row-oriented vs. column-oriented storage

In a row-oriented database, a table's data is physically stored as a
sequence of complete rows — all of row 1's columns together, then all of
row 2's columns, and so on. This is efficient for retrieving or updating a
specific record (one disk read gets everything about that record) but
means an aggregate query touching only 2 of a table's 50 columns still
has to read all 50 columns' worth of data for every row scanned, because
they're physically interleaved together on disk.

<a id="fig-row-vs-column-storage"></a>
**Figure 3.11.1: row-oriented storage interleaves columns; column-oriented storage keeps each contiguous**

```mermaid
flowchart TD
    subgraph "Row-oriented storage"
        R1["Row 1: id, name, region, order_value, ..."]
        R2["Row 2: id, name, region, order_value, ..."]
        R3["Row 3: id, name, region, order_value, ..."]
        RNote["Aggregating order_value across all rows<br/>still reads every other column too -<br/>they're physically interleaved"]
    end
    subgraph "Column-oriented storage"
        C1["order_value column: [45.00, 12.50, 89.00, ...]"]
        C2["region column: [US, EU, US, ...]"]
        C3["name column: [Alice, Bob, Carol, ...]"]
        CNote["Aggregating order_value reads only<br/>that column's contiguous storage -<br/>region and name are never touched"]
    end
```

In a column-oriented database like ClickHouse, each column is stored
contiguously, separately from every other column. An aggregate query over
`order_value` reads only the physically contiguous block of storage
holding that column's values, for exactly as many rows as the query
actually needs to scan — dramatically reducing I/O for wide tables where
a typical analytical query touches a small fraction of the total columns.
This is the single structural fact that explains ClickHouse's performance
advantage for analytical workloads, and precisely why it's a poor fit for
the opposite access pattern — fetching one complete row (all columns) for
a single entity now requires reading from many separate column stores
instead of one contiguous location, the exact inverse of the row-oriented
tradeoff.

### Compression: a direct beneficiary of column orientation

Storing values from the same column contiguously has a powerful secondary
effect: values within a single column tend to be far more similar to each
other than values across different columns of the same row (a `region`
column has a small number of distinct repeating values; a row mixing
`region`, `name`, and `order_value` together does not compress nearly as
well). ClickHouse exploits this heavily, applying per-column compression
codecs (general-purpose ones like LZ4 or ZSTD, and specialized ones like
delta encoding for monotonically-increasing values, or dictionary
encoding for low-cardinality repeated values) that routinely achieve
dramatically higher compression ratios than would be possible on
row-oriented data — directly reducing both storage cost and, just as
importantly, the actual amount of data that must be read from disk (and
therefore I/O time) to answer a query, since compressed data is read and
decompressed on the fly rather than needing to be stored uncompressed to
be queryable.

### Vectorized query execution

Beyond storage layout, ClickHouse executes queries using **vectorized
execution**: rather than processing one row at a time through a chain of
per-row function calls (the traditional "iterator" model many databases
use, where each operator pulls one row at a time from the operator below
it), ClickHouse processes data in **batches of values (vectors)** at a
time, applying operations to an entire batch using CPU-efficient,
often SIMD-accelerated operations. This amortizes the per-operation
overhead (function call overhead, branch prediction costs) across many
values at once instead of paying it per single row, which compounds with
the columnar storage advantage: a query scanning a column already has that
column's data available as a large, contiguous, appropriately-typed batch,
which is exactly the shape vectorized execution is built to process
efficiently.

### Merge tree table engine and sparse primary indexes

ClickHouse's primary table engine family, **MergeTree**, borrows the
LSM-tree philosophy from chapter 4 of this section — data is written to
new, immutable parts, and a background process merges smaller parts into
larger ones over time — but is tuned specifically for analytical bulk
insert and scan patterns rather than the frequent-small-write OLTP pattern
Cassandra (chapter 10) targets. Rather than a dense, per-row B-tree index
(chapter 4), MergeTree tables use a **sparse primary index**: an index
entry is stored only for every Nth row (a configurable granularity, often
every 8,192 rows), pointing to the start of that block within the sorted
data — trading the ability to jump directly to one exact row (which
row-oriented, OLTP-optimized indexes prioritize) for a dramatically
smaller index that still lets a query skip directly to roughly the right
block and then scan a small, bounded range sequentially, which is more
than sufficient for the "scan a large contiguous range and aggregate"
access pattern ClickHouse is built for, at a fraction of a dense index's
memory footprint.

### Why this is a poor fit for OLTP workloads

The same design choices that make ClickHouse excellent for analytical
aggregation make it a poor fit for the transactional (OLTP) workloads that
PostgreSQL (chapter 6) or MongoDB (chapter 9) target: individual row
updates and deletes are comparatively expensive and, in older ClickHouse
versions, were explicitly discouraged or unsupported in the way a
relational database supports them casually and frequently (modern
ClickHouse supports mutations, implemented as asynchronous background
rewrites, and also lightweight `DELETE` and `UPDATE` statements that
record changes for later merging, but neither is a fast in-place update of
the OLTP kind) — fetching or modifying one specific row by primary key means
reconstructing that row from multiple separate column stores and
potentially rewriting entire data parts, the exact inverse of the
column-store's strength. There is also no support for the kind of
fine-grained, high-frequency transactional guarantees (row-level locking,
frequent single-row ACID transactions) that OLTP applications rely on
constantly. This is not a shortcoming to be fixed — it's the direct,
structural consequence of a storage and execution model built for a
fundamentally different workload, and it's precisely why real-world
architectures pair ClickHouse alongside (not instead of) an OLTP database:
the OLTP system remains the authoritative, transactional source of truth
for individual entity operations, while ClickHouse ingests a (often
append-only, event-shaped) stream of data — frequently via exactly the
CDC/outbox mechanisms covered in chapter 5 of this section and section 02
chapter 5 — specifically to serve analytical, aggregate queries over that
same data at a scale and speed the OLTP system was never designed to
provide.

A CDC stream is not append-only: it carries updates and deletes. Inserting
those events naively leaves several versions of each row and produces wrong
aggregates, so the pipeline typically uses a `ReplacingMergeTree` (or
collapsing) table and deduplicates at query time, since merges happen in the
background at no guaranteed moment. A delete must arrive as a new version
carrying a deletion marker, which queries exclude after deduplicating. It
should also insert in batches: row-by-row inserts create too many small
parts.

<a id="fig-oltp-clickhouse-cdc-pipeline"></a>
**Figure 3.11.2: an OLTP database feeding ClickHouse via a CDC/event pipeline for analytics**

```mermaid
flowchart LR
    App["Application"] --> OLTP["OLTP database<br/>(PostgreSQL/MongoDB) -<br/>authoritative, transactional"]
    OLTP -->|"CDC / event stream<br/>(section 02 ch. 5)"| CH["ClickHouse -<br/>analytical aggregation,<br/>dashboards, reporting"]
```

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Column-oriented storage | Dramatically less I/O for aggregate queries touching few columns across many rows | Reconstructing one full row (all columns) is comparatively expensive |
| Heavy per-column compression | Reduced storage cost and I/O volume | Compression/decompression CPU cost, though typically far outweighed by the I/O savings |
| Vectorized execution | High throughput for batch-oriented aggregate operations | Less naturally suited to single-row, low-latency point operations |
| Sparse primary index (MergeTree) | Small index footprint even over huge tables | Coarser granularity than a dense B-tree; not a good fit for pinpointing one exact row efficiently |
| Pairing ClickHouse alongside an OLTP database | Each system does what it's structurally good at | Requires building and maintaining a synchronization pipeline (CDC/events) between them |

## When you would NOT reach for ClickHouse

If the workload's actual need is frequent, low-latency, single-row reads
and writes — the OLTP pattern PostgreSQL or MongoDB are built for —
ClickHouse is a poor structural fit, regardless of how impressive its
analytical performance numbers are; using it as a general-purpose
application database would mean fighting its column-oriented design at
every turn for exactly the operations that design deliberately deprioritizes.
Reach for ClickHouse specifically when the genuine requirement is
aggregating and analyzing large volumes of largely append-only data
(metrics, logs, events, analytics) — not as a replacement for a
transactional primary datastore.

## Common Interview Questions

- What is the structural difference between row-oriented and column-
  oriented storage, and why does it matter for analytical queries
  specifically?
- Why does column-oriented storage compress so much better than row-
  oriented storage?
- What is vectorized query execution, and how does it complement columnar
  storage?
- What is a sparse primary index, and what tradeoff does it make compared
  to a dense B-tree index?
- Why is ClickHouse a poor fit for OLTP workloads, and how do real
  architectures typically combine it with an OLTP database?

## Staff-level Follow-ups

- "Your team wants to run real-time dashboards aggregating billions of
  event rows, currently querying directly against the production
  PostgreSQL primary, and it's degrading transactional performance.
  Diagnose the mismatch and propose an architecture."
- "Explain, mechanically, why a query aggregating one column across a
  billion-row ClickHouse table can be dramatically faster than the same
  aggregation in a row-oriented database with a dense index on that
  column."
- "A team proposes using ClickHouse as the primary datastore for a
  high-frequency, single-row-update-heavy application. Make the case
  against it, specifically in terms of MergeTree's design."
- "Design the data pipeline connecting an OLTP system to ClickHouse for
  near-real-time analytics, and explain why you wouldn't just query the
  OLTP system directly for this need."

## Common Mistakes

- Attributing ClickHouse's analytical performance to vague "it's
  optimized for big data" reasoning rather than the specific mechanics of
  columnar storage, compression, and vectorized execution.
- Proposing ClickHouse as a general-purpose application database without
  acknowledging its poor fit for frequent single-row transactional
  operations.
- Believing a sparse primary index behaves like a dense B-tree index for
  point lookups.
- Querying an OLTP system's primary for heavy analytical workloads
  instead of routing that workload to a purpose-built system like
  ClickHouse via a synchronization pipeline.

## Red Flags

- Cannot explain the structural difference between row-oriented and
  column-oriented storage.
- Cannot explain why columnar storage compresses better than row-oriented
  storage.
- Unfamiliar with vectorized execution as a complementary mechanism to
  columnar storage.
- Recommends ClickHouse (or a similar columnar store) as a transactional
  primary datastore without any caveat.

## Key Takeaways

- ClickHouse's core structural decision — storing data by column rather
  than by row — directly explains its analytical performance advantage:
  aggregate queries touching few columns across many rows read only the
  relevant, contiguous column data, skipping everything else.
- Column-oriented storage compresses far better than row-oriented storage
  because values within one column are typically far more similar to each
  other than values across different columns of the same row.
- Vectorized query execution processes data in large batches rather than
  row-by-row, amortizing per-operation overhead and complementing
  columnar storage's strengths.
- MergeTree's sparse primary index trades the ability to jump directly to
  one exact row for a dramatically smaller index footprint, appropriate
  for the large-range-scan-and-aggregate access pattern ClickHouse
  targets.
- ClickHouse is a poor fit for OLTP workloads by direct structural design,
  not by accident — real architectures pair it alongside (via CDC/event
  pipelines) rather than instead of a transactional primary datastore.
