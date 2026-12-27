# MVCC and Isolation Levels

## Motivation

Chapter 1 named isolation as one of the four ACID properties and deferred
its detail here, because isolation is not a single guarantee — it is a
family of named levels, each permitting a precisely defined subset of
possible anomalies when transactions run concurrently. "Our database is
ACID" tells you almost nothing about what concurrent transactions can
actually observe about each other's in-flight work unless you know which
isolation level is actually configured — and most relational databases do
not default to the strongest level, for exactly the throughput reasons
chapter 1 introduced.

This chapter also covers **multi-version concurrency control (MVCC)**, the
mechanism most modern relational databases (PostgreSQL, MySQL/InnoDB,
Oracle) use to provide strong isolation *without* the heavy read-blocking
that naive lock-based isolation would otherwise require — understanding
MVCC is what lets you explain, precisely, why a long-running read in
Postgres doesn't block concurrent writers, a fact every engineer who's
used Postgres has relied on without necessarily knowing why it's true.

## Intuition

Imagine a shared spreadsheet where, instead of everyone editing the same
cells directly (risking one person's read seeing another person's
half-finished edit), each edit instead creates a new dated version of the
row being changed, leaving all older versions intact and visible under
their old date. Anyone reading the spreadsheet simply looks at "the latest
version as of when I started reading" — they never see a half-written
edit, because a writer's new version doesn't become visible to a reader
already in progress until that writer is completely done, and old readers
are entirely unaffected by writers working on later versions. Nobody has
to wait for anybody else just to *read*.

That's MVCC. The isolation levels, in turn, are different answers to a
narrower question: exactly how "as of when I started reading" is defined,
and what looser variations of that promise the database is willing to
make to go faster.

## Deep explanation

### The anomalies isolation levels are defined against

The ANSI SQL standard (and, more precisely, the Berenson et al. 1995
critique of it, which most real database vendor documentation now
actually follows) defines isolation levels by which of these specific
anomalies they permit:

- **Dirty read** — a transaction reads data written by another transaction
  that has not yet committed (and might later roll back, meaning the
  reader saw data that officially never existed).
- **Non-repeatable read** — a transaction reads the same row twice and
  gets different values, because another transaction committed a change
  to that row in between.
- **Phantom read** — a transaction re-runs the same *range* query twice
  and gets a different set of rows, because another transaction inserted
  or deleted rows matching that range in between.
- **Write skew** — a subtler anomaly (not always listed in the classic
  three): two transactions each read overlapping data, each make a
  decision based on what they read, and each write disjoint data — such
  that neither transaction's individual write conflicts with the other in
  a way simple locking would catch, but the *combination* of both writes
  violates an invariant that held before either transaction ran. The
  canonical example: a hospital rule requires at least one doctor on call;
  two doctors, both currently on call, each independently check "am I the
  last one on call?", both see the other is still on call, and both go
  off-call simultaneously — leaving zero doctors on call, even though each
  individual check appeared valid at the time it ran.

<a id="fig-write-skew-doctor-example"></a>
**Figure 3.2.1: write skew — two doctors each go off-call, leaving zero on call**

```mermaid
sequenceDiagram
    participant D1 as Doctor A's transaction
    participant D2 as Doctor B's transaction
    Note over D1,D2: Invariant: at least 1 doctor on call
    D1->>D1: read: 2 doctors on call (A, B)
    D2->>D2: read: 2 doctors on call (A, B)
    Note over D1,D2: Both see "someone else is still on call"
    D1->>D1: write: A goes off call
    D2->>D2: write: B goes off call
    Note over D1,D2: Both commit. Now 0 doctors on call -<br/>invariant violated, even though no single<br/>row-level conflict was detected.
```

### The four standard isolation levels

| Level | Dirty read | Non-repeatable read | Phantom read | Write skew |
|---|---|---|---|---|
| Read Uncommitted | Possible | Possible | Possible | Possible |
| Read Committed | Prevented | Possible | Possible | Possible |
| Repeatable Read | Prevented | Prevented | Possible (standard); prevented in practice by some engines' implementations | Possible |
| Serializable | Prevented | Prevented | Prevented | Prevented |

**Read Uncommitted** permits reading uncommitted, in-flight writes from
other transactions — genuinely dangerous, rarely used deliberately in
practice, and not even truly implemented as distinct from Read Committed
by some engines (e.g., PostgreSQL treats Read Uncommitted identically to
Read Committed, because MVCC makes true dirty reads essentially never
worth offering).

**Read Committed** — the most common default (PostgreSQL's default,
Oracle's default, and SQL Server's default) — guarantees a transaction
never sees another transaction's uncommitted writes, but each individual
statement within the transaction sees the latest committed data *as of
when that statement started*, meaning two separate reads of the same row
within the same transaction can still see different values if another
transaction committed a change in between.

**Repeatable Read** guarantees that once a transaction has read a row, it
will see the same value for that row for the entire duration of the
transaction, regardless of what other transactions commit in the
meantime — implemented, under MVCC, by fixing the transaction's
"snapshot" (the set of committed data visible to it) at the start of the
transaction rather than re-taking it per statement. The SQL standard still
permits phantom reads at this level, but notably, PostgreSQL's actual
implementation of Repeatable Read prevents phantoms too (via the same
whole-transaction snapshot mechanism) — a good example of why the
standard's guarantee is a *minimum*, and different engines can and do
provide stronger practical behavior at the same named level, which is
exactly why "what isolation level are you using" is an incomplete
question without also asking "on which specific database engine,
precisely."

**Serializable** guarantees that the result of running a set of
concurrent transactions is equivalent to *some* serial (one-at-a-time)
ordering of those same transactions — the strongest level, preventing
every anomaly including write skew. This is the only level that fully
delivers on the "as if it ran alone" intuition most engineers implicitly
assume weaker levels also provide, which they do not.

Reading from one snapshot for a whole transaction, and refusing to let two
transactions overwrite the same row, is called **snapshot isolation**. It is
what PostgreSQL's Repeatable Read provides, and it is weaker than
serializability: in write skew the two transactions write different rows,
so nothing stops either of them.

One important caveat on the name: Oracle's `SERIALIZABLE` is actually
snapshot isolation, and it still allows write skew. There you have to
protect the invariant explicitly, for example by locking the rows it
depends on with `SELECT ... FOR UPDATE`, by updating a common parent row
when the conflicting rows don't exist yet (locking it without changing it
leaves the other transaction's snapshot stale and raises no error), or by
expressing it as a database constraint.

### MVCC: how strong isolation avoids blocking readers

Under **multi-version concurrency control**, a write does not overwrite
data in place — it creates a new version of the row, tagged with the
transaction ID (or a monotonic sequence number) that created it, while the
old version remains in storage, tagged with the range of transactions that
could still legitimately see it. Every transaction is assigned a
**snapshot** — conceptually, "the set of transaction IDs that were already
committed when I started" — and when reading a row, the transaction walks
backward through that row's versions to find the most recent version that
was committed as of its own snapshot, ignoring any version created by a
transaction that hadn't committed yet at that point (or that committed
after the reading transaction's snapshot was taken).

<a id="fig-mvcc-row-versions-snapshot"></a>
**Figure 3.2.2: MVCC readers see different row versions based on their snapshot**

```mermaid
flowchart TD
    subgraph "Row versions over time"
        V1["Version 1<br/>(created by txn 100, committed)"]
        V2["Version 2<br/>(created by txn 150, committed)"]
        V3["Version 3<br/>(created by txn 200, NOT YET committed)"]
    end
    R1["Reader with snapshot as of txn 160<br/>(sees committed txns up to 160)"] -->|"sees"| V2
    R2["Reader with snapshot as of txn 250"] -->|"sees"| V2
    Note["Neither reader sees V3 - it's uncommitted.<br/>Neither reader blocks on the writer of V3,<br/>and the writer of V3 doesn't block on them."]
```

This is precisely the mechanism that lets ordinary reads and writes of rows
proceed without blocking each other under MVCC (a property often summarized as
"readers don't block writers, writers don't block readers," though writers
can still conflict with *other writers* attempting to modify the same
row): a reader simply looks at an older, still-preserved version of the
data rather than needing to wait for an in-progress writer to finish and
release a lock. This is a direct, dramatic improvement over naive
lock-based isolation (where a long-running read would hold a shared lock
that blocks writers, and vice versa) — and it's the specific mechanism
that makes strong isolation levels (Repeatable Read, Serializable)
practically usable at real throughput, rather than purely theoretical
guarantees paid for with unacceptable blocking.

"Never block" refers to ordinary reads and writes of rows. Explicit locks
still block: `SELECT ... FOR UPDATE` takes row locks that make writers wait,
and in PostgreSQL many `ALTER TABLE` forms take a table lock that blocks
even plain reads.

The cost MVCC introduces in exchange: old row versions that are no longer
visible to any active transaction's snapshot become **dead tuples** —
garbage that must eventually be reclaimed, or storage grows unboundedly
and query performance degrades as more dead versions accumulate that
readers must skip past. PostgreSQL's **VACUUM** process is exactly this
garbage collector, and understanding that VACUUM exists *because of* MVCC
(rather than as an unrelated maintenance chore) is a concrete, practical
piece of knowledge worth having explicitly: a long-running transaction
that never commits (or a standby reporting an old snapshot back through
`hot_standby_feedback`) prevents VACUUM from reclaiming dead tuples it
might still need to preserve for that snapshot. This is a very common, very real cause of
production Postgres performance degradation — table and index bloat from
a stuck long-running transaction — that's directly explained by the MVCC
mechanics in this chapter. An inactive replication slot still holding an
`xmin` (check `pg_replication_slots`), for example one left behind by a
standby that used `hot_standby_feedback`, can block VACUUM in the same
way.

### Serializable isolation, implemented without pure locking

Achieving true serializability without simply locking everything (which
would destroy the throughput MVCC exists to preserve) is done via
**Serializable Snapshot Isolation (SSI)**, the mechanism PostgreSQL (and
similar systems) use: transactions run under ordinary MVCC snapshot
isolation, but the database additionally tracks read/write dependencies
between concurrent transactions, watching specifically for the pattern
that produces write skew and other serialization anomalies (a cycle of
"transaction A read something transaction B later wrote, while transaction
B read something transaction A later wrote"). If such a dangerous
dependency pattern is detected among concurrently committing
transactions, one of them is aborted (with a serialization failure error)
and must be retried by the application — trading a small, occasional abort
rate for a guarantee that anything that *does* commit is genuinely
consistent with some serial ordering.

This means **using Serializable isolation correctly requires the
application to handle transaction retries on serialization failure** —
a detail frequently missing from application code that assumes
Serializable, once selected, requires no further defensive coding. This is
a common, concrete Staff-level probe: "your team switched to Serializable
isolation and is now seeing occasional transaction failures under load —
is this a bug?" (No — it's the expected, correct behavior of SSI, and the
application needs a retry loop around transactions using it.)

## Tradeoffs

| Isolation level | Anomalies prevented | Cost |
|---|---|---|
| Read Committed | Dirty reads only | Lowest overhead; widely used default |
| Repeatable Read | + non-repeatable reads (+ phantoms, on some engines) | Snapshot held for the whole transaction; longer transactions hold snapshots longer, delaying vacuum/cleanup |
| Serializable (via SSI) | All anomalies, including write skew | Occasional transaction aborts requiring application-level retry logic; some dependency-tracking overhead |
| MVCC in general | Ordinary reads and writes do not block each other (explicit locks still can) | Old row versions accumulate as dead tuples requiring garbage collection (VACUUM); long-running transactions can bloat storage by pinning old versions |

## When you would NOT reach for Serializable isolation

Serializable isolation is not a safe-by-default upgrade to reach for
everywhere "just to be sure" — it requires application-level retry
handling, and for the large majority of transactions that don't actually
have a write-skew-shaped invariant (most simple single-row updates don't),
Read Committed or Repeatable Read is both sufficient and cheaper. Reach
for Serializable specifically when a transaction's correctness depends on
an invariant spanning multiple rows read and written by concurrent
transactions in a way weaker isolation levels can't protect (the on-call
doctor example, inventory reservation combined with a business rule check,
double-booking prevention) — and build the retry loop deliberately when
you do.

## Common Interview Questions

- Define dirty read, non-repeatable read, phantom read, and write skew,
  and state which isolation levels prevent each.
- Explain, mechanically, how MVCC lets readers avoid blocking writers and
  vice versa.
- What is a "snapshot" in the context of MVCC, and how does a transaction
  decide which row version it's allowed to see?
- Why does PostgreSQL need VACUUM, and how does that relate directly to
  MVCC?
- How does Serializable Snapshot Isolation achieve full serializability
  without locking every row, and what does the application need to handle
  as a result?
- Give a concrete example of write skew that simple row-level locking
  would not catch.

## Staff-level Follow-ups

- "Your production Postgres database has developed severe table bloat and
  degraded query performance over the past week, with no obvious increase
  in write volume. Walk me through your investigation, connecting it back
  to MVCC." (Expected: check for a long-running or prepared transaction, a
  standby's `hot_standby_feedback`, or an inactive replication slot still
  holding an `xmin` (check `pg_replication_slots`), preventing VACUUM from
  reclaiming dead tuples.)
- "Your team just switched a critical transaction to Serializable
  isolation, and you're now seeing a small but nonzero rate of transaction
  failures under concurrent load. Is this a regression? What should the
  application be doing?"
- "Design a booking system that must never double-book a resource under
  concurrent requests. Which isolation level would you choose, and what
  anomaly are you specifically defending against?"
- "Explain why 'my database is ACID' tells an interviewer almost nothing
  about what two concurrent transactions can observe about each other,
  without further qualification."

## Common Mistakes

- Assuming all isolation levels prevent phantom reads or write skew,
  rather than knowing precisely which anomalies each level permits.
- Believing MVCC eliminates all concurrency control overhead rather than
  shifting the cost to garbage collection of old row versions.
- Deploying Serializable isolation without adding application-level retry
  logic for serialization failures.
- Treating "Repeatable Read" as identical across all database engines,
  without checking whether a specific engine's implementation is stricter
  than the SQL standard's minimum guarantee.

## Red Flags

- Cannot name or define the classic anomalies (dirty read, non-repeatable
  read, phantom read) precisely.
- Unfamiliar with write skew as a distinct anomaly from simple row-level
  write conflicts.
- Cannot explain, even at a high level, why MVCC allows readers and
  writers to avoid blocking each other.
- Unaware that Serializable isolation in MVCC-based systems requires
  handling occasional transaction aborts.

## Key Takeaways

- Isolation levels are defined by which specific anomalies (dirty reads,
  non-repeatable reads, phantom reads, write skew) they permit or prevent
  — "ACID" alone says nothing about this without specifying the level.
- MVCC lets transactions read a consistent snapshot of data without
  blocking concurrent writers, by preserving old row versions and letting
  each transaction see only the versions committed as of its own
  snapshot — at the cost of needing garbage collection (e.g., PostgreSQL's
  VACUUM) to reclaim old versions no longer visible to any active
  transaction.
- Write skew is a subtler anomaly than simple row-level conflicts: two
  transactions can each individually appear valid while their combination
  violates an invariant, and only true Serializable isolation reliably
  prevents it (Oracle's level of that name does not).
- Serializable Snapshot Isolation achieves full serializability without
  locking every row by detecting dangerous read/write dependency cycles
  among concurrent transactions and aborting one side — which means using
  Serializable isolation correctly requires the application to retry
  transactions on serialization failure.
- Choosing an isolation level is a per-transaction (or per-critical-
  invariant) decision, not a single database-wide setting to leave at its
  default without considering what specific anomalies that default
  actually permits.
