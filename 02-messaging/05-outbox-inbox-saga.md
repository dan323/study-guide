# The Outbox Pattern, Inbox Pattern, and Saga Pattern

## Motivation

Every chapter so far in this section has assumed a message eventually gets
published or consumed reliably, given enough retries. This chapter
addresses a subtler, easy-to-miss problem that sits *before* all of that:
how do you guarantee that a database write and a message publish either
both happen or neither happens, when the database and the message broker
are two separate systems with no shared transaction? This is the **dual-write
problem**, and getting it wrong is one of the most common sources of
silent data-integrity bugs in event-driven systems — the kind that don't
show up in testing because they require a crash at exactly the wrong
instant, and then show up in production as "why does our order table say
this order was placed, but no confirmation email was ever sent."

The second half of this chapter extends the same reasoning to
multi-service transactions: once you accept that a business operation
often needs to touch multiple independently-owned services (each with its
own database), you no longer have a single ACID transaction available at
all — the **saga pattern** is how real distributed systems achieve
something transaction-like across service boundaries without a
distributed transaction coordinator locking everything up.

## Intuition

Imagine writing an entry in your personal diary ("paid rent today") and
separately mailing a paper receipt to your landlord, as two physically
separate actions. If you write the diary entry and then get interrupted
before mailing the receipt, your diary says you paid but the landlord has
no record. If you mail the receipt first and get interrupted before
writing the diary entry, the landlord has proof but your own records don't
reflect it. There is no way to make these two physically separate actions
atomic by sheer willpower — you need a *process*, not just good intentions:
for instance, writing "paid rent — need to mail receipt" in the diary
first, then mailing the receipt, then crossing out "need to mail receipt"
once it's sent, so that if you're interrupted at any point, you (or anyone
checking your diary) can tell exactly what's outstanding and finish the
job.

That's the outbox pattern: write the intent to do something durably, in
the same transaction as the state change it's tied to, and separately,
reliably, get around to actually doing it.

## Deep explanation

### The dual-write problem

Consider a service that, when an order is placed, needs to (a) insert a
row into its `orders` table and (b) publish an `OrderPlaced` event to a
message broker so downstream services (shipping, notifications, analytics)
can react. The naive implementation does these as two separate operations:

<a id="fig-naive-dual-write-crash-gap"></a>
**Figure 2.5.1: a crash between the DB commit and the publish leaves the event unpublished**

```mermaid
sequenceDiagram
    participant App as Application
    participant DB as Database
    participant MQ as Message Broker

    App->>DB: INSERT INTO orders (...)
    Note over App: What if the app crashes<br/>right here, after the DB<br/>commit but before publishing?
    App->>MQ: publish(OrderPlaced)
```

If the application crashes between the database commit and the message
publish, the order exists in the database but the event is never
published — every downstream consumer that should have reacted to this
order never learns about it, silently. Reversing the order (publish first,
then write to the database) just relocates the same problem: a crash
between the two steps now means downstream services believe an order
exists that was never actually persisted. There is no ordering of two
independent operations against two independent systems that eliminates
this gap — this is the dual-write problem, and it is a direct, concrete
instance of section 01 chapter 3's partial-failure argument: the
application itself can fail at any point between two operations, and there
is no way to make "write to system A" and "write to system B" atomic
without one of them somehow participating in the other's transaction.

### The transactional outbox pattern

The **outbox pattern** solves this by never treating the message publish
as a separate operation in the first place. Instead of publishing directly
to the broker, the application writes the event to an **outbox table** — a
regular table in the *same database* as the business data — as part of
the *same local database transaction* that writes the business state
change. Because both writes go to the same database in the same
transaction, they are atomic by construction: either both the order row
and the outbox row are committed, or neither is.

<a id="fig-transactional-outbox-relay"></a>
**Figure 2.5.2: the outbox table commits atomically with business data, then a relay publishes it**

```mermaid
sequenceDiagram
    participant App as Application
    participant DB as Database (single transaction)
    participant Relay as Outbox Relay (separate process)
    participant MQ as Message Broker

    App->>DB: BEGIN TRANSACTION
    App->>DB: INSERT INTO orders (...)
    App->>DB: INSERT INTO outbox (event: OrderPlaced, ...)
    App->>DB: COMMIT
    Note over DB: Order row and outbox row<br/>are atomic - both or neither.

    loop polls or reads change stream
        Relay->>DB: read unpublished outbox rows
        Relay->>MQ: publish(OrderPlaced)
        Relay->>DB: mark outbox row as published
    end
```

A separate process — the **outbox relay** — is then responsible for
actually getting rows out of the outbox table and onto the message broker,
either by polling the table for unpublished rows, or (a lower-latency,
more efficient approach used by tools that read a database's write-ahead
log, such as change-data-capture systems like Debezium) tailing the
database's transaction log directly for inserts into the outbox table,
converting each into a message. Critically, the relay's job — reading an
outbox row and publishing it — is naturally idempotent-safe: if the relay
crashes after publishing but before marking the row as published, it will
publish the same event again on restart, which is simply at-least-once
delivery (chapter 3 of this section) — and downstream consumers already
need to handle at-least-once semantics via idempotency regardless, so this
doesn't introduce a new category of problem, just an instance of one
already being handled.

The outbox pattern trades the dual-write problem (which has no clean
solution) for a well-understood one: at-least-once delivery from the
outbox relay to the broker, layered on top of a genuinely atomic local
database write. This is a strictly better position to be in, because
at-least-once-plus-idempotency has well-understood techniques (chapter 3),
while dual-write atomicity across two unrelated systems is not solvable at
all without this kind of restructuring. Those techniques still take care: the
consumer must commit its effect and its deduplication record together, or
make the effect safe to repeat, which is harder when the effect is a call to
an external system.

### The inbox pattern

The **inbox pattern** is the mirror image, applied on the consuming side.
A consumer receiving events at-least-once (as established, this is the
only honest guarantee available) needs to avoid processing the same
logical event twice if its business logic isn't naturally idempotent
(chapter 3's idempotency techniques apply directly here). The inbox
pattern implements this by having the consumer, within the same local
database transaction as whatever business-state change the event
triggers, also insert a record into an **inbox table** keyed by the
event's unique ID.

<a id="fig-inbox-dedup-check"></a>
**Figure 2.5.3: the inbox table detects and skips a redelivered event within the same transaction**

```mermaid
sequenceDiagram
    participant MQ as Message Broker
    participant Consumer as Consumer
    participant DB as Database (single transaction)

    MQ->>Consumer: deliver OrderPlaced (event_id=abc123)
    Consumer->>DB: BEGIN TRANSACTION
    Consumer->>DB: check inbox: has event_id=abc123 been processed?
    alt not yet processed
        Consumer->>DB: apply business state change<br/>(e.g., reserve inventory)
        Consumer->>DB: INSERT INTO inbox (event_id=abc123)
        Consumer->>DB: COMMIT
    else already processed
        Consumer->>DB: no-op, commit nothing new
    end
```

Because the business-state change and the inbox record are written in one
local transaction, a redelivered event (chapter 3's at-least-once
guarantee) is detected and safely ignored — the consumer's business logic
never actually executes twice, even though the message was delivered
twice. This is the general-purpose deduplication-table technique from
chapter 3, specifically packaged to be transactionally consistent with the
consumer's own state changes, rather than a separate, potentially
inconsistent tracking mechanism. Make the event ID a unique key: two
concurrent deliveries can both pass the check, but the second insert then
fails and its whole transaction, state change included, rolls back.
If several handlers share a database, make the key (handler name, event ID),
so that one handler's record does not make another skip the event. The name
identifies the logical handler, such as its consumer group, not one running
instance: all replicas must share it, or a redelivery to a different replica
runs the effect again.

### The saga pattern

Both the outbox and inbox patterns solve atomicity for a *single*
service's local state plus its messaging. The **saga pattern** addresses a
larger problem: a single business operation (e.g., "place an order") that
must coordinate state changes across *multiple independently-owned
services* (inventory, payment, shipping), each with its own database, where
no distributed transaction spanning all of them is available (and
usually deliberately so — two-phase commit can give atomic commit across
participants that support it, but each one holds its locks until it learns
the outcome, so a slow participant or a failed coordinator stalls the others.
That couples services that are meant to stay independently available, the
priority discussed in section 01's CAP/PACELC chapter).

A saga is a sequence of local transactions, each in one service, where
each step publishes an event (via the outbox pattern, naturally)
triggering the next step. Critically, if any step fails, the saga must
execute **compensating transactions** — explicit, business-logic-defined
undo operations for each already-completed step — rather than relying on
a database-level rollback, because there is no database-level mechanism
that spans multiple independent services.

<a id="fig-saga-payment-failure-compensation"></a>
**Figure 2.5.4: a saga's payment step fails, triggering a compensating transaction on inventory**

```mermaid
sequenceDiagram
    participant Order as Order Service
    participant Inv as Inventory Service
    participant Pay as Payment Service
    participant Ship as Shipping Service

    Order->>Order: create order (pending)
    Order->>Inv: reserve inventory
    Inv-->>Order: reserved
    Order->>Pay: charge payment
    Pay-->>Order: FAILED (card declined)
    Note over Order,Inv: Payment failed - must compensate<br/>the already-completed inventory reservation
    Order->>Inv: release reserved inventory (compensating transaction)
    Order->>Order: mark order as failed
```

There are two structural approaches to coordinating a saga:

- **Choreography**: each service reacts to events from the previous step
  and publishes its own event when done, with no central coordinator —
  fully decentralized, but the overall business process ("what's the
  current state of this order, across all services") is implicit,
  reconstructed only by tracing events across multiple services' logs,
  which becomes hard to reason about as the number of steps grows.
- **Orchestration**: a central orchestrator service explicitly calls each
  step in sequence (or listens for each step's completion event) and
  explicitly triggers compensating transactions on failure — the overall
  process is visible in one place, at the cost of that orchestrator being
  a new, explicit dependency every step now has, and a new piece of
  infrastructure that itself needs to be reliable.

| | Choreography | Orchestration |
|---|---|---|
| Central coordinator | None — logic distributed across services reacting to events | Yes — one service explicitly drives the sequence |
| Visibility into overall process state | Implicit — must trace events across services | Explicit — orchestrator holds the current state |
| Coupling | Services only need to know which events to react to | Services depend on the orchestrator calling them correctly |
| Best fit | Few steps, simple compensation logic | Many steps, complex branching/compensation logic, need for visibility into in-flight process state |

### Compensating transactions are not automatic rollbacks

A crucial, frequently-missed point: a compensating transaction is not a
generic "undo" — it is a deliberately designed, business-meaningful
operation, because the original operation may have already had
externally-visible effects that can't be silently erased. "Charge the
customer's card" cannot be compensated by pretending the charge never
happened — the compensation is "refund the customer," which is a distinct
business operation with its own side effects (a refund may take days to
process, may incur fees, and is visible to the customer in a way a true
rollback wouldn't be). Designing sagas well requires designing the
compensating transaction for every step *before* building the happy path,
not as an afterthought — a very common Staff-level probe is asking a
candidate to name the specific compensating transaction for each step of a
saga they've proposed, not just wave at "we'd roll it back."

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Naive dual-write (DB write, then publish) | Simple to write | Can silently lose the event or the business-state consistency between them on a crash |
| Transactional outbox | Atomicity between local state change and eventual publish, using only the existing local database transaction | Requires a relay process (polling or log-tailing) and outbox table maintenance/cleanup |
| Inbox pattern | Prevents duplicate business-logic execution from at-least-once redelivery | Requires an inbox table and a check on every incoming event |
| Saga (choreography) | Decentralized, minimal new infrastructure | Hard to see overall process state; compensation logic spread across services |
| Saga (orchestration) | Centralized visibility and control over the process | New orchestrator dependency; every step now depends on it |

## When you would NOT reach for the outbox/saga machinery

If a single service's own database already holds everything a business
operation touches, none of this is needed — a plain ACID transaction
handles atomicity natively, and introducing an outbox table, an inbox
table, or a saga orchestrator adds real complexity for no benefit. Reach
for the outbox pattern specifically when a local state change must reliably
result in a message being published; reach for the inbox pattern when a
consumer's business logic isn't naturally idempotent and duplicate
processing would cause real harm; reach for sagas specifically when a
business operation genuinely spans multiple independently-owned services
with no shared database — not as a default architecture for any
multi-step process that happens to touch more than one table.

## Common Interview Questions

- What is the dual-write problem, and why can't reordering the two writes
  fix it?
- How does the transactional outbox pattern achieve atomicity between a
  database write and an eventual message publish?
- What does the outbox relay do, and why is it safe for it to publish the
  same event more than once?
- What is the inbox pattern, and how does it relate to idempotency
  (chapter 3)?
- What is a saga, and why can't a traditional distributed transaction
  (two-phase commit) be used instead across independent services?
- What is a compensating transaction, and why is it not simply an
  automatic rollback?
- Compare choreography and orchestration as saga coordination styles.

## Staff-level Follow-ups

- "Walk me through exactly what happens, step by step, if your outbox
  relay crashes immediately after publishing an event but before marking
  it as published in the outbox table. Is this a problem? Why or why not?"
- "Design a saga for placing an order that involves inventory reservation,
  payment, and shipping. For each step, name the specific compensating
  transaction, not just 'roll it back.'"
- "Your team is debating choreography versus orchestration for a
  7-step saga with complex conditional branching on failure. Make the case
  for orchestration here, specifically."
- "A payment has already been charged and the customer has been notified,
  and now a later step in the saga fails. What does 'compensating' the
  payment step actually look like, concretely, and why is it different
  from a database rollback?"

## Common Mistakes

- Proposing to fix the dual-write problem by simply reordering the
  database write and the message publish, without recognizing the
  fundamental problem persists either way.
- Treating the outbox relay's occasional duplicate publish as a new
  problem, rather than recognizing it as ordinary at-least-once delivery
  that downstream consumers already need to handle.
- Designing a saga's happy path without designing compensating
  transactions for each step up front.
- Proposing a distributed two-phase-commit transaction across
  independently-owned services instead of a saga, without acknowledging
  the availability and coupling cost that imposes.

## Red Flags

- Cannot explain why reordering a database write and a message publish
  doesn't solve the dual-write problem.
- Unfamiliar with the outbox pattern as the standard solution to
  reliable event publication tied to a local transaction.
- Cannot name a concrete compensating transaction for a saga step when
  asked, defaulting to "just roll it back."
- Proposes two-phase commit across independent services as a casual
  default without discussing its availability cost.

## Key Takeaways

- The dual-write problem — atomically updating a database and publishing
  a message to a separate broker — has no clean solution by reordering
  operations; it is a direct instance of the partial-failure problem from
  section 01.
- The transactional outbox pattern solves this by writing the
  to-be-published event to a table in the same local database transaction
  as the business state change, then relying on a separate relay process
  to reliably (at-least-once) get it onto the broker.
- The inbox pattern mirrors this on the consuming side, using a
  transactionally-consistent inbox table to detect and ignore duplicate
  event deliveries before business logic executes twice.
- The saga pattern coordinates a business operation across multiple
  independently-owned services via a sequence of local transactions and
  events, using explicit, business-meaningful compensating transactions
  instead of a distributed rollback, because a distributed transaction
  across independent services would undermine their independent
  availability.
- Compensating transactions must be designed deliberately per step — they
  are not automatic undos, especially once a step has caused a real,
  externally-visible effect.
- Choreography suits simple sagas with few steps; orchestration suits
  complex sagas needing centralized visibility and control, at the cost of
  a new shared dependency.
