# CQRS and Event Sourcing

## Motivation

Every pattern so far in this section has treated "the current state of the
business data" as living in a conventional table that gets overwritten in
place — an order row whose `status` column changes from `pending` to
`paid` to `shipped`, destroying the previous value each time. This final
chapter of the messaging section asks: what if you never overwrite state
at all, and instead treat the *sequence of things that happened* as the
single source of truth, deriving current state (and any other view of the
data you need) from that sequence whenever required? This is **event
sourcing**, and it pairs naturally with **CQRS** (Command Query
Responsibility Segregation), which separates the model used to accept and
validate changes from the model(s) used to answer queries.

These two patterns show up disproportionately often in Staff-level system
design interviews for domains with a genuine audit or "how did we get
here" requirement — financial ledgers, inventory systems, anything
involving dispute resolution — because they solve a problem conventional
CRUD storage structurally cannot: conventional storage keeps only the
current state and discards the history of how it got there, unless you
separately and manually engineer an audit log. Event sourcing makes the
history the *primary* artifact, and the current state a derived,
reconstructable view.

## Intuition

A conventional database row is like a whiteboard: you erase the old value
and write the new one. If someone asks "what did this say three revisions
ago," the whiteboard has no idea — that information is gone the moment it
was overwritten.

A bank's paper ledger, historically, worked the opposite way: every
transaction was a new line, appended below the last, never erased. The
"current balance" wasn't stored anywhere directly — it was *calculated* by
summing every line in the ledger up to now. If a clerk needed to know the
balance as of last Tuesday, they didn't need a separate "balance as of
Tuesday" record — they just summed the ledger up through Tuesday's last
entry. Event sourcing is this ledger model, applied to arbitrary
application state instead of just financial balances.

## Deep explanation

### CQRS: separating reads from writes, structurally

**Command Query Responsibility Segregation** separates the model that
handles **commands** (requests to change state, validated against business
rules) from the model that handles **queries** (requests to read state,
optimized for whatever shape the reader actually needs). In a
conventional design, one data model (one set of tables) serves both
purposes — which forces compromises: a schema normalized enough to
enforce write-side invariants cleanly is often awkward and slow to query
for read-heavy use cases (requiring joins across many tables to answer a
question a reader asks constantly), and a schema denormalized for
fast reads makes enforcing write-side invariants harder.

<a id="fig-cqrs-write-read-model-split"></a>
**Figure 2.6.1: one write model feeding two independently-shaped, event-synchronized read models**

```mermaid
flowchart LR
    Client -->|command: PlaceOrder| WriteModel["Write model<br/>(normalized, enforces invariants)"]
    WriteModel -->|publishes events| Sync["Synchronization<br/>(event-driven)"]
    Sync --> ReadModel1["Read model 1:<br/>order summary view<br/>(denormalized for UI)"]
    Sync --> ReadModel2["Read model 2:<br/>analytics aggregate<br/>(denormalized for reporting)"]
    Client -->|query| ReadModel1
    Client -->|query| ReadModel2
```

CQRS's core move is to let the write model be shaped purely around
correctly validating and applying commands (enforcing invariants, staying
normalized, whatever makes writes correct and simple to reason about), and
let one or more read models be shaped purely around efficiently answering
specific queries (denormalized, pre-joined, indexed exactly for the
access pattern needed) — with an explicit, usually asynchronous,
event-driven synchronization mechanism keeping the read models updated
from the write model's changes. This directly reuses the messaging
machinery from earlier in this section: the write model publishes events
(via the outbox pattern, chapter 5, for reliability) whenever state
changes, and each read model is simply a consumer of those events,
projecting them into whatever shape best serves its queries.

The consistency implication is significant and must be stated plainly:
when read models are updated asynchronously from the write model, as they
usually are, they are **eventually consistent** with it (section 01, chapter 5) — a query
against a read model immediately after a command has been accepted may not
yet reflect that command's effect. This is a real, user-visible tradeoff
(a classic manifestation being "I just placed an order and it doesn't show
up in my order history yet"), and it needs the same treatment section 01
chapter 5 recommended: apply a stronger guarantee (e.g., read-your-writes,
by routing a user's own immediate post-write read to the write model
directly, or to a read model known to have caught up) specifically where
this staleness would be visibly broken, rather than solving it everywhere
at the cost of losing CQRS's benefits entirely.
CQRS does not require asynchrony: a read model updated in the same
transaction as the write has no projection lag, though reading it from a
lagging replica can still return old data. Every write then pays for that
update, which is simplest when both models share a transactional store;
separate stores need a distributed commit such as two-phase commit.

### Event sourcing: the log as the source of truth

**Event sourcing** stores every state change as an immutable, appended
event, and derives current state by replaying (folding over) the full
sequence of events for a given entity, rather than storing current state
directly.

<a id="fig-event-sourcing-fold-to-state"></a>
**Figure 2.6.2: an order's current state derived by folding over its full event history**

```mermaid
flowchart TD
    E1["OrderCreated"] --> E2["ItemAdded: widget x2"]
    E2 --> E3["ItemAdded: gadget x1"]
    E3 --> E4["PaymentReceived: $45.00"]
    E4 --> E5["OrderShipped"]
    E1 -.->|"fold/replay all events"| State["Current state:<br/>order with 2 items, paid,<br/>shipped, total $45.00"]
```

Concretely, "current state" is computed as `reduce(apply_event, initial_state,
event_1, event_2, ..., event_N)` — the same fold/reduce operation familiar
from functional programming, applied to a domain entity's full event
history instead of a list of numbers. This has several consequences that
are worth stating precisely because they're what event sourcing actually
buys you, beyond "it's like Kafka but for one entity":

- **Complete audit history for free.** Because every change is an
  immutable event, you automatically have a full record of exactly what
  happened, when, and (if captured in the event) why or by whom — without
  building and maintaining a separate audit-log system that could itself
  drift out of sync with the "real" data.
- **Temporal queries.** "What did this order look like as of last
  Tuesday" is answered by folding only the events up to that point in
  time — a query conventional CRUD storage cannot answer at all unless a
  separate versioning/audit mechanism was built specifically for it.
- **New read models can be built retroactively.** If a new reporting
  requirement appears — "we now need to track total time-in-transit per
  order" — and that information was implicitly present in the existing
  event stream all along (order-shipped and order-delivered events with
  timestamps), a new read model can be built by replaying the *entire
  historical event log* through new projection logic, producing correct
  historical values for data that existed before anyone thought to ask this
  question — directly reusing the log-structured broker replay capability
  from chapter 1 of this section, but now framed as a first-class
  application design pattern rather than an operational detail of the
  messaging layer.
- **Natural fit with CQRS.** The event log is exactly the mechanism CQRS's
  read-model synchronization needs — read models are, precisely, folds
  over the event stream projected into a query-friendly shape. Event
  sourcing and CQRS are frequently adopted together because each supplies
  what the other needs: CQRS needs a reliable stream of changes to build
  read models from, and event sourcing needs *some* reason to justify its
  added complexity, which building multiple denormalized read models
  efficiently is exactly.

### The cost: replay time and snapshots

Folding over an entity's entire event history to compute its current state
becomes slow once that history grows large — an order with 5 events folds
instantly; a long-lived entity (a user account active for years, a
long-running subscription) with tens of thousands of events does not. The
standard mitigation is **snapshotting**: periodically (e.g., every N
events, or on a schedule) persist the computed current state as of a
specific event, so that reconstructing current state only requires
replaying events *since* the last snapshot, not from the beginning of
time.

<a id="fig-snapshot-plus-replay"></a>
**Figure 2.6.3: reconstructing state from a snapshot plus only the events since it**

```mermaid
flowchart LR
    Snap["Snapshot at event 1000<br/>(pre-computed state)"] --> E1001["Event 1001"]
    E1001 --> E1002["Event 1002"]
    E1002 --> Now["Current state = snapshot<br/>+ fold(events 1001..1002)"]
```

Snapshotting reintroduces a cached, precomputed value alongside the
authoritative event log — but critically, the snapshot is always
*derivable* from the log (it's a cache of a fold result, not a second
source of truth), so if a snapshot is ever found to be wrong (a bug in the
projection logic, corrected later) it can be safely discarded and
regenerated by replaying from a snapshot taken before the bug (earlier ones
may carry it too) or from scratch, which
is precisely the guarantee conventional mutable storage cannot offer once
history has been discarded.

### Schema evolution: the sharp edge of event sourcing

Because old events are never rewritten, a schema or meaning change to an
event type must remain capable of correctly interpreting every version of
that event ever previously written — you cannot simply migrate old rows
in place the way you might with a mutable table's schema migration,
because the old events are the permanent historical record, not a
disposable intermediate state. "Never rewritten" is the model's rule, not a
promise that data is kept forever: retention limits and legal erasure
requests still apply, and have to be designed for, for example by keeping
personal data outside the events or encrypting it with a per-subject key that
can be destroyed. Once history has been removed or made unreadable, a replay
can no longer rebuild everything it once could. Production event-sourced
systems handle schema evolution via explicit event versioning (each event carries a version number,
and the fold/projection logic contains version-aware upgrade logic for
older event shapes) or **upcasting** (a transformation step that converts
an old-version event into the current version's shape before folding,
keeping the fold logic itself simple while pushing version-compatibility
concerns into a separate, explicit layer). This is a genuinely harder,
more persistent maintenance burden than a conventional schema migration,
and it is one of the most common reasons teams that adopt event sourcing
without anticipating it run into real pain a year or two later, once
several event schema versions have accumulated.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| CQRS | Write model optimized for correctness/invariants; read models optimized independently per query need | Read models are eventually consistent with the write model when updated asynchronously; more moving pieces (multiple models, synchronization plumbing) to build and operate |
| Event sourcing | Full audit history, temporal queries and retroactive read-model construction (as far as events are retained), no schema-migration data loss (stored events are not migrated in place) | Slower state reconstruction without snapshotting; permanent schema-evolution burden since old events can never be rewritten |
| Snapshotting | Bounds replay time for long event histories | Adds a derived cache that must be kept correctly regenerable from the log; extra storage and complexity |
| Event versioning / upcasting | Keeps fold/projection logic simple despite evolving event shapes | Ongoing maintenance burden as schema versions accumulate over the system's lifetime |

## When you would NOT reach for CQRS or event sourcing

Both patterns add real, ongoing complexity, and neither should be a
default architectural starting point. CQRS is worth its cost specifically
when write-side invariant enforcement and read-side query performance
genuinely pull the data model in conflicting directions — for a simple
CRUD resource with no such tension, one shared model is simpler and
entirely sufficient. Event sourcing is worth its cost specifically when a
genuine, ongoing business requirement exists for full history, audit
trail, or "what did this look like at time T" queries — not merely because
it sounds architecturally sophisticated. For the majority of business
entities, a conventional table with an explicit, bounded audit-log table
alongside it (recording just the fields that actually need historical
tracking) delivers most of the practical benefit at a fraction of the
schema-evolution and tooling cost of full event sourcing. A very common
and telling Staff-level answer is recommending *against* event sourcing for
a proposed design specifically because the stated requirements don't
actually need temporal queries or retroactive read-model construction —
recognizing unneeded complexity is as much a signal as recognizing where
the pattern genuinely fits.

## Common Interview Questions

- What problem does CQRS solve that a single shared read/write model
  cannot?
- Why are asynchronously updated CQRS read models eventually consistent
  with the write model, and how would you mitigate the user-visible staleness this
  can cause?
- What is event sourcing, and how is "current state" computed if it's
  never stored directly?
- What is snapshotting, and what specific problem does it solve?
- Why is schema evolution harder in an event-sourced system than in a
  conventional mutable-table system?
- When would you specifically recommend against adopting event sourcing
  for a proposed system?

## Staff-level Follow-ups

- "A user reports that after placing an order, their order history page
  doesn't show it for a few seconds. Your system uses CQRS. Explain why
  this happens and how you'd fix the specific user-visible symptom without
  abandoning CQRS."
- "Your team wants to add a new report requiring data that was never
  explicitly stored as a separate field, but was implicitly present in
  historical user actions. How does event sourcing make this possible, and
  how would you build it?"
- "An event-sourced entity now has 200,000 events and reconstructing its
  state takes seconds. Walk me through your fix, and what invariant your
  fix needs to preserve to remain trustworthy."
- "You changed the shape of an `OrderPlaced` event two years ago. Walk me
  through how your projection logic handles both the old and new event
  shapes correctly, forever."
- "A team proposes event sourcing for a simple settings/preferences
  service with no audit requirement. Make the case against it."

## Common Mistakes

- Treating CQRS's read models as if they were strongly consistent with
  the write model by default.
- Proposing event sourcing without a concrete, ongoing requirement for
  audit history or temporal queries — adopting it because it "sounds more
  correct" rather than because it's needed.
- Forgetting that old events must remain forever interpretable, and not
  planning for event schema evolution from the start.
- Treating a snapshot as an independent source of truth rather than a
  regenerable cache of a fold over the event log.

## Red Flags

- Cannot explain why asynchronously updated CQRS read models are
  eventually, not strongly, consistent with the write model.
- Cannot describe how "current state" is derived in an event-sourced
  system, or believes it's stored directly alongside the events.
- Unfamiliar with snapshotting as the standard fix for slow event replay.
- Recommends event sourcing reflexively for any system involving state
  changes, without checking whether audit/temporal requirements actually
  exist.

## Key Takeaways

- CQRS separates the write model (optimized for correctly validating and
  applying commands) from one or more read models (optimized per query
  need), synchronized via the same event-driven machinery covered earlier
  in this section — at the cost, when synchronization is asynchronous, of
  read models being eventually consistent with the write model.
- Event sourcing stores the sequence of things that happened as the
  source of truth, deriving current state by folding over that sequence,
  which provides a full audit history, temporal queries, and the ability
  to build new read models retroactively from historical data, as far as the
  events are still retained and readable.
- Snapshotting bounds replay time for entities with long event histories
  by persisting a periodically-computed, always-regenerable cache of the
  fold result.
- Event sourcing's most persistent cost is schema evolution: old events
  can never be rewritten, so projection logic must remain capable of
  correctly interpreting every version of an event type that has ever
  existed, indefinitely.
- Neither CQRS nor event sourcing should be a default architectural
  choice — both are justified by a specific, concrete requirement (query
  performance tension for CQRS; audit/temporal/retroactive-projection needs
  for event sourcing), not by architectural sophistication for its own
  sake.
