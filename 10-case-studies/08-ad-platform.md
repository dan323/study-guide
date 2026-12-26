# Design an Ad Platform

## Prompt

"Design a system that shows ads on websites and charges the advertisers."

## Try it first

Give yourself 45 minutes before reading on. Work out:

- What happens between "a page asks for an ad" and "an advertiser is billed," and which steps are on the latency path.
- How you pick a winner and what the winner pays.
- How a daily budget is spent evenly across the day, and what "never overspend" can actually mean when the billable event arrives after the ad was served.
- How a click that is delivered three times is billed once.

## Requirements

| Ask | Why it changes the design | Assumed here |
|---|---|---|
| Our own advertisers only, or external bidders over real-time bidding? | External bidders add network calls and a hard per-bidder timeout | Our own advertisers (external bidders are a follow-up) |
| Charge per impression (CPM) or per click (CPC)? | CPC needs a click-probability model to compare ads, and the billable event arrives later | Both |
| Is the daily budget a billing promise or a delivery target? | A billing promise needs a transactional cap, a target needs only pacing | Advertisers are never billed above it |
| How fast must the ad response be? | Decides what can be fetched over the network per request | p99 under 100 ms inside our system |
| How fresh must reports be? | Seconds needs a streaming path | About a minute, and marked provisional |
| How fast must pausing a campaign take effect? | Sets how configuration reaches ad servers | Within 10 seconds |

Three properties with different strengths drive the design:

1. **Serving** favours availability and latency. A slightly stale campaign is acceptable.
2. **Billing** favours correctness. It can lag by minutes, but it must not count one event twice and must not invoice above the budget.
3. **Over-delivery** (ads shown that cannot be billed) is our cost, so it should be small. It cannot be zero without making every ad request wait for a global, strongly consistent budget check and for the outcome of every earlier ad.

Saying "over-delivery is bounded and absorbed by us, over-billing is prevented by the ledger" early is the most useful sentence in this interview.

## Estimation

Assume 5 billion ad requests per day, 80% filled, a 1% click-through rate, 1 million active ads, and a peak of 3 times the average.

| Quantity | Arithmetic | Result | Decision it drives |
|---|---|---|---|
| Ad requests | 5×10⁹ / 86,400 ≈ 57,900/s, ×3 | ≈ 175,000/s peak | No per-request database queries |
| Impressions | 4×10⁹ / 86,400 ≈ 46,300/s, ×3 | ≈ 139,000/s peak | Events go to a partitioned log, not straight to a database |
| Clicks | 1% of 4×10⁹ = 4×10⁷/day ≈ 463/s, ×3 | ≈ 1,400/s peak | Small volume, high value per event |
| Raw impression data | 4×10⁹ × 500 bytes | 2 TB/day, 42 TB for 7 days at replication factor 3 | Short log retention, archive to object storage |
| Ad index size | 10⁶ ads × 2 KB | ≈ 2 GB | The whole index fits in memory on every ad server |

If one ad server handles 3,000 requests per second (an assumption to verify by load test), 175,000 / 3,000 ≈ 58 servers, so provision about 80. See section 05 chapter 2 for the method.

## API and data model

```text
POST /v1/ads                 {slot_id, page_url, user_id?, device}
  200 {auction_id, creative_url, impression_url, click_url}
  204 no eligible ad

GET /v1/impression?t=<token>   204 after the event is durably queued
GET /v1/click?t=<token>        302 to the advertiser landing page
```

The token is signed by the ad server (for example with an HMAC) and carries `auction_id`, `auction_time`, `ad_id`, `campaign_id`, `pricing_model`, `price_micros` and an expiry 24 hours after the auction. The collector verifies the signature, so a client cannot change the price or invent an auction. A signature does not stop **replay** of a valid URL, which is what deduplication is for.

Money is stored as integer micro-units, never as floating point.

```sql
CREATE TABLE campaign_day (
    campaign_id   bigint  NOT NULL,
    budget_date   date    NOT NULL,
    cap_micros    bigint  NOT NULL CHECK (cap_micros >= 0),
    gross_micros  bigint  NOT NULL DEFAULT 0,  -- value delivered, may exceed cap
    cap_version   bigint  NOT NULL DEFAULT 0,  -- version of the budget change applied
    PRIMARY KEY (campaign_id, budget_date)
);

CREATE TABLE charge (
    auction_id    uuid        NOT NULL,
    event_type    text        NOT NULL CHECK (event_type IN ('impression', 'click')),
    auction_time  timestamptz NOT NULL,        -- from the signed token, not arrival time
    campaign_id   bigint      NOT NULL,
    budget_date   date        NOT NULL,
    amount_micros bigint      NOT NULL CHECK (amount_micros >= 0),
    PRIMARY KEY (auction_id, event_type, auction_time),
    FOREIGN KEY (campaign_id, budget_date) REFERENCES campaign_day
) PARTITION BY RANGE (auction_time);
```

The invoiced amount for a day is `LEAST(gross_micros, cap_micros)`, minus any credits for invalid traffic. The difference between `gross_micros` and the cap is over-delivery, which is worth a dashboard of its own.

`auction_time` is in the primary key because PostgreSQL requires a unique constraint on a partitioned table to include the partition key. It does not weaken deduplication here: every copy of one event carries the same signed `auction_time`. Daily partitions must be created ahead of time.

## Baseline design

One application, one PostgreSQL database. On each request it queries the eligible ads, sorts them by expected value, returns the winner, and on each billable event updates the campaign's spend.

<a id="fig-cs-ads-baseline"></a>
**Figure 10.8.1: baseline with one application and one database on both the serving and billing paths**

```mermaid
flowchart LR
    Page["Page"] -->|"ad request"| App["Ad application"]
    App -->|"query eligible ads"| DB[("PostgreSQL<br/>ads, budgets, charges")]
    Page -->|"impression and click"| App
    App -->|"record charge, update spend"| DB
```

This works for a few hundred requests per second, and it is correct in a way the bigger design has to work to keep: deduplication and spend are updated in one transaction.

## Stress it

### Round 1: the serving path cannot query a database

At 175,000 requests per second, each running a targeting query over a million ads, the database is saturated long before peak.

**Fix.** Build the ad index offline and hold it in memory on every ad server. Campaign changes are written to the database with an outbox record (section 02 chapter 5), published to a log, and applied by each server as deltas on top of a periodic snapshot. A request then goes through a funnel:

1. **Retrieve** by targeting using inverted indexes (country, device, site category): perhaps 2,000 candidates.
2. **Pre-rank** with a cheap score, keeping 200.
3. **Score** the 200 with the click-probability model. At an assumed 5 µs each, that is 1 ms of CPU.
4. **Auction**.

User features come from a key-value store, the one network read on the path, with a 10 ms timeout and a fallback to a contextual-only model (section 05 chapter 7).

<a id="fig-cs-ads-serving"></a>
**Figure 10.8.2: serving from an in-memory index, with configuration pushed to ad servers**

```mermaid
flowchart LR
    Console["Campaign console"] --> ConfigDB[("Campaign DB<br/>with outbox")]
    ConfigDB --> Log["Config log"]
    Log -->|"snapshot and deltas"| Ad["Ad servers<br/>in-memory index and model"]
    Page["Page"] -->|"ad request"| Ad
    Ad -->|"10 ms timeout"| Features[("User feature store")]
    Ad -->|"winner and signed URLs"| Page
```

**Cost.** Servers disagree for a few seconds after a change, and a server that stops applying deltas silently breaks "pause". To detect that, the source writes a timestamped heartbeat into the outbox every second, so it travels the same path as the changes: database, relay, log, server. A server whose newest applied heartbeat is more than 5 seconds old fails its health check, which with 1-second checks and two failures takes it out of rotation inside the 10-second requirement. Consumer offset lag is not enough, because a stalled relay shows an offset lag of zero.

The load balancer, not the server, makes the final decision. It fails open: if ejecting the unhealthy servers would leave less than a set fraction of the fleet (say 70%), it keeps sending them traffic and raises an alert. A server cannot tell whether only it is behind or everyone is. A pause must still arrive during such a fleet-wide stall, so the console writes every pause, besides the normal path, to a separate kill list that every ad server polls every 5 seconds. An entry stays until the campaign is resumed.

### Round 2: the budget row becomes a hot spot

Suppose a large campaign wins 5% of peak impressions: about 7,000 per second. Updating one row in a transaction that holds its lock for an assumed 2 ms allows about 500 updates per second. The queue grows without bound.

**Fix.** Do not update the budget once per event. Billing consumers process batches and add one sum per campaign per batch (see the deep dive), so 7,000 events per second become a few row updates per second. The serving path never reads this table.

**Cost.** The ad server's knowledge of spend is now behind. At a $2 CPM, 7,000 impressions per second is $14 per second. A 30-second feedback delay means up to $420 delivered after the budget was already used up: 4% of a $10,000 budget, but four times a $100 budget if it can win at the same rate.

### Round 3: budgets run out too early, then overshoot

At $14 per second, a $10,000 daily budget is gone in 10,000 / 14 ≈ 714 seconds, about 12 minutes. The advertiser wanted the whole day.

**Fix, in two layers above the ledger cap.**

**Pacing** shapes delivery. A pacer compares each campaign's spend with a target curve (the expected traffic shape over the day, not a flat line) every few seconds and publishes a participation probability. Each ad server enters the campaign into an auction with that probability. No coordination happens per request. A token bucket per server is the alternative (section 05 chapter 6), but with 80 servers a small budget fragments into shares too small to spend.

**Holds** limit what is in flight. When a campaign wins, the ad server reserves the cost in Redis before returning the ad. For CPM the hold is the price of one impression. For CPC it is the expected cost, price per click × predicted click probability ($2 × 1% = $0.02). The check and the reservation must be one atomic step, so they run as a Lua script (section 03 chapter 7). All three keys share a hash tag such as `{c123}`, so they land in the same Redis Cluster slot.

```lua
-- KEYS: budget:{c123}:DATE (cap, settled, held), holds:{c123}:DATE, expiry:{c123}:DATE
-- ARGV: auction_id, amount_micros, expires_at_ms
if redis.call('HEXISTS', KEYS[2], ARGV[1]) == 1 then
  return 1
end
local b = redis.call('HMGET', KEYS[1], 'cap', 'settled', 'held')
if not (b[1] and b[2] and b[3]) then
  return 0
end
local n = redis.call('HLEN', KEYS[2])
if n ~= redis.call('ZCARD', KEYS[3]) or (n == 0 and tonumber(b[3]) > 0) then
  return 0 -- the holds or expiry key was lost: wait for a rebuild
end
if tonumber(b[2]) + tonumber(b[3]) + tonumber(ARGV[2]) > tonumber(b[1]) then
  return 0
end
redis.call('HSET', KEYS[2], ARGV[1], ARGV[2])
redis.call('ZADD', KEYS[3], ARGV[3], ARGV[1])
redis.call('HINCRBY', KEYS[1], 'held', ARGV[2])
return 1
```

**If the reservation fails.** The script returns 0 when the budget is used up, the hash is missing or the holds and expiry keys do not match it, and the call can time out. In both cases the ad server drops every ad of that campaign and tries the next-ranked candidate, with its price recomputed against the one below it. It makes at most three attempts within the latency budget, then returns 204. A single timeout never means "serve without a hold". The reservation may still have succeeded, and that orphaned hold simply expires. Only a shard that a circuit breaker has declared down gets the degraded mode in the failure table.

**Releasing holds follows billing progress, not the clock.** A billing transaction can be minutes or hours behind. If holds expired on wall-clock time while their events waited in a queue, the same money could be reserved again and again. So each collector writes a marker to every partition of the event log every second: "I have forwarded every event I accepted before time T." A collector that is spooling to disk cannot move T past its oldest unsent event. A billing consumer publishes a partition's **billing watermark**, the lowest T over all registered collectors, only after everything before those markers is committed to the ledger and settled in Redis. Two kinds of event count as done without that. If Redis cannot be reached, the consumer first records in the ledger which campaigns and dates are still unsettled: one new row per batch, with its own id, so that the pacer deletes exactly the rows it read and never one added since. An event that is dead-lettered or diverted to manual review counts once it is durably set aside. A new collector joins the registry before it accepts traffic. The pacer runs the release script (below), which releases a hold only when its expiry time is older than the lowest watermark of the campaign's partitions, and subtracts only an amount it finds in the holds hash. It reads the watermark first, then the unsettled records. For each campaign and date in them, it reads `gross_micros` from the ledger and runs the settlement script (below) with no auction IDs, which only raises `settled` to that value, or the rebuild script (below) if the budget hash is missing or incomplete. It deletes the records it has settled this way, and only then releases. While a record cannot be settled, it releases nothing for that campaign. The holds of those events stay until the watermark releases them, so their money is counted twice for a while. If any part of the path stalls, holds stay, `settled + held` reaches the cap and the campaign stops. The pacer also lowers participation, and never raises it, while the watermark is more than a minute old.

**One collector can stall every campaign**, because every collector writes to every partition and the watermark is a minimum. So a collector that shuts down (scale-in, redeploy) first drains its spool and writes a final "leaving" marker to every partition. A consumer stops counting it on a partition only after processing that marker. Once everything before the marker is committed and settled (or counts as done, as above), it records in the registry that this collector has left this partition, and only then commits the offset past the marker, so a restarted or rebalanced consumer still knows. The registry entry is deleted once all partitions have left. A leaving marker is final: a collector that joins again does so under a new id. Alert when a single collector holds the minimum back. A dead one has no automatic bound: the wait lasts until it is restarted or an operator removes it from the registry, so give that alert a short response time. A collector that is only cut off from Kafka may still be accepting and spooling events, which the watermark would no longer cover after removal. So the operator first takes it out of the load balancer, confirms that it receives no more traffic, and lets it back only after it has joined the registry again. Removing a collector whose disk still holds events releases holds before those events are billed. When they are forwarded, the ledger still deduplicates and caps them, but the money may already have been spent again: over-delivery.

After a billing transaction commits, the settlement script releases the matching holds and sets `settled` to the larger of its current value and the `gross_micros` the transaction returned, so running it again is harmless:

```lua
-- Settlement. KEYS: budget:{c123}:DATE, holds:{c123}:DATE, expiry:{c123}:DATE
-- ARGV: gross_micros from the ledger, then the billed auction_ids (may be none)
local b = redis.call('HMGET', KEYS[1], 'cap', 'settled', 'held')
if not (b[1] and b[2] and b[3]) then
  return 0 -- rebuild first, then run this again
end
for i = 2, #ARGV do
  local amount = redis.call('HGET', KEYS[2], ARGV[i])
  if amount then
    redis.call('HDEL', KEYS[2], ARGV[i])
    redis.call('ZREM', KEYS[3], ARGV[i])
    redis.call('HINCRBY', KEYS[1], 'held', -tonumber(amount))
  end
end
if tonumber(ARGV[1]) > tonumber(b[2]) then
  redis.call('HSET', KEYS[1], 'settled', ARGV[1])
end
return 1
```

The release script takes expired holds in small batches, so it does not block the shard for long. The pacer repeats it until it returns 0:

```lua
-- Release. KEYS: budget:{c123}:DATE, holds:{c123}:DATE, expiry:{c123}:DATE
-- ARGV: lowest watermark of the campaign's partitions (ms), batch size
if redis.call('HEXISTS', KEYS[1], 'held') == 0 then
  return 0 -- wait for a rebuild
end
local ids = redis.call('ZRANGEBYSCORE', KEYS[3], '-inf', '(' .. ARGV[1],
                       'LIMIT', 0, ARGV[2])
for _, id in ipairs(ids) do
  local amount = redis.call('HGET', KEYS[2], id)
  if amount then
    redis.call('HDEL', KEYS[2], id)
    redis.call('HINCRBY', KEYS[1], 'held', -tonumber(amount))
  end
  redis.call('ZREM', KEYS[3], id)
end
return #ids
```

**Creating and changing budgets.** The pacer creates the next day's `campaign_day` rows and then their `budget` hashes before the day begins. It inserts each row with the current budget and its version (`ON CONFLICT DO NOTHING`), then reads the campaign database again and applies anything newer with the upsert below, so a change made during the copy is not lost. A new campaign or a mid-day cap change goes into the campaign database with an outbox record that carries a version number, like any other configuration change. A budget applier consumes it and, for today's budget date and every later one that already has a row, works in this order:

1. Upsert `campaign_day` on the ledger shard, ignoring a version older than the stored one.
2. Set `cap` in Redis from the stored row, again only if the version is not older. It leaves `settled` and `held` alone, except that a missing hash is built with the rebuild script.
3. For a new campaign, only now let it into the ad index.

```sql
INSERT INTO campaign_day AS d (campaign_id, budget_date, cap_micros, cap_version)
VALUES (123, '2026-03-02', 8000000000, 2)
ON CONFLICT (campaign_id, budget_date) DO UPDATE
SET cap_micros  = GREATEST(EXCLUDED.cap_micros, LEAST(d.gross_micros, d.cap_micros)),
    cap_version = EXCLUDED.cap_version
WHERE d.cap_version < EXCLUDED.cap_version;
```

A lowered cap therefore stops new holds within seconds, and a raised cap lets delivery resume.

**Rebuilding.** The three keys can be lost independently, for example by eviction (so run this Redis with `noeviction`). The rebuild script keeps every hold that survived, recomputes `held` as their sum, restores any missing `expiry` entry with a fresh expiry time and removes entries whose hold is gone, all in one atomic step. Setting `held` to 0 would let later releases drive it negative, and discarding the holds would let the same money be reserved again. The pacer runs it when the hash is missing or incomplete and for every campaign on a shard that has been unreachable. It also checks each campaign every few seconds, in one script, and rebuilds if `HLEN` of the holds hash differs from `ZCARD` of the expiry set, or if `held > 0` and there are no holds. The reserve script refuses in the same two cases, so new holds cannot hide a loss before the pacer sees it. This relies on every script adding or removing a hold and its expiry entry together.

```lua
-- KEYS: budget:{c123}:DATE, holds:{c123}:DATE, expiry:{c123}:DATE
-- ARGV: cap_micros, cap_version, gross_micros (all read from the ledger),
--       expires_at_ms for restored expiry entries
local b = redis.call('HMGET', KEYS[1], 'cap_version', 'settled')
local holds = redis.call('HGETALL', KEYS[2])
local held = 0
for i = 1, #holds, 2 do
  held = held + tonumber(holds[i + 1])
  redis.call('ZADD', KEYS[3], 'NX', ARGV[4], holds[i])
end
if redis.call('ZCARD', KEYS[3]) > #holds / 2 then -- entries without a hold
  for _, id in ipairs(redis.call('ZRANGE', KEYS[3], 0, -1)) do
    if redis.call('HEXISTS', KEYS[2], id) == 0 then
      redis.call('ZREM', KEYS[3], id)
    end
  end
end
redis.call('HSET', KEYS[1], 'held', held,
           'settled', math.max(tonumber(b[2]) or 0, tonumber(ARGV[3])))
if not b[1] or tonumber(b[1]) <= tonumber(ARGV[2]) then
  redis.call('HSET', KEYS[1], 'cap', ARGV[1], 'cap_version', ARGV[2])
end
return 1
```

A surviving hold may belong to an event that is already billed. It is then counted twice until it is released, which errs towards under-delivery. A lost hold cannot be recovered and can cause over-delivery. The script's run time grows with the number of holds, possibly more than a million for the hottest campaign, and it blocks that Redis shard while it runs. This is tolerable only because rebuilds are rare.

<a id="fig-cs-ads-hold"></a>
**Figure 10.8.3: a hold at serve time, then charge and settlement after the billable event**

```mermaid
sequenceDiagram
    participant A as Ad server
    participant R as Redis budget
    participant P as Page
    participant L as Event log
    participant B as Billing consumer
    participant D as Ledger
    A->>R: reserve(auction, amount)
    R-->>A: accepted (else try the next candidate)
    A-->>P: ad with signed URLs
    P->>L: billable event via collector
    L->>B: consume batch
    B->>D: insert new charges and add to gross in one transaction
    D-->>B: committed gross
    B->>R: release hold and raise settled
    B->>B: publish billing watermark
    Note over R,B: A hold with no event is released only after the watermark passes its expiry
```

**Cost.** One more network call per filled request (139,000 per second across shards, with the 7,000 per second campaign on one of them), and a tight timeout on it. Holds are only as good as their expiry: too short and late events arrive unreserved, too long and unused money blocks delivery. CPM holds can expire after a few minutes, and here CPC holds do too, on the assumption that most clicks arrive quickly. CPC holds are statistical, so they limit spend on average, not in the worst case. Tying release to the watermark trades delivery for safety: a stalled pipeline stops campaigns that are near their cap. Redis replication is asynchronous, so a failover can lose recent holds. All of these produce over-delivery, never over-billing, because the invoice is capped in the ledger.

### Round 4: events are lost or repeated

Browsers retry, users double-click, consumers crash mid-batch, and someone replays a click URL in a loop.

**Fix.** The collector verifies the token, appends the event to a replicated Kafka topic (`acks=all`, `min.insync.replicas=2` with replication factor 3, section 02 chapter 2), and only then answers. The collector does not try to deduplicate. Duplicates are removed where money is counted, by the unique key in the ledger.

<a id="fig-cs-ads-pipeline"></a>
**Figure 10.8.4: one durable log feeding billing, reporting and archive independently**

```mermaid
flowchart LR
    Client["Browser"] --> Col["Collectors<br/>verify token"]
    Col --> Log["Event log<br/>keyed by campaign_id"]
    Log --> Bill["Billing consumers"]
    Bill --> Ledger[("Ledger<br/>sharded by campaign_id")]
    Log --> Rep["Stream aggregation"]
    Rep --> CH[("Reporting store")]
    Log --> Arch[("Object storage<br/>raw events")]
    Arch --> Recon["Daily reconciliation"]
    Ledger --> Recon
```

**Cost.** Keying by `campaign_id` keeps a campaign's billing on one consumer and one ledger shard, but recreates the hot key (section 01 chapter 8). Large campaigns can be split over several partitions: the unique key and the additive update stay correct with concurrent consumers, at the price of contention on the `campaign_day` row.

## Deep dive

### Billing accuracy: deduplicate and count in one transaction

Delivery is at-least-once (section 02 chapter 3). The billing consumer makes the effect count once by claiming the event and adding the money in the same transaction:

```sql
BEGIN;
WITH fresh AS (
    INSERT INTO charge (auction_id, event_type, auction_time,
                        campaign_id, budget_date, amount_micros)
    VALUES
      ('7d9f1c2e-0000-4000-8000-000000000001', 'click',
       '2026-03-02 10:15:00+00', 123, '2026-03-02', 1500000),
      ('7d9f1c2e-0000-4000-8000-000000000001', 'click',
       '2026-03-02 10:15:00+00', 123, '2026-03-02', 1500000)
    ON CONFLICT DO NOTHING
    RETURNING campaign_id, budget_date, amount_micros
)
UPDATE campaign_day AS d
SET gross_micros = d.gross_micros + f.total
FROM (SELECT campaign_id, budget_date, SUM(amount_micros) AS total
      FROM fresh GROUP BY campaign_id, budget_date) AS f
WHERE d.campaign_id = f.campaign_id AND d.budget_date = f.budget_date
RETURNING d.campaign_id, d.gross_micros;
COMMIT;
```

The batch above holds the same click twice and adds it once. Commit the Kafka offset only after the database commit and the Redis settlement. If Redis stays unreachable past a limit, record the batch's campaigns and dates as unsettled in the ledger and then commit the offset anyway, because the pacer raises their `settled` from the ledger. This also covers a consumer that alone has lost its connection to the shard. A crash before the offset commit redelivers the batch, the inserts conflict and nothing is added. No separate "seen" marker exists that could be written without the money. A redelivered batch need not have the same boundaries, so after every commit the consumer reads `gross_micros` for each campaign and date in the batch that the `UPDATE` did not return, and settles those too.

Details that decide whether this is right:

- **Which event bills.** The consumer bills impressions only for CPM tokens and clicks only for CPC tokens. One auction yields at most one charge of each type.
- **Budget date** is derived from `auction_time` in the advertiser's time zone, so a late event is charged to the day that served it. `campaign_day` rows exist before any ad of that day is served (see "Creating and changing budgets" above).
- **Lowering a cap mid-day** must not reduce what is already owed: the upsert above keeps the new cap at or above `LEAST(gross_micros, cap_micros)`.
- **Retention.** Keep 7 daily partitions, and divert any event whose `auction_time` is older to manual review, because its duplicate may already be dropped. At 4×10⁹ rows of about 150 bytes, that is 600 GB per day and 4.2 TB for 7 days before indexes, spread over shards. Charging only CPM impressions and CPC clicks makes the real figure lower.
- **Invalid traffic** (bots, click floods across many auctions) is not a duplicate problem. Filter the obvious cases before billing, and record later findings as append-only credits, never by editing charges.
- **Reconciliation.** A daily job recomputes totals from the archived raw events, using the same rules, and compares them with the ledger. It catches bugs that idempotency cannot, such as a consumer that dropped events.

The reporting store (for example ClickHouse, section 03 chapter 11) is not the billing source. Its merge-time deduplication is eventual, so dashboard numbers are labelled provisional.

### The auction: comparing CPM with CPC

Rank every candidate by **eCPM**, the expected revenue per thousand impressions. For CPM it is the bid. For CPC it is bid × predicted click probability × 1,000.

| Ad | Bid | Predicted CTR | eCPM |
|---|---|---|---|
| A | $2.00 per click | 1% | $20 |
| B | $15.00 per thousand | n/a | $15 |
| C | $0.50 per click | 2% | $10 |

A wins. With a second-price rule it pays just enough to beat B: $15 / (0.01 × 1,000) = $1.50 per click, never more than its bid, and subject to a floor price. This is for a single slot. With several slots, the generalized second-price auction does not make truthful bidding the best strategy, and first-price auctions are a common alternative that is simpler to explain but pushes bidders to shade their bids.

The model is now part of billing and pacing: if predicted CTR is twice the real one, CPC ads win too often and their holds are too large. Monitor predicted against observed clicks per model version, and roll models out gradually (section 05 chapter 9).

## Failure modes

| What fails | Behaviour | Why acceptable |
|---|---|---|
| Feature store slow | Contextual-only model | Lower relevance, ads still serve |
| Redis budget shard down | Campaigns with plenty of budget left (per the last pacer update) serve at a reduced rate without holds, and only while the billing watermark is fresh. Campaigns near their cap stop | Over-delivery is limited and never billed |
| Redis failover loses holds | Some money is reserved twice | Ledger cap protects the advertiser |
| Pacer down | Servers keep the last probability, then lower it after a timeout | Under-delivery is safer than a flat-out spend |
| Config deltas stall | A lagging server fails its health check and leaves rotation. If too many fail, the load balancer fails open: keep serving, honour the separately delivered kill list, alert | Avoids turning a stale index into a full outage |
| Kafka unavailable to a collector | Spool to local disk, redirect the click anyway, forward later. The watermark stops advancing, so holds are kept and the pacer slows down | The user is not blocked and budgets are not reserved twice. Events on a lost disk are lost revenue |
| Billing consumer crashes | Batch is redelivered | The unique key absorbs it |
| Ledger shard down | Consumers stop and lag grows. Their watermark freezes, so holds are not released, campaigns near their cap stop and the pacer lowers participation | Events wait in the log. Retention must exceed the worst outage |
| Unparseable event, or one older than the retained partitions | Dead letter topic or manual review, with alert (section 02 chapter 4). The watermark advances past it | Other campaigns are not stalled. Its hold can be released before it is billed, which risks over-delivery until it is replayed, and an event never billed is lost revenue |
| One collector dead or cut off from Kafka | The watermark stops on every partition, so no holds are released and the pacer slows all campaigns. Alert, then restart it, or take it out of the load balancer and remove it from the registry | Under-delivery until someone acts, never over-billing |

## Rejected options

| Option | Why not here | When it would be right |
|---|---|---|
| Strongly consistent budget check against the ledger per request | Hot row and added latency on every request | Few requests with large value each |
| Per-server budget leases instead of central holds | Small budgets fragment across 80 servers and unused leases strand money | Very large budgets, or a Redis call that does not fit the latency budget |
| Deduplicate only in the collector with Redis `SET NX` | Marking an event seen before it is durably queued loses it on a crash | As a best-effort volume filter that fails open, after the durable append |
| Stream processor state as the only deduplication for billing | Correctness then depends on checkpoint and sink configuration and on state retention | Reporting, or with a transactional sink whose guarantees you have tested |
| Bill from the reporting store | Deduplication is eventual and rows can be rewritten | Never for invoices |

## Common Interview Questions

- Why can over-delivery not be zero, and which of pacing, holds and the ledger cap is an actual guarantee?
- A click URL is delivered three times, and the billing consumer crashes after committing. What is billed, and why?
- The ledger is down for an hour. What happens to holds, delivery and invoices?
- An advertiser halves the daily budget at noon. Which stores change, in what order, and what is still owed?
- How do you rank a CPC ad against a CPM ad, and what breaks if the click model is off by a factor of two?

## Staff-level Follow-ups

- **External bidders (real-time bidding).** Fan out in parallel with a per-bidder deadline, drop late bids, circuit-break slow bidders, and meter their spend separately.
- **Frequency capping** ("show a user this ad at most three times a day"). A per-user counter in the feature store, incremented when the ad is served. It is approximate across regions.
- **Multiple regions.** Give each region a share of each daily budget, held and capped regionally, and rebalance periodically. The sum of the regional caps must never exceed the campaign cap, so move budget only by first reducing the donor.
- **Prepaid accounts.** Add an account balance check, which spans campaigns and therefore shards. Holds and a periodic, conservative allocation per shard work the same way.
- **Conversions billed days later.** The deduplication window, token expiry and budget attribution all have to grow.

## Common Mistakes

- Promising that a budget is never exceeded in delivery, without saying what happens to ads already served.
- Checking the remaining budget and then decrementing it in two separate steps.
- Marking a click as processed before the charge is committed.
- Using arrival time for the budget day, so late events move money between days.
- Ranking CPC bids against CPM bids without a click probability.
- Treating dashboard counts as invoice amounts.
- Designing the event pipeline in detail and never stating the serving latency budget.

## Red Flags

- Holds that expire on a timer while the events they cover are still waiting to be billed.
- Every ad server ejecting itself when configuration lags, so a stalled source takes down all serving.
- Rebuilding the budget counters without regard to the surviving holds: resetting `held` to zero drives it negative later, and discarding the holds reserves the same money twice.
- "The budget is in Redis" with no answer for how a cap change or a new campaign reaches it.

## Key Takeaways

- Split the system by guarantee: serving is fast and tolerates staleness, billing is slower and transactional.
- Pacing shapes delivery, holds limit what is in flight, and the ledger cap protects the invoice. Only the last is a guarantee.
- Release holds as billing catches up, not as the clock advances.
- Delivery is at-least-once. The charge insert and the spend update share a transaction, keyed by identifiers fixed at auction time.
- Keep the serving path in memory, and push configuration to it with a bounded and monitored lag.
- Name over-delivery as a cost you measure, not a bug you claim to have removed.
