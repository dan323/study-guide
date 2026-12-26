# Optimistic vs. Pessimistic Locking

## Motivation

Chapter 2 explained how MVCC lets readers avoid blocking writers, but said
little about what happens when two *writers* target the same row
concurrently — that conflict cannot be dissolved by MVCC's
multi-versioning alone, because two transactions genuinely cannot both
have the last word on the same piece of data. This chapter is about the
two fundamentally different philosophies for handling that specific
conflict: **pessimistic locking**, which prevents the conflict from ever
occurring by serializing access up front, and **optimistic locking**,
which allows the conflict to occur and detects it after the fact, at
commit time.

This is a direct, concrete continuation of section 01 chapter 1's mutex
discussion, applied to database rows instead of in-memory variables — and,
just as with mutexes and lock-free structures there, the choice between
optimistic and pessimistic strategies here is a real engineering tradeoff
with a correct default (favor optimism unless proven otherwise), not a
matter of taste.

## Intuition

Pessimistic locking is reserving a conference room before the meeting:
you claim exclusive access up front, and everyone else who wants the room
has to wait until you're done, even if it turns out you only needed it for
two minutes.

Optimistic locking is walking into a conference room assuming it's free,
and only checking the door sign (which someone might have flipped to
"occupied" while you were walking over) right as you sit down. If it's
occupied, you back out and try again — but most of the time, nobody else
wanted the room at the same moment, and you saved yourself the trouble of
reserving it in advance.

## Deep explanation

### Pessimistic locking

Pessimistic locking acquires a lock on a row (or range of rows) *before*
reading or modifying it, and holds that lock until the transaction
completes, blocking any other transaction that wants conflicting access in
the meantime. In SQL, this is typically expressed via `SELECT ... FOR
UPDATE` (acquiring an exclusive lock on the selected rows for the duration
of the transaction) or `SELECT ... FOR SHARE` (a shared lock, allowing
other readers but blocking writers).

<a id="fig-pessimistic-lock-blocking"></a>
**Figure 3.3.1: a `SELECT ... FOR UPDATE` blocks a second transaction until the first commits**

```mermaid
sequenceDiagram
    participant T1 as Transaction 1
    participant DB as Database
    participant T2 as Transaction 2

    T1->>DB: SELECT ... FOR UPDATE (row X)
    DB-->>T1: row X, locked
    T2->>DB: SELECT ... FOR UPDATE (row X)
    Note over T2: Blocks - waits for T1's lock to release
    T1->>DB: UPDATE row X, COMMIT
    DB-->>T2: row X, now locked for T2
    Note over T2: T2 proceeds, sees T1's committed change
```

Pessimistic locking is the right default specifically when **conflicts are
expected to be frequent**, because it avoids the wasted work of an
optimistic approach discovering a conflict only after doing all the work
of the transaction. It's also appropriate when the cost of a conflict
being discovered late (after significant work, or after an external,
non-transactional side effect has already occurred) is high enough that
preventing the conflict entirely is worth the blocking cost.

The direct cost, precisely mirroring section 01 chapter 1's mutex
discussion: transactions serialize behind the lock, throughput suffers
under high contention, and — critically — **pessimistic locking
reintroduces exactly the deadlock risk described in section 01 chapter
1**, now at the database row level instead of the in-memory mutex level.
Two transactions acquiring locks on the same two rows in opposite order
produce a classic deadlock:

<a id="fig-pessimistic-lock-deadlock-cycle"></a>
**Figure 3.3.2: two transactions acquiring row locks in opposite order deadlock**

```mermaid
flowchart LR
    T1[Transaction 1] -- holds lock on --> RowA[Row A]
    T1 -- waits for lock on --> RowB[Row B]
    T2[Transaction 2] -- holds lock on --> RowB
    T2 -- waits for lock on --> RowA
```

Database engines detect this via a **wait-for graph** (tracking which
transaction is waiting on a lock held by which other transaction) and
resolve it by picking a **deadlock victim** and aborting it with an error
the application must catch and retry. How the victim is chosen is
engine-specific: MySQL/InnoDB tries to roll back a small transaction, while
PostgreSQL documents its choice as difficult to predict. The application-
level fix precisely mirrors section 01 chapter 1's prevention technique:
establish a consistent lock acquisition order across all code paths (e.g.,
always lock rows in ascending primary key order) so the cyclic wait
condition can never form in the first place, rather than relying solely on
the database's deadlock detector to clean up after the fact.

### Optimistic locking

Optimistic locking does not acquire any lock during the transaction's
read/compute phase. Instead, it records a **version marker** for the data
read (a version number column, a `updated_at` timestamp, or a row hash),
proceeds with the transaction's logic without blocking anyone, and at
commit time, checks whether the version marker still matches what it was
when originally read. If another transaction modified the row in the
meantime (and therefore changed its version marker), the commit is
rejected, and the application must handle the conflict — typically by
retrying the entire operation against the now-current data.

<a id="fig-optimistic-lock-version-conflict"></a>
**Figure 3.3.3: optimistic locking detects a version mismatch at commit time**

```mermaid
sequenceDiagram
    participant T1 as Transaction 1
    participant DB as Database
    participant T2 as Transaction 2

    T1->>DB: SELECT row X (version=5)
    T2->>DB: SELECT row X (version=5)
    T2->>DB: UPDATE row X SET ..., version=6 WHERE version=5
    DB-->>T2: 1 row updated - success
    T1->>DB: UPDATE row X SET ..., version=6 WHERE version=5
    DB-->>T1: 0 rows updated - version mismatch, conflict detected
    Note over T1: T1's application code must detect<br/>the 0-row result and retry, re-reading<br/>the current data first.
```

Optimistic locking's central advantage is that it imposes **zero blocking
cost** on the common case where no conflict actually occurs — most
concurrent transactions, in most workloads, touch different rows or
happen to be spaced out enough in time that they never actually collide,
and optimistic locking lets all of them proceed at full speed with no
lock-wait overhead whatsoever. This is why it's the better default in the
common case: **most application workloads have low actual contention on
any specific row**, even if the system as a whole has high overall
throughput, because that throughput is spread across many different rows.

Its cost is entirely conditional: when a conflict *does* occur, the
transaction that loses has already done its work for nothing and must
retry from scratch — which means optimistic locking's performance
degrades specifically as **contention on the same specific rows**
increases, exactly the opposite failure mode from pessimistic locking
(which degrades under contention by blocking, rather than by wasting
retried work). Under very high contention on the same row, optimistic
locking can perform *worse* than pessimistic locking, because many
transactions repeatedly redo work only to conflict again — precisely the
livelock-shaped problem from section 01 chapter 1, and precisely why
retries under optimistic locking should use backoff with jitter (section
01 chapter 1 and section 02 chapter 4's retry-storm mitigations apply
identically here).

### Choosing between them

The deciding factor is the actual, measured contention rate on the
specific data in question — not a general philosophy applied uniformly
across an entire system:

| Contention level | Better choice | Why |
|---|---|---|
| Low (most rows rarely touched concurrently) | Optimistic | No blocking overhead paid for conflicts that almost never happen |
| High (many transactions target the same specific rows, e.g., a single popular inventory item during a flash sale) | Pessimistic | Avoids repeated wasted work from retried optimistic conflicts; serializes access predictably |
| Correctness is more critical than throughput, and conflicts must never silently retry-and-possibly-livelock | Pessimistic | Predictable wait (bounded if a lock timeout such as PostgreSQL's `lock_timeout` is set; the default is to wait indefinitely) rather than an unbounded retry loop under adversarial contention |
| High throughput is critical and occasional conflict/retry is cheap to handle | Optimistic | Maximizes parallelism for the common uncontended case |

A concrete, frequently-tested scenario: a flash sale on a single limited-
stock item is exactly the high-contention case where naive optimistic
locking (every customer's purchase attempt reads the current stock count,
computes a decrement, and tries to write it back) causes a storm of
conflicting retries as stock approaches zero — precisely the scenario
where either pessimistic locking (serializing access to that specific hot
row) or a different structural fix entirely (a dedicated atomic
decrement operation, or pre-allocating a bounded set of "tickets"
representing available stock, distributing contention away from a single
row) is the right answer, not "just add more retries."

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Pessimistic locking | Predictable behavior under contention; no wasted work from failed optimistic attempts | Blocking reduces throughput; introduces deadlock risk requiring detection/prevention |
| Optimistic locking | Zero overhead in the common low-contention case; high overall throughput | Wasted work and possible livelock-shaped retry storms under high contention on the same rows |
| Consistent lock ordering (pessimistic) | Eliminates deadlock risk structurally | Requires discipline across all code paths that acquire multiple locks |
| Backoff + jitter on optimistic retries | Avoids synchronized retry storms under contention | Adds latency to the conflicted transaction's eventual success |

## When you would NOT reach for pessimistic locking by default

Defaulting to pessimistic locking "to be safe" imposes a real, continuous
throughput cost across the overwhelming majority of transactions that
would never actually have conflicted — most application data has low
per-row contention, and optimistic locking handles that case with strictly
less overhead. Reach for pessimistic locking specifically once contention
is measured (not assumed) to be high enough that optimistic retries would
be wasteful or would risk livelock, or where the cost of the wasted work
from a failed optimistic attempt is itself unacceptable (e.g., the
transaction has an expensive or irreversible side effect partway through).

## Common Interview Questions

- What's the structural difference between optimistic and pessimistic
  locking, mechanically?
- Why does pessimistic locking reintroduce deadlock risk, and how is that
  risk detected and resolved by the database?
- Why does optimistic locking perform well under low contention and
  poorly under high contention on the same rows?
- Design the concurrency control for a flash-sale checkout on a
  limited-stock item. Justify your choice.
- How would you prevent a deadlock at the application level, given that
  the database can only detect and resolve it after the fact?

## Staff-level Follow-ups

- "Your system uses optimistic locking uniformly, and a specific popular
  product's stock count is experiencing a huge number of failed retries
  during a flash sale, degrading overall throughput. Walk me through your
  fix, and why simply adding retries with backoff isn't the complete
  answer here."
- "A production incident report says 'random transaction failures due to
  deadlock' during peak load. Walk me through your investigation and fix."
  (Expected: identify inconsistent lock acquisition order across code
  paths, and recommend a canonical ordering.)
- "You're designing a collaborative document editor where many users
  might edit different parts of the same document concurrently. Would you
  use optimistic or pessimistic locking, and at what granularity?"

## Common Mistakes

- Defaulting to pessimistic locking as the "safe" choice for all data,
  without considering the throughput cost on the common uncontended case.
- Using optimistic locking with naive immediate retries (no backoff) under
  genuinely high contention, producing a livelock-shaped retry storm.
- Believing the database automatically prevents deadlocks rather than
  merely detecting and resolving them after the fact by aborting a victim
  transaction.
- Treating "add more retries" as a complete fix for high-contention
  optimistic locking failures, rather than considering a structural change
  (serialization, pessimistic locking for that specific hot row, or
  distributing contention).

## Red Flags

- Cannot explain, mechanically, how an optimistic locking conflict is
  detected at commit time.
- Unaware that pessimistic locking can produce deadlocks, or cannot
  explain how database engines detect and resolve them.
- Recommends one locking strategy universally without discussing
  contention level as the deciding factor.
- Proposes optimistic locking with immediate, unbounded retries for a
  known high-contention hot row without recognizing the livelock risk.

## Key Takeaways

- Pessimistic locking prevents conflicts up front by acquiring locks
  before reading/modifying data, serializing conflicting access at the
  cost of blocking and reintroducing deadlock risk, resolved by the
  database's wait-for-graph-based deadlock detection and victim
  selection.
- Optimistic locking allows conflicts to occur and detects them at commit
  time via a version marker, imposing zero overhead in the common
  low-contention case but wasting work (and risking livelock-shaped retry
  storms) under high contention on the same rows.
- The deciding factor between them is measured contention on the specific
  data in question, not a system-wide philosophical default — optimistic
  locking is the right default for most application data, with
  pessimistic locking reserved for genuinely high-contention hot spots.
- Deadlock prevention under pessimistic locking follows the same
  consistent-lock-ordering discipline introduced for in-memory mutexes in
  section 01, now applied to database row locks.
- High-contention hot rows (flash sales, popular counters) often warrant a
  structural fix beyond either locking strategy alone — serialization,
  dedicated atomic operations, or distributing contention away from a
  single row.
