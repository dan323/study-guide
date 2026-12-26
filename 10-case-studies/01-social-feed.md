# Design a Social Feed Platform

## Prompt

"Design a service where people post short messages and see a feed of
posts from the people they follow."

## Try it first

Give yourself 45 minutes (section 05 chapter 1) before reading on. Have
an answer for each of these:

- Which questions would change the design, and what do you assume?
- When a user posts, what gets written, and how many times?
- When a user opens their feed, what gets read, and from how many places?
- What happens when an account with 100 million followers posts?
- Which single key in your design receives the most traffic?
- A fan-out worker crashes halfway. What does a follower see?

## Requirements

| Question to ask | How the answer changes the design | Assumed here |
|---|---|---|
| Is the feed chronological or ranked? | Ranking adds candidate generation and scoring, and makes a stored ordered list only an input | Reverse chronological |
| How skewed is the follower graph? | Without very large accounts, pure fan-out on write is enough | Heavily skewed, up to 100 million followers |
| How fresh must a feed be? | Sets the fan-out lag budget and cache TTLs | p99 under 5 s from post to follower feed |
| Must authors see their own post at once? | Needs read-your-writes (section 01 chapter 5) on the read path | Yes |
| How fast must a delete take effect? | Decides between filtering on read and removing from every feed | Hidden within a few seconds |
| How far back can a user scroll? | Sizes the precomputed feed, older pages take a slower path | Fast for 400 entries, slower beyond |
| Media, search, direct messages, ads? | Each is its own system | Out of scope |

The words *timeline* and *feed* mean the same thing below.

## Estimation

Assumed: 500 million registered accounts, 200 million daily active users
(DAU), peak 3 times average.

**Posts and reads**

- Posts: 200M DAU x 0.5 = 100M per day. 100M / 86,400 = 1,160 per
  second, peak about 3,500.
- Timeline reads: 200M x 10 = 2 billion per day, about 23,000 per second,
  peak about 70,000.

**Follower graph.** Call an account *large* above 100,000 followers (the
threshold is justified in round 2). Assume 10,000 large accounts with a
mean of 1 million followers, each posting 10 times a day, and that the
average active user follows 200 accounts, 20 of them large. Assume the
other posts reach 200 followers on average, weighted by post.

| Fan-out source | Posts per day | Inserts per day | Average per second | Peak per second |
|---|---|---|---|---|
| Ordinary accounts | 100M | 100M x 200 = 20B | 231,000 | 694,000 |
| Large accounts, if pushed | 10,000 x 10 = 100,000 | 100,000 x 1M = 100B | 1.16M | 3.5M |

The large accounts add 0.1% to the post count and, if pushed, five times
the fan-out work of everyone else. This drives the hybrid design.

**Storage.** At an assumed 1 KB per post with indexes: 100 GB a day,
about 37 TB a year, about 110 TB a year with three copies. Text has to be
partitioned. It is not the hard part.

**Precomputed feeds.** 400 entries per DAU at an assumed 100 bytes per
entry in a Redis sorted set (measure this) is 40 KB per user. 200M x
40 KB = 8 TB, or 16 TB with one replica. That is why each feed is capped
and holds IDs, not post bodies.

## API and data model

```http
POST   /v1/posts                        header Idempotency-Key
DELETE /v1/posts/{post_id}
GET    /v1/timeline?cursor={post_id}&limit=20
PUT    /v1/users/{user_id}/following/{followee_id}
DELETE /v1/users/{user_id}/following/{followee_id}
PUT    /v1/posts/{post_id}/likes/{user_id}
```

A timeline page. IDs are strings because 64-bit integers lose precision
in JavaScript clients.

```json
{
  "items": [
    {"post_id": "0000219902325555201", "author_id": "42", "body": "hello", "like_count": 17}
  ],
  "next_cursor": "0000219902325555201"
}
```

`post_id` is a 64-bit time-ordered identifier: a millisecond timestamp, a
generator ID and a sequence number. Sorting by ID therefore sorts by
creation time, only as accurately as the generators' clocks agree. It is
not a causal order. The cursor is the last ID seen (keyset pagination,
section 05 chapter 3). A post that fan-out delivers late, below a cursor
the client has already passed, is missed until the next refresh from the
top.

```sql
CREATE TABLE posts (
  post_id    BIGINT PRIMARY KEY,
  author_id  BIGINT NOT NULL,
  body       TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  deleted_at TIMESTAMPTZ
);
CREATE INDEX posts_by_author ON posts (author_id, post_id DESC);

CREATE TABLE follows (
  follower_id BIGINT NOT NULL,
  followee_id BIGINT NOT NULL,
  PRIMARY KEY (follower_id, followee_id)
);
CREATE INDEX follows_by_followee ON follows (followee_id, follower_id);

CREATE TABLE idempotency_keys (
  author_id    BIGINT NOT NULL,
  idem_key     TEXT NOT NULL,
  request_hash TEXT NOT NULL,
  post_id      BIGINT NOT NULL,
  PRIMARY KEY (author_id, idem_key)
);

CREATE TABLE outbox (
  outbox_id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  post_id      BIGINT NOT NULL,
  event_type   TEXT NOT NULL,
  published_at TIMESTAMPTZ
);

CREATE TABLE likes (
  post_id BIGINT NOT NULL,
  user_id BIGINT NOT NULL,
  PRIMARY KEY (post_id, user_id)
);
```

Creating a post is one local transaction. `$1` to `$5` are author ID,
idempotency key, request hash, new post ID and body.

```sql
BEGIN;
INSERT INTO idempotency_keys (author_id, idem_key, request_hash, post_id)
VALUES ($1, $2, $3, $4)
ON CONFLICT (author_id, idem_key) DO NOTHING;
-- If zero rows were inserted: ROLLBACK, read the stored row, and return its
-- post_id (or 422 if request_hash differs). Otherwise continue.
INSERT INTO posts (post_id, author_id, body) VALUES ($4, $1, $5);
INSERT INTO outbox (post_id, event_type) VALUES ($4, 'post_created');
COMMIT;
```

The key, the post and the event commit together or not at all, so no
"pending" state is needed. A concurrent request with the same key waits
on the unique index until the first one commits or aborts. Once
partitioned, the key, post and outbox rows are placed by `author_id`, so
this stays a single-shard transaction. `follows` is placed by
`follower_id`, with a second copy placed by `followee_id` that is updated
asynchronously for fan-out. `likes` is placed by `post_id`.

## Baseline design

One relational database, a stateless API, and a feed computed on read
(**fan-out on read**, or pull).

<a id="fig-cs-feed-baseline"></a>
**Figure 10.1.1: baseline, the feed is computed by a join at read time**

```mermaid
flowchart LR
    C[Client] --> API[Stateless API]
    API -->|"insert post"| DB[(Relational DB<br/>posts and follows)]
    API -->|"join follows with posts"| DB
```

```sql
SELECT p.post_id, p.author_id, p.body
FROM follows f
JOIN posts p ON p.author_id = f.followee_id
WHERE f.follower_id = $1
  AND p.post_id < $2
  AND p.deleted_at IS NULL
ORDER BY p.post_id DESC
LIMIT 20;
```

A user's own posts are included by giving every user a follow row for
themselves. This baseline is the right answer for a small product: one
write per post, deletes and unfollows take effect immediately, and there
is no pipeline to operate.

## Stress it

### Round 1: reads do too much work

At peak, 70,000 reads per second x 200 followees = **14 million
per-author index lookups per second**, then a merge. Once posts are
partitioned by author, each read also touches many shards, so its latency
follows the slowest one.

**Fix: fan-out on write (push).** When a post is created, insert its ID
into a precomputed feed for each follower. A read becomes one range query
on one key: 70,000 per second instead of 14 million.

Each feed is a Redis sorted set (section 03 chapter 7), `tl:{user_id}`,
with the post's millisecond timestamp as score and the ID, zero-padded to
19 digits, as member. The full 64-bit ID cannot be the score: scores are
doubles and lose integer precision above 2^53. Equal scores sort by
member, so padded IDs keep ID order.

**Cost:** 694,000 inserts per second at peak, 16 TB of memory, feeds that
lag behind posts, and a pipeline that can fail.

### Round 2: large accounts

Say the fan-out workers are provisioned for 1 million inserts per second.
At peak, ordinary traffic uses 694,000, leaving 306,000. One post to 100
million followers takes 100M / 306,000 = **about 330 seconds**, against a
5 second target. In a shared queue it also delays posts behind it. Pushing
all large accounts needs about 4.2 million per second at peak.

**Fix: hybrid fan-out.** Push for ordinary accounts, pull for large ones.
At read time, merge the precomputed feed with the recent posts of the
large accounts this user follows.

Why does follower count decide? Not total work: for an account with F
followers posting P times a day, followers reading R times a day, push
costs F x P inserts and pull costs F x R lookups, and F cancels. What F
changes is the **size of the burst** one post creates, and how well pull
caches: one cached list serves all F followers. At 100,000 followers a
post takes at most 100,000 / 306,000 = 0.33 s of spare capacity. The
threshold is a tunable, not a constant.

**Cost:** two code paths, a merge on every read, and about 20 extra
list lookups per read: 70,000 x 20 = 1.4 million per second.

<a id="fig-cs-feed-hybrid"></a>
**Figure 10.1.2: hybrid fan-out, push for ordinary authors and pull for large ones**

```mermaid
flowchart TD
    W[Post service] -->|"post and outbox row"| P[(Posts, sharded by author)]
    P --> R[Outbox relay]
    R --> K[Post event log]
    K --> Planner[Fan-out planner]
    Planner -->|"ordinary author"| Jobs[Chunk job log]
    Planner -->|"large author"| AL[(Recent posts<br/>per large author)]
    Jobs --> Workers[Fan-out workers]
    Graph[(Followers by followee)] --> Workers
    Workers --> TL[(Precomputed feeds)]
    TS[Timeline service] --> TL
    TS --> AL
    TS --> PC[(Post cache)]
    PC --> P
```

### Round 3: hot keys

The pull lists are not evenly loaded. An account followed by 100 million
of the 500 million accounts is followed by 20% of readers, if followers
are as active as everyone else. Its list is then read 70,000 x 0.2 =
**14,000 times per second**, on one key, on one shard. Adding shards does
not help (section 01 chapter 8, hot spots beyond key distribution).

**Fix: keep the large-author lists in every timeline server's memory.**
The set is small: 10,000 authors x 50 IDs x an assumed 50 bytes = 25 MB.
Each server refreshes it once a second, with one refresh in flight at a
time (single-flight, section 05 chapter 4). With 100 servers, each list
is read about 100 times a second at the source, however many users ask.

Post bodies have the same shape: a viral post is in many pages at once. A
small in-process cache with a short TTL in front of the shared post cache
absorbs it.

**Cost:** up to about 1 s of extra staleness for large-account posts, and
a delete stays visible until the cached copy expires. Keep the TTL within
the delete requirement.

### Round 4: writes pile onto one post

A viral post may receive an assumed 20,000 likes per second. One counter
row would serialize all of them on a row lock.

**Fix:** record each like as a row keyed by `(post_id, user_id)`, so a
repeated like inserts nothing (an unlike deletes the row). Partition by `(post_id, bucket)` where the
bucket is derived from `user_id`, which spreads one post's likes over
several shards and still sends a retry to the same place. A consumer of
the table's change stream recomputes the count of each changed bucket and stores it as an absolute
value, so replays are harmless. The displayed count is the sum of the
buckets, cached.

**Cost:** the count is eventually consistent, and recounting a huge bucket
is expensive, so very hot posts need batched, less frequent recounts or a
reconciled incremental counter. "Did I like this?" is read from the like
row on its primary, so the user's own action shows at once.

The follower list of a large account is also one enormous partition
(section 03 chapter 10, wide partitions). Store it as
`(followee_id, bucket)`, which also lets chunk jobs run in parallel.

## Deep dive

### 1. A fan-out pipeline that survives crashes

The outbox (section 02 chapter 5) gets events to the log at least once. A
planner reads each post event and, for an ordinary author, emits one job
per 1,000 followers, about 700 jobs per second at peak (694,000 / 1,000).
It commits its offset only after the log has acknowledged every job. A
worker commits only after all its inserts succeed. A crash in either
place redoes work, which is safe because adding the same member to a
sorted set twice leaves one entry.

<a id="fig-cs-feed-publish"></a>
**Figure 10.1.3: publish path, each stage acknowledges only after the next one has the work**

```mermaid
sequenceDiagram
    participant Relay as Outbox relay
    participant Planner
    participant Log as Chunk job log
    participant Worker
    participant Feed as Feed store
    Relay->>Planner: post_created
    Planner->>Log: one job per 1000 followers
    Log-->>Planner: all jobs acknowledged
    Planner->>Planner: commit offset
    Log->>Worker: chunk job
    Worker->>Feed: guarded insert per follower
    Feed-->>Worker: ok
    Worker->>Log: commit offset
```

**The partial feed trap.** If a user's key has been evicted, a blind
`ZADD` creates a feed holding one post, which looks complete. So every
insert, from fan-out and from rebuild, is guarded by a marker member `S`:

```lua
-- KEYS[1] = tl:{user_id}, ARGV[1] = created_ms, ARGV[2] = padded post_id
if redis.call('ZSCORE', KEYS[1], 'S') then
  redis.call('ZADD', KEYS[1], ARGV[1], ARGV[2])
  redis.call('ZREMRANGEBYRANK', KEYS[1], 1, -401)
end
return 0
```

The marker's score is below any timestamp, so it sits at rank 0 and the
trim keeps it plus the newest 400 posts. Its score says whether the feed
is building (0) or ready (1). To rebuild:

1. Claim atomically with `SET tlbuild:{user_id} <token> NX EX 30`.
2. `ZADD tl:{user_id} 0 S`. From now on live fan-out lands in the key.
3. Query recent posts from followed ordinary authors and add them with
   the guarded script.
4. `ZADD tl:{user_id} XX 1 S`. `XX` means an evicted key is not
   recreated as an empty "ready" feed.

While the marker is absent or 0, reads are served by the pull query. If
the builder dies, the claim expires and another request rebuilds. An
expired claim can let two builders overlap, which is harmless because all
their writes are idempotent. A post committed just before step 2 whose
fan-out already skipped the key is found by step 3 only if that query
sees it, so query the primaries or replicas known to be caught up.

**Deletes and unfollows are filtered at read time.** A delete event can
overtake a slow fan-out job, which would then insert a deleted post.
Instead of requiring ordering, the read path drops deleted posts and
authors the reader no longer follows. Cleanup of feed entries is optional.
A new follow backfills that author's recent posts.

Users inactive for 30 days get no feed. Their key expires, fan-out skips
them, and the next visit rebuilds it.

### 2. Merging push and pull

<a id="fig-cs-feed-read"></a>
**Figure 10.1.4: read path, merge two sources and then filter**

```mermaid
flowchart TD
    Req[Timeline request with cursor] --> A[Range query on own feed key]
    Req --> B[Recent posts of followed large authors<br/>from process memory]
    Req --> Own[Reader's own recent posts<br/>from the author shard primary]
    A --> M[Merge by post ID and remove duplicates]
    B --> M
    Own --> M
    M --> H[Hydrate from post cache<br/>drop deleted and unfollowed]
    H --> Page[Return page and next cursor]
```

The range query is `ZRANGE tl:{user_id} <cursor_ms> -inf BYSCORE REV LIMIT
0 40`. The bound is inclusive, so discard IDs at or above the cursor, and
over-fetch so filtering still leaves 20. If it does not, fetch the next
batch. Reading the reader's own posts from the primary gives
read-your-writes without waiting for fan-out. Past 400 entries, or past
the 50 IDs cached per large author, fall back to querying author shards,
which is slower and acceptable because it is rare.

**Accounts that cross the threshold** are where hybrids lose posts:

- *Promotion* (becomes large): add the author to the set of large authors
  and let every timeline server load it *before* the planner stops
  pushing. Overlap is removed by de-duplication.
- *Demotion*: posts made while large were never pushed. Resume pushing,
  but keep pulling the author until those posts age out, say 7 days.
  Older ones can then disappear from the fast path, so backfill them if
  that matters.
- *Flapping*: promote at 100,000 and demote at 80,000, so an account near
  the line does not switch back and forth.

## Failure modes

| What fails | Effect | Handling |
|---|---|---|
| Post database primary | Authors on that shard cannot post | Promote a replica. With asynchronous replication, recently acknowledged posts can be lost, so use synchronous replication to at least one replica |
| Outbox relay or event log | Posts are stored but do not spread | The outbox accumulates and is replayed. Alert on the age of the oldest unpublished row |
| Fan-out workers | Feeds go stale, nothing errors | Alert on consumer lag in seconds. Scale out up to the partition count. Separate queues so bulk work cannot delay fresh posts |
| Feed store shard | Those users have no feed | Fail over to a replica. Rebuilds are rate-limited, and excess requests get a shorter pull-based page |
| Feed store failover | Recent inserts can be silently lost (asynchronous replication) | Rewind the job log by a few minutes and replay. Inserts are idempotent |
| Post cache | Hydration load hits the database | Single-flight and load shedding (section 05 chapter 7) |
| Large-author refresh | Lists go stale | Serve the last copy, alert on its age |

The replay only repairs a failover if the log retains the jobs and the
lost window is shorter than the rewind.

## Rejected options

| Option | Why not here | What would make it right |
|---|---|---|
| Pure pull | 14M lookups per second at peak | Small scale, or users who follow very few accounts and read rarely |
| Pure push | 4.2M inserts per second at peak, minutes of lag per large post | A capped follower count, as in a friends-only network |
| Full post bodies in feeds | Multiplies memory and makes edits and deletes fan out | Tiny immutable items with few followers |
| Durable wide-column store for feeds | Slower reads than memory at this rate | Long history must be served fast, or memory cost dominates |
| Synchronous fan-out in the post request | Post latency grows with follower count | Groups with a small hard member limit |
| Delete by rewriting every feed | As expensive as the fan-out, and races with it | A requirement to physically purge IDs, run as an extra cleanup job |

## Follow-ups

- **Ranked feed.** The merge becomes candidate generation, followed by
  scoring. Cursors by post ID stop working, so store a short-lived ranked
  snapshot and page through it.
- **Multiple regions.** Each region keeps its own feeds, built from
  replicated post events. A follower abroad sees a post later, and
  read-your-writes needs the author pinned to a home region.
- **Edits.** Feeds hold IDs, so only the post and its cached copies change.
- **Private accounts and blocks.** Check at hydration. A feed entry is
  never proof of permission.
- **10 times the read traffic.** More timeline servers and feed replicas.
  The write path is unaffected.
- **A 1 second freshness target.** Lower the threshold, shorten cache
  TTLs, and reserve more spare fan-out capacity, all of which cost money.

## Common Mistakes

- Choosing push or pull for the whole system instead of per author.
- Using average follower count and missing that a few accounts dominate
  the fan-out.
- Claiming that sharding fixes a hot key.
- Publishing to the log after the database commit without an outbox.
- Writing into a missing feed key and creating a feed that looks complete.
- Storing 64-bit IDs as sorted set scores.
- Relying on event order to make deletes work.
- Forgetting what happens when an account crosses the threshold.

## Key Takeaways

- Fan-out on write moves work from reads to writes. It pays because reads
  outnumber posts 20 to 1 here, and fails for accounts whose single post
  creates a burst larger than the spare capacity.
- A hybrid bounds that burst at the price of a merge and two code paths.
- A hot key needs copies closer to the reader, not more partitions.
- Make fan-out idempotent and filter at read time, so the pipeline needs
  neither a once-only guarantee nor ordering.
- A precomputed feed is a disposable cache: cap it, expire it, and be able
  to rebuild it from posts and follows.
