# ACID vs. BASE

## Motivation

Section 01 established consistency as a spectrum (chapter 5) and CAP/PACELC
as the forces that push a system along that spectrum (chapter 4). This
chapter applies that same reasoning to the specific vocabulary the
database world uses to describe transactional guarantees — ACID — and its
looser, availability-favoring counterpart, BASE. These two acronyms are
quoted constantly and understood precisely far less often: "ACID" is
frequently used as a synonym for "correct" and "BASE" as a synonym for
"eventually consistent, and therefore somewhat sketchy" — both
characterizations miss what's actually being traded and why.

A Staff Engineer needs a working vocabulary here for a very practical
reason: choosing a database, or choosing how to use one, is fundamentally
a choice about which of these guarantees you need for a *specific* piece
of data, made explicit rather than inherited by default from whatever
database happened to be already running.

## Intuition

ACID is the promise a bank vault makes: every transaction is all-or-
nothing, the vault's contents always satisfy the rules that govern it (no
negative balances), transactions don't interfere with each other even when
processed concurrently, and once a transaction is recorded, it's permanent
— a power outage the instant after doesn't unwind it. This is an expensive
promise to keep, because keeping it sometimes means telling a customer
"please wait" while the vault ensures no conflicting transaction is in
progress.

BASE is the promise a large retail chain's inventory system makes across
its many store locations: each store keeps functioning and selling
products even if it temporarily can't reach the corporate database, on the
assumption that inventory counts will reconcile later. The chain
deliberately gives up the vault's strict guarantee (a store might briefly
sell an item that corporate inventory shows as unavailable) in exchange
for something the vault can't offer at all: every store stays open and
sellable, all the time, network problems or not.

## Deep explanation

### ACID, precisely

**Atomicity** — a transaction's operations either all take effect or none
do. If a transaction debits one account and credits another, and the
process crashes between the two operations, atomicity guarantees that on
recovery, the system behaves as if neither operation happened — not as if
only the debit did. This is implemented via a combination of a **write-
ahead log (WAL)**: before any change is applied to the actual data files,
the intended change is durably recorded in a sequential log; if a crash
occurs mid-transaction, recovery replays or discards logged-but-unfinished
changes based on whether a commit record was written, guaranteeing the
transaction's effects are either fully present or fully absent after
recovery.

**Consistency** — every transaction takes the database from one state
satisfying all defined integrity constraints (foreign keys, uniqueness
constraints, check constraints, application-level invariants enforced via
triggers) to another state also satisfying them. Note precisely, and
worth stating explicitly in an interview: this is a *different* and
weaker-scoped concept than CAP's "Consistency" (section 01, chapter 4) —
ACID's C is about a single database instance never being left in a state
that violates its own declared rules; CAP's C is about whether multiple
replicas agree on the most recent value. A database can be perfectly ACID-
consistent on every individual node and still be CAP-inconsistent across
nodes during a partition. Conflating these two is one of the most common
vocabulary errors in system design interviews, and correcting it
unprompted is a strong signal.

**Isolation** — the degree to which concurrent transactions are
protected from interfering with one another. This is the one letter with
the most internal nuance, because isolation is a spectrum of named levels
(Read Uncommitted, Read Committed, Repeatable Read, Serializable), each
permitting a different set of anomalies. Only Serializable, the strongest,
guarantees a result equivalent to *some* serial (one-at-a-time) execution
of the same transactions; weaker levels allow more, and the SQL standard's
Read Uncommitted even allows reading uncommitted work — covered in
full in chapter 2 of this section, because the isolation levels are
substantial enough to deserve their own dedicated treatment rather than a
one-paragraph summary here.

**Durability** — once a transaction is confirmed committed to the client,
its effects survive any subsequent crash, power loss, or restart. This is
what the write-ahead log actually guarantees operationally: the log
entries for a committed transaction are flushed to durable storage (disk,
or a durably-replicated equivalent) *before* the commit is acknowledged to
the client — if this ordering were reversed (acknowledging before the
flush), a crash in the gap would silently violate durability, which is
precisely section 01 chapter 7's synchronous-vs-asynchronous replication
tradeoff, applied here to local disk flush rather than cross-node
replication, but the identical underlying mechanic: pay a latency cost now
(wait for the flush) to avoid a data-loss risk later.

### Why ACID is expensive, structurally

Every one of the four properties has a real runtime cost that compounds
under concurrency and scale:

- Durability requires the commit record in the write-ahead log to be
  flushed to durable storage before the commit is acknowledged — an I/O operation
  that, even on fast storage, is orders of magnitude slower than an
  in-memory operation, and that cost is paid on every committing
  transaction. Atomicity relies on the same log, but on recovery discarding
  unfinished transactions, not on the timing of that flush: PostgreSQL with
  `synchronous_commit = off` can lose an acknowledged commit in a crash, yet
  each transaction is still recovered whole or not at all.
- Isolation, at its stronger levels, requires the database to detect and
  prevent (or roll back and retry) transactions whose concurrent execution
  would produce a result inconsistent with some serial ordering — this
  either means acquiring locks (blocking other transactions, chapter 3 of
  this section) or performing extra bookkeeping and occasionally aborting
  transactions that conflict (optimistic approaches, also chapter 3),
  neither of which is free.
- Consistency (constraint enforcement) requires checking constraints on
  every write — foreign key checks, uniqueness checks — each an additional
  piece of work beyond simply writing the new value.

This is why a single-node ACID database has a real, physical ceiling on
write throughput that no amount of application-level cleverness alone
removes — the ceiling comes from durable log flushes, lock contention, and
constraint-checking overhead, not from an arbitrary vendor limitation. When
that ceiling becomes the actual bottleneck (a genuinely rare situation for
most applications, worth stressing, since premature concern about ACID
overhead is a common overreaction), the available responses are to scale
the ACID database out via partitioning (section 01, chapter 8, applied
concretely in chapter 5 of this section) or to relax one of the ACID
guarantees for the specific data that doesn't need it — which is exactly
what BASE describes doing.

### BASE, precisely

BASE is not a rigorous formal specification the way ACID's four letters
are — it is a looser, descriptive characterization (coined in the late
1990s by Eric Brewer, the same person behind the CAP theorem, and his
colleagues, and later popularized by the NoSQL movement) of the guarantees
systems provide when they deliberately choose availability over strict
consistency:

- **Basically Available** — the system prefers to keep answering through
  partial failures, possibly with stale, incomplete or degraded results,
  rather than refusing requests it can't fully verify. This is a design
  priority, not CAP's formal availability guarantee: such a system can still
  be unavailable through overload or the loss of the nodes holding some data.
- **Soft state** — the system's state may change over time even without
  new input, as replicas asynchronously converge toward agreement (a
  direct consequence of accepting eventual, rather than strong,
  consistency, section 01 chapter 5).
- **Eventual consistency** — as covered in full in section 01 chapter 5:
  replicas converge to the same value if writes stop, with no guaranteed
  bound on how long convergence takes, and no guarantee about what
  intermediate reads return.

The relationship between BASE and ACID is best understood not as "two
competing standards" but as a **design tradeoff**, loosely related to
PACELC (section 01, chapter 4) without being equivalent to it. Distributed
systems offering ACID transactions usually pay coordination cost to protect
them, while BASE designs accept temporary inconsistency to reduce refusals
and latency. ACID itself says nothing about distribution: a single-node
ACID database has no cross-node coordination at all. Neither
is more "correct" in the abstract — the correct choice is a property of
the specific data and the specific business requirement, exactly as
established in section 01 chapter 5's discussion of choosing the weakest
consistency model that satisfies the actual need.

### Not a database-wide binary choice

The single most important practical point in this chapter, and a
frequent Staff-level correction to make explicit: **a real system rarely
needs to choose ACID or BASE for its entire dataset.** Modern databases
commonly described as "NoSQL" or "BASE" often support tunable consistency
per operation (chapter 10 of this section, on Cassandra, covers this
concretely via per-query consistency levels), and a system built primarily
around a BASE-style datastore can and often should still route its
genuinely correctness-critical data (payment records, inventory counts
that gate fulfillment decisions) through an ACID-transactional path —
whether that's a dedicated relational database for just that data, or a
BASE-style store's strong-consistency mode used selectively. The mature
answer to "ACID or BASE" in an interview is almost never "we chose X for
the whole system" — it's "here's which specific data needs ACID's
guarantees, and here's what's fine with BASE's, and here's why."

## Tradeoffs

| | ACID | BASE |
|---|---|---|
| Consistency scope | Strong, transactional (up to serializable isolation) | Eventual, tunable per operation in many modern systems |
| Availability under partition | Favors consistency — may refuse operations it can't verify (CP, section 01 ch. 4) | Favors availability — keeps serving even when it can't fully verify recency (AP) |
| Write throughput ceiling | Bounded by durable log flush, locking/conflict overhead, constraint checks | Generally higher — coordination cost deferred or avoided |
| Failure handling | Transaction aborts and rolls back cleanly on conflict/failure | Application must tolerate temporarily stale or conflicting data |
| Best fit | Financial ledgers, inventory gating fulfillment, anything where a wrong answer is worse than a slow one | High-volume, availability-critical data tolerant of temporary staleness (activity feeds, caches, presence, most read-heavy data) |

## When you would NOT default to ACID everywhere

Defaulting every piece of data in a system to full ACID transactional
handling, including data that doesn't need it (view counters, session
caches, ephemeral presence indicators, analytics events), needlessly
imports ACID's throughput ceiling and latency cost onto workloads that
would be entirely fine with BASE's looser guarantees. Conversely, defaulting
everything to a BASE-style eventually-consistent store — including
genuinely correctness-critical data like account balances — trades away a
guarantee you actually needed to save a cost you didn't need to save. The
Staff-level skill, again, is per-data-type judgment, not a system-wide
default in either direction.

## Common Interview Questions

- Define each of the four ACID properties precisely, including how
  atomicity and durability are actually implemented (write-ahead logging).
- How is ACID's "Consistency" different from CAP's "Consistency"?
- Why does ACID have an inherent throughput ceiling, and where does that
  ceiling actually come from?
- What does BASE stand for, and how does it relate to the CAP/PACELC
  tradeoffs from section 01?
- Can a single system use both ACID and BASE guarantees for different
  parts of its data? Give a concrete example.

## Staff-level Follow-ups

- "Your team's e-commerce platform uses a BASE-style datastore for
  everything, including inventory counts, and customers are occasionally
  able to purchase items that are actually out of stock. Diagnose the
  design mistake and propose a fix that doesn't require abandoning the
  BASE store entirely."
- "A teammate says 'ACID is just objectively safer, we should use it
  everywhere.' What's your response, framed in terms of the actual cost
  ACID imposes and where that cost isn't worth paying?"
- "Walk through, mechanically, how a write-ahead log provides both
  atomicity and durability, and what happens during crash recovery."
- "Explain, precisely, why ACID's Consistency and CAP's Consistency are
  different guarantees, with an example of a system satisfying one but not
  the other."

## Common Mistakes

- Using "ACID" as a general synonym for "correct" or "reliable" without
  being able to define its four components individually.
- Conflating ACID's Consistency (constraint satisfaction on one instance)
  with CAP's Consistency (cross-replica recency agreement).
- Treating ACID vs. BASE as a single, system-wide architectural choice
  rather than a per-data-type decision.
- Assuming BASE necessarily means "no consistency guarantees at all"
  rather than recognizing many BASE-style systems offer tunable, per-
  operation consistency levels.

## Red Flags

- Cannot name and define all four ACID properties without prompting.
- Cannot explain why atomicity and durability both rely on write-ahead
  logging.
- Believes ACID and CAP use the word "consistency" to mean the same thing.
- Proposes an entire system be ACID or entirely BASE without considering
  that different data within it may need different guarantees.

## Key Takeaways

- ACID (atomicity, consistency, isolation, durability) is a rigorous set
  of transactional guarantees implemented primarily via write-ahead
  logging (atomicity, durability), constraint enforcement (consistency),
  and locking or conflict detection (isolation) — each with a real,
  physical performance cost.
- ACID's "Consistency" (constraint satisfaction within one database
  instance) is a distinct, narrower concept than CAP's "Consistency"
  (cross-replica recency agreement) — conflating them is a common and
  telling mistake.
- BASE (basically available, soft state, eventual consistency) describes
  systems that deliberately favor availability over strong consistency; it
  is a design philosophy, not a formal guarantee or a competing standard.
- ACID and BASE are not mutually exclusive within one system — mature
  designs route each specific piece of data to the guarantee level it
  actually needs, rather than picking one guarantee level for the entire
  system.
