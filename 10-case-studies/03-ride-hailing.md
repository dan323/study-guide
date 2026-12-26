# Design a Ride-Hailing Platform

## Prompt

"Design a service where a rider asks for a car and a nearby driver picks them up."

## Try it first

Give yourself 45 minutes (section 05 chapter 1) before reading on. Work out:

- How many location updates per second arrive, and where they are stored.
- How you find drivers near a point without scanning every driver.
- What stops two riders from being given the same driver.
- The states a trip passes through, and what happens when two of them race.
- How you split the system geographically, and what happens at the edges.

## Requirements

| Question to ask | How the answer changes the design | Assumption chosen |
|---|---|---|
| On-demand only, or also scheduled and shared rides? | Pooling turns matching into route insertion, scheduled rides add a timer-driven dispatcher | On-demand, one rider per car |
| Offer to one driver at a time, or broadcast to many? | Broadcast turns assignment into "first accept wins" | One driver at a time, 15 s to accept |
| How fresh must a driver position be? | Sets the update rate, which dominates write load | A ping every 4 s, positions older than 15 s are ignored |
| Must every ping be durable? | Durable writes on the live path cost far more than an in-memory overwrite | No for the live position. History is kept, small gaps are acceptable |
| What must never happen? | Decides where strong consistency is paid for | A driver holding two active offers or trips |
| One city or worldwide? | Worldwide forces regional partitioning and a handoff rule | Worldwide, regions made of whole metro areas |

Out of scope: payments, pricing, ratings, map routing (assume an ETA service
exists). The system emits a "trip completed" event for billing to consume.

The important split: **driver location is high-volume, disposable data** and
**trip and driver assignment state is low-volume data that must be correct**.
They get different stores.

## Estimation

Assumptions: 500,000 drivers online at peak, 250,000 on average, one ping
per driver per 4 s, 10 million trips per day, peak trip rate 5 times average.

```
Peak location writes   = 500,000 / 4 s            = 125,000 per second
Average trip requests  = 10,000,000 / 86,400 s    ≈ 116 per second
Peak trip requests     = 116 x 5                  ≈ 580 per second
Offers at peak         = 580 x 1.5 offers/trip    ≈ 870 claims per second

Live index size        = 500,000 drivers x 200 B  = 100 MB
History per day        = 250,000 / 4 s x 86,400 s = 5.4 billion points
                         5.4 billion x 100 B      = 540 GB/day raw
                         x 3 replicas x 30 days   ≈ 49 TB
```

What the numbers decide:

- 125,000 overwrites per second is the write problem. A single relational
  primary is the wrong place for it.
- 100 MB of live positions fits in memory many times over. The index is
  partitioned for throughput and failure isolation, not for size.
- Under 1,000 claims per second, spread over regions, is comfortable for a
  relational database with conditional updates. Correctness is affordable.
- History belongs in a log and cheap storage, off the matching path.

The 200 B and 100 B per record figures are rough guesses, good to an order of
magnitude.

## API and data model

```
POST /v1/trips                      Idempotency-Key header, pickup and dropoff
GET  /v1/trips/{trip_id}            current state, driver position
POST /v1/trips/{trip_id}/cancel
POST /v1/offers/{offer_id}/accept   or /decline
```

Drivers hold one persistent connection (section 04 chapter 8) and send:

```json
{
  "type": "location",
  "driver_id": "6f1c2b7e-9a41-4c55-8d0e-2b9f3a7c1e10",
  "seq": 18342,
  "lat": 40.4168,
  "lon": -3.7038,
  "recorded_at": "2026-03-14T18:22:05Z"
}
```

The server takes the driver identity from the authenticated connection, not
from the message body, and rejects a mismatch.

The regional PostgreSQL database holds everything that must be correct:

```sql
CREATE TABLE trips (
  trip_id     uuid PRIMARY KEY,
  rider_id    uuid NOT NULL,
  state       text NOT NULL CHECK (state IN ('REQUESTED','OFFERED','ACCEPTED',
                'ARRIVED','IN_PROGRESS','COMPLETED','CANCELLED','NO_DRIVER')),
  driver_id   uuid,
  pickup_lat  double precision NOT NULL,
  pickup_lon  double precision NOT NULL,
  dropoff_lat double precision NOT NULL,
  dropoff_lon double precision NOT NULL,
  version     bigint NOT NULL DEFAULT 0,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX one_active_trip_per_driver ON trips (driver_id)
  WHERE state IN ('OFFERED','ACCEPTED','ARRIVED','IN_PROGRESS');

CREATE TABLE driver_state (
  driver_id        uuid PRIMARY KEY,
  status           text NOT NULL CHECK (status IN
                     ('OFFLINE','AVAILABLE','OFFERED','ON_TRIP','MOVED')),
  home_epoch       bigint NOT NULL DEFAULT 0,
  trip_id          uuid REFERENCES trips (trip_id),
  offer_id         uuid,
  offer_expires_at timestamptz
);

CREATE INDEX expiring_offers ON driver_state (offer_expires_at)
  WHERE status = 'OFFERED';

CREATE INDEX pending_trips ON trips (created_at) WHERE state = 'REQUESTED';

CREATE TABLE trip_offers (
  trip_id   uuid NOT NULL REFERENCES trips (trip_id),
  driver_id uuid NOT NULL,
  offer_id  uuid NOT NULL UNIQUE,
  outcome   text NOT NULL DEFAULT 'PENDING' CHECK (outcome IN
              ('PENDING','ACCEPTED','DECLINED','EXPIRED','CANCELLED')),
  PRIMARY KEY (trip_id, driver_id)
);

CREATE TABLE handoffs (
  driver_id    uuid NOT NULL REFERENCES driver_state (driver_id),
  epoch        bigint NOT NULL,
  to_region    text NOT NULL,
  delivered_at timestamptz,
  PRIMARY KEY (driver_id, epoch)
);

CREATE INDEX pending_handoffs ON handoffs (driver_id)
  WHERE delivered_at IS NULL;

CREATE TABLE idempotency_keys (
  rider_id     uuid NOT NULL,
  idem_key     text NOT NULL,
  request_hash text NOT NULL,
  trip_id      uuid NOT NULL REFERENCES trips (trip_id),
  PRIMARY KEY (rider_id, idem_key)
);

CREATE TABLE outbox (
  id           bigserial PRIMARY KEY,
  trip_id      uuid NOT NULL,
  type         text NOT NULL,
  payload      jsonb NOT NULL,
  published_at timestamptz
);

CREATE INDEX unpublished_outbox ON outbox (id) WHERE published_at IS NULL;
```

The partial indexes keep the matcher and the relay from scanning the whole of
`trips` (about 10 million new rows a day) or `outbox` to find the few rows
still waiting. `trip_offers` records who has already been offered each trip.

Creating a trip inserts the `trips` row, the key row and an outbox row in one
transaction. The primary key claims the idempotency key atomically: a
concurrent duplicate fails on the constraint, rolls back, and returns the
first request's trip. The same key with a different request hash is an error
(section 05 chapter 3).

## Baseline design

One service and one database. Drivers update a `lat`/`lon` pair in a table,
and matching selects available drivers inside a bounding box, sorts by
distance and assigns the first.

<a id="fig-cs-ride-baseline"></a>
**Figure 10.3.1: baseline with one service and one database**

```mermaid
flowchart LR
    D["Driver app"] -->|"location every 4 s"| S["Ride service"]
    R["Rider app"] -->|"request trip"| S
    S -->|"update position, query box, assign"| DB[("Relational database")]
```

For one small city (say 2,000 drivers, 500 writes per second) this works, and
it is the right thing to say first. Every later component needs a number that
justifies it.

## Stress it

### Round 1: location writes swamp the database

**What breaks.** At 125,000 updates per second, each update in PostgreSQL
creates a new row version and WAL records, and the dead versions must be
vacuumed (section 03 chapter 2). An index on position also has to be
maintained, and it changes on almost every write.

**Fix.** Keep live positions in memory, in Redis geospatial sets (section 03
chapter 7). `GEOADD` stores members in a sorted set scored by a geohash, and
`GEOSEARCH` returns members within a radius or box. Location gateways
terminate driver connections, overwrite the position in Redis, and append the
ping to a log partitioned by `driver_id` (section 02 chapter 2) for history.

A sorted set has no per-member expiry, so each geo set has a companion `seen`
set scored by last ping time. A script writes both, and a sweeper script
removes members silent for 15 s from both. Doing each as one script stops the
sweeper from deleting a driver who pinged between its read and its delete.

**What it costs.** Positions are volatile. After a node is lost, the index is
partly empty until drivers ping again, about one ping interval once a
replacement is serving.

The geo sets are keyed by area, so they cannot answer "where is driver 42?",
which the rider on a trip needs. So a ping from a driver on a trip also writes
`driver:pos:{driver_id}` with a 15 s expiry, and `GET /v1/trips/{trip_id}`
reads that key. A plain `SET ... EX 15` is enough: a rare late ping moves the
marker back until the next one.

Two writes per ping means about 250,000 operations per second, and at most
375,000 if all 500,000 drivers were on trips. At an assumed safe 100,000 per
node, that needs at least 4 primaries, so run more for headroom and uneven
load. The assignment truth is now in a
different store from the positions, and the two can disagree.

### Round 2: one city key is hot

**What breaks.** A Redis Cluster key lives on one primary. One key per city
means a city with 50,000 online drivers sends 12,500 pings per second, plus
every search, to one node. Search cost grows with the number of members in
the area scanned, so dense downtowns are the slowest. Riders looking at the
map are worse: assume 1 million open apps refreshing every 5 s, which is
200,000 searches per second.

**Fix.** Key by grid cell, not city. This design uses H3 hexagons at
resolution 7 (average edge about 1.4 km, average area about 5 km²), with keys
`drivers:geo:{cell}` and `drivers:seen:{cell}`. The braces make both keys of
a cell hash to the same slot, so one script can touch both. A search queries
the rider's cell and its neighbours in parallel.

Ring size matters. One ring (7 cells) only guarantees coverage of roughly 1 km
around a rider who stands near the corner of the centre cell. Start with one
ring, and widen to two (19 cells) or more when there are too few candidates or
the closest one found lies beyond the guaranteed radius.

For the rider map, do not search at all. Publish a snapshot of each cell every
2 s, have API servers hold their region's snapshots in memory, and serve the
map from those. The map is decoration and may be a few seconds old.

<a id="fig-cs-ride-ingest"></a>
**Figure 10.3.2: location ingestion and cell-keyed index**

```mermaid
flowchart TD
    D["Driver app"] --> G["Location gateway<br/>(persistent connections)"]
    G -->|"write by cell"| RA[("Redis primary<br/>cells group A")]
    G -->|"write by cell"| RB[("Redis primary<br/>cells group B")]
    G --> L["Location log<br/>(keyed by driver_id)"]
    L --> H[("History storage")]
    M["Matching service"] -->|"search cell and neighbours"| RA
    M -->|"search cell and neighbours"| RB
    RA --> P["Cell snapshots"]
    RB --> P
    P --> API["Rider map API"]
```

**What it costs.** A search is now several requests, gated by the slowest
(section 01 chapter 8). A driver crossing a boundary is removed from one cell
and added to another, possibly on different nodes, so the move is not atomic:
for a moment the driver can appear twice or not at all. Matching deduplicates
by `driver_id` and keeps the newest. A single packed venue still lands in one
cell, so finer cells there, or splitting that cell's key by driver hash, may
be needed.

### Round 3: two riders get the same driver

**What breaks.** At 580 requests per second, two matchers can search at the
same moment, see the same nearest driver, both read "available" and both
assign. Check-then-act is the bug. Removing the driver from the geo set does
not fix it, because the search and the removal are separate steps and the
index is allowed to be stale.

**Fix.** The index only proposes candidates. The database decides, with a
conditional update:

```sql
BEGIN;

UPDATE driver_state
   SET status = 'OFFERED', trip_id = $1, offer_id = $3,
       offer_expires_at = now() + interval '15 seconds'
 WHERE driver_id = $2 AND status = 'AVAILABLE';
-- 0 rows: ROLLBACK and try the next candidate

UPDATE trips
   SET state = 'OFFERED', driver_id = $2, version = version + 1
 WHERE trip_id = $1 AND state = 'REQUESTED';
-- 0 rows: ROLLBACK, the trip was cancelled or already offered

INSERT INTO trip_offers (trip_id, driver_id, offer_id)
VALUES ($1, $2, $3)
ON CONFLICT (trip_id, driver_id) DO NOTHING;
-- 0 rows: ROLLBACK, this driver already had this trip

INSERT INTO outbox (trip_id, type, payload)
VALUES ($1, 'OFFER_CREATED',
        jsonb_build_object('offer_id', $3::uuid, 'driver_id', $2::uuid));

COMMIT;
```

The second matcher's update blocks on the row lock, re-evaluates its `WHERE`
against the committed row and matches nothing. This holds in PostgreSQL's
default Read Committed level (section 03 chapter 3 covers the technique). The
partial unique index is a second line of defence against a code path that
forgets the condition.

Matching also drops every driver already in `trip_offers` for this trip before
ranking. Without that record, a driver who declines or never taps returns to
`AVAILABLE`, is still the nearest, and gets the same trip again until it ends
in `NO_DRIVER`. The primary key enforces the rule even when a matcher works
from a stale candidate list. (To stop an unattended phone delaying other trips
too, set a driver `OFFLINE` after a few ignored offers in a row.)

<a id="fig-cs-ride-claim"></a>
**Figure 10.3.3: two matchers race for one driver and one wins**

```mermaid
sequenceDiagram
    participant M1 as Matcher 1
    participant M2 as Matcher 2
    participant DB as Regional database
    participant Relay as Outbox relay
    participant Dr as Driver app
    M1->>DB: claim driver 7 for trip A
    M2->>DB: claim driver 7 for trip B
    DB-->>M1: 1 row updated, committed
    DB-->>M2: 0 rows updated
    M2->>DB: claim next candidate for trip B
    Relay->>DB: read unpublished offer
    Relay->>Dr: push offer (may repeat)
    Dr->>DB: accept offer_id, via offer API
```

The offer push goes through the outbox (section 02 chapter 5), so a crash
after commit does not lose it. It can be delivered more than once, and the app
deduplicates on `offer_id`.

**What it costs.** Every offer is a database transaction, and the guarantee is
only as strong as that database: it needs one writable primary per region and
a failover that does not lose committed claims, which means synchronous
replication and higher commit latency (section 01 chapter 7). Expired offers
need a sweeper.

### Round 4: a stadium empties

**What breaks.** 3,000 riders request within a minute, about 50 per second in
one spot. Greedy matching gives every request the same ranked list, so claims
collide and each loser walks further down it. First come, first served also
produces poor pairings: an early rider can take the only driver who was close
to a later one.

**Fix.** Batch per zone. Collect requests for 1 to 2 s, solve one assignment
between waiting riders and candidate drivers that minimises total pickup ETA,
then run the same conditional claim for each pair. Give each zone one owning
matcher to reduce collisions. Ownership is an optimisation only: during a
rebalance two matchers can both think they own a zone, and the database claim
is still what prevents double assignment. When demand far exceeds supply,
queue requests with an honest wait time and a deadline that ends in
`NO_DRIVER`.

**What it costs.** Up to one batch window of extra latency, a more complex
matcher, and border effects between adjacent zones. ETA calls grow with riders
times drivers, so prefilter by straight-line distance to a few candidates each.

## Deep dive

### The trip state machine

<a id="fig-cs-ride-states"></a>
**Figure 10.3.4: trip states and allowed transitions**

```mermaid
stateDiagram-v2
    [*] --> REQUESTED
    REQUESTED --> OFFERED: driver claimed
    OFFERED --> REQUESTED: declined or expired
    OFFERED --> ACCEPTED: driver accepts
    ACCEPTED --> ARRIVED: driver at pickup
    ARRIVED --> IN_PROGRESS: ride starts
    IN_PROGRESS --> COMPLETED: ride ends
    REQUESTED --> NO_DRIVER: deadline passed
    REQUESTED --> CANCELLED: rider cancels
    OFFERED --> CANCELLED: rider cancels
    ACCEPTED --> CANCELLED: rider cancels
    ARRIVED --> CANCELLED: rider cancels or no-show
```

A driver who cancels after accepting would add `ACCEPTED --> REQUESTED`. It is
left out here for brevity, and it must release the driver in the same
transaction.

Decline and expiry release the driver, return the trip and record the outcome
together:

```sql
BEGIN;

UPDATE driver_state
   SET status = 'AVAILABLE', trip_id = NULL, offer_id = NULL,
       offer_expires_at = NULL
 WHERE driver_id = $2 AND status = 'OFFERED' AND offer_id = $3;
-- the sweeper adds: AND offer_expires_at <= now()
-- 0 rows: ROLLBACK, something else already settled this offer

UPDATE trips
   SET state = 'REQUESTED', driver_id = NULL, version = version + 1
 WHERE trip_id = $1 AND state = 'OFFERED' AND driver_id = $2;
-- 0 rows: ROLLBACK and re-read

UPDATE trip_offers SET outcome = $4   -- 'DECLINED' or 'EXPIRED'
 WHERE offer_id = $3;

COMMIT;
```

Rules that keep it correct:

- **Every transition is conditional** on the current state (and on `offer_id`
  or `driver_id`). Zero rows means the caller lost a race: re-read and report.
- **Trip and driver change in one transaction**, locking `driver_state` first
  and `trips` second everywhere, which avoids deadlocks between these paths.
  A cancel therefore reads the trip's `driver_id`, updates the driver row
  matching that `trip_id`, then updates the trip only if state and `driver_id`
  are unchanged, and otherwise rolls back and retries. If an offer was pending,
  the same transaction marks it `CANCELLED`.
- **Accept against expiry.** Accept requires `status = 'OFFERED'`, the matching
  `offer_id` and `offer_expires_at > now()`. The sweeper requires
  `offer_expires_at <= now()`. The row lock lets only one take effect. The
  database clock decides, not the phone. A successful accept also sets the
  `trip_offers` outcome to `ACCEPTED`.
- **Retries are safe.** A repeated accept that finds this `offer_id` already
  accepted returns success only if the trip still has this `driver_id` and is
  `ACCEPTED`, `ARRIVED` or `IN_PROGRESS`. Otherwise, for example after a rider
  cancel, it returns the current trip state.
- **Events leave through the outbox** and are delivered at least once. Billing
  must deduplicate, for example by using `trip_id` as its idempotency key and
  keeping the charge pending until the provider confirms it (section 02
  chapter 3).

Drivers lose signal in tunnels and car parks. "Arrived", "start" and "end" are
queued on the phone and replayed in order. The conditional update rejects
duplicates and stale commands. Do not cancel an `IN_PROGRESS` trip merely
because pings stopped: silence is not evidence that the ride stopped (section
01 chapter 10).

### Regional partitioning and handoff

A request only ever needs drivers near the pickup, so geography is a natural
partition key. Each region runs its own gateways, index, matchers and
database. A metro area is never split, and region borders run through sparse
land. A global directory maps location to region, is read-mostly and is
cached. It also records each driver's home region, set at registration and
updated by each handoff. That record only routes handoff requests and grants no
right to claim.

Commands about a trip (accept, decline, arrived, start, end, cancel) go to the
region where the trip is homed, wherever the phone is. Offers and trip responses
name that region, and gateways forward to it.

The rider still has to see a driver who has crossed the border. While on a
trip, the app names the trip's home region on every location ping, and a gateway
in any other region also forwards the ping there. The home region writes it to
`driver:pos:{driver_id}`, so the trip response reads the same key wherever the
driver is. A forwarded ping does not enter the home region's geo index. If the link between
the regions fails, the key expires after 15 s and the trip response has no
position until the link recovers. The rider app keeps showing the last one it
received, marked as out of date.

The hard case is a driver who ends a trip in another region. The trip stays
homed where it began. The authority to claim the driver must be in at most one
region at a time, so the move is a recorded handoff with a per-driver epoch
(`home_epoch`) that increases on each move:

<a id="fig-cs-ride-handoff"></a>
**Figure 10.3.5: moving an idle driver between regions**

```mermaid
sequenceDiagram
    participant Dr as Driver app
    participant B as Region B database
    participant D as Global directory
    participant A as Region A database
    participant R as Relay
    Dr->>B: go online
    B-->>Dr: refused, retry later
    B->>D: look up home region
    D-->>B: region A
    B->>A: request handoff to B
    A->>A: in one transaction set MOVED if idle and record handoff epoch 8
    R->>A: read pending handoff
    R->>B: transfer driver, epoch 8
    B->>B: apply as OFFLINE only if epoch is higher than stored
    B-->>R: confirmed
    R->>D: set home to B only if epoch is higher than stored
    R->>A: mark handoff delivered
    Dr->>B: retry go online
    B->>B: OFFLINE to AVAILABLE
```

A driver's app asks to go online in the region where it now is, whether after
a trip or after travelling while offline. A region that already holds them as
`AVAILABLE`, `OFFERED` or `ON_TRIP` returns that status as success, so a
repeated request is harmless. A region where the driver has no row, or a
`MOVED` one, refuses, looks up the home region and, if that is another region,
asks it to hand the driver over. The relay marks a handoff delivered only after
both the new region and the directory have it, so a failed directory update is
retried.

Region A gives up the driver, only if they hold no offer or trip, and never to
itself (`$2` is the destination, `$3` is region A's own name):

```sql
WITH moved AS (
  UPDATE driver_state
     SET status = 'MOVED', home_epoch = home_epoch + 1,
         trip_id = NULL, offer_id = NULL, offer_expires_at = NULL
   WHERE driver_id = $1 AND status IN ('OFFLINE','AVAILABLE')
     AND $2::text <> $3::text
  RETURNING driver_id, home_epoch
)
INSERT INTO handoffs (driver_id, epoch, to_region)
SELECT driver_id, home_epoch, $2 FROM moved;
```

Region B accepts authority, ignoring repeated or late messages:

```sql
INSERT INTO driver_state (driver_id, status, home_epoch)
VALUES ($1, 'OFFLINE', $2)
ON CONFLICT (driver_id) DO UPDATE
   SET status = 'OFFLINE', home_epoch = EXCLUDED.home_epoch
 WHERE driver_state.home_epoch < EXCLUDED.home_epoch;
```

`MOVED` is not the same as `OFFLINE`. Going online is an
`UPDATE ... WHERE status = 'OFFLINE'`, never an upsert, and claims require
`AVAILABLE`. So a go-online that reaches region A through a stale directory
entry matches nothing, and only a handoff with a higher epoch can bring the row
back. A region with no row for a driver refuses in the same way (the first row
is created once, at registration).

The handoff moves authority, not availability. Region B never marks the driver
`AVAILABLE` by itself: the app asks to go online, retrying until the handoff
has arrived. A driver who goes offline while it is pending simply stops asking,
and their row lands in B as `OFFLINE`.

A delayed handoff request can move an idle driver who has already turned back.
Nothing is claimed twice, but the driver gets no offers until they are online
again, so the app should check its status from time to time.

A crash in the middle leaves a pending record that is retried, and the driver
is briefly unmatchable rather than matchable twice. This holds only while
neither database loses a committed handoff. A region recovered from a lagging
standby may have lost a `MOVED` mark, so it must compare epochs with the other
regions before it claims drivers again.

Near a border, a rider may miss a closer driver across it. That is accepted
because borders are placed where this is rare. If it is not rare, move the
border rather than adding cross-region claims.

## Failure modes

| What fails | Effect | Handling |
|---|---|---|
| Location gateway | Its drivers disconnect | Reconnect with jittered backoff (section 05 chapter 7) to any gateway |
| Redis primary | Candidates in its cells are missing or stale | Promote a replica, pings repair it. Claims still protect assignment |
| Matching service | Requests wait | Stateless, another instance re-reads `REQUESTED` trips |
| Regional database primary | No claims or transitions in that region | Fail over to a synchronous replica and fence the old primary. Do not assign from the cache meanwhile |
| Outbox relay | Offers and events are delayed | Restart and resume, duplicates are deduplicated |
| Offer expiry sweeper | Silent drivers stay `OFFERED` | Run several, the update is conditional. Alert on oldest expired offer |
| Location log | History gaps grow | Gateways buffer within a limit, then drop history before live updates |
| Whole region | That region stops taking trips | Other regions unaffected. Recover from a standby region, accepting that asynchronous cross-region replication can lose recent writes, then reconcile driver epochs with other regions and trips with driver apps |

Out-of-order pings can occur around a reconnect. A gateway drops a `seq` lower
than one it has seen on that connection, but two gateways can briefly disagree.
The next ping corrects it, which is acceptable for positions and would not be
for claims.

## Rejected options

| Option | Why not here | When it would be right |
|---|---|---|
| Positions in PostgreSQL with PostGIS | Update rate (round 1) | One city, a few thousand drivers, or mostly static points |
| Geohash rectangles as partition keys | Cell size varies with latitude and neighbours are at unequal distances | Simplicity matters and prefix queries on strings are convenient |
| Quadtree that splits dense areas | It is stateful and needs rebalancing as cars move | Density is extremely uneven and an in-process index is acceptable |
| Redis `SET NX PX` lock per driver | A failover can lose the lock, and expiry does not stop a paused holder (section 03 chapter 7) | As a hint to reduce collisions, with the database still deciding |
| One global database | Cross-ocean latency and one failure domain | A single-market product |
| Multi-leader assignment across regions | Two leaders can claim one driver before they sync | Not for claims. Fine for profile data with a merge rule |
| Actor per driver holding claim state | Needs durable actor state and single-activation care | The team already runs an actor framework with those properties |

## Common Interview Questions

- Why are live positions and trip state kept in different stores?
- How do you find nearby drivers, and what happens at a cell edge?
- Two matchers pick the same driver at the same moment. What exactly stops the
  second one?
- A driver accepts just as the offer expires. Who wins?
- A driver ignores an offer. How do you make sure the next one goes elsewhere?
- A driver finishes a trip in another region. When can they be matched again?

## Staff-level Follow-ups

- **Pooled rides.** A driver holds several trips. Replace the one-active-trip
  index with a capacity counter updated conditionally
  (`seats_taken + n <= seats`), and match on route insertion cost.
- **Broadcast offers.** Offer to five drivers and let the first accept win.
  Sending offers only records them in `trip_offers`; the claim happens at
  accept time. In one transaction, update the driver row first (`AVAILABLE` to
  `ON_TRIP`) and then the trip row (`REQUESTED` to `ACCEPTED`), both
  conditionally, and roll back if either matches nothing. The other four get a
  "taken" message. A driver may now see several offers but can win only one
  trip, so the "one active offer" requirement has to be relaxed or enforced
  separately by the matcher.
- **Ping every second.** Writes quadruple to 500,000 per second. Ping adaptively
  instead: often on a trip or near a pickup, rarely when parked.
- **Scheduled rides.** A durable timer creates the `REQUESTED` trip ahead of
  pickup time, idempotently.
- **Surge pricing.** Aggregate demand and supply per cell from the event and
  location logs. It is a stream job, off the matching path.

## Common Mistakes

- Writing every ping to the relational database, or making the live index
  durable at the cost of its throughput.
- Checking availability and then assigning in two steps.
- Treating the geo index, or a cache lock, as the authority on who is free.
- Searching only the rider's own cell and missing a driver across the edge.
- Trip updates with no condition on the current state.
- Forgetting offer expiry, so an unresponsive phone blocks a driver forever.
- Sharding by `driver_id`, which forces every proximity search to hit every
  shard.
- Re-offering a trip to a driver who already declined or ignored it.
- Letting a driver who was handed to another region go online in the old one.

## Red Flags

- "Redis knows who is available, so we assign from it." The index is allowed to
  be stale and can be lost.
- "A distributed lock per driver makes double assignment impossible." Expiry
  and failover can both leave two holders.
- "Regions can each assign the driver and reconcile later." Two riders are
  promised the same car.
- "The claim is exactly-once, so the offer push is too." The push can repeat,
  and the app and billing must deduplicate.
- Quoting a design for millions of trips without saying how many location
  writes per second it must absorb.

## Key Takeaways

- Separate disposable, high-rate positions from low-rate, must-be-correct
  assignment state.
- A spatial index narrows candidates. It does not decide ownership.
- A conditional claim in one authoritative database prevents double
  assignment, within the limits of that database's failover guarantees.
- Remember who has been offered a trip, so a silent driver is not asked again.
- Model the trip as an explicit state machine, so every race has one winner and
  every retry has a defined result.
- Partition by geography, and design the handoff so authority is briefly
  absent, never duplicated. The old home marks the driver as moved, not merely
  offline.
