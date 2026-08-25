# Solved Example: Live Odds Board & Bet Placement

This is a full self-worked pass at **Problem 2** from
`07-system-design-practice-problems.md`, written up the way I'd actually
narrate it live — decisions stated with the reasoning behind them, not
just the final diagram — so it can be read either as a worked reference or
compared against your own attempt at the same problem. If I were doing
this live against Superbet's stated ~1 hour, this is roughly a
50-minute pass; the write-up is longer than the spoken version would be
because I'm making the reasoning explicit that would normally stay in my
head or get compressed into a sentence.

---

## Phase 1 — Core: requirements, estimation, API, architecture, data model

### Requirements

**Functional**
- A user can view live, continuously updating odds for an in-progress
  sporting event.
- A user can place a bet at the odds currently shown to them.

**Non-functional**
- Odds updates should reach a viewing client within roughly a second or
  two of the odds actually changing — this is a "feels live" product,
  not a hard real-time system.
- Bet placement must be correct under concurrency and retries: no
  double-spend, no silent double-bet, and a user must never be settled
  against odds they didn't actually agree to.
- The read path (viewing odds) is orders of magnitude higher volume than
  the write path (placing bets) — I'll design for that asymmetry rather
  than treating both paths the same.

**Explicit non-goals** (stated up front, the way I'd say it out loud):
I'm not designing authentication/KYC, deposits/withdrawals, multi-currency
support, or bet settlement (that's a separate system — see Problem 5 in
the practice file) — I'll treat "the user has a balance" and "the event
outcome eventually arrives from elsewhere" as given. I'm also treating
single-region as the default and will flag multi-region as a "with more
time" item rather than design for it up front.

### Back-of-envelope estimation

Baseline (non-peak) assumption, stated and open to correction: **500 live
events at any given moment**, averaging **500 concurrently interested
viewers per event** → **250K concurrent viewer-connections** platform-wide.
Odds on an average in-progress event change roughly **every 5–10 seconds**
(more often near notable moments like a goal, rarely during dead time).

That gives a rough peak fan-out rate of `500 events × 500 viewers ÷ ~7s ≈
36K messages/sec` if every viewer needed an individually-computed push.
That number alone is the justification for **not** having one process
compute and send 36K individual messages/sec — it's the reason a
publish/subscribe fan-out layer belongs in the architecture rather than a
service directly iterating over viewer lists (this reasoning gets reused
and pushed harder in Phase 4, where the number is ~50x this).

Bet placement, by contrast: even at a generous 2% of viewers placing a
bet per minute, that's `250K × 0.02 ÷ 60 ≈ 83` bet-placement requests/sec
baseline — two to three orders of magnitude below the read path. This
asymmetry is the single most important number in this design: it means
the display path and the placement path should be architected, scaled,
and reasoned about **separately**, not as one undifferentiated "the
system."

### API design

```
GET  /events/{eventId}/odds
     → snapshot of current odds for all markets on the event (cacheable, short TTL)

WS   /events/{eventId}/odds/stream
     → subscribe to a push stream of odds changes for this event
       (WebSocket chosen over polling given the "feels live" requirement;
        SSE would also be defensible if push is one-directional only —
        I'm picking WS because a later requirement, e.g. subscribing to
        multiple events in one connection, is easy to imagine and WS
        keeps that option open cheaply)

POST /bets
     Body: { eventId, marketId, selectionId, stake, oddsSeen, idempotencyKey }
     → places a bet at oddsSeen if still valid; 201 with bet + confirmed
       odds, or 409 with the current odds if oddsSeen is stale (see Phase 2)

GET  /bets/{betId}
     → current status (PLACED / WON / LOST / VOID / CANCELLED)

POST /bets/{betId}/cancel
     → cancels if the bet is still in a cancellable state (event hasn't
       reached the point where cancellation is disallowed)
```

`oddsSeen` and `idempotencyKey` on the placement request are the two
fields doing the real work here, and both are deliberate: `oddsSeen`
makes "what did the user actually agree to" an explicit, checkable value
instead of an assumption; `idempotencyKey` (client-generated, e.g. a UUID
minted at button-tap) is what Phase 3 depends on.

### High-level architecture

```mermaid
flowchart TB
    subgraph Clients
        C1["Web / Mobile Client"]
    end

    subgraph Edge
        GW["API Gateway / BFF"]
        RT["Realtime Gateway<br/>WebSocket fan-out, stateless, horizontally scaled"]
    end

    subgraph Odds Path
        FEED["External Odds Provider Feed"]
        ING["Odds Ingestion Service"]
        KODDS[("Kafka topic: odds.updates<br/>partitioned by eventId")]
        OCACHE[("Odds Cache — Redis<br/>current price per market")]
    end

    subgraph Bet Path
        BET["Bet Placement Service"]
        RISK["Risk / Validation Service"]
        LEDGER["Ledger and Balance Service"]
        DB[("Postgres — Bets + Ledger<br/>system of record")]
        KBETS[("Kafka topic: bet.placed")]
    end

    DOWN["Settlement, analytics,<br/>notifications (out of scope here)"]

    C1 -->|"GET odds snapshot, POST /bets"| GW
    C1 -->|"WS subscribe"| RT

    GW --> BET
    BET --> RISK
    BET -->|"read current odds"| OCACHE
    BET -->|"debit balance + write bet, one transaction"| LEDGER
    LEDGER --> DB
    BET -->|"publish"| KBETS

    FEED --> ING
    ING --> KODDS
    KODDS --> OCACHE
    KODDS --> RT
    RT -->|"push update"| C1

    KBETS -.->|"consumed downstream by"| DOWN
```

Notes on the shape, since an interviewer will ask "why these boxes":

- **Odds path and bet path are separate lanes** deliberately, mirroring
  the read/write asymmetry from the estimation step. The odds path is
  read-optimized and tolerates staleness on the order of ~1s; the bet
  path is a strongly-consistent transactional path and is comparatively
  tiny in volume.
- **Realtime Gateway is stateless and only holds connections** — it
  subscribes to Kafka (or a Redis Pub/Sub layer sitting in front of
  Kafka for lower-latency fan-out, see the note in Phase 4) and forwards
  to whichever connected clients are subscribed to that event. It does
  not own any authoritative data.
- **Bet Placement Service never trusts the client's `oddsSeen` value
  blindly** — it re-reads current odds from the cache (or, if freshness
  matters more than the cache's TTL allows, directly from an
  authoritative in-process view kept fresh by the same `odds.updates`
  stream) before deciding whether to honor the request. This is the
  seam Phase 2 lives in.
- **Risk/Validation is a separate service** (stake limits, basic fraud
  checks) rather than folded into Bet Placement, matching the
  microservices shape the evidence suggests this company already uses —
  but I'm flagging in Phase 5 that keeping it synchronous in the
  critical path is a real latency tradeoff worth questioning.

### Data model

```mermaid
erDiagram
    USER ||--o{ BET : places
    USER ||--o{ LEDGER_ENTRY : owns
    EVENT ||--o{ MARKET : has
    MARKET ||--o{ ODDS_SNAPSHOT : "current price for"
    MARKET ||--o{ BET : "bet against"
    BET ||--o| LEDGER_ENTRY : "debits via"

    USER {
        uuid userId PK
    }
    EVENT {
        uuid eventId PK
        string sport
        string status
        timestamp startTime
    }
    MARKET {
        uuid marketId PK
        uuid eventId FK
        string type
    }
    ODDS_SNAPSHOT {
        uuid marketId FK
        uuid selectionId
        decimal currentPrice
        timestamp updatedAt
    }
    BET {
        uuid betId PK
        uuid userId FK
        uuid marketId FK
        uuid selectionId
        decimal oddsAtPlacement
        decimal stake
        string status
        string idempotencyKey
        timestamp createdAt
    }
    LEDGER_ENTRY {
        uuid entryId PK
        uuid userId FK
        uuid betId FK
        decimal amount
        string type
        timestamp createdAt
    }
```

Two choices here I'd call out unprompted, because they're the kind of
thing that separates a system-of-record from a derived view (the
distinction the fundamentals track keeps coming back to):

1. **`ODDS_SNAPSHOT` is a mutable "current value" table/cache entry, not
   an append-only log** — it's a derived, display-oriented view. The
   append-only version of odds history (useful for analytics/audit) can
   live cheaply as the Kafka topic's own retention, or a separate cold
   store — it doesn't need to be in the hot path.
2. **`LEDGER_ENTRY` is append-only**, not a mutable `balance` column on
   `USER`. A user's current balance is the sum of their ledger entries
   (materialized/cached for fast reads, but the ledger is the source of
   truth). I'm making this choice *now*, in Phase 1, rather than waiting
   to be pushed into it — real money should default to an auditable log,
   not a value that gets silently overwritten.

---

## Phase 2 — New requirement: bet placement at displayed odds

The interesting problem here isn't "how do you record a bet" — it's:
**the odds a user saw when they tapped "place bet" may no longer be the
current odds by the time the request arrives** (network latency, user
hesitation, a fast-moving in-play market). Three options, stated with
tradeoffs rather than picked silently:

1. **Accept at the old (stale) odds regardless.** Simplest for the user,
   but wrong for the business — if odds moved because new information
   arrived (a goal was scored), honoring stale odds is a real financial
   exposure the platform didn't intend to take on.
2. **Silently re-price to current odds and accept.** Wrong for the user
   — they agreed to a specific number; changing it without consent is a
   trust and (in a regulated gambling product) likely a compliance
   problem.
3. **Reject with a "odds changed" response carrying the new odds, and
   let the client re-confirm.** More round-trips, but it's the only
   option that doesn't quietly cost either party money they didn't agree
   to. This is also the pattern real betting products actually use — I'd
   flag this as pattern-matching product knowledge, not just invented
   reasoning.

I'm picking **option 3**. Concretely: `Bet Placement Service` reads the
authoritative current price at request time; if it matches `oddsSeen`
(exactly, or within a small configurable tolerance if the business wants
to allow minor movement — I'd ask the interviewer whether tolerance is
wanted here rather than assume it) it proceeds; if not, it returns `409
Conflict` with the current odds and does **not** create a bet. The client
UI is responsible for showing "odds have changed, confirm new odds?" —
this is the "frontend considerations" seam Superbet's own post calls out,
and it's a real design decision, not just a UI afterthought: the backend
contract (409 + current odds, no partial bet created) is what makes that
UX possible at all.

```mermaid
sequenceDiagram
    participant C as Client
    participant GW as API Gateway
    participant BET as Bet Placement Service
    participant OC as Odds Cache
    participant RISK as Risk Service
    participant LED as Ledger Service
    participant DB as Postgres

    C->>GW: POST /bets {oddsSeen: 2.50, idempotencyKey: "k1", ...}
    GW->>BET: forward request
    BET->>OC: read current odds for market
    OC-->>BET: currentPrice = 2.50

    alt odds unchanged
        BET->>RISK: validate stake / limits
        RISK-->>BET: OK
        BET->>LED: debit(userId, stake) + create bet, one transaction
        LED->>DB: INSERT ledger_entry, INSERT bet
        DB-->>LED: committed
        LED-->>BET: bet confirmed
        BET-->>GW: 201 {betId, oddsAtPlacement: 2.50}
        GW-->>C: 201 Created
    else odds moved (currentPrice = 2.65)
        BET-->>GW: 409 {currentOdds: 2.65}
        GW-->>C: 409 — "odds changed, confirm 2.65?"
    end
```

---

## Phase 3 — Edge case: duplicate submission

Same request arrives twice — a genuine client-side double-tap, or a
client-side retry after a timeout where the first request actually
succeeded server-side but the response never made it back. Either way,
the client can't tell the difference, so the server has to make it safe.

This is exactly what `idempotencyKey` on the `POST /bets` request is for.
Mechanism, two layers for two different reasons:

- **Fast-path guard (Redis `SETNX (userId, idempotencyKey)` with a short
  TTL, e.g. a few minutes)** — cheap, avoids hitting the database for the
  common case of an immediate double-tap, but it's *not* the source of
  correctness (Redis can lose data, TTL can race) — it's purely a latency
  optimization.
- **Source of truth: a unique constraint on `(userId, idempotencyKey)`
  in the `BET` table.** The first insert succeeds. A second attempt with
  the same key hits a constraint violation; the service catches that
  specifically, **fetches the existing bet, and returns it with the same
  201 response** rather than surfacing an error — from the client's
  point of view, retrying a request that already succeeded is safe and
  returns the same result, which is the actual definition of idempotent.

```mermaid
sequenceDiagram
    participant C as Client
    participant BET as Bet Placement Service
    participant R as Redis (fast-path guard)
    participant DB as Postgres (source of truth)

    Note over C,BET: Request 1 (original)
    C->>BET: POST /bets {idempotencyKey: "k1"}
    BET->>R: SETNX user:123:k1
    R-->>BET: acquired
    BET->>DB: INSERT bet (unique on userId+idempotencyKey)
    DB-->>BET: inserted, betId=B1
    BET-->>C: 201 {betId: B1}

    Note over C,BET: Request 2 (retry after client timeout)
    C->>BET: POST /bets {idempotencyKey: "k1"}  (same key)
    BET->>R: SETNX user:123:k1
    R-->>BET: already exists
    BET->>DB: SELECT bet WHERE userId=123 AND idempotencyKey='k1'
    DB-->>BET: found B1
    BET-->>C: 201 {betId: B1}  (same result, not a new bet)
```

The key point I'd say out loud here: the **database constraint, not the
Redis check, is what actually prevents a double-bet** — Redis is there so
the common case doesn't pay a DB round-trip under load, but if Redis were
unavailable or raced, the unique constraint still makes a duplicate
insert fail safely, so correctness doesn't depend on Redis being right.

---

## Phase 4 — Scale: World Cup final, 50x peak

New numbers: instead of 500 events averaging 500 viewers, one single
event now has on the order of **500 × 50 × 10 = ~250K–1M+ concurrent
viewers on that one event alone** (I'd sanity-check this order of
magnitude with the interviewer rather than assert it), and odds are
updating every **1–2 seconds** instead of every 5–10 during the live
match. Two separate bottlenecks, because — as established in Phase 1 —
read and write paths are architecturally separate:

**Read/fan-out path (the actual bottleneck here).** Naively, one publish
of an odds change needing to reach ~1M open WebSocket connections is not
something a single process does — this is a **targeted fan-out** problem,
not a "push harder" problem. Concretely:

- Realtime Gateway is already stateless and horizontally scaled behind a
  load balancer (Phase 1) — that part just needs more instances, which
  is the cheap, boring part of this answer.
- The part that actually needs to change: gateway instances should only
  subscribe to the Kafka partitions / pub-sub channels for events that
  have connected clients on *that instance*, not consume the entire
  firehose and filter client-side — otherwise every gateway node pays
  the cost of every event's updates regardless of who's actually
  connected to it. Practically, this looks like a channel-per-event
  pub-sub layer (Redis Pub/Sub or an equivalent purpose-built fan-out
  system sitting between Kafka and the gateway tier) where a gateway
  node subscribes to channel `event:{id}` only while it holds at least
  one connection interested in that event.
- Since `odds.updates` is already partitioned by `eventId` (Phase 1's
  ordering justification, module 6 in the fundamentals file), a
  mega-event landing on one partition is itself a **hot partition** —
  worth naming explicitly. Mitigation: this one event's updates can be
  further fanned out by a dedicated consumer for that partition into
  many pub-sub channels/shards for the fan-out tier, so the
  hot-partition problem is contained to one internal consumer rather
  than propagating into a hot shard of WebSocket gateway nodes.

**Write/placement path.** 83 baseline bets/sec doesn't scale to a
concerning number even at 50x (~4K/sec) purely from event popularity —
but if it did become the bottleneck, the natural partition point
(module 7) is **sharding the Bets/Ledger store by `userId`**, since no
single user drives outsized volume, at the acknowledged cost that "all
bets on event X" becomes a cross-shard query — which I'd solve by
projecting `bet.placed` events (already published to Kafka) into a
separate read-optimized aggregation store for that kind of reporting
query, rather than querying the transactional shards live.

```mermaid
flowchart LR
    subgraph "Odds Path at Peak"
        K["Kafka: odds.updates<br/>hot partition for mega-event"]
        SPLIT["Dedicated consumer:<br/>fans hot partition out to<br/>N pub-sub channels"]
        PS1[("channel: event123-shard-1")]
        PS2[("channel: event123-shard-2")]
        PSn[("channel: event123-shard-N")]
        RT1["Gateway node 1<br/>subscribes to shard-1"]
        RT2["Gateway node 2<br/>subscribes to shard-2"]
        RTn["Gateway node N"]
    end
    K --> SPLIT
    SPLIT --> PS1 --> RT1
    SPLIT --> PS2 --> RT2
    SPLIT --> PSn --> RTn
    RT1 -->|"push"| CLIENTS1["subset of ~1M clients"]
    RT2 -->|"push"| CLIENTS2["subset of ~1M clients"]
```

---

## Phase 5 — Self-review

**Weakest points, said honestly rather than glossed over:**

- The odds-tolerance question in Phase 2 (exact match vs. small allowed
  movement) is a real product decision I flagged but didn't resolve — in
  a live interview I'd ask rather than assume, and I'm noting it here as
  the kind of thing I'd want to nail down before calling this design
  done.
- Risk/Validation being a **synchronous** call inside the bet-placement
  critical path adds real latency on every single placement. I kept it
  that way because a betting product plausibly needs pre-commit fraud/
  limit checks, but with more time I'd examine whether some of that
  validation can be precomputed/cached per-user (limits rarely change
  request-to-request) so the hot path isn't paying a full service call
  every time.
- I designed for single-region. Multi-region would reopen the
  consistency questions in module 8 of the fundamentals file
  specifically for the Ledger — a naive multi-region Ledger risks the
  same double-spend class of bug this design otherwise avoids, and I
  did not solve that here; I'd name this explicitly as out of scope
  rather than imply it's handled.
- I didn't design authentication or session management for the
  WebSocket connections (how does the Realtime Gateway know which user/
  which events a connection is entitled to see) — reasonable to treat
  as solved elsewhere, but worth stating as an assumption rather than
  silently skipping it.

**What I'd defend as correct if pushed:** the read/write split as the
organizing principle of the whole design, the append-only ledger over a
mutable balance field, and the reject-and-reprice (not silently accept or
silently reject) response to odds movement — those three decisions are
where I'd expect the strongest pushback in a real interview, and they're
also the ones I'm most confident are right for this domain.
