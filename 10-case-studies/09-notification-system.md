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
10 million emails, 500,000 SMS. A campaign can target every user by push. Email
campaigns reach only users opted in to marketing email, assumed to be 10
million, and add to the daily figures. SMS campaigns are out of scope.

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
day. With 30 days retained and three copies, about 1.8 TB x 3 = 5.4 TB. This
excludes campaigns: one push and email campaign of the size above adds 85
million delivery records, about 85 GB, or 255 GB with three copies.

Database writes during a campaign:

- Each send needs at least three delivery row writes (create, claim, record
  result): 10,400 x 3 = about 31,200/s for push.
- Each targeted user also gets a notification row, inserted and later marked
  `planned`: 6,900 x 2 = about 13,800/s.
- An email campaign running alongside, at the 600/s set in round 1, adds
  600 x 5 = 3,000/s.
- Each claim also share-locks the parent notification row, and PostgreSQL
  writes a row lock into the row and the WAL: 10,400 + 600 = 11,000/s.

That is about **59,000 row writes/s**. We assume one relational primary is
comfortable at about 10,000/s for this workload.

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
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, now() + $11::interval)
ON CONFLICT (user_id, producer_id, idempotency_key) DO NOTHING
RETURNING notification_id;
```

`$8` is `scheduled` for a future `send_at`, otherwise `accepted`. `$11` is how
long to wait before assuming the queue message was lost. If no row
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
atomic claim in the deep dive.

Whoever publishes a row sets `republish_at` well beyond the time a healthy
message waits in that queue, say 30 seconds for urgent classes and 5 minutes
for bulk, so queued work is not published again. It is never set earlier than
`not_before`. Instead of republishing, the sweeper marks a `pending` delivery
`expired` if it is past `expires_at`, or `cancelled` if its notification was
cancelled. It runs every second, so that a short retry delay is not stretched
by the wait for the next sweep.

The planner locks the notification row (`SELECT ... FOR UPDATE`), checks it is
still `accepted`, inserts deliveries with `ON CONFLICT DO NOTHING` and marks it
`planned`, all in one transaction. If `expires_at` has passed, it marks the
notification `expired` instead and inserts no deliveries. After commit it publishes the IDs of
deliveries that are due now. The sweeper publishes the rest when their time
comes, and covers a crash in between.

## Stress it

### Round 1: a campaign buries the login codes

With one FIFO queue, a campaign enqueues 75 million sends. At 10,000/s the
backlog takes up to 7,500 s, about **2 hours**. A login code queued behind it
misses a 5-second target by three orders of magnitude and has usually expired
on arrival.

**Fix: isolate by channel and priority.** Separate queues and separate worker
pools for each combination, so a slow email provider cannot occupy push
workers and bulk cannot occupy critical ones. This is the bulkhead of section
05 chapter 7. The planner's input queue is split by priority in the same way.

Separate queues are not enough, because all lanes share each provider's quota.
Reserve part of it for critical sends: normal and bulk together draw from a
non-critical bucket that is smaller than the provider limit. Bulk also has its
own, lower cap, so it cannot take all of the non-critical share. A send takes a
token from every bucket on its path, atomically. For email, assume security
mail peaks at 50/s and transactional mail at 300/s. With a 1,000/s limit,
capping non-critical at 900/s and bulk at 600/s keeps 100/s that only critical
sends can use, and leaves at least 300/s for normal. Apply the same rule to
every provider account.

<a id="fig-cs-notify-priority"></a>
**Figure 10.9.2: separate lanes per priority, with provider quota reserved for critical sends**

```mermaid
flowchart LR
    PL["Planner"] --> C["critical queue"]
    PL --> N["normal queue"]
    PL --> B["bulk queue"]
    C --> CW["critical workers"]
    N --> NW["normal workers"]
    B --> BW["bulk workers"]
    BW --> BB["bulk bucket<br/>600 per second"]
    BB --> NC["non-critical bucket<br/>900 per second"]
    NW --> NC
    NC --> G["provider bucket<br/>1000 per second"]
    CW --> G
    G --> E["Email provider"]
```

The campaign expander also paces itself, separately for each channel, because
channels drain at very different speeds. It walks each channel's audience in
batches with its own cursor, instead of materializing every row up front:

- Push: 50 million users / 7,200 s = about 6,900 users/s, or 10,400 sends/s.
- Email: 600 users/s, the bulk cap.

It pauses while the planner's bulk queue or that channel's bulk queue holds
more than a minute of work, so a slower provider slows expansion instead of
piling up `pending` rows for the sweeper to republish. It inserts one
notification per user and channel, with the campaign ID and channel as
idempotency key, so restarting from an old cursor creates no duplicates.

**Cost:** more queues and pools to operate, reserved quota that sits idle, and
the 10 million email campaign at 600/s takes 16,700 s, about 4.6 hours.
Emailing all 50 million users at that rate would take about 23 hours and need a
higher contracted limit.

### Round 2: the database becomes the limit

The campaign's 59,000 row writes/s is nearly six times our assumed primary
budget.

**Fix: shard by `user_id`** (section 01 chapter 8). Eight shards carry about
7,400 writes/s each if users spread evenly. Each user's notifications,
deliveries and preferences sit on one shard, so planning and deduplication stay
single-shard transactions. Queue messages carry `user_id` to route the worker.

**Cost:** sweepers and schedulers run per shard, campaign progress is an
aggregate across shards, and the suppression list needs its own store. Provider
callbacks must find the shard: attach `user_id` and `delivery_id` as custom
metadata where the provider echoes it, otherwise keep a lookup table keyed by
provider and message ID. A send that timed out returned no provider message
ID. Unless the provider echoes the metadata, or lets us choose the message ID
and we record it in the lookup table before the call, a callback for that send
cannot be matched, and the row stays `unknown` until retention removes it.

### Round 3: providers throttle and fail

A provider answers 429, slows down, or stops responding.

**Rate limits.** Enforce them before calling, with a shared token bucket per
provider account (section 05 chapter 6). On 429, honour `Retry-After`. FCM's
guidance is to wait 60 seconds if the header is absent.

**Retries.** Use exponential backoff with jitter, stored as `not_before` with
state back to `pending`, not a sleeping worker. Set `republish_at` to the same
time, so the sweeper publishes the retry when the delay ends. Stop at
`expires_at` or at the attempt limit. Permanent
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

The claim is a single conditional update. It first takes a share lock on the
parent notification, which makes it wait for a cancel in progress:

```sql
WITH parent AS (
  SELECT n.user_id, n.notification_id, n.category, n.payload
  FROM delivery d
  JOIN notification n USING (user_id, notification_id)
  WHERE d.user_id = $1 AND d.delivery_id = $2 AND n.state <> 'cancelled'
  FOR SHARE OF n
)
UPDATE delivery d
SET state = 'sending', lease_token = $3,
    lease_until = now() + interval '60 seconds',
    attempt_count = d.attempt_count + 1
FROM parent p
WHERE d.user_id = $1 AND d.delivery_id = $2
  AND d.notification_id = p.notification_id
  AND d.state = 'pending'
  AND d.not_before <= now() AND d.expires_at > now()
RETURNING d.notification_id, d.channel, d.target_id, d.attempt_count,
          d.resend_if_unknown, p.category, p.payload;
```

No row means someone else has it, or it is finished, cancelled, early or
expired. The returned columns are what the worker needs to build the message
and handle a failure. The result is recorded only by the lease holder:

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
stored policy, with `$1` as the attempt limit:

```sql
UPDATE delivery
SET state = CASE WHEN resend_if_unknown AND attempt_count < $1
                 THEN 'pending' ELSE 'unknown' END,
    lease_token = NULL, lease_until = NULL, republish_at = now()
WHERE state = 'sending' AND lease_until < now();
```

The worker applies the same rule when it sees a timeout itself. A send that was
definitely not accepted goes to `failed` once the limit is reached.

<a id="fig-cs-notify-states"></a>
**Figure 10.9.4: delivery state machine**

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> sending: atomic claim
    sending --> suppressed: opted out or suppressed
    sending --> expired: quiet hours outlast expiry
    pending --> cancelled: producer cancels
    pending --> expired: past expiry
    sending --> accepted: provider accepts
    sending --> failed: permanent error, or not accepted and attempts used up
    sending --> pending: retry allowed or quiet hours
    sending --> unknown: ambiguous, and no resend or attempts used up
    unknown --> accepted: delivery callback
    unknown --> failed: delivery callback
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
takes due rows, with `$1` as the list of bulk categories:

```sql
WITH due AS (
  SELECT user_id, notification_id FROM notification
  WHERE state = 'scheduled' AND send_at <= now()
  ORDER BY send_at
  LIMIT 500
  FOR UPDATE SKIP LOCKED
)
UPDATE notification n
SET state = 'accepted',
    republish_at = now() + CASE WHEN n.category = ANY($1)
                                THEN interval '5 minutes'
                                ELSE interval '30 seconds' END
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
    W->>D: recheck opt-out, suppression and quiet hours
    W->>W: call provider, defer or mark suppressed
```

- **Preferences apply at send time.** A user who opts out after scheduling must
  not receive it. The planner filters, and the worker checks again because a
  bulk delivery can wait hours. An opt-out that arrives during the provider
  call is too late for that message.
- **Quiet hours** move `not_before` to the end of the window for non-critical
  messages. If that is past `expires_at`, the delivery expires. The planner
  applies this, and the worker checks again, because a queued or retried
  delivery can come up inside the window. The worker then releases its claim as
  shown below.
- **Local time.** "09:00 for each user" becomes one UTC `send_at` per user,
  computed from a named timezone, not a fixed offset. Define what happens to
  times that daylight saving skips or repeats. For schedules months ahead,
  store local time and zone and recompute, because timezone rules change.
- **Spikes.** Everyone picks 09:00. Spread non-urgent sends with a random
  offset over several minutes, including at the end of quiet hours. The rate
  caps bound the damage anyway.
- **Cancellation** locks the notification row, marks it `cancelled` and cancels
  its `pending` deliveries. A delivery already `sending` cannot be recalled, so
  the API reports what was and was not stopped. If that attempt ends back in
  `pending`, the claim refuses it and the sweeper marks it `cancelled`.

Releasing a claim for quiet hours, with `$4` as the end of the window, gives the
attempt back because no provider call was made:

```sql
UPDATE delivery
SET state = CASE WHEN $4 < expires_at THEN 'pending' ELSE 'expired' END,
    not_before = $4, republish_at = $4,
    attempt_count = attempt_count - 1,
    lease_token = NULL, lease_until = NULL
WHERE user_id = $1 AND delivery_id = $2
  AND lease_token = $3 AND state = 'sending';
```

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
| Rate limiter store down | No shared budget | Each worker falls back to a conservative static share that keeps the critical reserve |
| Preference lookup fails | Unknown consent | Retry. Hold marketing. Send security messages, which have no opt-out |
| Provider outage | Lane backs up | Breaker opens, fail over or wait, expire stale messages |
| Bad template or producer loop | Mass wrong messages | Per-producer and per-user rate caps, campaign pause switch, staged rollout to a small share first |
| Recovery after a long outage | Huge stale backlog | Expiry drops dead messages, rate caps pace the rest, the sweeper republishes only into queues with room |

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

## Staff-level Follow-ups

- **Login codes must survive a provider outage.** Two SMS providers both
  carrying live traffic, a voice or app-based alternative, and a code that stays
  valid across resends.
- **Campaign in 30 minutes.** 75 million / 1,800 s = about 42,000/s. Needs
  higher quotas agreed in advance, more shards and a pre-built audience. FCM
  alone would need 25,000/s for its 45 million.
- **Per-user frequency cap, such as three marketing messages a day.** A counter
  row on the user's shard, incremented conditionally in the planning
  transaction. Record the campaign ID too, so its push and email count once.
- **Digests.** Hold events per user and render one message at the window's end,
  which adds a state before planning.
- **Ordering per user.** Partition the queue by `user_id` and send one at a
  time per user. Retries then block that user, and devices may still receive
  pushes out of order, so put a sequence or timestamp in the payload.
- **Multiple regions.** Give each user a home region that owns their rows.
  Failover needs a rule for in-flight sends, which are unknown.

## Common Interview Questions

- Why does an API call return 202, and what can a producer learn afterwards?
- How do you stop a retried request or a redelivered queue message from sending
  twice? Which duplicate can you not prevent?
- Why are separate priority queues not enough to protect login codes?
- A provider call times out. Do you resend a login code? A promotion?
- A user opts out, or enters quiet hours, while their message is queued. What
  happens?
- A producer cancels while a worker is sending. What can you still promise?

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

## Red Flags

- Promising exactly-once delivery, or that "accepted" means the user saw it.
- Quoting a campaign window from fleet size, without checking provider quotas
  and audience size per channel.
- Adding queues or workers as the only answer to a shared provider limit.
- A retry or cancel design that ignores deliveries already in flight.

## Key Takeaways

- The hard limits are usually external: provider quotas set the campaign
  window, whatever your own fleet can do.
- Priority isolation needs separate queues, separate workers and a share of
  each provider's quota that only critical sends can use.
- Deduplicate at each boundary you control with unique keys and atomic claims.
  At the provider boundary a timeout leaves the outcome unknown, so choose per
  message class between a possible duplicate and a possible loss.
- Failover is safe for rejected requests and risky for ambiguous ones.
- Schedules belong in a database. Preferences and quiet hours are checked again
  when sending, and a cancelled notification is never claimed again.
