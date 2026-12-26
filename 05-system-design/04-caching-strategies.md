# Caching Strategies: Cache-Aside, Write-Through, Write-Back

## Motivation

Multiple earlier chapters have relied on "add a cache" as an implicit
answer to read latency and load problems — section 04 chapter 6's CDN,
section 03 chapter 7's Redis. This chapter makes precise the specific
patterns for keeping an application-level cache and its underlying source
of truth in sync, because "add a cache" is not one decision — it's a
choice among several distinct strategies, each with a different failure
mode when the cache and the source of truth diverge, which they
inevitably will at some point.

## Intuition

A cache is a sticky note you write to yourself so you don't have to
re-derive or re-fetch something you already looked up. The entire design
problem is: when does the sticky note get written, and what happens if
the real answer changes after you wrote it down? Cache-aside is writing
the sticky note *after* you've gone and looked something up yourself,
purely reactively. Write-through is updating the sticky note *the
instant* you update the real answer, keeping them permanently in sync at
the cost of extra work on every update. Write-back is updating only the
sticky note immediately, promising yourself you'll update the real answer
later — faster in the moment, and risky if you forget (or a crash makes
you forget) before you get around to it.

## Deep explanation

### Cache-aside (lazy loading)

The application checks the cache first; on a **cache hit**, it returns
the cached value directly; on a **cache miss**, it reads from the
underlying datastore, populates the cache with the result, and returns
it. Writes go directly to the datastore, and the corresponding cache
entry is either invalidated (removed, so the next read repopulates it) or
updated directly.

<a id="fig-cache-aside-sequence"></a>
**Figure 5.4.1: cache-aside sequence for cache hit, miss, and write with invalidation**

```mermaid
sequenceDiagram
    participant App as Application
    participant Cache
    participant DB as Database

    App->>Cache: GET key
    alt cache hit
        Cache-->>App: cached value
    else cache miss
        App->>DB: read value
        DB-->>App: value
        App->>Cache: SET key = value (with TTL)
    end

    Note over App,DB: On write:
    App->>DB: write new value
    App->>Cache: invalidate (DEL) key
```

Cache-aside is the most common pattern precisely because it's the most
forgiving: the cache is purely a derived, disposable optimization layer —
if it's ever lost entirely (a Redis restart, section 03 chapter 7's
persistence caveats), the application functions correctly, just slower
until the cache repopulates from subsequent reads, because the database
remains the sole, always-correct source of truth. The cache itself can
still go stale: a read that misses, fetches the old value, and is delayed
can `SET` it *after* a concurrent write has already issued its `DEL`,
leaving the old value cached. Always set a TTL as a backstop, and where
that staleness window matters use versioned writes or leases (the cache
accepts a fill only if no invalidation arrived since the miss). Cache-aside's
other weakness is that
the first request for any given key always pays the full datastore read
cost (a cache miss), and popular keys that expire can cause a **thundering
herd** — many concurrent requests for the same now-expired key all miss
the cache simultaneously and all hit the database at once, precisely
section 01 chapter 1's synchronized-retry problem, now manifesting as
synchronized cache-miss traffic — mitigated by techniques like a short
lock/single-flight pattern (only one of the concurrent missing requests
actually queries the database, while the others wait for that one result
and reuse it) or staggered expiration times to avoid many keys expiring at
the exact same instant.

### Write-through

Every write goes through the cache, which synchronously writes to the
underlying datastore *before* acknowledging the write — the cache and the
datastore are updated synchronously, though not atomically, so when both
steps succeed the cache is not stale relative to an acknowledged write. A
failure or timeout between the two, concurrent writers, or a write that
bypasses the cache can still make them diverge; on a failed or ambiguous
write, invalidate the key. A timed-out write can still commit after a reader
has refilled the old value, so also invalidate once the outcome is known
(for example from change data capture) and keep a TTL.

<a id="fig-write-through-sequence"></a>
**Figure 5.4.2: write-through sequence with synchronous cache-and-DB update**

```mermaid
sequenceDiagram
    participant App as Application
    participant Cache
    participant DB as Database

    App->>Cache: write value
    Cache->>DB: write value (synchronous)
    DB-->>Cache: ack
    Cache-->>App: ack (cache and DB both updated)
```

This keeps the cache consistent with the datastore for acknowledged writes
that go through it (subject to the failure cases above), directly trading
away some of cache-aside's
performance benefit (every write now pays the full underlying datastore
write latency, since the cache write and datastore write are coupled) in
exchange for that consistency guarantee — a direct, explicit instance of
section 01 chapter 4's PACELC latency-vs-consistency tradeoff, applied
specifically to a cache layer. Write-through also doesn't, by itself, help
with the first-read cache-miss cost cache-aside has (a key that's never
been read still isn't in the cache even though it's been written-through,
unless the write-through implementation also proactively populates on
write, which many do) — its benefit is specifically about read-after-write
correctness for keys that get written, not about avoiding cold-cache
misses generally.

### Write-back (write-behind)

Writes go to the cache only, immediately acknowledged, with the
underlying datastore updated **asynchronously**, later, in a batch or on
a delay — directly, section 01 chapter 7's asynchronous replication
tradeoff, applied to a cache-to-datastore relationship instead of a
leader-to-follower one.

<a id="fig-write-back-sequence"></a>
**Figure 5.4.3: write-back sequence with async flush of dirty writes to the DB**

```mermaid
sequenceDiagram
    participant App as Application
    participant Cache
    participant DB as Database

    App->>Cache: write value
    Cache-->>App: ack immediately
    Note over Cache: value marked "dirty" -<br/>not yet persisted to DB
    Cache->>DB: asynchronously flush<br/>dirty writes later (batched)
```

Write-back offers the lowest possible write latency (the client never
waits on the underlying datastore at all) and can meaningfully reduce
datastore write load by batching many writes to the same key into a
single eventual flush — but it carries a real, explicit data-loss risk
precisely mirroring section 01 chapter 7's asynchronous-replication
danger: if the cache fails before flushing a dirty write to the
datastore, that write is lost, permanently, even though the client
already received a successful acknowledgment. This makes write-back
appropriate specifically for data where this loss window is genuinely
tolerable (a view counter, a non-critical activity log) and a poor fit for
data where losing an acknowledged write is unacceptable (anything with the
ACID durability expectations from section 03 chapter 1) — the exact same
per-data-type judgment call section 03 chapter 1 argued for ACID versus
BASE, now applied specifically to the choice of caching strategy.

### Comparing the three

| | Cache-aside | Write-through | Write-back |
|---|---|---|---|
| Write latency | N/A directly (writes bypass the cache) | Higher — waits on both cache and datastore | Lowest — only waits on the cache |
| Read-after-write consistency | Depends on invalidation being correct and prompt; a concurrent miss can re-cache the old value | Consistent for acknowledged writes through the cache, barring partial failures and concurrent writers | Cache is authoritative; datastore may lag |
| Data loss risk on cache failure | None — datastore is always authoritative | None — datastore is updated synchronously | Real — un-flushed dirty writes are lost |
| First-read cost | Always pays a cache miss for a never-read key | Same, unless write-through also populates proactively | N/A — cache is authoritative for written keys |
| Best fit | General-purpose read-heavy workloads | Data needing fresh reads after writes, where the added write latency is acceptable | High write-volume, latency-sensitive data tolerant of a bounded loss window |

### Cache invalidation, and why it's a genuinely hard problem

Phil Karlton's famous remark that there are only two hard problems in
computer science — cache invalidation and naming things — is worth taking
seriously rather than treating as a throwaway joke: invalidation is hard
specifically because it requires reliably identifying *every* place a
piece of data might be cached and *every* event that should invalidate it,
and getting this wrong produces a specific, insidious class of bug where
the application appears to work but silently serves stale data
indefinitely, often undetected until a user notices something that should
have changed didn't.

Standard invalidation approaches, each with a direct tradeoff already
familiar from earlier chapters:

- **TTL-based expiration** — the same mechanism as section 04 chapters 5
  and 6's DNS/CDN TTL discussion, applied to an application cache: simple,
  requires no explicit invalidation logic, but caps freshness at the TTL
  duration regardless of whether the underlying data actually changed.
- **Explicit invalidation on write** — the cache-aside pattern's typical
  approach: the code path performing a write is also responsible for
  invalidating (or updating) the corresponding cache entry. This is
  precise but fragile — it requires every single write path that touches
  a given piece of data to remember to invalidate every cache entry
  derived from it, and a missed invalidation path is a silent,
  hard-to-detect bug.
- **Event-driven invalidation** — rather than relying on every write path
  to remember to invalidate the cache directly, subscribe the cache
  invalidation logic to a change-event stream (section 02's outbox
  pattern or section 03 chapter 5's CDC mechanisms), so invalidation
  happens centrally, driven by the same durable event stream used
  elsewhere in the system, rather than being duplicated and
  independently maintained at every write call site.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Cache-aside | Simple, cache loss is fully recoverable, database always authoritative | First-read cache miss cost; thundering herd risk on popular expiring keys |
| Write-through | Read-after-write consistency for writes through the cache | Every write pays both cache and datastore latency |
| Write-back | Lowest write latency, reduced datastore write load via batching | Real data-loss risk on cache failure before flush |
| TTL-based invalidation | Simple, no explicit invalidation logic needed | Freshness capped at TTL regardless of actual change timing |
| Event-driven invalidation | Centralized, reliable, doesn't depend on every write path remembering to invalidate | Requires a durable event/CDC pipeline already in place |

## When you would NOT reach for write-back caching

Write-back's data-loss window makes it a poor default for anything where
an acknowledged write must actually be durable — reaching for it
specifically because it's the fastest option, without checking whether
the specific data can tolerate losing recently-acknowledged writes on a
cache failure, reproduces exactly the kind of mistake section 03 chapter
1 warned against for BASE-style storage generally. Cache-aside is the
correct default for the large majority of caching needs; write-through and
write-back should be deliberate choices justified by a specific
consistency or latency requirement, not defaults reached for out of habit.

## Common Interview Questions

- Compare cache-aside, write-through, and write-back: what does each
  guarantee, and what does each risk?
- What is a thundering herd in the context of cache expiration, and how
  would you mitigate it?
- Why is cache invalidation considered a genuinely hard problem, not just
  a minor implementation detail?
- When would write-back's data loss risk be acceptable, and when would it
  be unacceptable?
- Design an event-driven cache invalidation strategy for a system with
  multiple write paths touching the same cached data.

## Staff-level Follow-ups

- "A popular cache key just expired, and your database is suddenly
  receiving a spike of identical concurrent queries. Diagnose this and
  propose two different mitigations."
- "Your team is debating write-through versus write-back for a
  high-volume counter that doesn't need to survive a cache crash. Make
  the case for write-back specifically here, and identify what data in
  the same system should NOT use write-back."
- "A production bug caused a cached value to remain stale for weeks
  because one specific write path forgot to invalidate it. How would you
  redesign the invalidation strategy to prevent this class of bug
  structurally, not just fix this one instance?"

## Common Mistakes

- Defaulting to cache-aside for everything without recognizing when
  write-through's stronger consistency is actually needed.
- Choosing write-back for data that can't tolerate losing an acknowledged
  write.
- Relying entirely on explicit, per-write-path cache invalidation without
  considering the structural fragility of that approach as more write
  paths accumulate over time.
- Ignoring the thundering herd risk when a popular cache key's TTL
  expires.

## Red Flags

- Cannot explain the practical difference in guarantees between
  cache-aside, write-through, and write-back.
- Recommends write-back without any acknowledgment of its data-loss risk.
- Unfamiliar with the thundering herd problem or any mitigation for it.
- Treats cache invalidation as a trivial implementation detail rather
  than a genuinely hard, error-prone problem.

## Key Takeaways

- Cache-aside populates the cache reactively on read misses and treats
  the datastore as the sole always-correct source of truth — the safest,
  most common default, at the cost of first-read misses and thundering
  herd risk on popular expiring keys.
- Write-through keeps the cache in step with the datastore by writing to
  both synchronously (not atomically), trading write latency for read-after-
  write correctness — a direct application of PACELC's latency-vs-
  consistency tradeoff to a cache layer.
- Write-back acknowledges writes from the cache alone and flushes to the
  datastore asynchronously, minimizing write latency at the cost of a
  real data-loss window on cache failure — appropriate only for data that
  can tolerate losing recently-acknowledged writes.
- Cache invalidation is a genuinely hard problem because it requires
  reliably identifying every cached representation of a piece of data and
  every event that should invalidate it — event-driven invalidation,
  built on a durable change stream, is more structurally reliable than
  scattering explicit invalidation logic across every write path.
- The choice among these strategies, like ACID vs. BASE (section 03
  chapter 1), is a per-data-type decision based on actual tolerance for
  staleness and data loss, not a single system-wide default.
