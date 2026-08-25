# System Design Fundamentals

Coding round: **passed (2026-08-24).** This track is for the **system design
round, Monday 2026-08-31**, ~1 hour per Superbet's own engineering blog.

Same compact-module format as `01-oop-design-theory.md`: concept → when it
matters here → tradeoffs → pitfalls → a drill → a self-test. Answer the
self-test out loud before reading the note under it.

## What we know about this specific round

Sourced 2026-08-25, from Superbet Engineering's own post ("7 Tips to Crush
Your Next System Design Interview," dev.to) plus aggregated Glassdoor/
InterviewDB signal:

- **~1 hour.** You will not finish a fully detailed design — pacing matters
  more than completeness.
- **The prompt is a named real product**, e.g. their own stated example is
  *"design an application like DEV.to"* (a content/publishing platform:
  articles, feed, comments, reactions). Don't assume it'll be that exact
  prompt, but do assume a **recognizable consumer-ish product**, not an
  abstract "design a distributed cache" puzzle. Given the domain they hire
  for, a betting/iGaming-flavored prompt (live odds, bet placement, in-play
  settlement, promotions) is also plausible — see `07-system-design-practice-problems.md`
  for both flavors.
- **Explicitly evaluated areas**, per the post: data modeling, services
  architecture, scaling, **frontend considerations**, logging and error
  handling. The "frontend considerations" bit is atypical for a backend
  system-design round — be ready to briefly address how the client
  consumes your API (polling vs push, pagination, what a page-load needs),
  not just the backend internals.
- **What's actually scored**: "the way you approach a technical problem and
  how well you reason about your decision making" — not a perfect final
  architecture. Consistent with the coding round's stated philosophy
  (`README.md`): they explicitly say it's fine not to reach a full solution.
- **Their 7 tips, restated as constraints on you**: understand the problem
  before designing; treat your clarifying questions as signal, not
  throat-clearing; take visible notes; use a diagramming tool (they name
  Draw.io — confirm what tool the interview platform actually offers, e.g.
  shared doc/whiteboard, before the call); go top-down, breadth before
  depth; narrate continuously; and it's fine to say "I don't know that
  specific technology, here's how I'd reason about it anyway."
- **Stack signal** (from candidate reports, not confirmed as interview
  content but useful color): Go, Erlang, Kafka, microservices. This means
  event-driven/async designs and message-queue tradeoffs are likely to land
  as *natural* vocabulary to this interviewer, not a stretch — lean on
  Kafka-shaped answers (topics, partitions, consumer groups, at-least-once
  delivery) when async fits, rather than defaulting to generic "a queue."
  Erlang's presence hints they value actor-style isolation/fault-tolerance
  reasoning (let-it-crash, supervision) — worth having as a mental model for
  the reliability module below, even though you'll design in prose/diagrams,
  not Erlang.

## The top-down structure to run every time

Default agenda for any prompt, budgeted for a ~50-minute working portion
(save ~10 min buffer):

1. **Clarify & scope (5–7 min).** Functional requirements, non-functional
   requirements (scale, latency, consistency needs), explicit non-goals.
2. **Back-of-envelope numbers (2–3 min).** Rough DAU/QPS/storage — just
   enough to justify later choices, not a math contest.
3. **API design (5 min).** The 3–6 endpoints/operations that matter.
4. **High-level architecture (10–12 min).** Boxes and arrows: clients,
   services, datastores, queues, caches. Breadth first — every major
   component named before any one is detailed.
5. **Data model (5–8 min).** Core entities, key access patterns, storage
   choice justified by those access patterns.
6. **Deep dive (10–15 min).** The interviewer will usually steer this —
   follow, but have 1–2 "hard parts" of your own design pre-identified in
   case they ask "what's the hardest part of this?"
7. **Failure modes, scaling, observability (5–8 min).** What breaks, how you
   detect it, how you'd scale the bottleneck.
8. **Wrap-up (1–2 min).** State what you'd do with more time / what you're
   least sure about — this is the humility signal they say they reward.

Deviating from this order is fine if the interviewer leads elsewhere —
staying flexible while keeping a mental checklist of what hasn't been
covered yet is the actual skill, not slavish agenda-following.

---

## 1. Requirements gathering & scoping

**Concept.** Separate *functional requirements* (what the system does — "a
user can place a bet") from *non-functional requirements* (how well it does
it — latency, availability, consistency, scale) and from *explicit
non-goals* (what you're deliberately not designing, stated out loud).

**When it matters here.** Immediately, every time. This is the single
highest-leverage 5 minutes of the interview — a design built on an
unstated wrong assumption ("I assumed 1000 users" when they meant 10M)
costs you the rest of the hour.

**Tradeoffs.** Asking too many questions burns your 50 minutes; asking too
few means designing the wrong thing. Aim for the questions whose answer
*changes your architecture* (read-heavy vs write-heavy? strong consistency
required or is eventual fine? global or single-region?) — skip questions
whose answer wouldn't actually change what you'd draw.

**Pitfalls**
1. Silently assuming scale instead of asking — then having to redo the
   architecture when the interviewer corrects you at minute 20.
2. Over-scoping: trying to design auth, billing, and notifications when the
   prompt was about the core domain object. State non-goals explicitly
   ("I'll treat auth as already solved, out of scope unless you want it").
3. Asking generic checklist questions ("what's the scale?") without
   listening to the answer and adjusting the plan — asking becomes theater
   instead of information-gathering.
4. Not distinguishing "must be true" (money must never be double-spent)
   from "nice to have" (search should be fast) — this ranking drives every
   later tradeoff decision.

**Drill.** Prompt: "Design a live odds board that shows current betting
odds for in-progress sports events." Write 4 clarifying questions whose
*answers would change your architecture* (not just flavor text).

**Self-test.** Why does "how often do odds change?" matter more here than
"how many sports do you support?"
> Update frequency drives the read/write ratio and whether you need
> push-based fan-out (websockets/SSE) vs. simple polling — it changes the
> architecture. Sport count is closer to a data-modeling detail (an enum/
> category field) that doesn't change the shape of the system.

---

## 2. Back-of-envelope estimation

**Concept.** Rough order-of-magnitude math — QPS, storage growth,
bandwidth — used to justify a design decision, not to produce a precise
number.

**When it matters here.** Right after requirements, briefly, and again
whenever you're about to argue "this needs a cache" or "this needs
sharding" — back it with a number instead of asserting it.

**Tradeoffs.** Spending more than ~3 minutes here is a bad trade in a
1-hour interview. The point is a sanity-check magnitude (thousands vs
millions vs billions), not a spreadsheet.

**Pitfalls**
1. Precision theater — computing to 3 significant figures when the input
   assumptions are themselves guesses.
2. Doing the math and then never using the result to justify a decision
   later ("so this is why I'm adding a cache here").
3. Forgetting peak vs average — a betting platform's real constraint is
   peak load during a major match, not daily average.
4. Not knowing the handful of reference numbers below and fumbling basic
   arithmetic live — memorize the reference table, don't derive it from
   scratch under pressure.

**Reference numbers worth having memorized**
- 1 million requests/day ≈ 12 QPS average (86,400 sec/day).
- Peak is commonly ~3–10x average for consumer traffic; for live sports
  betting, peak-during-event can be far higher than that — say so.
- A read-heavy system is commonly ~100:1 to 1000:1 read:write.
- 1 KB row × 1M rows ≈ 1 GB. Keep storage estimates at this granularity.
- SSD random read ~0.1–1ms; network round-trip same datacenter ~0.5–1ms;
  cross-region ~50–150ms. These justify caching/replication placement
  arguments.

**Drill.** The odds board has 5,000 concurrent live events at peak, each
needing an odds update pushed to viewers roughly every 2 seconds, average
2,000 viewers per event at peak. Estimate outbound update messages/sec at
peak. (Answer: 5,000 events × 2,000 viewers ÷ 2 sec ≈ 5,000,000 msgs/sec —
say out loud why that number alone tells you "don't push directly per
viewer per event; fan out via a pub/sub layer, and consider whether every
viewer really needs a push every 2s or whether batching/throttling is
acceptable.")

**Self-test.** Why compute this number at all instead of just saying
"we'll need a pub/sub system for fan-out"?
> The number is what makes "we'll need a pub/sub system for fan-out" a
> *justified* conclusion instead of a guess — and it's also what tells you
> *how much* infrastructure (a handful of servers vs. a purpose-built
> fan-out tier), which is the actual design decision.

---

## 3. API design

**Concept.** The contract between clients and your system: operations,
request/response shape, and the cross-cutting concerns (idempotency,
pagination, versioning, error semantics) that make it usable in production.

**When it matters here.** Right after requirements — it forces you to
nail down exactly what the system does before you draw boxes, and it's one
of the explicitly-named evaluated areas.

**Tradeoffs.** REST (resource-oriented, cacheable, well-understood) vs
RPC/gRPC (action-oriented, efficient, good for internal service-to-service
calls) vs GraphQL (client-driven shape, avoids over/under-fetching, adds
server complexity). For an external-facing API, default to REST unless
something specific argues otherwise; for internal microservice-to-
microservice calls (relevant given their stack), gRPC/RPC is a reasonable
default to name.

**Pitfalls**
1. Designing CRUD-shaped endpoints for something that's actually a
   workflow/state-machine (e.g. `PATCH /bets/{id} {status: "cancelled"}`
   hides that cancellation is a business operation with its own rules —
   prefer `POST /bets/{id}/cancel`).
2. No idempotency story for any endpoint that moves money or is
   retriable — "the client's request timed out and retried, did we place
   the bet twice?" is exactly the kind of question this domain rewards
   asking yourself.
3. Forgetting pagination on any list endpoint that isn't provably bounded.
4. Vague error semantics ("returns an error") instead of naming what kinds
   of failure the caller needs to distinguish (validation vs conflict vs
   downstream unavailable) and how each is signaled.

**Drill.** Sketch the 3 core endpoints for bet placement: place a bet,
view a bet's status, cancel a bet (if still cancellable). Include the
idempotency mechanism for placement.

**Self-test.** Why does "place a bet" need an idempotency key but "view a
bet's status" doesn't?
> Placement is a non-idempotent write with real-money consequences — a
> client retry (timeout, mobile network drop) must not create a second
> bet, so the client supplies an idempotency key and the server dedupes on
> it. A GET is naturally idempotent (repeating it changes nothing), so
> there's nothing to dedupe.

---

## 4. Data modeling & storage choice

**Concept.** Choosing entities, relationships, and a storage engine driven
by **access patterns** (what you read/write, how often, together with
what) — not by familiarity or habit.

**When it matters here.** After the API is sketched, because the API
tells you the access patterns the data model has to serve efficiently.
Explicitly named as an evaluated area.

**Tradeoffs.** Relational (strong consistency, joins, transactions — good
default when you have related entities with real invariants, e.g. a bet
and its settlement) vs document/NoSQL (flexible schema, horizontal scale,
good when access is single-entity-at-a-time and schema varies) vs
key-value (simplest, fastest, good for cache/session/lookup-by-id) vs
wide-column/time-series (good for high-write append-heavy data like odds
history or event logs). Name the option, then justify by access pattern —
"relational, because a bet-settlement needs an atomic transaction across
the bet and the user's balance" beats "relational because that's what I
know."

**Pitfalls**
1. Picking NoSQL reflexively for "scale" when the actual requirement is a
   multi-row transaction (e.g. debit balance + create bet atomically) —
   that's an argument *for* relational, not against it.
2. Not distinguishing the system-of-record (needs strong consistency,
   durability) from derived/read-optimized views (can be eventually
   consistent, denormalized) — conflating them forces the whole system to
   the strictest requirement.
3. Normalizing everything by habit even where a denormalized read model
   would directly serve a hot read path (classic CQRS-flavored tradeoff).
4. No mention of indexing for the access patterns just described — naming
   an index that serves "find all of a user's open bets" is a concrete,
   checkable design decision, not decoration.

**Drill.** For the bet placement domain: name the core entities (at
minimum: User, Bet, Event, Odds, Balance/Ledger) and, for each, whether it
belongs in a strongly-consistent transactional store or can live in a more
loosely-consistent/derived store. Justify Balance's placement specifically.

**Self-test.** Why must Balance and Bet-creation be in the same
transactional boundary, but Odds-history probably doesn't need to be?
> Placing a bet must atomically check-and-debit the balance and create the
> bet record — if these aren't atomic, a race between two concurrent bets
> from the same user can double-spend the balance (classic
> check-then-act race). Odds history is append-only and read for display/
> analytics, not for a correctness-critical decision at write time, so
> eventual consistency there costs nothing.

---

## 5. Caching

**Concept.** Storing a cheap-to-read copy of expensive-to-compute or
expensive-to-fetch data, trading staleness for latency/load reduction.

**When it matters here.** Any read-heavy hot path — a live odds board is
close to the canonical caching example (extremely read-heavy, tolerates
some staleness, needs low read latency).

**Tradeoffs.** Cache-aside (app checks cache, falls back to DB on miss,
writes back) is the simple, flexible default. Write-through (write hits
cache and DB together) keeps cache fresher at write-cost. Read-through
(cache itself owns the fallback) simplifies app code. TTL-based
invalidation is simple but allows staleness; explicit invalidation on
write is fresher but couples cache logic to every write path. Where you
put the cache matters: CDN/edge for static-ish content, in-memory
service-local cache for hot small data, a shared cache tier (Redis-like)
for data that must be consistent across service instances.

**Pitfalls**
1. Caching data that changes as fast as it's read (defeats the purpose) —
   e.g. caching live odds for 30s when odds move every 2s without saying
   why that staleness is acceptable (or making it much shorter/event-driven
   instead).
2. No plan for cache stampede (many requests miss simultaneously on
   expiry and all hit the DB at once) — mention request coalescing or
   staggered TTLs as the fix, don't just say "add a cache" and move on.
3. Caching something with real-money/correctness implications (a balance,
   an odds value used to actually settle a bet) without being explicit
   that the cache is for *display* only and the authoritative value is
   re-checked at the moment it matters (bet placement re-validates the
   live odds, doesn't trust a stale cached display value).
4. Treating "add a cache" as a free win without naming the invalidation
   strategy — an interviewer will ask "how does it know when to update?"

**Drill.** For the live odds board: propose a caching layer, its TTL/
invalidation approach, and explicitly state what happens at the moment a
user actually places a bet (does it read from cache or bypass it?).

**Self-test.** Why should bet placement bypass the display cache and read
current odds from the source of truth, even though the odds board itself
is heavily cached?
> Because placing a bet is the moment odds become financially binding —
> using a stale cached value could let a user lock in odds that no longer
> exist, creating a real financial discrepancy. Display is a UX concern
> that tolerates staleness; placement is a correctness-critical operation
> that doesn't. This is the same "derived view vs system of record"
> distinction as module 4, applied to caching specifically.

---

## 6. Async processing: queues & events

**Concept.** Decoupling producers from consumers via a durable message
broker (queue or log), so slow/unavailable downstream work doesn't block
the caller and can be retried/scaled independently.

**When it matters here.** Any fan-out (notify many subscribers of one
event), any workflow with steps that don't need to complete before
responding to the user (settlement, notifications, analytics ingestion),
and anywhere the stated stack (Kafka) makes this the natural default
rather than a stretch.

**Tradeoffs.** Point-to-point queue (SQS-like: message consumed once,
removed) vs pub/sub log (Kafka-like: message retained, multiple consumer
groups can each read independently, replay possible) — Kafka's log model
fits "many independent consumers of the same event stream" (e.g. an
odds-changed event consumed by the display layer, the risk-engine, and
analytics, independently) better than a plain queue does. At-least-once
delivery (the common default) means consumers must be idempotent;
exactly-once is achievable but adds real complexity (transactional
outbox, idempotent consumers, dedup keys) — name the cost, don't just
assert "we'll use exactly-once."

**Pitfalls**
1. Treating "use a queue" as automatically consistent — a message can be
   delivered twice (retry after a crash before ack) or, more subtly, the
   DB write and the message publish can get out of sync (wrote to DB,
   crashed before publishing, or vice versa) — this is what the **outbox
   pattern** solves and is worth naming if asked about this failure mode.
2. Consumers that aren't idempotent, silently assuming exactly-once
   delivery that the broker doesn't actually guarantee.
3. Using sync request/response for something that's actually a multi-step
   workflow (settlement touching several services) instead of an
   event-driven saga — makes the caller wait on and be coupled to every
   downstream step's availability.
4. No mention of ordering guarantees where order matters (e.g. odds
   updates for the same event must be applied in order — Kafka gives
   per-partition ordering, so partitioning by event ID is the concrete
   answer, not "Kafka handles it").

**Drill.** Design the event flow for "odds change → all subscribed
clients see the update within ~1s." Name the topic, the partition key,
and why that partition key.

**Self-test.** Why partition a Kafka topic of odds updates by event ID
rather than randomly/round-robin?
> Ordering is only guaranteed within a partition. Updates for the *same*
> sporting event must be applied in the order they occurred (a stale
> update arriving after a fresher one would show wrong odds), so all
> updates for one event must land in the same partition — keying by event
> ID guarantees that, while still spreading different events across
> partitions for parallelism.

---

## 7. Partitioning & sharding

**Concept.** Splitting data/load across multiple nodes because a single
node can't hold or serve it all — by key range, hash, or domain
(functional partitioning by service).

**When it matters here.** Once back-of-envelope numbers show a single DB
instance won't hold the data or handle the write throughput — say this
explicitly rather than sharding by default.

**Tradeoffs.** Hash-based sharding (even distribution, but range queries
become expensive/scatter-gather) vs range-based (efficient range queries,
risk of hot shards) vs functional/domain partitioning (split by service
boundary — e.g. Bets DB separate from Users DB — simpler, often the first
partitioning step before within-entity sharding is even needed).

**Pitfalls**
1. Reaching for sharding before exhausting simpler options (indexing,
   read replicas, caching, vertical scaling) — sharding adds real
   operational complexity (rebalancing, cross-shard queries/transactions)
   and should be justified by numbers, not reflex.
2. Picking a shard key that creates a hot shard — e.g. sharding bets by
   sport when one sport (football) dominates volume.
3. Ignoring cross-shard transaction/query cost — "how would you query
   across shards" is a natural interviewer follow-up; have an answer
   (scatter-gather, a separate aggregation store, or avoid the need by
   shard-key choice).
4. Conflating sharding (splitting one logical dataset across nodes) with
   replication (copying the same data to multiple nodes) — they solve
   different problems and are often used together.

**Drill.** The Bets table is sharded. Propose a shard key and identify
one query pattern that becomes hard as a result.

**Self-test.** Why is user ID usually a better bet-table shard key than
sporting-event ID here?
> Sharding by event ID would make a single popular event (a major match)
> concentrate enormous write volume on one shard — a hot shard — right
> when load peaks. Sharding by user ID spreads load evenly since no
> single user drives outsized traffic, at the cost of making "all bets on
> event X" a cross-shard query — a tradeoff worth stating explicitly
> rather than picking silently.

---

## 8. Replication & consistency

**Concept.** Keeping copies of data on multiple nodes for availability/
read-scaling (replication), and the guarantees about what a reader sees
relative to the most recent write (consistency).

**When it matters here.** Whenever you add a read replica, a multi-region
deployment, or anywhere the interviewer asks "what if the leader dies" or
"can a user see stale data."

**Tradeoffs.** Leader-follower (single writer, simple, followers can lag →
eventual consistency for reads from followers) vs multi-leader/leaderless
(better write availability across regions, harder conflict resolution).
CAP theorem in practice: under a network partition, choose availability
(keep serving, maybe stale/conflicting) or consistency (refuse until
partition heals) — for a betting platform, **anything touching money
leans CP** (a partitioned node must not accept a bet it can't verify
funds/odds for), while **display data leans AP** (show slightly stale
odds rather than an error page).

**Pitfalls**
1. Claiming "strongly consistent" without saying what mechanism provides
   it (synchronous replication/quorum writes, single-writer + reads from
   leader) — the word alone isn't a design.
2. Applying the same consistency requirement uniformly to the whole
   system instead of per-component (see module 4 & 5 — this is the same
   pattern again: system-of-record vs derived view).
3. Not considering read-your-own-writes — a user who just placed a bet
   and immediately refreshes should see it; reading from a lagging
   replica can violate this in a way users notice and complain about.
4. Treating eventual consistency as a synonym for "eventually correct" —
   it means "eventually converges to a value," not "eventually validated"
   — validation/business rules are a separate concern.

**Drill.** State, for Balance (financial) vs Odds-display, which
consistency model you'd use for reads and why, including what a user
might visibly experience in each case under replica lag.

**Self-test.** What's the concrete user-visible bug if Balance reads are
served from a lagging replica during bet placement?
> A user could place a bet using a stale balance that doesn't reflect a
> very recent debit (e.g. from a prior bet moments ago), potentially
> allowing an overdraft/double-spend — so the balance check at placement
> time must read from the leader (or an equivalently fresh source), not an
> async replica, even though displaying "your balance" on a dashboard page
> elsewhere in the app could tolerate a replica read.

---

## 9. Reliability & failure modes

**Concept.** Designing for the failures that *will* happen — network
timeouts, partial failures, retries, downstream unavailability — rather
than a happy-path-only design.

**When it matters here.** Explicitly named as an evaluated area ("logging
and error handling"), and it's the natural place to bring domain-aware
correctness concerns (idempotency under retry, exactly-once-feeling
money movement) that read as senior-level here.

**Tradeoffs.** Retries with backoff improve resilience to transient
failures but can amplify load on an already-struggling downstream
(retry storm) — pair with backoff + jitter and a cap. Circuit breakers
stop calling a failing downstream after a threshold, trading some
availability now for protecting the system from cascading failure.
Timeouts everywhere vs none: no timeout means one slow downstream can
exhaust caller threads/connections; aggressive timeouts risk false
failures on a merely-slow-but-fine call — pick timeouts informed by
observed p99 latency, not a guess.

**Pitfalls**
1. Retrying a non-idempotent operation (placing a bet) without a dedup
   key — this is the same idempotency point as module 3, showing up again
   because it's genuinely the connective tissue of this whole domain.
2. No mention of what happens to a message/request that fails repeatedly
   — a dead-letter queue (or equivalent) for operator visibility instead
   of silently dropping or retrying forever.
3. Designing for the average case failure only — "what if the payment/
   risk service is down for 30 seconds during peak match time" is a more
   interesting and more likely question than "what if a server dies."
4. Treating logging as an afterthought rather than a design decision —
   what would you actually want logged to debug "a user says they placed
   a bet but it's not showing" at 2am? (Structured logs with a
   correlation/request ID that threads through every service in the call
   is the concrete answer.)

**Drill.** The risk/odds-validation service that bet placement depends on
becomes unavailable for 45 seconds during a high-traffic match. Walk
through what the bet-placement service should do: reject, queue, degrade?
Justify against the money-correctness constraint from module 4.

**Self-test.** Why is "queue the bet and process it later" usually wrong
for bet placement specifically, even though queuing is fine for, say, a
notification?
> Odds are time-sensitive and part of the contract of the bet — accepting
> a bet now and "settling" its odds later means the user doesn't actually
> know what they agreed to, and the platform takes on odds risk it never
> priced. The correct move is closer to: fail fast and tell the user to
> retry (reject clearly), rather than silently queue something whose
> correctness depends on a value (current odds) that can't be deferred.
> A notification has no such time-coupling, so queuing it is free.

---

## 10. Scalability patterns

**Concept.** The standard toolkit for handling more load: statelessness +
horizontal scaling behind a load balancer, read replicas for read-heavy
loads, connection pooling, async offload of non-critical-path work.

**When it matters here.** Whenever the interviewer asks "what if this
gets 10x traffic" — a near-certain question given it's explicitly a named
evaluated area.

**Tradeoffs.** Horizontal scaling (add more instances) requires
statelessness (no in-memory session/state pinned to one instance) —
naming this requirement explicitly is a concrete, checkable design point.
Vertical scaling (bigger machine) is simpler but has a ceiling and is a
single point of failure. Read replicas scale reads cheaply but reintroduce
the consistency questions from module 8.

**Pitfalls**
1. Saying "just add more servers" without addressing what state (if any)
   needs to move out of the server for that to actually work (sessions →
   shared store/cache, in-memory queues → real broker).
2. Ignoring the load balancer itself and the datastore as the next
   bottleneck once app servers are scaled — scaling stops at whatever the
   true bottleneck currently is, and it's rarely the stateless tier.
3. Not distinguishing scaling the read path (usually easy: replicas,
   cache) from the write path (usually the hard part: partitioning, as in
   module 7).
4. Proposing scale-out solutions for a problem that a cache or an index
   would have solved more cheaply — cost/complexity ordering matters, as
   in module 7's pitfall 1.

**Drill.** State, in one sentence each, how you'd scale: (a) the odds-read
path at 10x traffic, (b) the bet-write path at 10x traffic. They should be
different answers.

**Self-test.** Why is scaling the write path structurally harder than the
read path in most systems, including this one?
> Reads can be served from any of many interchangeable copies (replicas,
> caches) because reading doesn't need to agree on order or avoid
> conflicts. Writes need a single point (or a coordinated protocol) that
> resolves ordering/conflicts to keep the data correct — which is exactly
> what partitioning/sharding and consensus protocols exist to address, and
> why module 7 exists as a separate, harder topic from "add a replica."

---

## 11. Observability

**Concept.** Being able to answer "what is the system doing right now"
and "why did this specific request fail" after the fact — logging,
metrics, tracing, alerting.

**When it matters here.** Explicitly named as an evaluated area ("logging
and error handling") — don't let this be an afterthought mentioned in the
last 30 seconds; it's worth a deliberate 2–3 minutes.

**Tradeoffs.** Logs (detailed, per-event, expensive to store/search at
volume) vs metrics (cheap, aggregated, good for alerting/dashboards, loses
per-request detail) vs traces (follow one request across services, best
for debugging a specific slow/broken request, needs propagated context).
Use all three for different questions rather than picking one.

**Pitfalls**
1. "We'll add logging" with no mention of *what* — structured logs with a
   correlation ID that follows a request across every service it touches
   is the concrete, interview-worthy answer.
2. No distinction between what pages someone (SLO-violating, e.g. bet
   placement error rate) vs what's just useful for later debugging
   (verbose per-request logs) — alerting on everything is the same
   mistake as alerting on nothing.
3. Not naming domain-specific metrics — for a betting platform, "bet
   placement success rate," "odds-update latency," "settlement lag" are
   concrete, business-meaningful SLIs, and naming them (vs. only generic
   CPU/latency) is a domain-awareness signal.
4. Treating observability as separate from the reliability design instead
   of the thing that lets you *detect* the failure modes named in module
   9 — tie them together explicitly when you present.

**Drill.** Name 3 SLIs you'd track for the bet-placement service and, for
one of them, what an alert threshold and likely root-cause investigation
step would look like.

**Self-test.** Why is a correlation/request ID that propagates across
services more valuable here than just having good logs in each service
individually?
> In a microservices architecture (their stated stack), a single user
> action (place a bet) touches multiple services (API gateway, bet
> service, risk/odds service, ledger). Without a shared ID threading
> through all of them, reconstructing what happened to one specific
> failed request means manually correlating timestamps across several
> services' logs — slow and error-prone. A propagated correlation ID
> turns that into one query.

---

## Quick pre-interview cheat sheet

(Skim only, morning-of — see README day plan.)

- **Structure**: clarify → estimate → API → high-level architecture → data
  model → deep dive → failure/scale/observability → wrap-up with what
  you're unsure about.
- **Ask questions that would change your architecture**, not generic ones.
- **Say numbers out loud** before asserting "needs a cache" / "needs
  sharding."
- **Separate system-of-record from derived/display data** — this single
  distinction resolves most of the consistency/caching questions above.
- **Idempotency key on every non-idempotent, retriable, money-touching
  operation.** Say this unprompted.
- **Kafka-shaped vocabulary** for anything async: topic, partition key,
  consumer group, at-least-once + idempotent consumer, ordering-within-
  partition.
- **Name what you're unsure about at the end** instead of hand-waving
  past it — this reads as senior, not weak, per their stated philosophy.
