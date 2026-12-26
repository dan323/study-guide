# Elasticsearch Deep Dive

## Motivation

Every database covered so far in this section is optimized around
retrieving data by a known key, a range, or a small set of indexed
columns. None of them are built to answer the question "which documents,
among millions, best match this loosely-specified free-text query,
ranked by relevance" — a fundamentally different retrieval problem that
requires a fundamentally different index structure. Elasticsearch (built
on Apache Lucene) exists specifically to answer that question efficiently,
and understanding *why* its underlying data structure — the inverted
index — is shaped the way it is explains both its strengths and the
sharp edges that trip up teams who treat it as a general-purpose
database, which it is not designed to be.

## Intuition

A B-tree index (chapter 4 of this section) answers "where is the row with
this exact key" efficiently because it's organized *by key*. Full-text
search asks a different question: "which documents contain this word" —
and answering that efficiently requires an index organized *by word*,
mapping each term back to the set of documents containing it, rather than
mapping each document to its contents. This is exactly the structure of
the index at the back of a printed textbook: instead of reading every page
to find where "consensus" is discussed, you look up "consensus" in the
index and get a list of page numbers directly. That back-of-book index is,
structurally, exactly what an inverted index is.

## Deep explanation

### The inverted index

An **inverted index** maps each distinct term to the list of documents (and
typically, the positions within each document) where that term appears —
inverted relative to the "forward" representation of a document as a
sequence of terms.

<a id="fig-inverted-index-structure"></a>
**Figure 3.8.1: a forward index (document to terms) versus an inverted index (term to documents)**

```mermaid
flowchart LR
    subgraph "Forward index (document -> terms)"
        D1["Doc 1: 'the cat sat'"]
        D2["Doc 2: 'the dog sat'"]
    end
    subgraph "Inverted index (term -> documents)"
        T1["'the' -> [Doc 1, Doc 2]"]
        T2["'cat' -> [Doc 1]"]
        T3["'sat' -> [Doc 1, Doc 2]"]
        T4["'dog' -> [Doc 2]"]
    end
```

A search for "cat" becomes a direct lookup into the inverted index rather
than a scan through every document's content — precisely the same
performance principle as any other index (chapter 4), applied to a
fundamentally different access pattern than key equality or range lookup.
Before terms are indexed, they go through an **analysis** pipeline —
tokenization (splitting text into individual terms), lowercasing, and,
if the analyzer is configured for them, stemming (reducing words to a root
form, so "running" and "runs" both index as "run") and stop-word removal
(discarding extremely common, low-information words like "the" or "and").
The default `standard` analyzer does neither of the last two. The specific
analyzer
configuration used at index time fundamentally determines what queries
can later match, which is why changing an analyzer's configuration
typically requires re-indexing existing documents from scratch rather than
being a simple configuration change applied retroactively.

### Relevance scoring: why results are ranked, not just matched

Unlike a relational database's equality/range predicates (which either
match a row or don't), full-text search results are typically **ranked**
by an estimated relevance score, because "which documents match this
query" is rarely a binary question for free text — a document mentioning
the search terms once, briefly, is a weaker match than one substantially
about the topic. Elasticsearch's default relevance algorithm (BM25, a
refinement of the classic TF-IDF approach) scores a document based on:

- **Term frequency (TF)** — how often a query term appears in the
  document (with diminishing returns for very high frequency, which is
  BM25's specific improvement over naive raw-frequency scoring — a
  document repeating a word 100 times isn't 100x more relevant than one
  mentioning it once).
- **Inverse document frequency (IDF)** — how rare the term is across the
  entire document collection; a match on a rare term ("consensus")
  contributes more to relevance than a match on a common term ("the"),
  because a rare-term match is more discriminating.
- **Field-length normalization** — a match in a short field (a title)
  is typically weighted differently than the same match in a long field
  (a full document body), since a short field matching is proportionally
  more significant.

Understanding that search results are a *ranking*, not a strict filter, is
the single most important conceptual difference from every other database
covered in this section, and it's the reason full-text search queries
don't compose the same way SQL predicates do — combining multiple search
clauses (e.g., "must contain X," "should contain Y for a relevance boost,"
"must not contain Z") is expressed through Elasticsearch's query DSL as a
combination of scoring and filtering clauses (`must`, `should`,
`must_not`, `filter`), a structurally different composition model than SQL
`WHERE` clauses because it needs to express *both* strict filtering *and*
relevance contribution simultaneously.

### Sharding and replication in Elasticsearch

An Elasticsearch index is divided into **shards** (each shard is,
internally, a complete Lucene index) distributed across nodes — directly,
section 01 chapter 8's hash partitioning applied to search documents,
with the number of primary shards for an index fixed at creation time
(a direct instance of that chapter's warning about resharding cost: unlike
Redis Cluster's slot-based approach or true consistent hashing,
Elasticsearch's primary shard count cannot be changed in place. The
`_split` and `_shrink` APIs can build a new index with a multiple or a
factor of the original count from a write-blocked source without
reindexing documents; a split target must also fit
`index.number_of_routing_shards` (by default only doublings do), and any
other count requires a full reindex — a specific, concrete operational
constraint worth knowing precisely, since choosing shard count too small or
too large upfront is a common, costly mistake). Each shard is additionally
replicated (section 01 chapter 7's replication, applied here) to one or more
replica shards for both durability and read-throughput scaling, with a query
against an index scattered across all its shards and results merged and
re-ranked centrally — a direct instance of section 01 chapter 2's fan-out
and tail-latency concerns: a search query's latency is gated by the slowest
shard it touches, exactly the tail-amplification math from that chapter, now
applied concretely to search infrastructure.

### Near-real-time search and the refresh interval

A newly indexed document is not immediately searchable — Elasticsearch
buffers new documents in memory and periodically (by default, once per
second) performs a **refresh**, which makes an in-memory segment visible
to search without yet committing it to disk as part of the index (that
step, a full **flush**, happens separately and less frequently).
Durability does not wait for either one: a translog conceptually
equivalent to chapter 1's write-ahead log is fsynced, by default, before
each indexing request is acknowledged. (Also by default, a shard that has
had no searches for 30 seconds stops refreshing every second until a
search arrives.) This
means Elasticsearch is, by design, **near-real-time**, not instantaneous
— a document indexed right now will typically not appear in search
results until the next refresh cycle completes, a small but real and
often-overlooked eventual-consistency window (directly, section 01
chapter 5's consistency spectrum, here manifesting as a specific,
bounded, configurable delay rather than an unbounded eventual-consistency
guarantee) that matters for any workflow expecting "index, then
immediately search and find it" behavior without accounting for this gap.

### Why Elasticsearch is not a primary datastore

A recurring, consequential Staff-level point: Elasticsearch is explicitly
not recommended, including by its own maintainers, as the **sole,
authoritative source of truth** for data you cannot afford to lose or
reconstruct. Its transactional guarantees are weaker than a relational
database's (no multi-document ACID transactions in the general case;
document-level updates use an internal optimistic-concurrency version
check, chapter 3 of this section's optimistic locking, applied at the
document level, but there is no equivalent of a multi-row relational
transaction spanning multiple documents), and its primary design goal —
fast, ranked, full-text retrieval — is architecturally in tension with
strict transactional correctness guarantees. The standard, correct
architecture pattern is to keep an authoritative datastore (a relational
or other durable primary database) as the source of truth, and
synchronize a derived, denormalized copy of the searchable subset of data
into Elasticsearch — precisely CQRS's read-model pattern (section 02,
chapter 6), with Elasticsearch playing the role of one specific, purpose-
built read model, kept in sync via the same event-driven or
change-data-capture mechanisms (section 02 chapter 5, section 03 chapter
5) covered elsewhere in this book. Losing or corrupting the Elasticsearch
index in this architecture is an inconvenience (rebuild it by reindexing
from the authoritative source) rather than a data-loss incident — which
is precisely the point of treating it as a read model rather than a
primary store.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Inverted index (vs. a B-tree) | Efficient free-text term lookup and relevance ranking | Poor fit for exact-match/range queries a B-tree handles better; requires a defined analysis pipeline |
| Choosing shard count at index creation | Predictable per-shard size and query fan-out | Cannot be changed in place; needs `_split`, `_shrink`, or a reindex into a new index |
| Near-real-time refresh (default ~1s) | Balances indexing throughput against search freshness | A document isn't searchable the instant it's indexed — a real, bounded consistency gap |
| Using Elasticsearch as a read model, not a primary store | Losing the index is recoverable by reindexing; keeps transactional guarantees with an authoritative primary store | Requires building and maintaining a synchronization pipeline (CDC or event-driven) |

## When you would NOT reach for Elasticsearch

If the actual requirement is exact-match or range lookups on structured
data — the bread-and-butter case a relational database's B-tree indexing
(or, for JSONB-shaped semi-structured data, PostgreSQL's GIN index,
chapter 6 of this section) already handles well — introducing
Elasticsearch adds a whole additional system to operate, synchronize, and
reason about, for a benefit (relevance-ranked free-text search) the
workload doesn't need. Reach for it specifically when free-text search,
relevance ranking, or complex faceted/aggregated search across
large, loosely-structured text data is a genuine, present requirement.

## Common Interview Questions

- What is an inverted index, and why is it structured fundamentally
  differently from a B-tree?
- How does BM25 relevance scoring work, at a conceptual level, and why is
  search "ranked" rather than simply "matched"?
- Why can't you change an Elasticsearch index's primary shard count in
  place, and what does this imply for capacity planning?
- What does "near-real-time" mean in Elasticsearch specifically, and what
  causes the delay between indexing a document and it becoming
  searchable?
- Why shouldn't Elasticsearch be used as a system's sole source of truth,
  and what's the standard architecture pattern instead?

## Staff-level Follow-ups

- "Your team indexed a document and, in an automated test immediately
  following, queried for it and got no results — the test is flaky.
  Diagnose this precisely."
- "You need to add full-text search to a system whose authoritative data
  lives in PostgreSQL. Design the synchronization architecture, and
  explain why Elasticsearch shouldn't become the primary store for this
  data."
- "An Elasticsearch index was created with too few shards for its actual
  data volume, and queries are now slow. What are your remediation
  options, given that shard count can't be changed on an existing index?"
  (Expected: split into a new index, or reindex, then switch an alias.)
- "Explain, precisely, how BM25 avoids over-rewarding a document that
  simply repeats a search term many times."

## Common Mistakes

- Treating Elasticsearch as a general-purpose database interchangeable
  with a relational database, ignoring its weaker transactional
  guarantees.
- Assuming a newly indexed document is immediately searchable, without
  accounting for the refresh interval.
- Choosing shard count without capacity planning, then discovering it
  can't be changed in place, only by splitting, shrinking, or reindexing
  into a new index.
- Using Elasticsearch as the sole source of truth for data that can't be
  reconstructed from another authoritative source.

## Red Flags

- Cannot explain what an inverted index is or how it differs structurally
  from a B-tree.
- Unfamiliar with relevance scoring as a ranking concept distinct from
  exact-match filtering.
- Unaware of the near-real-time refresh delay between indexing and
  searchability.
- Recommends Elasticsearch as a primary datastore without caveats about
  its transactional guarantees.

## Key Takeaways

- Elasticsearch (via Lucene) is built around an inverted index — mapping
  terms to the documents containing them — a fundamentally different
  structure from a B-tree, purpose-built for free-text search rather than
  exact-match or range lookups.
- Search results are ranked by relevance (commonly via BM25, balancing
  term frequency, inverse document frequency, and field-length
  normalization), not merely filtered, which is the key conceptual
  difference from every other database in this section.
- Data is sharded (with a shard count that can't be changed in place) and
  replicated, and query fan-out across shards reintroduces section 01
  chapter 2's tail-latency amplification concretely.
- Elasticsearch is near-real-time, not instantaneous — a refresh interval
  (default ~1 second) governs the delay between indexing a document and
  it becoming searchable.
- Elasticsearch should be treated as a derived read model (CQRS, section
  02 chapter 6), synchronized from an authoritative primary datastore, not
  as the sole source of truth for data that must never be lost.
