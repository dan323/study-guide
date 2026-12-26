# Design a Notification System

## Prompt

"Design the system that sends notifications to our users."

## Try it first

Take 45 minutes before reading on. Work out:

- Which questions change the design, and what you assume if nobody answers.
- Peak send rate per channel, and which external limit you hit first.
- How a one-time login code still arrives quickly while a campaign to every
  user is running.
- What you do when a provider call times out and you don't know whether the
  message was sent.
- How a message scheduled for tomorrow survives restarts, and whose
  preferences apply to it: today's or tomorrow's.

## Requirements

| Question | If the answer is A | If the answer is B | Assumed here |
|---|---|---|---|
| Which channels? | One channel: one adapter, one limit | Several: per-channel queues, limits and failure policy | Push, email, SMS |
| Which message classes? | Only marketing: throughput matters, latency doesn't | Login codes too: priority isolation is a core requirement | Security, transactional, marketing |
| What does "delivered" mean? | Handed to the provider | Seen on the device: needs client acknowledgments | Accepted by the provider, plus delivery callbacks where offered |
| Are duplicates acceptable? | Yes: retry anything | No: some messages may be lost instead | Decided per class (see deep dive) |
| Ordering? | None required | Per user: serialize sends per user | None |
| Scheduled sends? | Immediate only: queues suffice | Days ahead: a durable, queryable schedule | Yes, including the user's local time |
| Who sends? | One service | Many internal producers: authentication, quotas, idempotency | Many |

Targets: security messages handed to the provider within 5 seconds at p99,
transactional within 1 minute, marketing within a few hours. Users can opt out
per category and channel, except for security messages.

"Accepted by the provider" is the honest boundary. A push service, mail server
or mobile carrier can still delay or drop the message afterwards.

## Estimation

Assumptions: 50 million registered users, 10 million daily active, 1.5 push
devices per user. Per day: 50 million device pushes (5 per active user),
10 million emails, 500,000 SMS. A campaign can target every user.

Average load:

- Total: 60.5 million / 86,400 = about **700 sends/s**.
- Email: 10 million / 86,400 = about 116/s, about 350/s at a 3x peak.
- SMS: 500,000 / 86,400 = about 6/s, about 60/s at a 10x peak.

A push campaign to everyone is 50 million x 1.5 = **75 million sends**. Over
one hour that is about 20,800/s, 30 times the average.

Provider limits (check the current values and your contract):

- FCM's default quota is 600,000 messages per minute per project, which is
  10,000/s. If 60% of devices go through FCM, that is 45 million messages,
  so at least 4,500 s = **75 minutes**. A one-hour campaign is impossible at
  the default quota. We assume a 2-hour window: 75 million / 7,200 = about
  10,400/s, of which FCM takes 6,250/s and leaves 3,750/s for everything else.
- Email: assume a contracted 1,000/s.
- SMS: assume 100 messages/s per provider account.

Concurrency, by Little's law with an assumed 200 ms provider call:
10,400 x 0.2 = about 2,100 requests in flight. That needs connection reuse and
non-blocking I/O, not a very large fleet.

Storage: 60.5 million delivery records a day x 1 KB (assumed) = about 60 GB a
day. With 30 days retained and three copies, about 1.8 TB x 3 = 5.4 TB.

Database writes: each send needs at least three row writes (create, claim,
record result), so the campaign is about 31,000 row writes/s. We assume one
relational primary is comfortable at about 10,000/s for this workload.

## API and data model

Producers call:

```
POST   /v1/notifications                          Idempotency-Key header, returns 202
GET    /v1/users/{user_id}/notifications/{id}     status per channel and device
DELETE /v1/users/{user_id}/notifications/{id}     cancel what has not been sent
POST   /v1/campaigns                              audience, template, window
PUT    /v1/users/{user_id}/preferences
```

```json
{
  "user_id": 42,
  "category": "order_update",
  "channels": ["push", "email"],
  "template": "order_shipped",
  "params": { "order_id": "A1001" },
  "send_at": "2027-01-15T09:00:00Z",
  "expires_at": "2027-01-15T21:00:00Z"
}
```

The producer names a category, not a priority. The server maps category to
priority, opt-out rules and resend policy, so a producer cannot promote its
marketing to the urgent lane.

PostgreSQL schema:

```sql
CREATE TABLE notification (
  user_id         bigint      NOT NULL,
  notification_id uuid        NOT NULL,
  producer_id     text        NOT NULL,
  idempotency_key text        NOT NULL,
  request_hash    bytea       NOT NULL,
  category        text        NOT NULL,
  payload         jsonb       NOT NULL,
  state           text        NOT NULL
    CHECK (state IN ('scheduled','accepted','planned','cancelled','expired')),
  send_at         timestamptz NOT NULL,
  expires_at      timestamptz NOT NULL,
  republish_at    timestamptz NOT NULL,
  PRIMARY KEY (user_id, notification_id),
  UNIQUE (user_id, producer_id, idempotency_key)
);

CREATE TABLE delivery (
  user_id             bigint      NOT NULL,
  delivery_id         uuid        NOT NULL,
  notification_id     uuid        NOT NULL,
  channel             text        NOT NULL CHECK (channel IN ('push','email','sms')),
  target_id           text        NOT NULL,
  priority            text        NOT NULL CHECK (priority IN ('critical','normal','bulk')),
  resend_if_unknown   boolean     NOT NULL,
  state               text        NOT NULL CHECK (state IN
    ('pending','sending','accepted','failed','unknown','suppressed','cancelled','expired')),
  not_before          timestamptz NOT NULL,
  expires_at          timestamptz NOT NULL,
  republish_at        timestamptz NOT NULL,
  lease_token         uuid,
  lease_until         timestamptz,
  attempt_count       int         NOT NULL DEFAULT 0,
  provider            text,
  provider_message_id text,
  PRIMARY KEY (user_id, delivery_id),
  UNIQUE (user_id, notification_id, channel, target_id),
  FOREIGN KEY (user_id, notification_id)
    REFERENCES notification (user_id, notification_id)
);

CREATE INDEX notification_due ON notification (send_at) WHERE state = 'scheduled';
CREATE INDEX notification_stuck ON notification (republish_at) WHERE state = 'accepted';
CREATE INDEX delivery_stuck ON delivery (republish_at) WHERE state = 'pending';
CREATE INDEX delivery_leased ON delivery (lease_until) WHERE state = 'sending';
```

Beside these: `preference (user_id, category, channel, enabled)`, a per-user
timezone and quiet hours, `device (user_id, device_id, platform, token,
invalidated_at)`, and a `suppression (channel, address_hash, reason)` list for
bounced addresses and SMS stop replies. Suppression is keyed by address, not
user, because an address can be shared or reassigned.

Accepting a request is one insert, so two concurrent retries cannot both win:

```sql
INSERT INTO notification (user_id, notification_id, producer_id, idempotency_key,
    request_hash, category, payload, state, send_at, expires_at, republish_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, now())
ON CONFLICT (user_id, producer_id, idempotency_key) DO NOTHING
RETURNING notification_id;
```

`$8` is `scheduled` for a future `send_at`, otherwise `accepted`. If no row
comes back, read the existing one: same request hash returns the original ID,
a different hash returns 409. Deduplication lasts as long as the row is kept.

## Baseline design

An API writes the notification, a queue carries its ID, a planner applies
preferences and creates one delivery row per channel and device, and workers
call the providers.

<a id="fig-cs-notify-baseline"></a>
**Figure 10.9.1: baseline pipeline from producer to provider**

```mermaid
flowchart LR
    P["Producers"] --> API["Notification API"]
    API --> DB["PostgreSQL<br/>notification and delivery"]
    DB -->|"relay publishes IDs"| Q["Queue"]
    Q --> PL["Planner<br/>preferences, devices, templates"]
    PL --> DB
    Q --> W["Send workers"]
    W --> DB
    W --> PUSH["Push services"]
    W --> MAIL["Email provider"]
    W --> SMS["SMS provider"]
```

The notification row doubles as a transactional outbox (section 02 chapter 5):
it commits first, and a relay publishes it. A sweeper republishes any
`accepted` notification or `pending` delivery whose `republish_at` has passed,
then pushes that time forward. A lost queue message therefore delays a send
rather than losing it. A queue message delivered twice is handled by the
atomic claim in the deep dive. `republish_at` is never set earlier than
`not_before`, and the sweeper marks `pending` rows past `expires_at` as
`expired` instead of republishing them.

The planner locks the notification row (`SELECT ... FOR UPDATE`), checks it is
still `accepted`, inserts deliveries with `ON CONFLICT DO NOTHING` and marks it
`planned`, all in one transaction. It publishes delivery IDs after commit, and
the sweeper covers a crash in between.

## Stress it

### Round 1: a campaign buries the login codes

With one FIFO queue, a campaign enqueues 75 million sends. At 10,000/s the
backlog takes up to 7,500 s, about **2 hours**. A login code queued behind it
misses a 5-second target by three orders of magnitude and has usually expired
on arrival.

**Fix: isolate by channel and priority.** Separate queues and separate worker
pools for each combination, so a slow email provider cannot occupy push
workers and bulk cannot occupy critical ones. This is the bulkhead of section
05 chapter 7.

Separate queues are not enough, because all lanes share each provider's quota.
Give bulk its own cap below the provider limit. A bulk send takes a token from
both the bulk bucket and the provider bucket, atomically. Critical and normal
take only from the provider bucket. For email, a 1,000/s limit with bulk capped
at 600/s leaves 400/s, above the 350/s peak estimated for other mail.

<a id="fig-cs-notify-priority"></a>
**Figure 10.9.2: separate lanes per priority, with bulk capped below the provider limit**

```mermaid
flowchart LR
    PL["Planner"] --> C["critical queue"]
    PL --> N["normal queue"]
    PL --> B["bulk queue"]
    C --> CW["critical workers"]
    N --> NW["normal workers"]
    B --> BW["bulk workers"]
    BW --> BB["bulk bucket<br/>600 per second"]
    BB --> G["provider bucket<br/>1000 per second"]
    CW --> G
    NW --> G
    G --> E["Email provider"]
```

The campaign expander also paces itself. It walks the audience in batches,
keeps a cursor, and creates rows at the send rate (50 million users / 7,200 s
= about 6,900 users/s) instead of materializing 75 million rows up front. It
inserts with the campaign ID as idempotency key, so restarting from an old
cursor creates no second notification for the same user.

**Cost:** more queues and pools to operate, idle critical capacity, and a
10 million email campaign at 600/s takes 16,700 s, about 4.6 hours.

### Round 2: the database becomes the limit

The campaign's 31,000 row writes/s is three times our assumed primary budget.

**Fix: shard by `user_id`** (section 01 chapter 8). Eight shards carry about
3,900 writes/s each if users spread evenly. Each user's notifications,
deliveries and preferences sit on one shard, so planning and deduplication stay
single-shard transactions. Queue messages carry `user_id` to route the worker.

**Cost:** sweepers and schedulers run per shard, campaign progress is an
aggregate across shards, and the suppression list needs its own store. Provider
callbacks must find the shard: attach `user_id` and `delivery_id` as custom
metadata where the provider echoes it, otherwise keep a lookup table keyed by
provider and message ID.

### Round 3: providers throttle and fail

A provider answers 429, slows down, or stops responding.

**Rate limits.** Enforce them before calling, with a shared token bucket per
provider account (section 05 chapter 6). On 429, honour `Retry-After`. FCM's
guidance is to wait 60 seconds if the header is absent.

**Retries.** Use exponential backoff with jitter, stored as `not_before` with
state back to `pending`, not a sleeping worker. Stop at `expires_at`. Permanent
errors (invalid number, unregistered device token) go to `failed` without
retry, and the token or address is invalidated. Unparseable queue messages go
to a dead letter queue (section 02 chapter 4).

**Failover.** A circuit breaker per provider (section 05 chapter 7) stops
traffic to a failing one. SMS and email can switch to a secondary. Push cannot
switch arbitrarily: a device token belongs to a particular push service and
application registration, so during an outage push waits, expires, or falls
back to another channel where the category and preferences allow it.

<a id="fig-cs-notify-failover"></a>
**Figure 10.9.3: what to do with a failed send depends on whether it may have been accepted**

```mermaid
flowchart TD
    S["Send to primary"] --> R{"Outcome"}
    R -->|"accepted"| OK["Record accepted"]
    R -->|"permanent error"| F["Record failed"]
    R -->|"definitely not accepted"| RT["Retry later or<br/>use secondary"]
    R -->|"unknown, such as a timeout"| U{"Resend if unknown?"}
    U -->|"yes"| RS["Resend, accept a<br/>possible duplicate"]
    U -->|"no"| K["Record unknown,<br/>wait for a callback"]
```

"Definitely not accepted" means the request never left (connection refused) or
the provider explicitly rejected it (429). Treat timeouts and unexplained 5xx
responses as unknown unless the provider documents otherwise.

**Cost:** a secondary you never use is likely to fail when needed. Send it a
small steady share, such as 5%. This also matters for email, where a new
sending IP or domain has no reputation and a sudden surge can be throttled.

## Deep dive

### Duplicate suppression

Three different duplicates need three different defences:

| Duplicate | Defence |
|---|---|
| Producer retries the API call | Unique `(user_id, producer_id, idempotency_key)` |
| Queue redelivers, or planner runs twice | Unique delivery key, then an atomic claim |
| Worker sends, then loses the response or crashes | No general defence unless the provider deduplicates |

The claim is a single conditional update:

```sql
UPDATE delivery
SET state = 'sending', lease_token = $3,
    lease_until = now() + interval '60 seconds',
    attempt_count = attempt_count + 1
WHERE user_id = $1 AND delivery_id = $2
  AND state = 'pending'
  AND not_before <= now() AND expires_at > now()
RETURNING channel, target_id, attempt_count;
```

No row means someone else has it, or it is finished, early or expired. The
result is recorded only by the lease holder:

```sql
UPDATE delivery
SET state = 'accepted', provider = $4, provider_message_id = $5
WHERE user_id = $1 AND delivery_id = $2
  AND lease_token = $3 AND state = 'sending';
```

The provider call timeout must be well below the lease. The lease token protects
our row, not the provider: a worker paused past its lease can still send.

`sending` is a recoverable state, never a "done" marker written ahead of the
effect. When a lease expires the outcome is unknown, and the sweeper applies the
stored policy:

```sql
UPDATE delivery
SET state = CASE WHEN resend_if_unknown THEN 'pending' ELSE 'unknown' END,
    lease_token = NULL, lease_until = NULL, republish_at = now()
WHERE state = 'sending' AND lease_until < now();
```

The worker applies the same policy when it sees a timeout itself. In both
paths, a row that has reached its attempt limit is not resent.

<a id="fig-cs-notify-states"></a>
**Figure 10.9.4: delivery state machine**

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> sending: atomic claim
    sending --> suppressed: opted out or suppressed
    pending --> cancelled: producer cancels
    pending --> expired: past expiry
    sending --> accepted: provider accepts
    sending --> failed: permanent error
    sending --> pending: safe to retry
    sending --> unknown: ambiguous and no resend
    unknown --> accepted: delivery callback
    accepted --> [*]
```

The policy per class:

- **Login code: resend.** A second copy of the same code is harmless, a missing
  code locks the user out. Resend the same code, don't generate a new one.
- **Transactional: resend**, with a bounded attempt count.
- **Marketing: don't resend.** A missed promotion costs less than a double one.

Some providers help. Pass `delivery_id` as the provider's idempotency key if it
has one, and check how long it remembers keys. For push, set APNs
`apns-collapse-id` (at most 64 bytes) or an Android notification tag to the
notification ID, so a repeat tends to replace the earlier one on screen. That
hides many duplicates but is not a delivery guarantee.

### Scheduled sends, preferences and quiet hours

A queue delay is a poor schedule: it is hard to query, cancel or change, and
many brokers cap it. Keep the schedule in the database. Each shard's scheduler
takes due rows:

```sql
WITH due AS (
  SELECT user_id, notification_id FROM notification
  WHERE state = 'scheduled' AND send_at <= now()
  ORDER BY send_at
  LIMIT 500
  FOR UPDATE SKIP LOCKED
)
UPDATE notification n
SET state = 'accepted', republish_at = now()
FROM due
WHERE n.user_id = due.user_id AND n.notification_id = due.notification_id
RETURNING n.user_id, n.notification_id;
```

`SKIP LOCKED` lets several schedulers take different rows without waiting on
each other. If one crashes after commit, the sweeper republishes.

<a id="fig-cs-notify-scheduled"></a>
**Figure 10.9.5: a scheduled send is planned when due and checked again before sending**

```mermaid
sequenceDiagram
    participant S as Scheduler
    participant D as Database
    participant Q as Queue
    participant P as Planner
    participant W as Worker
    S->>D: move due rows to accepted
    S->>Q: publish notification ID
    Q->>P: deliver ID
    P->>D: read preferences and devices, insert deliveries
    P->>Q: publish delivery IDs
    Q->>W: deliver ID
    W->>D: claim delivery
    W->>D: recheck opt-out and suppression
    W->>W: call provider or mark suppressed
```

- **Preferences apply at send time.** A user who opts out after scheduling must
  not receive it. The planner filters, and the worker checks again because a
  bulk delivery can wait hours. An opt-out that arrives during the provider
  call is too late for that message.
- **Quiet hours** move `not_before` to the end of the window for non-critical
  messages. If that is past `expires_at`, the delivery expires.
- **Local time.** "09:00 for each user" becomes one UTC `send_at` per user,
  computed from a named timezone, not a fixed offset. Define what happens to
  times that daylight saving skips or repeats. For schedules months ahead,
  store local time and zone and recompute, because timezone rules change.
- **Spikes.** Everyone picks 09:00. Spread non-urgent sends with a random
  offset over several minutes. The rate caps bound the damage anyway.
- **Cancellation** locks the notification row, marks it `cancelled` and cancels
  its `pending` deliveries. A delivery already `sending` cannot be recalled, so
  the API reports what was and was not stopped.

Marketing email also needs one-click unsubscribe (RFC 8058 headers) and
prompt suppression. Large mailbox providers require this of bulk senders.

## Failure modes

| What fails | Effect | Response |
|---|---|---|
| API instance dies after commit, before replying | Producer retries | Idempotency key returns the original ID |
| Queue unavailable | Sends stall, requests still accepted | Relay and sweeper publish after recovery. Alert on oldest pending age |
| Planner crashes mid-plan | Transaction rolls back | Redelivery or sweeper replans |
| Worker crashes mid-send | Lease expires | Resend or `unknown` by policy |
| One database shard down | Its users get nothing new | Replica failover. Asynchronous replication can lose recent state, causing lost or repeated sends |
| Rate limiter store down | No shared budget | Each worker falls back to a conservative static share |
| Preference lookup fails | Unknown consent | Retry. Hold marketing. Send security messages, which have no opt-out |
| Provider outage | Lane backs up | Breaker opens, fail over or wait, expire stale messages |
| Bad template or producer loop | Mass wrong messages | Per-producer and per-user rate caps, campaign pause switch, staged rollout to a small share first |
| Recovery after a long outage | Huge stale backlog | Expiry drops dead messages, rate caps pace the rest |

Watch, per channel and priority: age of the oldest pending delivery, time from
request to provider acceptance, rate of `unknown` and `failed`, bounce and
complaint rates, and breaker state.

## Rejected options

- **Call providers synchronously in the API request.** Provider latency becomes
  producer latency and outages propagate. Right for a single low-volume service
  whose user can simply press "send again".
- **One queue with message priorities.** Lanes still share workers, and strict
  priority can starve bulk. Right at low volume with one provider and relaxed
  latency targets.
- **A log such as Kafka as the only store.** Good for throughput and replay,
  poor for "cancel this one" or "send at 09:00 next Tuesday". Right for
  immediate, fire-and-forget event notifications.
- **Deduplicate with a cache key set before sending.** A crash after setting it
  silently drops the message. Right only if losing messages is acceptable and
  documented, and then it is deliberate at-most-once.
- **Buy a hosted notification platform.** Often the right answer. Build when
  volume pricing, data residency or custom priority rules justify operating it.

## Follow-ups

- **Login codes must survive a provider outage.** Two SMS providers both
  carrying live traffic, a voice or app-based alternative, and a code that stays
  valid across resends.
- **Campaign in 30 minutes.** 75 million / 1,800 s = about 42,000/s. Needs
  higher quotas agreed in advance, more shards and a pre-built audience. FCM
  alone would need 25,000/s for its 45 million.
- **Per-user frequency cap, such as three marketing messages a day.** A counter
  row on the user's shard, incremented conditionally in the planning
  transaction.
- **Digests.** Hold events per user and render one message at the window's end,
  which adds a state before planning.
- **Ordering per user.** Partition the queue by `user_id` and send one at a
  time per user. Retries then block that user, and devices may still receive
  pushes out of order, so put a sequence or timestamp in the payload.
- **Multiple regions.** Give each user a home region that owns their rows.
  Failover needs a rule for in-flight sends, which are unknown.

## Common Mistakes

- One queue for everything, so a campaign delays login codes.
- Separate queues but a shared, unreserved provider quota.
- Claiming that the system delivers each notification exactly once.
- Marking a message "sent" before calling the provider, with no way to recover.
- Read-then-write duplicate checks that two workers can both pass.
- Treating a timeout as a failure and resending everything to a second provider.
- Applying preferences only when the message was scheduled.
- Ignoring provider quotas when promising a campaign window.
- Retrying invalid tokens and bounced addresses forever.

## Key Takeaways

- The hard limits are usually external: provider quotas set the campaign
  window, whatever your own fleet can do.
- Priority isolation needs separate queues, separate workers and a reserved
  share of each provider's quota.
- Deduplicate at each boundary you control with unique keys and atomic claims.
  At the provider boundary a timeout leaves the outcome unknown, so choose per
  message class between a possible duplicate and a possible loss.
- Failover is safe for rejected requests and risky for ambiguous ones.
- Schedules belong in a database. Preferences are evaluated when sending.
