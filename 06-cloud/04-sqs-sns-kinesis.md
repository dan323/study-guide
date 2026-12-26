# SQS, SNS, and Kinesis

## Motivation

Section 02 chapter 1 built the abstract taxonomy this chapter now makes
concrete: a queue for point-to-point work distribution, a pub/sub topic
for broadcasting to independent subscribers, and a log-structured broker
for durable, replayable streams multiple consumer groups can read
independently. SQS, SNS, and Kinesis Data Streams are AWS's managed
realizations of exactly those three shapes — but knowing the abstract
model isn't sufficient for either an interview or a real design, because
the concrete mechanics of each service (SQS's visibility timeout,
SNS's transient-unless-paired-with-a-queue delivery, Kinesis's
explicitly provisioned shards) are exactly where the actual failure
modes and cross-service design decisions live.

## Intuition

Extending section 02's own analogies to their AWS-specific mechanics:
SQS's mail slot has a particular trick built in — if a carrier picks up
a letter but doesn't check back in within an agreed window, the post
office assumes something went wrong and puts the letter back in the
slot for another carrier to try, rather than trusting the first carrier
silently. SNS's bulletin board actively pushes a copy of every notice to
everyone on its mailing list the moment it's posted — but if a
recipient's mailbox is unreachable when the notice goes out, and it
stays unreachable past a retry window, that recipient simply never gets
it, because the board itself keeps no copy once it's finished trying.
Kinesis's ledger is the same append-only, replayable ledger from section
02 chapter 1, except instead of an elastic cluster automatically
balancing space across itself, you explicitly order a fixed number of
ledger books (**shards**) up front, each with its own fixed writing
speed — needing more total throughput means explicitly ordering more
books, not waiting for the cluster to grow itself.

## Deep explanation

### SQS: visibility timeout is the delivery mechanism, not a detail of it

SQS is the managed, point-to-point queue from section 02 chapter 1's
competing-consumers model. Its core delivery mechanic is the
**visibility timeout**: when a consumer receives a message, SQS does
*not* delete it — it becomes invisible to other consumers for a
configured window. The consumer must explicitly call `DeleteMessage`
once it has finished processing; if it doesn't (because it crashed, hung,
or simply never got there), the message becomes visible again once the
timeout elapses, and another consumer picks it up.

<a id="fig-sqs-visibility-timeout"></a>
**Figure 6.4.1: SQS's visibility timeout — an unacknowledged message reappears for another consumer once the timeout elapses**

```mermaid
sequenceDiagram
    participant Q as SQS queue
    participant C1 as Consumer 1
    participant C2 as Consumer 2

    C1->>Q: ReceiveMessage
    Q-->>C1: message (now invisible to others)
    Note over Q: Visibility timeout running
    Note over C1: Consumer 1 crashes before deleting
    Note over Q: Timeout elapses, message visible again
    C2->>Q: ReceiveMessage
    Q-->>C2: same message, redelivered
    C2->>Q: DeleteMessage (success)
```

This is precisely the at-least-once delivery model from section 02
chapter 3, made concrete: a message can and will be redelivered whenever
a consumer fails to acknowledge it in time, which means every SQS
consumer must be **idempotent** — processing the same message twice must
be safe — exactly the idempotency requirement section 02 chapter 3
argues is unavoidable once you accept at-least-once rather than trying
(and failing) to build true exactly-once delivery.

SQS offers two queue types with a genuine tradeoff between them:
**standard queues** provide effectively unlimited throughput but only
best-effort ordering and possible (rare) duplicate delivery beyond the
visibility-timeout-driven redelivery above; **FIFO queues** guarantee
strict ordering *within a message group* (the same per-partition
ordering-not-global-ordering shape section 02 chapter 3 describes for
partition keys) and deduplicate messages with the same deduplication ID
within a 5-minute window, at a materially lower throughput ceiling per
queue than standard queues (unless high-throughput mode, which
partitions a FIFO queue's message groups internally, is enabled).

Finally, a **redrive policy** specifies a `maxReceiveCount` — after a
message has been received and gone unacknowledged that many times, SQS
automatically moves it to a configured dead-letter queue instead of
redelivering it again — an SQS-specific, fully managed instance of the
same poison-message handling section 02 chapter 4 builds by hand for a
self-operated broker.

### SNS: push-based fan-out, and why it's almost always paired with SQS

SNS is AWS's managed pub/sub topic: a publisher sends one message to a
topic, and SNS pushes a copy to every current subscriber (HTTP/S
endpoints, email, SMS, mobile push, Lambda, or an SQS queue) — the same
broadcast-to-independent-subscribers model section 02 chapter 1
describes for pub/sub generally, including its stated limitation: SNS
on its own is **transient**. If a subscriber's endpoint is unreachable
and SNS's own retry policy for that subscription is exhausted, SNS
discards the message unless the subscription has a dead-letter queue.
The retry window depends heavily on the protocol: SQS and Lambda
subscriptions are retried for days, while an HTTP/S endpoint gets only 3
retries by default.

This is precisely why the single most common real-world SNS
architecture is not "SNS alone" but **SNS fanning out to a dedicated SQS
queue per subscriber**, rather than pushing directly to each
subscriber's own compute:

<a id="fig-sns-sqs-fanout"></a>
**Figure 6.4.2: the SNS + SQS fan-out pattern — each subscriber gets its own durable, retryable buffer instead of a transient push**

```mermaid
flowchart TD
    P["Producer"] --> Topic["SNS topic"]
    Topic --> Q1["SQS queue A"]
    Topic --> Q2["SQS queue B"]
    Topic --> Q3["SQS queue C"]
    Q1 --> S1["Email service<br/>(own pace, own DLQ)"]
    Q2 --> S2["Analytics service<br/>(own pace, own DLQ)"]
    Q3 --> S3["Fraud detection<br/>(own pace, own DLQ)"]
```

Each subscribing service now has its own durable, at-least-once,
independently-paced buffer — with its own visibility timeout and its
own dead-letter queue — rather than depending on being reachable at the
exact instant SNS attempts delivery. This converts SNS's transient
push-and-forget fan-out into something with the durability properties a
log-structured broker gives natively (section 02 chapter 1's "multiple
independent consumers, each at their own pace"), without actually
needing a log-structured broker — the right choice when what's needed is
fan-out to a known, relatively small set of downstream *services* rather
than a durably replayable *stream* new consumers might read from
arbitrary points in history.

The buffer is not indefinite. SQS keeps a message for 4 days by default
and 14 days at most, then deletes it, so set the retention period to
cover the longest outage you intend to survive.

### Kinesis Data Streams: shards as explicitly provisioned partitions

Kinesis Data Streams is AWS's log-structured broker — structurally the
same durable, ordered, replayable log section 02 chapter 1 describes
for Kafka, retained for a configurable window (24 hours by default, up
to 365 days), with independent consumer applications each tracking their
own position and reading at their own pace, exactly the multiple-
independent-consumer-groups property that distinguishes a log-structured
broker from a queue or transient pub/sub topic.

A Kinesis stream is divided into **shards** — the same partitioning
concept section 01 chapter 8 introduces in the abstract and section 02
chapter 1 applies to Kafka's partitions, applied again here — and each
shard carries a fixed throughput ceiling (1 MiB/s or 1,000 records/s
in, 2 MiB/s out, shared by default across every consumer reading that
shard). A stream's total capacity is simply shards × per-shard ceiling.

<a id="fig-kinesis-shards"></a>
**Figure 6.4.3: Kinesis shards — fixed per-shard throughput, requiring an explicit reshard to add capacity**

```mermaid
flowchart TD
    Producer["Producers"] --> S1["Shard 1<br/>1MiB/s in, 2MiB/s out"]
    Producer --> S2["Shard 2<br/>1MiB/s in, 2MiB/s out"]
    Producer --> S3["Shard 3<br/>1MiB/s in, 2MiB/s out"]
    S1 --> App1["Consumer app A<br/>(own checkpoint)"]
    S2 --> App1
    S3 --> App1
    S1 --> App2["Consumer app B<br/>(own checkpoint, own pace)"]
    S2 --> App2
    S3 --> App2
```

The operational difference worth being precise about: adding capacity to
a Kinesis stream in **provisioned** mode means an explicit **reshard**
operation (splitting a hot shard into two, or merging underused shards),
a deliberate action with its own rebalancing cost, not the largely
automatic partition rebalancing a self-managed Kafka cluster typically
handles as brokers are added. Kinesis's **on-demand** mode removes this
manual burden by scaling shard count automatically based on observed
throughput, trading the operational overhead of manual resharding for
less direct control and a different (usually higher, per-unit-of-
throughput) cost profile — the same "managed convenience costs more
per unit, self-managed control costs more operational effort" tradeoff
that recurs throughout this section.

A further throughput decision applies per consumer: the default,
**shared-throughput** consumer model gives all consumers of a shard a
combined 2 MiB/s read budget, while **enhanced fan-out** gives each
registered consumer its own dedicated 2 MiB/s per shard, independent of
how many other consumers are also reading — at additional cost, and
directly analogous in shape to Lambda's reserved-vs-shared concurrency
tradeoff (section 06 chapter 3): a shared, cheaper pool that one heavy
consumer can degrade for everyone else, versus a guaranteed, dedicated,
more expensive slice per consumer.

### Choosing among the three

| Need | Choice | Why |
|---|---|---|
| Distribute independent units of work across a worker pool | SQS | Point-to-point competing consumers, at-least-once, cheap, minimal operational overhead |
| Broadcast an event to several independent downstream services | SNS, or (durably) SNS fanning out to one SQS queue per subscriber | Native fan-out; pairing with SQS converts transient push into a durable, retryable buffer per subscriber |
| An ordered, replayable stream multiple independent consumer applications need to read at their own pace, including from arbitrary points in history | Kinesis Data Streams | The only one of the three offering durable replay and true multi-consumer-group semantics, per section 02 chapter 1 |

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| SQS standard over FIFO | Effectively unlimited throughput | Best-effort ordering only, possible rare duplicate delivery beyond redelivery |
| SQS FIFO over standard | Strict per-group ordering, deduplication | Materially lower throughput ceiling per queue |
| SNS alone | Simplest fan-out, lowest latency, no extra infrastructure | Transient — past the retry window the message is lost unless the subscription has a dead-letter queue |
| SNS + SQS fan-out | Durable, retryable, independently-paced buffer per subscriber | An SQS queue (and DLQ) to provision and monitor per subscriber |
| Kinesis provisioned mode | Predictable cost, full control over shard count | Manual resharding required to scale; a real operational task |
| Kinesis on-demand mode | No manual shard management | Higher per-unit cost, less direct control over capacity |
| Kinesis enhanced fan-out | Dedicated throughput per consumer | Additional cost per registered consumer |

## When you would NOT reach for Kinesis, or NOT pair SNS with SQS

Kinesis's replay and multi-consumer-group properties are wasted
sophistication for a workload that's really just "broadcast this event
to three known services" — that's SNS(+SQS)'s job, at a fraction of the
operational overhead of managing shards and consumer checkpoints.
Likewise, plain SNS without an SQS queue behind each subscriber is a
perfectly reasonable choice when the subscriber itself is either
inherently tolerant of occasional loss (a best-effort metrics ping) or
is a highly available, idempotent HTTP endpoint (a well-run webhook
receiver) where SNS's own retry policy is sufficient — reflexively
inserting an SQS queue behind every single SNS subscription "for
safety" is unnecessary infrastructure when the actual durability
requirement doesn't call for it.

## Common Interview Questions

- Explain SQS's visibility timeout, and why every SQS consumer must be
  idempotent as a direct consequence of it.
- Why is SNS almost always paired with SQS in production fan-out
  architectures, rather than used alone?
- What's the difference between SQS standard and FIFO queues, and what
  do you give up choosing FIFO?
- What is a Kinesis shard, and why does adding stream capacity require
  an explicit reshard in provisioned mode?
- When would you choose Kinesis over SQS+SNS for a fan-out use case?

## Staff-level Follow-ups

- "Design the event-fanout architecture for an order-placed event that
  three independent downstream services need to consume, each at its
  own pace, tolerating any one service being down for an extended
  period without losing events for it."
- "A team built their fan-out with SNS pushing directly to each
  service's HTTP endpoint. One service has been down for two hours.
  What happened to its events, and how would you redesign this?"
- "Your Kinesis stream is regularly hitting its shard throughput
  ceiling during traffic spikes. Walk through provisioned-mode
  resharding versus switching to on-demand mode, including the
  tradeoffs."
- "Explain why FIFO queue throughput is lower than standard queue
  throughput, in terms of what guarantee is actually being enforced."

## Common Mistakes

- Building SNS subscribers as if delivery were durable, without
  accounting for SNS's own transient, retry-then-drop behavior (absent
  a subscription dead-letter queue) when a subscriber is unreachable.
- Writing non-idempotent SQS consumers, assuming a message will only
  ever be delivered exactly once.
- Confusing SQS FIFO's per-message-group ordering with strict ordering
  across an entire queue.
- Assuming Kinesis shards scale automatically in provisioned mode the
  way Kafka partitions often appear to, and being surprised a stream
  needs an explicit reshard under sustained higher load.
- Reaching for Kinesis's replay and multi-consumer-group machinery for
  a workload that only needed simple SNS+SQS fan-out to a handful of
  known services.

## Red Flags

- Cannot explain what the visibility timeout actually does or why it
  implies idempotent consumers.
- Cannot explain why SNS alone is an insufficient durability guarantee
  for fan-out to services that might be temporarily unreachable.
- Confuses Kinesis shards with SQS queues or SNS topics structurally.
- Proposes Kinesis for a scenario with no genuine replay or
  multi-consumer-group requirement.
- Cannot describe the throughput/ordering tradeoff between SQS standard
  and FIFO queues.

## Key Takeaways

- SQS's visibility timeout, not message deletion, is the actual
  delivery mechanism — a message reappears for redelivery whenever a
  consumer fails to acknowledge it in time, making consumer idempotency
  mandatory, not optional.
- SNS alone is transient exactly as section 02 chapter 1 describes for
  generic pub/sub; pairing it with one SQS queue per subscriber is the
  standard way to convert that transient fan-out into a durable,
  independently-retryable buffer per downstream service.
- Kinesis Data Streams is AWS's log-structured broker: shards are its
  explicitly provisioned partitions, each with a fixed throughput
  ceiling, requiring a deliberate reshard (or on-demand mode) to scale,
  unlike a self-managed Kafka cluster's more automatic rebalancing.
- The choice among the three is driven by the same question section 02
  chapter 1 poses in the abstract: work distribution (SQS), fan-out to
  known services (SNS, usually plus SQS), or a durably replayable
  stream for multiple independent consumer applications (Kinesis) —
  not by defaulting to the most sophisticated option available.
