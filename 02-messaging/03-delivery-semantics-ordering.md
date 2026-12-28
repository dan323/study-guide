# Delivery Semantics, Ordering, and Idempotency

## Motivation

Chapter 2 ended on a single, load-bearing fact: whether a consumer commits
its offset before or after processing a message determines whether a crash
produces lost messages or duplicated processing. This chapter generalizes
that observation into the three named delivery semantics every messaging
system claims to provide — at-most-once, at-least-once, and
exactly-once — and, more importantly, explains precisely why "exactly-once"
as commonly advertised is not what it sounds like, tying directly back to
section 01 chapter 3's partial-failure argument: a sender can never fully
know whether its message was received and processed, so any claim of
"exactly-once delivery" is either scoped very narrowly and precisely, or
it's marketing.

This is one of the highest-leverage topics in a Staff interview because
"how do you guarantee exactly-once processing" is an extremely common
question, and the strong answer is not to describe a clever mechanism that
achieves true exactly-once delivery (no such mechanism exists across an
unreliable network) — it's to explain what's actually achievable
(at-least-once delivery plus idempotent processing, which behaves
*as if* exactly-once from the application's point of view) and why that
reframing is the only honest one.

## Intuition

Recall the group-chat intuition from section 01 chapter 3: if you send a
text and get no reply, you cannot tell whether it arrived. If message
delivery matters enough that you can't tolerate silence, your only two
honest choices are: give up and accept the message might never arrive
(at-most-once), or keep resending until you get a confirmation, accepting
the confirmation itself might get lost and cause you to resend a message
that already arrived and was processed (at-least-once). There is no third
option that lets you resend on uncertainty while somehow guaranteeing the
recipient never sees a message twice — unless the recipient itself is
built to shrug off duplicates, which is a property of the *receiver*, not
of the delivery mechanism.

## Deep explanation

### At-most-once delivery

The sender transmits a message and does not retry, regardless of whether
it receives confirmation. If the message is lost in transit, or the
receiver crashes before processing it, it is simply gone.

<a id="fig-at-most-once-delivery"></a>
**Figure 2.3.1: at-most-once delivery — no retry, so a lost message is gone forever**

```mermaid
sequenceDiagram
    participant S as Sender
    participant R as Receiver
    S->>R: message
    Note over S,R: If this is lost, or R crashes<br/>before processing, the message<br/>is gone forever - S never retries.
```

This is the cheapest and simplest semantic, appropriate exactly where
occasional message loss is tolerable and retrying could cause more harm
than the loss itself — high-volume telemetry/metrics pings, best-effort
UI notifications, or any signal where losing one instance out of millions
is a rounding error, not a correctness problem.

### At-least-once delivery

The sender retries until it receives explicit confirmation, meaning a
message can be delivered — and processed — more than once, if the
confirmation itself is lost or delayed even though the message was
actually received and handled. Real systems usually cap the retries: what
is left over must be kept somewhere, such as a dead letter queue (chapter 4
of this section), because discarding it gives up the at-least-once guarantee.

<a id="fig-at-least-once-duplicate-delivery"></a>
**Figure 2.3.2: at-least-once delivery — a lost ack triggers a retry and duplicate processing**

```mermaid
sequenceDiagram
    participant S as Sender
    participant R as Receiver
    S->>R: message
    R->>R: process message (side effect happens)
    R--xS: ack lost in transit
    Note over S: S never received confirmation,<br/>so it retries
    S->>R: message (redelivered)
    Note over R: R processes it again unless<br/>it recognizes this as a duplicate
```

This is the semantic almost every production messaging system defaults to
(Kafka, SQS standard queues, RabbitMQ with manual acknowledgment) because
it's the only one of the three that never silently loses a message — the
cost is shifted entirely onto the receiver needing to handle duplicates
correctly.

### "Exactly-once" — what it actually means

No mechanism can guarantee a message is delivered exactly one time across
an unreliable network with a receiver that might crash mid-processing —
this is a direct consequence of section 01 chapter 3's partial failure
argument: the sender can never distinguish "the receiver processed it and
the ack was lost" from "the receiver never got it," so it cannot know
whether retrying is redundant or necessary.

What real systems that advertise "exactly-once semantics" actually
provide is **at-least-once delivery combined with idempotent (or
transactionally deduplicated) processing**, such that the *observable
effect* is indistinguishable from true exactly-once, even though the
underlying delivery mechanism may have delivered the message multiple
times. Kafka's "exactly-once semantics" (EOS), for instance, achieves
this via idempotent producers (each producer attaches a sequence number
per partition, and the broker deduplicates retried sends with the same
sequence number) combined with transactional writes across
partitions/topics (so a consume-transform-produce pipeline either commits
its input offset and output message atomically, or neither happens, as seen
by downstream consumers that set `isolation.level=read_committed`; the
default, `read_uncommitted`, also returns records from aborted
transactions) — this
is a real, valuable, and narrowly-scoped guarantee, but it is scoped
specifically to interactions *within* that system (a Kafka-to-Kafka
pipeline), not to arbitrary external side effects like calling a
third-party payment API, which cannot participate in Kafka's internal
transaction mechanism. Being explicit about this scope — "exactly-once
within the broker's transactional boundary, at-least-once with idempotent
handling for anything crossing outside it" — is exactly the kind of
precision that separates a strong Staff-level answer from a buzzword
answer.

<a id="fig-exactly-once-reframed"></a>
**Figure 2.3.3: true exactly-once delivery is impossible; the achievable equivalent is at-least-once plus idempotency**

```mermaid
flowchart TD
    A["'Exactly-once delivery'<br/>across an unreliable network"] -->|"impossible per<br/>partial-failure argument"| X["Does not exist as literally described"]
    B["'Exactly-once processing'<br/>(the achievable goal)"] --> C["At-least-once delivery<br/>+ idempotent/deduplicated processing"]
    C --> D["Observable effect looks<br/>exactly-once, even though<br/>delivery itself was at-least-once"]
```

### Idempotency: the mechanism that makes at-least-once safe

An operation is **idempotent** if performing it multiple times has the
same effect as performing it once. This is the property that makes
at-least-once delivery — the only semantic that never silently loses
data — safe to build on, because it neutralizes the harm of duplicate
delivery rather than trying to prevent duplicates from occurring in the
first place (which, per the argument above, cannot be done reliably at the
delivery layer alone).

Common techniques for making an operation idempotent:

- **Idempotency keys**: the client (or upstream producer) attaches a
  unique identifier to each logical operation (not each delivery attempt —
  the same operation retried multiple times carries the *same* key). The
  receiver keeps a record of keys it has already processed and, on seeing
  a repeat, returns the previously recorded result without re-executing
  the side effect. This is the standard pattern for payment APIs
  specifically because "charge this card" is the textbook example of an
  operation that must never silently execute twice. The check must be
  atomic with the effect: claim the key with a unique constraint and commit
  it in the same transaction as the state change, because "look up, then
  execute" lets two concurrent deliveries both execute. For an external
  effect, which can't join your transaction, record the key as *pending*,
  pass the same idempotency key to the provider, and mark it done only after
  the effect is confirmed — marking it done first loses the work if you
  crash.
- **Natural idempotency via upserts**: designing the operation itself to
  be naturally idempotent — e.g., "set the user's email to X" is
  idempotent by construction (applying it twice yields the same end
  state), whereas "increment the user's balance by X" is not (applying it
  twice doubles the effect). Where possible, preferring naturally
  idempotent operation shapes (absolute sets over relative deltas) avoids
  needing separate deduplication bookkeeping at all.
- **Conditional writes / compare-and-swap**: applying an update only if
  the target is in an expected prior state (e.g., "mark order 123 as
  shipped only if it's currently in 'processing' state") — a duplicate
  delivery finds the precondition no longer holds and safely no-ops
  instead of double-applying the effect.
- **Deduplication tables with a bounded window**: recording processed
  message IDs (or offsets) in a durable store with a retention window
  matched to the maximum plausible redelivery delay, with the ID inserted
  under a unique constraint in the same transaction as the processing's
  effect (recording it beforehand, separately, loses the message if
  processing then fails) — this is the general-purpose fallback when the operation
  itself can't be made naturally idempotent, at the cost of extra storage
  and a lookup on every message.

### Ordering guarantees and partition keys

Ordering and delivery semantics are separate concerns that are easy to
conflate. A system can guarantee at-least-once delivery while providing no
ordering guarantee at all (a redelivered message might arrive interleaved
with newer messages), or it can guarantee strict ordering within some
scope while still allowing duplicates within that same ordered stream.

As chapter 2 of this section established concretely for Kafka, ordering
is typically guaranteed only **within a partition**, and the partition
assignment is typically derived from a **partition key** chosen by the
producer. This means the *scope* of your ordering guarantee is exactly
the scope of your partition key: if you key by order ID, you get strict
ordering of all events for a single order, but no ordering guarantee
between events for different orders (which is almost always the correct
tradeoff — cross-order ordering is rarely a real requirement, and
demanding it would force all events through a single partition, destroying
parallelism).

A common design mistake is choosing a partition key that's too coarse
(e.g., partitioning by a single tenant ID when the tenant has extremely
high volume, recreating a hot-spot exactly as described in section 01
chapter 8) or too fine (e.g., partitioning by a random UUID per message
when the actual requirement was "all events for the same entity must stay
in order," which the random key destroys). The correct partition key is
whatever the smallest unit is for which relative ordering actually
matters to downstream consumers — no coarser (unnecessary hot-spotting)
and no finer (loses the required ordering guarantee).

<a id="fig-partition-key-order-vs-uuid"></a>
**Figure 2.3.4: keying by order ID preserves order; keying by random UUID scatters an order's events**

```mermaid
flowchart LR
    subgraph "Correct: key by order ID"
        O1["order-123: created, paid, shipped"] --> Same["Same partition -<br/>strict order preserved"]
    end
    subgraph "Wrong: key by random UUID"
        O2["order-123: created"] --> P1[Partition A]
        O3["order-123: paid"] --> P2[Partition B]
        O4["order-123: shipped"] --> P3[Partition C]
        WrongNote["No ordering guarantee between<br/>these - consumer might see<br/>'shipped' before 'paid'"]
    end
```

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| At-most-once | Lowest overhead, no retry logic needed | Silent, unrecoverable message loss |
| At-least-once | Never silently loses a message | Requires the receiver to handle duplicates (idempotency) |
| At-least-once + idempotent processing ("effectively exactly-once") | Observable correctness equivalent to exactly-once, without an impossible guarantee | Requires deliberate idempotency design (keys, natural idempotency, dedup tables) — not free |
| Fine-grained partition key | Maximum parallelism | Loses ordering guarantees across the finer-grained units |
| Coarse-grained partition key | Strong ordering guarantee across a wider scope | Risk of hot-spotting if that scope has uneven load |

## When you would NOT reach for idempotency machinery

Not every operation needs an idempotency key or a deduplication table.
Naturally idempotent operations (absolute-value updates, conditional
writes keyed on expected prior state) need no additional bookkeeping at
all — building a full deduplication table for an operation that's already
idempotent by construction is unneeded complexity. Reserve explicit
idempotency-key infrastructure for operations that are inherently
non-idempotent by nature (charging a payment method, sending an email,
incrementing a counter) where the operation's meaning genuinely changes if
applied twice.

## Common Interview Questions

- Define at-most-once, at-least-once, and exactly-once delivery. Which of
  these can an unreliable network actually provide, and why?
- Why is "exactly-once semantics" in a real system actually at-least-once
  delivery plus idempotent processing?
- Give three different techniques for making an operation idempotent, and
  when you'd choose each.
- Why is ordering guaranteed only within a partition, and how does
  partition key choice determine the practical scope of that guarantee?
- What goes wrong if you choose too fine or too coarse a partition key?

## Staff-level Follow-ups

- "A payment service uses at-least-once delivery from an upstream queue.
  What specific mechanism would you put in place to guarantee a customer
  is never charged twice for the same logical transaction?"
- "Your team is deciding whether to key a Kafka topic by user ID or by a
  random UUID per event, for a topic where downstream consumers need to
  process each user's events in order. Make the case for the correct
  choice and the case against the wrong one."
- "Explain precisely what Kafka's 'exactly-once semantics' does and does
  not cover, especially once a consumer's processing pipeline calls out to
  an external, non-Kafka system."
- "A dedup table your team relies on for idempotency is unbounded and has
  grown to billions of rows. What would you change, and what's the
  correctness risk of bounding it?"

## Common Mistakes

- Claiming a system provides "exactly-once delivery" without qualifying
  that it's actually at-least-once delivery plus idempotent processing.
- Building deduplication infrastructure for operations that are already
  naturally idempotent.
- Choosing a partition key without considering both its parallelism and
  ordering-scope implications.
- Assuming ordering and delivery guarantees are the same property, or that
  guaranteeing one implies the other.

## Red Flags

- Describes a mechanism claiming to achieve "true exactly-once delivery"
  across an unreliable network without acknowledging the impossibility
  argument.
- Cannot name a concrete idempotency technique beyond "check if it's a
  duplicate" without specifics.
- Cannot explain why ordering is scoped to a partition/key rather than
  being a global property of a topic.
- Conflates "at-least-once" with "guaranteed order," or vice versa.

## Key Takeaways

- At-most-once never retries and can silently lose messages; at-least-once
  retries until confirmed and can therefore deliver duplicates —
  no delivery-layer mechanism can provide true exactly-once across an
  unreliable network, a direct consequence of partial failure (section 01,
  chapter 3).
- What's actually achievable, and what production "exactly-once" systems
  provide, is at-least-once delivery combined with idempotent or
  transactionally deduplicated processing, producing an observable effect
  equivalent to exactly-once.
- Idempotency can be achieved via idempotency keys, naturally idempotent
  operation design (absolute sets over relative deltas), conditional
  writes, or deduplication tables — pick the cheapest one that fits the
  operation, not a default heavyweight mechanism everywhere.
- Ordering guarantees are scoped to whatever unit the partition key
  defines; choosing that key is simultaneously an ordering-scope decision
  and a parallelism/hot-spot decision, and getting it wrong in either
  direction is a common, costly design mistake.
