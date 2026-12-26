# Queues, Pub/Sub, and Log-Structured Brokers

## Motivation

Section 01 established that synchronous request/response calls between
services inherit every latency and failure-mode problem the network can
throw at them: a caller blocked waiting for a callee is exposed to that
callee's full tail latency (chapter 2), and if the callee is down, the
caller has no way to proceed except retrying or failing outright
(chapter 3). Messaging systems exist to decouple producers of work from
consumers of work in time, not just in space — the producer can hand off a
unit of work and move on, without needing the consumer to be available,
fast, or even running at that exact moment.

This decoupling is not a minor convenience. It is what lets a payment
service accept an order without waiting for the shipping, inventory,
notification, and analytics systems to all be simultaneously healthy and
fast — it can drop a message and return immediately, and each downstream
system consumes that message whenever it is ready. Staff-level interviews
probe messaging architecture because almost every non-trivial backend
system eventually needs asynchronous work handoff, and the specific choice
of messaging primitive (a queue, a pub/sub topic, or a log-structured
broker) has very different implications for ordering, replay, scaling
consumers, and what happens when a consumer is slow or dies mid-processing.

## Intuition

A **queue** is a physical mail slot at a post office: a letter dropped in
is picked up by one carrier; once that carrier confirms delivery, it is
gone for good (if the carrier gives up first, it goes back in the slot).
Multiple carriers can pull letters from the same slot to parallelize
deliveries, but each specific letter is with only one carrier at a time.

A **pub/sub topic** is a bulletin board: someone pins a notice, and every
person who's subscribed to that board gets to read it. The notice isn't
"claimed" by one reader — everyone interested sees the same one. If you
want a new reader to see *only new* notices going forward, that's simple;
if you want that new reader to see notices posted last week, the bulletin
board has probably already taken them down.

A **log-structured broker** (Kafka's model) is a bulletin board that never
takes anything down — it's an append-only ledger, and it's each reader's
own responsibility to remember which line of the ledger they've read up
to. Because the full history stays on the board, a new reader can join
and start reading from the very first line, or from yesterday, or from
right now — the choice belongs to the reader, not the board.

## Deep explanation

### Queues: point-to-point, competing consumers

A classic message queue (the model RabbitMQ and Amazon SQS are built
around) delivers each message to exactly one consumer among a pool of
consumers subscribed to that queue — this is the **competing consumers**
pattern, and it's the natural way to parallelize processing of a stream of
independent units of work (send emails, resize images, process payments)
across many worker processes.

<a id="fig-competing-consumers-queue"></a>
**Figure 2.1.1: a queue delivers each message to exactly one of several competing consumers**

```mermaid
flowchart LR
    P1[Producer] --> Q[Queue]
    P2[Producer] --> Q
    Q --> C1[Consumer 1]
    Q --> C2[Consumer 2]
    Q --> C3[Consumer 3]
```

Once a message is delivered to (and acknowledged by) one consumer, it is
removed from the queue — no other consumer will ever see it. If the consumer
fails before acknowledging, the message is delivered again, so delivery is
at-least-once (chapter 3 of this section). This model
maps naturally onto **work distribution**: you don't want ten workers each
resizing the same image; you want the ten images in the queue distributed
one-each across ten workers.

Because a message disappears once consumed, a queue has no concept of
"replay history" — once processed, that unit of work is gone from the
system's messaging layer (whatever durable side-effect the consumer
produced is the only remaining record). This is a deliberate design point,
not a limitation to work around: queues are for units of work meant to be
handled by one worker at a time (at-least-once, so consumers must tolerate
redelivery), not for broadcasting state changes to multiple independent
interested parties.

### Pub/sub: broadcast to independent subscribers

A publish/subscribe system (conceptually what SNS or a topic exchange in
RabbitMQ provides) delivers each message to **every** subscriber
independently — publishing an event doesn't remove it for other
subscribers, and each subscriber tracks its own consumption independently.

<a id="fig-pubsub-broadcast-fanout"></a>
**Figure 2.1.2: pub/sub fans out one published message to every independent subscriber**

```mermaid
flowchart LR
    P[Producer] --> T[Topic]
    T --> S1[Subscriber: Email service]
    T --> S2[Subscriber: Analytics service]
    T --> S3[Subscriber: Fraud detection]
```

This maps onto **event broadcasting**: an "order placed" event is
independently relevant to the email service (send confirmation), the
analytics service (record a metric), and the fraud detection service
(evaluate risk) — none of these consumers is "competing" with the others
for the message; all three legitimately need to see it. Trying to model
this with a plain queue would require either publishing the same message
N times (one per interested consumer type) or building your own
fan-out logic on top of the queue — pub/sub exists precisely so the
broker handles fan-out for you.

Most production pub/sub implementations (traditional message-broker
topics, not log-structured ones) are still **transient**: once a message
has been delivered to all currently-subscribed consumers, it's gone. A
consumer that subscribes *after* a message was published simply never
sees it — there's no "rewind." This is the critical limitation
log-structured brokers were built to remove.

### Log-structured brokers: the durable, replayable middle ground

A log-structured broker (Kafka being the canonical example) reframes the
problem: instead of a broker actively pushing messages to subscribers and
discarding them once delivered, the broker maintains a durable,
append-only, ordered log of every message published to a topic, retained
for a configured period (or indefinitely) regardless of whether anyone has
consumed it yet. Consumers don't get messages "pushed" and removed —
consumers **pull** from the log at whatever position (offset) they choose,
and the log doesn't change as a result of being read.

<a id="fig-log-broker-independent-offsets"></a>
**Figure 2.1.3: independent consumers reading the same durable log at different offsets**

```mermaid
flowchart TD
    P[Producer] --> Log["Append-only log<br/>msg0, msg1, msg2, msg3, msg4, ..."]
    Log -->|"consumer A at offset 2"| CA["Consumer A reads from offset 2 onward"]
    Log -->|"consumer B at offset 4 (caught up)"| CB["Consumer B reads from offset 4 onward"]
    Log -->|"new consumer C, offset 0"| CC["Consumer C replays entire history<br/>from the beginning"]
```

This single design choice — the log is a durable, independently-replayable
record rather than a transient delivery mechanism — is what unlocks
several capabilities neither plain queues nor plain pub/sub topics
naturally provide:

- **Replay**: a new consumer (or a consumer recovering from a bug, or a
  brand-new downstream system built six months after the events were
  originally produced) can read the entire history from the start,
  reconstructing state that was never explicitly snapshotted.
- **Multiple independent consumer groups reading at different speeds**:
  one consumer group can be nearly caught-up in real time while another
  (perhaps a batch analytics job) lags behind by hours, each tracking its
  own position independently, without either affecting the other or the
  underlying log.
- **A natural fit for event sourcing** (chapter 6 of this section): the
  log itself can serve as the authoritative history of everything that
  happened, rather than merely a transient transport mechanism between
  services.

The cost of this durability and replayability is that log-structured
brokers require consumers to manage their own position (offset) explicitly,
and require more storage (the broker retains data rather than discarding
it after delivery) — a genuinely different operational model from a
traditional queue or pub/sub broker, not simply "a queue with extra
features."

### Comparison: Kafka vs. RabbitMQ vs. SQS

| | Kafka | RabbitMQ | SQS |
|---|---|---|---|
| Core model | Log-structured, pull-based, durable and replayable | Traditional broker, push-based queues with flexible routing (exchanges) | Managed, point-to-point queue (standard or FIFO) |
| Message retention after consumption | Retained per configured policy (time/size), independent of consumption | Removed once acknowledged (unless configured otherwise) | Removed once acknowledged (deleted from queue) |
| Consumer model | Consumer groups pull and track their own offsets; multiple groups can read independently at different speeds | Competing consumers per queue; routing via exchanges (direct, topic, fanout) to distribute to multiple queues | Competing consumers; fan-out requires pairing with a separate pub/sub service (e.g., a topic-based notification service) upstream |
| Ordering | Guaranteed per-partition (see chapter 3 of this section) | FIFO per queue on first delivery, except priority queues, which deliver higher priority first; competing consumers and requeued redeliveries can reorder processing | FIFO queues guarantee per-group ordering; standard queues do not guarantee order |
| Typical use case | High-throughput event streaming, event sourcing, log aggregation, systems needing replay | Complex routing logic, RPC-style messaging, priority queues, moderate throughput task queues | Simple, fully managed queueing without operating your own broker infrastructure |
| Operational model | Self-hosted or managed service; requires understanding partitions/replication | Self-hosted or managed service; simpler mental model, less throughput headroom than Kafka at extreme scale | Fully managed, minimal operational burden, throughput/latency tradeoffs fixed by the provider |

The distinguishing question to ask when picking among these in an
interview is not "which is more popular" but **"do downstream consumers
need to replay history, and do I need multiple independent consumer
groups reading the same stream at different paces?"** If yes, a
log-structured broker is the right shape. If the workload is genuinely
"distribute independent units of work across a worker pool, done once,"
a traditional queue is simpler and sufficient, and paying for Kafka's
operational complexity buys you replay capability you don't need.

### Topics, partitions, producers, consumers — the shared vocabulary

- **Topic**: a named stream of related messages (e.g., `order-events`).
  Applies to both pub/sub systems and log-structured brokers.
- **Partition**: a topic is typically split into multiple partitions (this
  is chapter 8 of section 01's partitioning applied directly to a
  messaging system) so that a single topic's throughput isn't bottlenecked
  by one node, and so multiple consumers can process the same topic in
  parallel. Messages within a single partition retain strict order;
  order across partitions is not guaranteed (chapter 3 of this section
  covers exactly what this means for partition-key design).
- **Producer**: the client publishing messages to a topic.
- **Consumer**: a client reading messages from a topic (or queue). In
  log-structured brokers, consumers are typically organized into
  **consumer groups**: each partition within a topic is assigned to
  exactly one consumer within a given consumer group — Kafka 4.2
  share groups are the exception, letting several consumers share a
  partition at the cost of its ordering — so the group as a whole
  processes the full topic in parallel, while a *different* consumer group
  independently gets its own full copy of the stream (chapter 2 of this
  section covers this mechanism precisely).

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Traditional queue (RabbitMQ/SQS) | Simple mental model, low operational overhead, good fit for pure work distribution | No replay; a message is gone once consumed; fan-out to multiple independent consumer types requires extra plumbing |
| Pub/sub topic (transient) | Native fan-out to many independent subscribers | No replay for late-joining subscribers; typically no durable history |
| Log-structured broker (Kafka) | Durable, replayable history; multiple independent consumer groups at different paces; natural fit for event sourcing | Higher operational complexity; consumers must manage offsets; not a natural fit for simple "process once and discard" work queues |

## When you would NOT reach for a log-structured broker

Kafka (or an equivalent log-structured broker) is not a universal
replacement for a task queue. If your actual requirement is "distribute
independent background jobs across a worker pool, each handled by one worker
(and safe to repeat on redelivery), no replay needed, no multiple independent consumer types" — a
traditional queue is simpler to operate, has a smaller learning curve, and
avoids the offset-management burden that log-structured brokers put on
every consumer. Reaching for Kafka by default because "it's what large
companies use" without a genuine replay or multi-consumer-group
requirement is a common over-engineering pattern worth pushing back on in
a design discussion.

## Common Interview Questions

- What's the structural difference between a queue, a pub/sub topic, and a
  log-structured broker?
- Why can a log-structured broker support both real-time and lagging
  consumers reading the same stream independently, while a traditional
  queue cannot?
- When would you choose Kafka over RabbitMQ or SQS, and vice versa?
- What is a consumer group, and how does it relate to a topic's
  partitions?
- Why does message retention after consumption matter for system design,
  concretely?

## Staff-level Follow-ups

- "Your team wants to add a new analytics pipeline that needs the full
  history of order events since the product launched three years ago.
  Your current messaging layer is a traditional queue. What's your plan?"
  (Expected: recognize a traditional queue can't provide this, and discuss
  migrating the relevant event stream to a log-structured broker, or
  building a separate durable event store.)
- "You're asked to add three new independent consumers to an existing
  RabbitMQ work queue, each of which needs to see every message. What
  breaks, and how would you restructure this?"
- "Justify, with a concrete cost/benefit argument, why you would *not*
  introduce Kafka into a system that currently just needs to distribute
  10,000 background image-processing jobs a day across a worker pool."

## Common Mistakes

- Treating "message queue" as a generic term covering Kafka, RabbitMQ, and
  SQS interchangeably, without acknowledging their different delivery
  models.
- Assuming a traditional queue supports replay for new consumers.
- Defaulting to Kafka for simple point-to-point work distribution because
  of its popularity, without a genuine need for replay or multiple
  independent consumer groups.
- Forgetting that pub/sub fan-out in a traditional broker is still
  transient unless explicitly paired with durable storage.

## Red Flags

- Cannot explain why a message disappearing after consumption is a
  deliberate design choice for queues, not a limitation.
- Cannot describe what a consumer group is or how it relates to
  partitions.
- Recommends a specific broker technology without asking about replay,
  fan-out, ordering, or throughput requirements first.
- Believes pub/sub and log-structured brokers are the same thing.

## Key Takeaways

- Queues (point-to-point, competing consumers) exist to distribute
  independent units of work across a worker pool; a message is gone once
  consumed.
- Pub/sub topics broadcast each message to every subscriber independently,
  but are typically transient — a message not yet delivered to a
  not-yet-subscribed consumer is lost.
- Log-structured brokers (Kafka) retain a durable, replayable, ordered log
  per partition, letting multiple independent consumer groups read the
  same stream at different paces and letting new consumers replay history
  from any point.
- The right choice among these is driven by whether replay and multiple
  independent consumer types are genuine requirements — not by popularity
  or perceived sophistication.
- Partitions split a topic's throughput and enable parallel consumption;
  ordering is guaranteed within a partition but not across partitions.
