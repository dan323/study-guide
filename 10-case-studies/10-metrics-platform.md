# Design a Metrics Platform

## Prompt

"We want one place where all our teams send their metrics, look at graphs, and get alerted. Design it."

## Try it first

Spend 45 minutes on these before reading on:

- What is the unit of load: requests, samples, or series?
- What happens when one team adds a label with a million values?
- Where does a sample live one minute, one day, and one year after it arrives?
- How can a 30-day graph load in seconds?
- What should an alert do when its query cannot be answered?

## Requirements

| Question | How the answer changes the design | Assumed here |
|---|---|---|
| Who sends data? One organization or many tenants? | Many tenants need isolation, quotas, and fair queries | 1,000 internal tenants |
| Numeric time series only? | Logs and traces need different storage | Metrics only |
| Is every sample needed, as for billing? | Billing needs an auditable event log, not a metrics store | No, small gaps are tolerable but must be visible |
| How many active series, how often sampled? | Sets ingester memory and write rate | 200 million, every 15 s, largest tenant 20 million |
| How long is data kept, at what resolution? | Sets storage tiers and downsampling | Raw 15 days, 5-minute 90 days, 1-hour 13 months |
| How fresh must queries and alerts be? | Decides whether recent data must be served from memory | A sample is queryable within seconds, alerts run every 60 s |
| What matters more in a failure, writes or queries? | Decides what to shed first | Ingestion, then alerting, then dashboards |
| Single region? | Multi-region changes where alerts run | One region, three zones |

Out of scope: the collection agent's internals, dashboard UI, anomaly detection.

## Estimation

All figures assume every series is alive all day and samples arrive evenly. Series churn (new Pods replacing old ones) makes the number of distinct series per day higher than the active count.

**Write rate.** 200,000,000 series / 15 s ≈ 13.3 million samples/s. Scrape traffic has little daily peak, so allow 1.5x for catch-up after outages and for rollouts: 20 million samples/s.

**Raw storage.** 13.3 million × 86,400 ≈ 1.15 trillion samples/day. At 16 bytes (8-byte timestamp, 8-byte float) that is 18.4 TB/day. With time-series compression, assume 1.5 bytes per sample (section 08 chapter 4 gives "a byte or two" for Prometheus): **1.7 TB/day**, or about 26 TB for 15 days. Index size is extra.

**Downsampled storage.** Each rollup window keeps 7 values (see the deep dive), assumed to compress to 1.5 bytes each.

| Tier | Points per series per day | Per day | Retained |
|---|---|---|---|
| Raw (15 s) | 5,760 | 1.7 TB | 15 days ≈ 26 TB |
| 5-minute | 288 × 7 = 2,016 | 200M × 2,016 × 1.5 B ≈ 605 GB | 90 days ≈ 54 TB |
| 1-hour | 24 × 7 = 168 | 200M × 168 × 1.5 B ≈ 50 GB | 395 days ≈ 20 TB |

The 5-minute tier is only about 2.9 times smaller than raw per day (20 samples become 7). Its main purpose is to make long queries read less, not to save space.

**Memory.** Assume 8 KB of memory per active series, covering labels, index entries, and the chunk being filled. With three replicas: 200M × 3 × 8 KB = **4.8 TB of RAM**. At 1.5 million series per ingester, that is 400 ingesters. Series count, not sample rate, sizes this fleet.

**Rule load.** 1,000 tenants × 500 rules = 500,000 rules, each every 60 s ≈ 8,300 evaluations/s. If a rule reads 100 series over 5 minutes (20 samples each), that is about 17 million samples/s read, more than the average write rate. Alerting is a first-class query load.

## API and data model

The gateway authenticates the caller and sets the tenant ID. A tenant ID supplied by the client is discarded.

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/write` | Batch of samples (compressed binary in practice, shown as JSON) |
| `GET /api/v1/query_range?query=&start=&end=&step=` | Graphs |
| `PUT /api/v1/rules/{group}` | Alert and recording rules |

<a id="fig-cs-metrics-write-request"></a>
**Example 10.10.1: JSON, a write request**

```json
{
  "series": [
    {
      "labels": { "__name__": "http_requests_total", "service": "checkout", "status": "200" },
      "samples": [ { "t": 1767225600000, "v": 1027 }, { "t": 1767225615000, "v": 1042 } ]
    }
  ]
}
```

A series is identified by the tenant plus the full sorted label set. Timestamps are assigned when the value is collected, so a retried batch carries the same points: an identical (series, timestamp, value) is ignored, and a different value for an existing timestamp is rejected. Samples more than one hour late are rejected.

<a id="fig-cs-metrics-limit-response"></a>
**Example 10.10.2: JSON, response when a tenant is over its series limit**

```json
{
  "error": "active_series_limit",
  "limit": 20000000,
  "accepted_samples": 1840,
  "rejected_samples": 160,
  "retryable": false
}
```

This returns a 4xx status, such as 400, so the client does not resend data that will be rejected again. Rate limiting returns 429 with `Retry-After`.

<a id="fig-cs-metrics-tenant-limits"></a>
**Example 10.10.3: YAML, per-tenant limits**

```yaml
tenant: team-checkout
limits:
  max_active_series: 2000000
  max_new_series_per_minute: 100000
  max_samples_per_second: 200000
  max_labels_per_series: 30
  max_label_value_bytes: 2048
  max_series_per_query: 100000
  max_concurrent_queries: 20
```

<a id="fig-cs-metrics-rule-group"></a>
**Example 10.10.4: YAML, an alert rule group**

```yaml
name: checkout
interval: 60s
rules:
  - alert: CheckoutErrorsHigh
    expr: |
      sum by (service) (rate(http_requests_total{service="checkout",status=~"5.."}[5m]))
      / sum by (service) (rate(http_requests_total{service="checkout"}[5m])) > 0.05
    for: 5m
    labels:
      severity: page
```

Storage is organized per tenant and per time block. A block holds compressed **chunks** (runs of samples for one series) and an **inverted index** from each `label=value` pair to the series that have it. A query intersects those lists, then reads only the matching chunks.

## Baseline design

One server receives samples, keeps recent ones in memory backed by a write-ahead log (WAL), flushes immutable blocks to local disk, answers queries, and evaluates rules. This is essentially a single Prometheus-style server (section 08 chapter 4), and it is the right answer for a few million series.

<a id="fig-cs-metrics-baseline"></a>
**Figure 10.10.1: the baseline is one node that ingests, stores, queries, and alerts**

```mermaid
flowchart LR
    Agents["Agents"] -->|"samples"| Node["Metrics server"]
    Node --> WAL["WAL and recent data in memory"]
    WAL --> Disk["Immutable blocks on local disk"]
    UI["Dashboards"] -->|"queries"| Node
    Node -->|"firing alerts"| Notify["Notifier"]
```

The write path is the log-structured pattern of section 03 chapter 4: append, buffer in memory, flush sorted immutable files, merge later.

## Stress it

### Round 1: the series do not fit on one node

A node with 64 GB free for series holds about 64 GB / 8 KB = 8 million. We need 200 million, 25 times more, before replication.

**Fix.** Add stateless **distributors** that validate each batch and hash `(tenant, all labels)` onto a consistent-hashing ring of **ingesters** (section 01 chapter 8). Each series is written to 3 ingesters in different zones, and succeeds when 2 acknowledge (section 01 chapter 7). An acknowledgment means the ingester appended to its WAL and memory. If the WAL is synced to disk periodically, a simultaneous power loss on the replicas can still lose the last moments.

Hashing by tenant alone would put a 20-million-series tenant on one node. Hashing by metric name creates hot spots on popular metrics.

**Cost.** A query does not know which ingesters hold its matching series, so it asks all ingesters that the tenant may use, needs answers from enough of them to cover 2 of every series' 3 replicas, then merges and removes duplicates by (series, timestamp). Three copies triple memory. The 2-of-3 rule is not linearizability: a write that reached only one replica is reported as failed but may still show up in a query.

### Round 2: one tenant explodes cardinality

A release adds `request_id` as a label on a service handling 20,000 requests/s. That is up to 1.2 million new series per minute. In 10 minutes it is 12 million series × 3 × 8 KB = 288 GB of new memory, spread over ingesters that other tenants also use. They run out of memory, restart, replay their WAL, and run out again.

**Fix, in layers.**

1. **Limits on active series and on series creation rate**, per tenant and optionally per metric name. Existing series keep flowing and only new ones are refused.
2. **Enforced at the ingester**, which is what knows whether a series is new. The check and the insert happen under one per-tenant lock, so two concurrent requests cannot both take the last slot.
3. **Shuffle sharding**: each tenant writes to its own subset of ingesters, so an explosion reaches only that subset.

The largest tenant needs at least 20M × 3 / 1.5M = 40 ingesters. Give it 80, and each enforces a local share of 20M × 3 / 80 = 750,000. Coordinating a global counter on every new series would add a dependency to the write path.

<a id="fig-cs-metrics-admission"></a>
**Figure 10.10.2: admission separates rate limits at the distributor from series limits at the ingester**

```mermaid
flowchart TD
    Batch["Write batch"] --> Rate{"Within tenant<br/>sample rate?"}
    Rate -->|"no"| R429["429, retry later"]
    Rate -->|"yes"| Route["Hash each series to 3 ingesters"]
    Route --> Known{"Series already<br/>active?"}
    Known -->|"yes"| Append["Append sample"]
    Known -->|"no"| Room{"Under local<br/>series limit?"}
    Room -->|"yes"| Create["Create series, append"]
    Room -->|"no"| Reject["Reject, report 4xx"]
```

**Cost.** The local share assumes series hash evenly, so a tenant can be refused slightly below or accepted slightly above its limit. Replicas can disagree about which new series got the last slots, so a series may be accepted by only one and be reported as failed. Worse, the refused series are often the ones from the new deployment, which is when the team most needs them. Alert the tenant at 80% of the limit, show the top labels by series count, and let owners drop a label at the distributor.

The sample-rate limit is a distributed rate limiter (section 05 chapter 6). Giving each distributor `limit / number of distributors` is cheap and assumes an even spread of requests.

### Round 3: memory and disk cannot hold the history

Ingesters cannot keep 15 days, let alone 13 months, and a lost local disk must not lose history.

**Fix.** Every 2 hours an ingester writes a block and uploads it to object storage, keeping it locally a while longer so queries never see a gap. A **compactor** merges blocks, removes the three-way replica duplicates, and builds the downsampled tiers. **Store gateways** serve old blocks, caching their indexes.

<a id="fig-cs-metrics-architecture"></a>
**Figure 10.10.3: write path, block storage, and the two query paths**

```mermaid
flowchart TD
    Agents["Agents"] --> GW["Auth gateway"]
    GW --> Dist["Distributors"]
    Dist -->|"3 replicas"| Ing["Ingesters<br/>WAL and recent data"]
    Ing -->|"upload blocks"| Obj["Object storage"]
    Comp["Compactor and downsampler"] <--> Obj
    Obj --> SG["Store gateways"]
    QF["Query frontend and cache"] --> Q["Queriers"]
    Q --> Ing
    Q --> SG
    Rulers["Rulers"] --> RQ["Rule queriers"]
    RQ --> Ing
    RQ --> SG
```

Publishing must survive a crash at any step. A block's metadata file is uploaded **last**, so readers ignore a block without one. The compactor publishes the merged block first, then marks the sources for deletion, then deletes them after a grace period long enough for readers to notice the new block. If it crashes in between, data exists twice, which query-time deduplication handles. It never exists zero times because of this ordering.

**Cost.** Until upload, the newest data exists only on ingester disks. Until compaction, object storage holds three copies, about 5 TB/day of raw blocks. The compactor is a new component that, if it falls behind, makes queries slower and storage larger.

### Round 4: queries and alerts compete

A dashboard asks for 10,000 series over 30 days. From raw data: 10,000 × 172,800 = 1.7 billion samples. From 5-minute data: 10,000 × 8,640 = 86 million per aggregate. From 1-hour data: 7.2 million. A few such panels refreshing every 30 s can starve rule evaluation.

**Fix.**

- The query frontend picks the coarsest tier that still gives at least one point per graph step, and data that tier's retention still covers. Recent ranges not yet downsampled come from raw.
- It splits long ranges by day, runs the pieces in parallel, and caches results older than the one-hour lateness window.
- Each tenant has query limits and its own fair queue.
- Rules use a **separate querier pool**, so dashboards cannot consume their capacity.

**Cost.** Zooming out changes what you see: an average hides a 15-second spike (graph `max` as well). Splitting multiplies load on store gateways. Two pools mean idle capacity, and both still share ingesters, so per-tenant limits remain necessary.

## Deep dive

### Compression and downsampling

**Compression** exploits regularity, as columnar stores do (section 03 chapter 11). The Gorilla paper's scheme stores:

- Timestamps as **delta of delta**. For 0, 15, 30, 45 s the deltas are all 15, their differences are 0, and each costs one bit. Jitter costs more bits.
- Values as the **XOR** with the previous value. An unchanged value costs one bit. Otherwise only the changed middle bits and a short header are stored.

The paper reports about 1.37 bytes per point on its workload. Noisy floating-point gauges compress much worse, so measure your own data before buying disks.

**Downsampling** cannot just keep an average. Each window stores `count`, `sum`, `min`, `max`, `first`, `last`, and `increase`.

- An average over a longer range is `total sum / total count`. An average of averages is wrong when counts differ.
- A counter may reset. Take samples 100, 160, 20, 80. `last - first` is -20. Reset-aware increase is 60 + 20 + 60 = 140.

With a window boundary after 160, window A has first 100, last 160, increase 60, and window B has first 20, last 80, increase 60. At the boundary, 20 is below 160, so it is a reset and contributes 20. Total: 140, matching raw. The same rule combines twelve 5-minute windows into one hour.

Limits: a counter that resets and climbs past its previous value between two samples looks like no reset, in raw data too. Rates over rollups cannot resolve anything shorter than the window. Histogram buckets are counters and follow the same rule, so quantiles are computed after summing bucket increases (section 08 chapter 2). Downsample only blocks older than the lateness window, and never expire a finer tier until the coarser block covering it is published.

### Alert evaluation

Each rule group is assigned to one ruler through the ring. The group is evaluated in order, at a timestamp slightly in the past (say 30 s) so that in-flight samples have landed.

Three answers must be kept apart: the condition is true, it is false, or **it could not be evaluated**. A timeout or a partial result must not resolve a firing alert. Record an evaluation error, keep the previous state, and alert the tenant if it persists. An empty result because the target stopped reporting is also not health, so rules on absent data and a dead man's switch are needed (section 08 chapter 7; see the repeat path below).

`for: 5m` needs state that survives a restart, or every ruler deployment resets pending alerts. Persist transitions and due repeats, not every evaluation, and write each notification in the same transaction as the state change behind it (the outbox of section 02 chapter 5).

<a id="fig-cs-metrics-alert-state"></a>
**Example 10.10.5: SQL (PostgreSQL), alert state and notification outbox**

```sql
CREATE TABLE rule_group_owner (
    tenant_id  text   NOT NULL,
    group_name text   NOT NULL,
    epoch      bigint NOT NULL,
    PRIMARY KEY (tenant_id, group_name)
);

CREATE TABLE alert_instance (
    tenant_id    text        NOT NULL,
    group_name   text        NOT NULL,
    rule_name    text        NOT NULL,
    fingerprint  text        NOT NULL,
    state        text        NOT NULL CHECK (state IN ('pending', 'firing', 'resolved')),
    active_since timestamptz NOT NULL,
    notify_seq       bigint  NOT NULL DEFAULT 0,
    last_notified_at timestamptz,
    PRIMARY KEY (tenant_id, group_name, rule_name, fingerprint)
);

CREATE TABLE notification (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dedup_key       text        NOT NULL,
    seq             bigint      NOT NULL,
    kind            text        NOT NULL CHECK (kind IN ('firing', 'resolved')),
    payload         jsonb       NOT NULL,
    attempts        integer     NOT NULL DEFAULT 0,
    next_attempt_at timestamptz NOT NULL DEFAULT now(),
    claimed_until   timestamptz,
    sent_at         timestamptz,
    failed_at       timestamptz,
    UNIQUE (dedup_key, seq)
);

CREATE INDEX notification_due ON notification (next_attempt_at, id)
    WHERE sent_at IS NULL AND failed_at IS NULL;
CREATE INDEX notification_unsent_by_key ON notification (dedup_key, id)
    WHERE sent_at IS NULL AND failed_at IS NULL;

-- Ruler, after a successful evaluation found the condition true and the
-- instance is in state 'firing'. $1-$4: instance key, $5: dedup_key,
-- $6: repeat interval, $7: payload.
-- Run in a transaction that has first passed the owner epoch check (see below).
WITH due AS (
    UPDATE alert_instance
    SET notify_seq = notify_seq + 1, last_notified_at = now()
    WHERE tenant_id = $1 AND group_name = $2
      AND rule_name = $3 AND fingerprint = $4
      AND state = 'firing'
      AND (last_notified_at IS NULL
           OR last_notified_at <= now() - $6::interval)
      AND NOT EXISTS (
          SELECT 1 FROM notification
          WHERE dedup_key = $5 AND sent_at IS NULL AND failed_at IS NULL)
    RETURNING notify_seq
)
INSERT INTO notification (dedup_key, seq, kind, payload)
SELECT $5, notify_seq, 'firing', $7::jsonb FROM due;
```

A new owner increments `epoch`. Every ruler write transaction, for transitions and repeats alike, first runs `SELECT epoch FROM rule_group_owner ... FOR SHARE` and aborts if it is not the epoch the ruler was given, so once the epoch has moved, a stalled former owner can neither overwrite state nor queue a notification. `dedup_key` combines tenant, group, rule, fingerprint (a hash of the alert's labels), and `active_since`. A new episode resets `active_since`, `notify_seq` and `last_notified_at`. Resolving moves the instance from `firing` to `resolved` and, in the same transaction, inserts one `resolved` row with the next `seq`. Updating the instance row before inserting keeps the ids for one key in commit order.

**Repeats and the dead man's switch.** A transition alone notifies once, so a firing instance is queued again every `repeat_interval`: hours for an ordinary alert, to remind, and whether that pages again is the pager's policy. The dead man's switch is a rule that is true while the platform is healthy, such as `count(count_over_time(up{job="canary"}[1m])) > 0` over a target that is always scraped, with a `repeat_interval` shorter than the rule interval, so that each successful evaluation queues a heartbeat. The `[1m]` range (four 15 s scrapes) matters: a plain `count(up{job="canary"})` keeps finding the last sample for the whole lookback window (5 minutes by default in Prometheus) after ingestion stops. With the range and the 30 s evaluation delay, heartbeats stop within about 90 s, and the watcher's wait comes on top. An outside watcher counts every `firing` arrival (a `resolved` is no sign of health), ignoring the dedup key, and pages after, say, 5 minutes without one. An evaluation error keeps the state `firing` but queues nothing. The `NOT EXISTS` stops repeats piling up behind an unsent one. This heartbeat proves one path: ingestion, query, this rule group's ruler, the state store, a sender and the way out. It says nothing about other groups or ingesters, so the independent monitor also watches each ruler's last successful evaluation.

Senders claim work atomically, and mark it sent only **after** the send succeeds. A row is not claimable while an earlier row with the same key is still waiting, including one that is backing off:

<a id="fig-cs-metrics-notification-claim"></a>
**Example 10.10.6: SQL (PostgreSQL), claiming notifications with a lease**

```sql
UPDATE notification
SET claimed_until = now() + interval '30 seconds',
    attempts = attempts + 1
WHERE id IN (
    SELECT n.id FROM notification n
    WHERE n.sent_at IS NULL AND n.failed_at IS NULL
      AND n.next_attempt_at <= now()
      AND (n.claimed_until IS NULL OR n.claimed_until < now())
      AND NOT EXISTS (
          SELECT 1 FROM notification p
          WHERE p.dedup_key = n.dedup_key AND p.id < n.id
            AND p.sent_at IS NULL AND p.failed_at IS NULL)
    ORDER BY n.next_attempt_at, n.id
    LIMIT 100
    FOR UPDATE SKIP LOCKED
)
RETURNING id, dedup_key, seq, kind, payload, attempts;

-- After a failed send. $1: id, $2: attempts as claimed,
-- $3: true if the error is permanent or attempts are used up,
-- $4: backoff delay.
UPDATE notification
SET claimed_until = NULL,
    next_attempt_at = now() + $4::interval,
    failed_at = CASE WHEN $3::boolean THEN now() END
WHERE id = $1 AND attempts = $2 AND sent_at IS NULL AND failed_at IS NULL;
```

A permanent rejection, such as a revoked pager key, sets `failed_at` at once. A timeout, a 5xx or a 429 backs off exponentially with jitter up to a cap, and the row is marked failed after a bounded number of attempts (also checked before sending, in case the send crashes the sender). Failed rows leave the queue, so they cannot fill every batch. Each one is a lost notification: alert on them through the independent monitor, not through the key that just failed. A later repeat of a still-firing alert queues a new row, but a failed `resolved` leaves the incident open until someone closes it.

<a id="fig-cs-metrics-notify"></a>
**Figure 10.10.4: a crash between sending and marking causes a resend, not a lost page**

```mermaid
sequenceDiagram
    participant R as Ruler
    participant DB as State store
    participant S as Sender
    participant P as Pager
    R->>DB: commit firing state and pending notification
    S->>DB: claim with lease
    S->>P: send with dedup key
    P-->>S: accepted
    Note over S: crashes before marking sent
    S->>DB: after restart, claim again when lease expires
    S->>P: resend with same dedup key
    S->>DB: mark sent
```

Delivery is at least once. Whether the resend pages twice depends on the pager honoring the dedup key.

Order is weaker than it looks. The claim stops a sender from starting `resolved` while the `firing` row before it is still waiting. It cannot recall a request already on the wire: a sender that stalls past its lease, or a timed-out request that the pager processes late, can deliver a `firing` after the `resolved` that another sender sent. Keep the send timeout, and the time to work through a batch, well inside the lease, and send `seq` so that a receiver can discard anything older than what it has seen for that key. With a pager that cannot do that, a rare stale page remains possible.

## Failure modes

| Failure | Effect | Response |
|---|---|---|
| Distributor | In-flight requests fail | Stateless, agents retry with backoff and jitter (section 05 chapter 7) |
| One ingester | Writes still reach 2 of 3 | Replay WAL on restart |
| Two ingesters in different zones | Series that share both lose write quorum | Agents buffer and retry, queries report partial data |
| A whole zone | Quorum holds, with no further margin for affected series | Pause rollouts, restore the zone |
| Object storage | Uploads and old queries fail | Ingesters retain blocks locally, watch disk headroom, recent queries and alerts continue |
| Compactor | Block count and query cost grow | Alert on backlog, safe to restart |
| Querier overload | Slow dashboards | Shed dashboard queries, protect the rule pool |
| Ruler | Its groups pause | Ring reassigns, state reloads, evaluations may be skipped |
| Pager rejects a notification | That alert does not reach its owner | Back off, mark failed, alert through the independent monitor |
| State store | Transitions cannot be committed, pages stop | Replicated database, dead man's switch outside the platform |
| Agent cannot reach platform | Gap in data, then a catch-up burst | Bounded agent buffer, data older than the lateness window is lost |

The platform cannot be its only monitor. Watch it with a small independent server.

## Rejected options

| Option | Why not here | What would make it right |
|---|---|---|
| General relational database with a row per sample | Index and row overhead at 13 million inserts/s | Small scale, or heavy joins with business data |
| Columnar analytics database (section 03 chapter 11) | Needs care to serve label-based queries and PromQL-style rules | Ad hoc analytics on high-cardinality events |
| Durable log between distributors and ingesters (section 02 chapter 2) | Another large system, and adds delay before data is queryable | Replay, absorbing ingest spikes, or decoupling ingester restarts from writes |
| One Prometheus per team, no central store | No global view, uneven operations | Few teams, short retention, strong isolation need |
| Stream processor evaluating alerts on arrival | A second query engine and state to keep consistent | Alerts needed within a second or two |
| Global series counter checked on each write | Latency and a shared point of failure | Exact limits are a contractual requirement and write volume is low |

## Common Interview Questions

- **Why does series count matter more than sample rate for memory?** Each active series holds labels, index entries and an open chunk, however often it is sampled.
- **Why is each series written to 3 ingesters and acknowledged by 2?** One ingester or zone can fail without stopping writes. It is not linearizability, and queries must remove duplicates.
- **Why can a downsampled tier not store only averages?** Averages cannot be combined correctly, and they lose extremes and counter resets.
- **What should an alert do when its query times out?** Keep the previous state, record the error, and never treat it as resolved.
- **Why is the notification written with the state change, and can it still arrive twice?** The shared transaction means neither is lost without the other. Sending then marking sent is at least once, so yes.
- **How do you know the alerting platform itself is working?** A heartbeat alert that an outside system expects, plus independent monitoring of the parts it does not exercise.

## Staff-level Follow-ups

- **Alerts within 5 seconds.** A 15 s scrape already exceeds it. Scrape faster for a small critical set and evaluate those rules near the source.
- **Two regions.** Ingest and alert in each region so a partition does not silence paging. Query across regions and label the result partial when one is missing.
- **Ten times the series.** Split into independent cells of tenants rather than one larger ring.
- **Seven-year retention.** Keep only 1-hour data, or selected recording-rule outputs. At the rate above, 1-hour data is about 50 GB × 2,555 days ≈ 128 TB.
- **External paying customers.** Stronger isolation, usage metering from an auditable log, and encryption keys per tenant.

## Common Mistakes

- Sizing by samples per second only and forgetting that active series drive memory.
- Saying "shard by tenant" without noticing that one tenant exceeds a node.
- Having no cardinality limit, or one that drops all of a tenant's data instead of only new series.
- Retrying a permanently rejected write or notification forever.
- Downsampling with averages only, or ignoring counter resets.
- Assuming a failed or empty query means the alert has resolved.
- Marking a notification sent before sending it.
- Monitoring the platform only with itself.

## Red Flags

- Proposing a single database or one large server for 200 million series, with no estimate of memory.
- Claiming exactly-once or strictly ordered paging from a queue and a lease.
- A dead man's switch built from a notification that is sent only when an alert changes state.
- Retrying a rejected notification forever, or dropping it with nothing that reports the loss.
- Promising exact per-tenant series limits without naming what a shared counter costs on the write path.

## Key Takeaways

- Active series size memory, sample rate sizes the write path, and rules are a heavy read load.
- Replicated ingesters serve recent data, and immutable blocks in object storage serve history.
- Per-tenant limits and shuffle sharding contain a cardinality explosion. They are approximate, and they cost the offender data.
- Downsampling needs sum, count, extremes, and reset-aware counter increase.
- Alert state and notifications need recoverable, at-least-once handling with bounded retries, and "unknown" is not "healthy".
- A dead man's switch needs a repeating notification that only a successful evaluation produces.
