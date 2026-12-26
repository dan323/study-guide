# Design a Mobile Messaging Platform

## Prompt

"Design a chat app for phones."

## Try it first

Spend 45 minutes alone before reading on. Produce:

- The questions you would ask, and the assumptions you would pick.
- Peak message rate, concurrent connections, and the group fan-out factor.
- A send protocol that survives a lost response and a killed app.
- A statement of exactly what order users see messages in.
- What "delivered" and "read" mean with two phones and a tablet.
- How a phone that was off for three days catches up.

## Requirements

| Question | How the answer changes the design | Assumption chosen |
|---|---|---|
| 1:1 only, or groups? How large? | Small groups can copy a pointer to every member on write. Very large groups cannot | Groups up to 1,000 members |
| Multiple devices per account? | Delivery state becomes per device, and the sender's own devices are recipients too | Yes, up to 5, average 1.5 |
| Does the server keep history? | Delete-after-delivery needs little storage but a new device starts empty | 30 days on the server |
| End-to-end encryption? | The server cannot read content, and encryption is per device or per group key | Not in the base design (see Staff-level Follow-ups) |
| What order must messages appear in? | A global order is expensive and rarely needed | One order per conversation, none across conversations |
| Which receipts? | Per-message, per-member receipts can outnumber messages | Sent, delivered, read |
| Latency target? | Decides persistent connections against polling | Under 500 ms p99 when both sides are online, same region |
| Media? | Large blobs should not travel through the chat path | Upload to object storage, send a reference |

Out of scope: calls, search, spam detection, contact discovery.

The durability promise is the one to state aloud: once the sender sees
"sent", the message is stored on a quorum and will be available to every
member device that syncs within the retention period.

## Estimation

Assume 50M daily active users, 40 messages sent per user per day, and a
3x peak-to-average ratio. Assume 80% of sends are 1:1 and 20% go to
groups with 50 other members on average.

```
Messages        = 50M x 40            = 2.0B/day  ≈ 23k/s avg, ~70k/s peak
Recipients/msg  = 0.8 x 1 + 0.2 x 50  = 10.8
User deliveries = 2.0B x 10.8         = 21.6B/day ≈ 250k/s avg, 750k/s peak
Device pushes   = 750k/s x 1.5        ≈ 1.1M/s peak (recipients only)

Concurrent connections at peak (assumed)      = 20M
Connections per gateway (assume, load test)   = 200k
Gateways = 20M / 200k = 100, at 70% target    ≈ 143, call it 150

Message storage = 2.0B x 500 B (row + indexes, assumed) = 1 TB/day
With 3 copies                                           = 3 TB/day
30 days retained                                        = 90 TB
```

Each number drives one decision:

- 20M sockets: a dedicated connection tier, separate from business logic.
- 70k writes/s and 30 TB per copy: partition the message store.
- 10.8 recipients per message: fan-out is the dominant load, not sending.

## API and data model

A mobile client keeps one persistent connection (WebSocket over TLS here)
while in the foreground. Frames are JSON for readability. A binary encoding
would save bandwidth.

Client sends:

```json
{"type": "send", "conversation_id": "c_81", "client_msg_id": "0b8f6c1e-4d2a-4f7b-9a53-2f1d9c7e6a10", "body": "on my way"}
```

Server replies only after the message is committed:

```json
{"type": "sent", "client_msg_id": "0b8f6c1e-4d2a-4f7b-9a53-2f1d9c7e6a10", "conversation_id": "c_81", "seq": 4182}
```

Server delivers, and the device acknowledges after saving to local disk:

```json
{"type": "message", "inbox_seq": 90311, "conversation_id": "c_81", "seq": 4182, "sender_id": "u_7", "body": "on my way"}
```

```json
{"type": "cursor", "conversation_id": "c_81", "delivered_up_to": 4182, "read_up_to": 4180}
```

The server replies once it has applied the update (Round 4). Until then the
device resends it, which is harmless:

```json
{"type": "cursor_ack", "conversation_id": "c_81", "delivered_up_to": 4182, "read_up_to": 4180}
```

HTTP endpoints cover catch-up and history:

```
GET /v1/sync?after_inbox_seq=90000&limit=500
GET /v1/conversations
GET /v1/conversations/{id}/messages?after_seq=4100&limit=100
GET /v1/conversations/{id}/messages?before_seq=4100&limit=100
GET /v1/conversations/{id}/receipts?seq=4182
```

A sync response carries the next inbox entries and, for large groups
(Deep dive), the latest `seq` of each, so the device does not need to know
about a group in advance. `GET /v1/conversations` lists the user's current
conversations, each with the caller's own `delivered_up_to` and `read_up_to`
from the receipt cursors. A 1:1 conversation also carries the other user's
(without `read_up_to` if they disabled read receipts). The history endpoint
returns only messages the caller may see. With neither `after_seq` nor
`before_seq` it returns the newest page.

```json
{"entries": [], "inbox_head": 90320, "large_groups": [{"conversation_id": "c_12", "head_seq": 5520}]}
```

A sync with no `after_inbox_seq` (a new device), or one whose next entries
have already expired, is instead answered "cursor expired". That response
also carries `inbox_head`.

The receipts endpoint serves the per-member detail of one message. Only that
message's sender may call it, while still a member. For each other user who
was a member at that `seq`, it says whether their cursors cover it as
delivered and as read, leaving out read state for users who disabled read
receipts. For a member who has since been added again, it uses the values
saved for the membership that contains `seq`.

The message store, sharded by `conversation_id`, so all three tables for
one conversation live on one shard:

```sql
CREATE TABLE conversations (
  conversation_id BIGINT PRIMARY KEY,
  last_seq        BIGINT NOT NULL DEFAULT 0,
  is_large        BOOLEAN NOT NULL DEFAULT false   -- see Deep dive
);

CREATE TABLE members (
  conversation_id BIGINT NOT NULL REFERENCES conversations,
  user_id         BIGINT NOT NULL,
  joined_seq      BIGINT NOT NULL,
  left_seq        BIGINT,
  delivered_at_rejoin BIGINT,         -- cursors saved when the same user is
  read_at_rejoin      BIGINT,         -- added again, see Membership changes
  PRIMARY KEY (conversation_id, user_id, joined_seq)
);
-- At most one open membership per user and conversation.
CREATE UNIQUE INDEX members_one_open
  ON members (conversation_id, user_id) WHERE left_seq IS NULL;

CREATE TABLE messages (
  conversation_id  BIGINT NOT NULL REFERENCES conversations,
  seq              BIGINT NOT NULL,
  sender_id        BIGINT NOT NULL,
  sender_device_id BIGINT NOT NULL,
  client_msg_id    UUID   NOT NULL,
  body             TEXT   NOT NULL,
  fanout_large     BOOLEAN NOT NULL,   -- is_large when this seq was assigned
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (conversation_id, seq),
  UNIQUE (conversation_id, sender_device_id, client_msg_id)
);
```

IDs such as `c_81` are the external string form of these numbers. Three other
stores appear later:

| Store | Key | Value |
|---|---|---|
| User inbox | `(user_id, inbox_seq)` | kind (message, receipt, read state, membership, group mode), `conversation_id`, message or cursor position |
| Membership index | `(user_id, conversation_id, joined_seq)` | `left_seq`, `is_large`, `mode_seq` |
| Receipt cursors | `(conversation_id, user_id)` | `delivered_up_to`, `read_up_to` |

## Baseline design

One server holds the sockets and one relational database holds everything.
On send, it assigns the next `seq` and stores the message in one
transaction, replies `sent`, then pushes to connected members. A client
that reconnects asks for everything after its last `seq` per conversation.

```sql
-- $1 conversation, $2 sender, $3 sender device, $4 client_msg_id, $5 body
BEGIN;
UPDATE conversations SET last_seq = last_seq + 1
 WHERE conversation_id = $1
RETURNING last_seq, is_large;

SELECT 1 FROM members
 WHERE conversation_id = $1 AND user_id = $2 AND left_seq IS NULL;
-- no row: ROLLBACK, then run the lookup below

INSERT INTO messages (conversation_id, seq, sender_id, sender_device_id,
                      client_msg_id, body, fanout_large)
VALUES ($1, $6, $2, $3, $4, $5, $7);   -- $6, $7 returned by the UPDATE
COMMIT;

-- Only after a failed membership check: was this send already committed?
SELECT seq FROM messages
 WHERE conversation_id = $1 AND sender_id = $2
   AND sender_device_id = $3 AND client_msg_id = $4;
```

If the insert hits the unique constraint, the whole transaction rolls back
(so no `seq` is consumed), and the server reads the existing row and
replies with its `seq`. The unique constraint is the atomic claim. There is
no separate "have I seen this?" check, and no marker written apart from the
message it stands for (section 02 chapter 3).

A sender can be removed after a send committed but before the `sent` reply
arrived. The retry then fails the membership check, so the server looks the
message up and, if it exists, replies `sent` with its `seq`. Only when it
does not exist is the send rejected. Joins and leaves update the same
`conversations` row, so they cannot interleave with a send.

<a id="fig-cs-messaging-baseline"></a>
**Figure 10.2.1: baseline send path, commit before acknowledging**

```mermaid
sequenceDiagram
    participant A as Sender
    participant S as Chat server
    participant D as Database
    participant B as Recipient
    A->>S: send (client_msg_id)
    S->>D: transaction, assign seq and insert
    D-->>S: committed, seq 4182
    S-->>A: sent, seq 4182
    S->>B: message, seq 4182
    B-->>S: cursor, delivered up to 4182
```

This is a sound design for a small product. Its guarantees do not change as
it grows. Only the places the work happens change.

## Stress it

### Round 1: 20M sockets

**Breaks:** one server holds nowhere near 20M connections, and every deploy
drops them all.

**Fix:** split into stateless chat services and about 150 gateways that
only terminate connections and shuttle frames. A **session registry** maps
`user_id` to `(device_id, gateway_id, connection_id)` so the system can
find a socket. An L4 load balancer spreads new connections (section 04
chapter 7).

**Cost and traps:**

- Connections are sticky by nature, so new gateways stay empty until
  clients reconnect (section 07 chapter 7). Deploys must drain gradually.
- A disconnect handler must delete only its own `connection_id`. Otherwise
  a late cleanup from the old socket removes the new one.
- One dead gateway means 200k reconnects. Spread over 10 s that is 20k TLS
  handshakes/s across the fleet. Clients need exponential backoff with
  jitter (section 05 chapter 7).
- Heartbeats at an assumed 60 s cost 20M / 60 ≈ 333k/s. Gateways absorb
  them. Do not turn each into a registry write. Instead give each gateway a
  lease, and ignore registry entries of a gateway whose lease expired.
- A socket can be half-open (section 04 chapter 8). The registry is a
  routing hint, never proof of delivery. Only the device's ack is proof.

### Round 2: 70k messages per second

**Breaks:** one primary cannot commit this rate or hold 30 TB comfortably.
Every member of a conversation also needs the same order.

**Fix:** shard the message store by `conversation_id`. With 32 shards, each
takes about 2.2k commits/s at peak and about 940 GB, assuming even spread.
Each shard is a leader with replicas, and a commit requires a quorum, so
that failover does not rewind `last_seq` and reissue numbers already shown
to clients (section 01 chapter 6). Use more logical shards than physical
ones so they can move (section 01 chapter 8).

**Cost:** no cheap transaction or query across conversations. "All my
conversations" now needs an index by user, which Round 3 adds.

What the order means, precisely:

- Within a conversation, `seq` is the order in which the shard committed
  messages. It is not the order in which people pressed send. A message
  typed offline at 09:00 and uploaded at 11:00 sorts at 11:00.
- A reply composed after seeing `seq` n gets a higher `seq` than n.
- One device's messages stay in typed order only if the client sends the
  next one in a conversation after the previous one is acknowledged, or
  sends an ordered batch committed together.
- There is no order across conversations. Never sort by device clocks
  (section 01 chapter 9).

### Round 3: fan-out and offline devices

**Breaks:** 1.1M device pushes/s at peak, and a reconnecting device does not
know which of its 200 conversations changed. With an assumed 20 reconnects
per device per day, 75M devices make 1.5B syncs/day, about 52k/s at peak.
Checking 200 conversation heads each time is about 10M lookups/s.

**Fix:** give each user an **inbox**: an append-only log of pointers, with
its own `inbox_seq`, shared by all that user's devices. Each device keeps
one cursor into it. A fan-out worker consumes committed messages and
appends a pointer to each member's inbox, including the sender's, so the
sender's other devices stay current.

The hand-off must not lose messages. The `messages` table acts as the
outbox (section 02 chapter 5): change data capture publishes committed rows
to a log partitioned by `conversation_id`, and a worker advances its offset
only after every inbox append has committed. A crash repeats some appends.
Devices drop duplicates by `(conversation_id, seq)`.

The inbox is sharded by `user_id`, and each shard's leader assigns
`inbox_seq` and appends in one replicated write. So a reader never sees
entry n+1 before entry n is visible.

The inbox cannot answer "which conversations am I in?": it expires after 7
days, so a quiet conversation drops out of it. Each inbox shard therefore
also holds a durable **membership index** keyed by user:

```sql
CREATE TABLE user_conversations (
  user_id         BIGINT  NOT NULL,
  conversation_id BIGINT  NOT NULL,
  joined_seq      BIGINT  NOT NULL,
  left_seq        BIGINT,
  is_large        BOOLEAN NOT NULL,
  mode_seq        BIGINT  NOT NULL,   -- seq that last set is_large
  PRIMARY KEY (user_id, conversation_id, joined_seq)
);

-- Applied for a join or leave. Safe to replay, in any order.
INSERT INTO user_conversations AS u
  (user_id, conversation_id, joined_seq, left_seq, is_large, mode_seq)
VALUES ($1, $2, $3, $4, $5, $6)
ON CONFLICT (user_id, conversation_id, joined_seq) DO UPDATE SET
  left_seq = COALESCE(u.left_seq, EXCLUDED.left_seq),
  is_large = CASE WHEN EXCLUDED.mode_seq > u.mode_seq
                  THEN EXCLUDED.is_large ELSE u.is_large END,
  mode_seq = GREATEST(u.mode_seq, EXCLUDED.mode_seq);

-- Applied to each current member when a group changes mode.
UPDATE user_conversations SET is_large = $3, mode_seq = $4
 WHERE user_id = $1 AND conversation_id = $2
   AND left_seq IS NULL AND mode_seq < $4;
```

The same fan-out worker maintains it from the join and leave system messages
(Deep dive), and writes the index **before** the matching inbox entry. A
device that has seen the entry therefore finds the index up to date. The
index lags the message store by the fan-out delay. It holds no last-activity
time, which would cost a write per member per message. A client rebuilding
its list reads each conversation's latest message instead (the history
endpoint with `limit=1`).

<a id="fig-cs-messaging-architecture"></a>
**Figure 10.2.2: connection tier, conversation log and per-user inbox**

```mermaid
flowchart TD
    Device["Devices"] <--> GW["Gateways"]
    GW --> Chat["Chat service"]
    Chat --> Msg[("Message shards<br/>by conversation_id")]
    Msg -->|"change data capture"| Log["Log partitioned<br/>by conversation_id"]
    Log --> Fan["Fan-out workers"]
    Fan --> Inbox[("Inbox and membership index<br/>shards by user_id")]
    Fan --> Reg[("Session registry")]
    Fan -->|"live delivery"| GW
    Fan --> Notify["Push notifier"]
    Notify --> Vendor["APNs or FCM"]
    Vendor -.-> Device
```

**Cost:** write amplification. Messages plus the sender's own entry give
23.6B inbox appends/day. Receipts add more (next round). This is why the
inbox holds pointers, not bodies, and is kept for 7 days, not 30.

**Offline devices.** Mobile operating systems suspend backgrounded apps, so
assume there is no socket. The platform push services (APNs, FCM) are the
way to wake the device, but they are **hints, not a queue**:

- APNs keeps only one notification per app for an offline device, and
  delivery is not guaranteed.
- FCM holds at most 100 pending non-collapsible messages for an offline
  app instance. Past that it discards them all and tells the app so.
- Both cap ordinary payloads at 4 KB.

So the app syncs from its cursor whenever it wakes, whatever the
notification said. Send a push when no delivery ack arrives within a few
seconds, not only when the registry says "offline", because the registry
can be wrong. Coalesce per conversation and skip muted members.

### Round 4: receipts

**Breaks:** a delivered and a read event per message per recipient is up to
43B events/day, about 500k/s on average. That is over 20 times the send
rate.

**Fix:** receipts are **cursors**, not events. "Read up to 4182" covers
everything below it. Clients batch updates for a second or two. Assume one
update covers 4 messages: about 125k/s average. The receipt store applies a
monotonic maximum in one conditional write, so a late or repeated ack never
moves a cursor backwards. The service then appends a receipt entry to the
sender's inbox and the reader's inbox, and only then replies `cursor_ack`
to the device. If it crashes in between, the device retries, and the service
appends again even though the cursor did not move.

Definitions to say aloud:

| State | Meaning |
|---|---|
| Sent | Committed on a quorum of the conversation's shard |
| Delivered | At least one recipient device saved it locally |
| Read | The recipient's app reported it displayed, on any device |

"Read" is a claim by the client. Users who disable read receipts still sync
their read position to their own devices.

**Cost:** receipts lag by the batching window. In groups, showing every
member's cursor to every member is quadratic: one message read by 1,000
members, broadcast to 1,000, is 1M events. Show per-member detail only to
the message's sender, on demand (the receipts endpoint), and turn live group
receipts off above 100 members.

Each update is two inbox entries (assuming it concerns one sender), so
receipts add 21.6B/day to the 23.6B, for 45.2B/day: about 520k/s average,
1.6M/s peak. At an assumed 20k batched appends/s per shard that needs about
80 shards, so provision 128. At 100 B per entry, 3 copies and 7 days, it is
about 95 TB.

## Deep dive

### Catching up without gaps

Two races matter on reconnect: a message arriving while the device is
syncing, and a gap the device does not notice.

<a id="fig-cs-messaging-sync"></a>
**Figure 10.2.3: register for live delivery first, then sync, and merge**

```mermaid
sequenceDiagram
    participant P as Device
    participant G as Gateway
    participant I as Inbox shard
    P->>G: connect
    G->>G: register session
    G-->>P: ready
    G-->>P: live entry 90320 (held by the device)
    P->>I: sync after 90000
    I-->>P: entries 90001 to 90320 with bodies, large group heads
    P->>P: save, upsert by conversation_id and seq
    P->>P: advance cursor to 90320
    P->>G: cursor, delivered up to
```

- **Register first, then sync.** The reverse order leaves a window where a
  new entry is neither in the sync result nor pushed.
- **Advance the cursor only over a contiguous, saved prefix.** A live entry
  90320 does not move a cursor at 90000. Live delivery is best effort, and
  any jump in `inbox_seq` triggers a sync.
- **Sync periodically while connected.** A jump only shows a loss if
  something arrives after it. If the newest frame is dropped and the
  connection stays up, nothing does, and a muted conversation gets no
  fallback push. So each connected device also syncs every 5 minutes, with
  jitter: 20M / 300 s is about 67k cheap requests/s. That bounds how long a
  lost last frame stays missing, at the price of minutes, not milliseconds,
  for that rare case.
- **Also check `seq` per conversation.** Deleted messages stay as tombstone
  rows, so a hole always means "fetch it", within the member's
  `joined_seq` to `left_seq` range (both ends included) and the retention
  window.
- **Beyond 7 days**, the server answers "cursor expired". The device takes
  `inbox_head` from that response first, then reloads the conversation list
  from the membership index, with its receipt cursors, and recent history,
  then syncs from that head. It saves the head as its cursor only after the
  reload is saved, so a crash part-way starts the rebuild again. Overlap is
  harmless: cursors only move forward.

A **new device** does the same as an expired one. The returned cursors
restore its unread counts and the ticks in 1:1 chats. Older group messages
show no delivered or read state until a later receipt covers them or the
sender asks for the detail, because the rebuild does not load other members'
cursors there. Each device has its own
cursor, so a tablet that was off for a week does not hold back the phone.
A read on one device travels as a read-state entry to the others, which
then clear their badges. Clearing an already shown notification is best
effort.

### Large and busy groups

A 1,000-member group at 5 messages/s would cause 5,000 inbox appends/s on
its own. So use a hybrid. A group becomes large above 100 members, and small
again only below 80, so that it does not flap:

<a id="fig-cs-messaging-fanout"></a>
**Figure 10.2.4: fan-out on write for small groups, fan-out on read for large ones**

```mermaid
flowchart TD
    M["Committed message"] --> Q{"Large group at this seq?"}
    Q -->|"no"| W["Append pointer to<br/>every member inbox"]
    Q -->|"yes"| R["No per-message inbox append"]
    W --> L["Push to connected devices"]
    R --> L
    R --> S["Sync returns the head seq<br/>of each large group"]
```

Live frames for large groups carry `seq` but no `inbox_seq`, so they never
move the inbox cursor. On each sync the server takes the user's large groups
from the membership index and returns their head `seq`. The device fetches
history for any group whose head is past what it has saved, including a group
it was added to while offline. A user in a few large groups adds a few head
lookups per sync. Limit joins to large groups (say 20 per user). It is a soft
limit, because a small group can grow large. Live delivery and notifications
still visit every member: the hybrid removes durable writes, not all the work.

Two kinds of change are always written to inboxes, even for large groups:

- **A join or leave**, to the inbox of the member affected.
- **A change of mode**, to every member's inbox. This is rare and costs at
  most 1,000 appends. When a group turns small again, the device uses this
  entry to fetch what was sent while there were no per-message entries.

The mode is part of the conversation's order. The transaction that crosses a
threshold flips `is_large` before inserting its system message, and each
message records the value in `fanout_large`, so a lagging worker decides correctly for each `seq`.

**Membership changes** must have a position in the same order. A join or
leave is committed as a system message that takes a `seq`, and sets
`joined_seq` or `left_seq` to it in the same transaction. A repeated add hits
`members_one_open`, the transaction rolls back without consuming a `seq`, and
the server answers "already a member". A removal or leave that finds no open
membership updates zero rows. The server then rolls back too, and answers
"not a member". These checks only stop a change that would do nothing: a
retry that arrives after the opposite change (remove, add again, then the
retried remove) still applies. Preventing that needs a request ID, as sends
have. The message names
the member, their `joined_seq` and any change of mode. A member sees messages
with `joined_seq <= seq` and, after leaving, `seq <= left_seq`. The upper
bound is inclusive so that a removed user's devices receive the removal
itself. Fan-out evaluates membership at the message's `seq`, not "now", so a
lagging worker cannot leak messages to someone who joined later.

A cursor covers everything below it, so a member who was removed, added again
and then acknowledged a newer message would appear to have received messages
from the earlier membership that never reached them. So when it adds a former
member again, the server reads the user's current cursors (0 if there are
none) and writes them into the previous membership row (`delivered_at_rejoin`,
`read_at_rejoin`), in the same transaction that inserts the new row. A retried
add fails on `members_one_open` and rolls both back, so it cannot overwrite the
saved values with newer ones. Until that transaction commits, the user cannot
see or acknowledge anything from the new membership, so the values belong to
the old one. Acknowledgments that arrive between removal and re-add still
count. A device that syncs old messages only after the re-add leaves them
shown as not delivered, which is the safe error. For the same reason, each
receipt entry and live cursor frame carries the member's current `joined_seq`,
and the sender's device applies the cursor only to messages from that `seq`
onwards. It then does not depend on having the join message in its history.

**The serial point.** Updating `last_seq` locks one row until commit, so one
conversation commits at most about 1 / commit time. At 5 ms that is around
200 messages/s. Human groups rarely need more. If one does, route the
conversation to a single writer that commits messages in batches, and rate
limit senders. Splitting the conversation across shards would give up the
single order.

## Failure modes

| Failure | Effect | Handling |
|---|---|---|
| Send response lost | Sender does not know if it was stored | Retry with the same `client_msg_id`, get the same `seq` |
| Gateway dies | Its sockets drop | Reconnect with backoff, sync from cursor |
| Live frame lost, connection stays up | Nothing may reveal the gap | A later `inbox_seq` jump, or the periodic sync |
| Session registry lost | Live delivery cannot find sockets | Rebuild as gateways re-register. Inbox entries are safe. Force reconnects gradually if needed |
| Message shard leader dies | Sends to its conversations fail until failover | Client keeps them in a local queue and retries. Quorum commit preserves acknowledged messages |
| Change capture or fan-out lags | "Sent" shows but delivery is late | Alert on lag. Resume from the last checkpoint and tolerate duplicates |
| Inbox shard down | Those users cannot sync | Fan-out retries. Do not skip past the entry, hold that log partition or park it for ordered replay |
| Push service slow or down | Offline users are not woken | Bounded retries. They catch up on next open |
| App killed before saving | Device has not acked | Cursor did not advance, so the entry is fetched again |
| Regional outage | Depends on placement | A single home region per conversation means those conversations stop. Cross-region asynchronous replication can lose recently acknowledged messages on failover |

## Rejected options

| Option | Why not here | When it would be right |
|---|---|---|
| Short polling | 20M devices every 5 s is 4M requests/s, mostly empty | Tiny user base, or minutes of delay are fine |
| Server-sent events plus HTTP POST | Works, but two channels to manage for heavily two-way traffic | Mostly server-to-client traffic |
| Push notifications as the delivery channel | Can drop or collapse, and size is capped | Disposable alerts with no history |
| One inbox per device with full bodies | Multiplies storage by devices and members | End-to-end encryption with per-device ciphertext, deleted on ack |
| Fan-out on read for everything | Sync cost grows with conversation count | Few, very large channels |
| Global sequence number | A serial bottleneck for an order nobody sees | A single shared feed at low write rate |
| Wide-column store for messages | Scales writes well (section 03 chapter 10), but atomic `seq` assignment with deduplication needs conditional writes or a separate sequencer | A sequencer already exists and history volume dominates |

## Common Interview Questions

- Why one `seq` per conversation, and what does it not tell the user?
- The reply to a send is lost. How do you avoid a duplicate, and what if the
  sender was removed from the group before retrying?
- A phone was off for three days, or a tablet is brand new. How does each
  find every conversation and catch up?
- What do "sent", "delivered" and "read" mean for a user with three devices?
- Why not fan out on write for every group, or on read for every
  conversation?
- What do push notifications guarantee, and what still has to sync?

## Staff-level Follow-ups

- **End-to-end encryption.** The server routes ciphertext. Devices hold
  keys, a new device cannot read old history without a transfer from an
  existing one, group key changes follow membership changes, and
  notification previews must be decrypted on the device.
- **100k-member broadcast channels.** Fan-out on read only, no per-member
  receipts, notifications sent in paced batches.
- **Users on two continents.** Give each conversation a home region that
  assigns `seq`. Far users pay a cross-region round trip on send. Accepting
  writes in both regions would give up the single order.
- **Networks that change constantly.** QUIC connection migration (section
  04 chapter 3) can avoid some reconnects, but the cursor protocol is still
  required.
- **Delete for everyone.** Commit a delete as a new message that tombstones
  the target. A device that is offline applies it later, and nothing can
  guarantee that a copy already read or saved disappears.

## Common Mistakes

- Treating a successful socket write as delivery.
- Promising exactly-once delivery instead of at-least-once with
  deduplication.
- Ordering messages by client timestamps.
- Replying "sent" before the message is durably committed.
- Checking for a duplicate, then inserting, as two separate steps.
- Relying on push notifications to carry the messages.
- Forgetting the sender's other devices.
- Designing receipts as one event per message per member.

## Red Flags

- "The WebSocket is reliable, so connected devices need no catch-up."
- A design that can only find a user's conversations in an expiring inbox or
  by asking every message shard.
- Large groups that skip the inbox with no way for a device to learn it was
  added to one.
- "Exactly once, in send order" promised without saying which component
  assigns the order and how retries are recognised.
- Fan-out that checks membership as of now instead of as of the message.

## Key Takeaways

- The durable log is the product. Sockets and push notifications only make
  it arrive sooner.
- Order per conversation, assigned by one shard at commit, is enough. State
  what it does not promise.
- Cursors make sync, receipts and multi-device cheap and safe to repeat,
  provided they advance only over saved, contiguous data.
- Group size decides between fan-out on write and on read.
- An expiring log cannot say what a user belongs to. That needs a durable
  index keyed by user.
- Every hop is retried, so every hop needs a key that makes repeats
  harmless.
