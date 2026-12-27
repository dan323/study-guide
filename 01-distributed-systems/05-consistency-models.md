# Consistency Models

## Motivation

Chapter 4 used the word "consistency" as if it were a single yes/no
property a system either has or doesn't. In reality, "consistency" names a
whole spectrum of guarantees, each with a precise definition, and each
implying a different set of legal behaviors a system may exhibit,
different implementation costs, and different mental burdens on the
application developer who has to reason about what a read might return.

This matters at the Staff level because "we chose eventual consistency"
is close to meaningless without qualification — eventual consistency is the
weakest member of a large family, and the specific guarantees a system
actually provides (does a client ever see its own writes disappear? can two
clients observe operations in different orders? can a read go backward in
time relative to an earlier read by the same client?) determine what bugs
are and aren't possible in the application built on top of it. Being able
to place a system precisely on this spectrum — not just say "strong" or
"eventual" — is what separates a Staff-level conversation from a
buzzword exchange.

## Intuition

Think of consistency models as answering a single recurring question:
**"Given what I already know happened, what is a read allowed to show me
next?"** The models differ only in how much freedom they give the system to
answer with something surprising.

A live collaborative document, where everyone sees edits appear near-
instantly in a plausible order, sits near one end of the spectrum. A group
chat where messages sometimes arrive out of order on your phone but
eventually settle into a full, correct history sits somewhere in the
middle. A globally distributed name-resolution record that takes minutes
to propagate, where different users might see the old or new value
depending on which resolver they hit, sits near the other end. All three
are "eventually correct" — they differ enormously in what you're allowed
to observe *before* eventually.

## Deep explanation

### The models, and which implies which

<a id="fig-consistency-spectrum"></a>
**Figure 1.5.1: which consistency guarantees imply which**

```mermaid
flowchart TD
    A["Linearizability<br/>(single-object)"] --> B["Sequential consistency"]
    B --> C["Causal consistency"]
    C --> D["Read-your-writes"]
    C --> M["Monotonic reads"]
    C --> W["Monotonic writes"]
    E["Eventual consistency<br/>(replicas converge)"]
```

An arrow means "also guarantees". This is not a single line from strong to
weak. Read-your-writes, monotonic reads and monotonic writes are separate
*session guarantees*, none of which implies another. Causal consistency
gives all three, provided a client stays with one replica or carries its
causal history with it. Eventual consistency stands apart: it promises that
replicas converge, which none of the session guarantees promises by itself,
and it promises nothing about what a client sees in the meantime. Giving up
guarantees buys lower latency and/or higher availability — the ELC half of
PACELC from the previous chapter, made concrete.

### Linearizability

**Linearizability** (sometimes called "strong consistency," though that
term is used loosely enough elsewhere that it's worth naming precisely)
requires that the system behave as if there were only a single copy of the
data, and every operation appears to take effect atomically at some point
between when it was invoked and when it completed — and crucially, that
single global order is consistent with real, wall-clock time: if operation
A completes before operation B begins (in real time), every observer must
see A before B.

<a id="fig-linearizability-read-after-ack"></a>
**Figure 1.5.2: under linearizability, every reader sees the write immediately after its ack**

```mermaid
sequenceDiagram
    participant W as Writer
    participant Sys as System
    participant R1 as Reader 1
    participant R2 as Reader 2

    W->>Sys: write(x = 5)
    Sys-->>W: ack
    Note over R1,R2: Any read starting after<br/>the ack must see x = 5.<br/>No reader may see a stale value.
    R1->>Sys: read(x)
    Sys-->>R1: 5
    R2->>Sys: read(x)
    Sys-->>R2: 5
```

This is the strongest, most intuitive model — it behaves like a single
variable that a single-threaded program reads and writes. One machine does
not give it for free once several threads are involved: without
synchronization, compiler and CPU reordering (including writes still
sitting in a core's store buffer) can show a thread stale or out-of-order
values. Providing it
across multiple nodes is expensive: it generally requires every write (and
often every read, unless read from a designated up-to-date replica) to
coordinate with enough other nodes to rule out a stale answer, which costs
a network round trip — directly incurring the EL cost from PACELC.
Linearizability is what CAP's "C" refers to.

### Sequential consistency

**Sequential consistency** drops the real-time constraint but keeps a
single global order: all operations from all clients appear to execute in
*some* sequential order, and each client's own operations appear in the
order that client issued them — but that global order doesn't have to
match wall-clock time. Concretely: if you and a colleague each
independently write to a shared value with no communication between you,
sequential consistency allows the system to decide either write "happened
first" in its single global order, as long as it's consistent about that
choice for everyone. What it forbids is two observers disagreeing about
which write came first, or a client seeing its own writes out of the order
it made them.

This distinction rarely comes up in typical CRUD systems (most engineers
never need to distinguish it from linearizability), but it matters in
systems that reorder for performance while still wanting a single agreed
history — and it is a common precise-definitions trap in interviews: "does
sequential consistency require real-time ordering?" (No — that's
linearizability's extra requirement.)

### Causal consistency

**Causal consistency** only requires operations that are *causally
related* to be seen in the same order by everyone; operations with no
causal relationship (concurrent, independent writes) may be seen in
different orders by different observers, and that's considered correct.

The canonical example is a comment thread: if user A posts "just shipped a
big refactor" and user B replies "nice work," every observer must see A's
post before B's reply — reversing them would be nonsensical (a reply to a
post that, from the reader's point of view, doesn't exist yet). But if
user C, unrelated to A or B, posts something at roughly the same time,
different readers are allowed to see C's post interleaved differently
relative to A/B's exchange — there's no causal link, so no ordering
requirement exists between them.

<a id="fig-causal-consistency-comment-thread"></a>
**Figure 1.5.3: causally related posts are ordered for all; unrelated post C is not**

```mermaid
sequenceDiagram
    participant A as User A
    participant B as User B
    participant C as User C (unrelated)

    A->>A: posts "shipped the refactor"
    Note over A,B: B's reply causally depends on<br/>having seen A's post
    B->>B: replies "nice work"
    Note over C: C's post is causally<br/>independent of A/B

    Note over A,C: Every reader must see A before B.<br/>Readers may see C before, between,<br/>or after A/B — any order is valid.
```

Implementing causal consistency requires tracking causality explicitly —
this is exactly what vector clocks (chapter 9) exist to do: give every
operation enough metadata that the system can determine "did the writer of
this operation know about that other operation when they made this one,"
without needing a single global clock.

### Read-your-writes / session consistency

**Read-your-writes** is a narrower, pragmatic guarantee: a specific client
will always see its own prior writes on subsequent reads, even if it might
not immediately see other clients' writes. This is the single most common
consistency complaint in production eventually-consistent systems — a user
updates their profile picture, refreshes the page, and sees the old one
because their read was served by a replica that hadn't yet received the
write. Read-your-writes fixes exactly this symptom without paying for full
linearizability: the common implementation is to route a client's reads to
the same replica that served its writes (session affinity, often via a
sticky session or by tracking the version/offset that client last wrote and
requiring reads to come from a replica that has caught up to at least that
version).

**Session consistency** generalizes this to a broader set of guarantees
scoped to a single client session: monotonic reads (a client never sees
data go backward in time across successive reads — it might see stale
data, but never data staler than what it already saw) and monotonic writes
(a client's writes are applied in the order it issued them). These are
weaker than causal consistency (they only apply within one client's
session, not across all causally related operations system-wide) but are
often exactly what a typical web/mobile application actually needs: the
user's own experience should feel coherent, even if other users'
experiences of the same data are momentarily out of sync with each other.

### Eventual consistency

**Eventual consistency** is the weakest useful guarantee: if no new writes
occur to a given piece of data, all replicas will *eventually* converge to
the same value — with no bound on how long "eventually" takes, and no
guarantee about what intermediate reads return in the meantime (they could
return any previously written value, in any order, until convergence).
This is the model most people mean when they say "eventually consistent,"
and it is the model that requires the least coordination, hence the lowest
latency and highest availability — it's the AP/EL corner of PACELC in its
purest form.

Critically, "eventual consistency" alone says nothing about read-your-
writes, monotonic reads, or causal ordering — a system can be purely
eventually consistent and still let a user see their own edit disappear on
refresh. This is why production systems described as "eventually
consistent" almost always layer additional guarantees on top (read-your-
writes being the most common) rather than shipping the bare minimum
guarantee, because the bare minimum is a genuinely confusing user
experience.

### A worked comparison table

| Model | Real-time ordering required? | Cross-client ordering agreement? | Same-client ordering guaranteed? | Typical cost |
|---|---|---|---|---|
| Linearizability | Yes | Yes (single global order) | Yes | Highest — coordination on every op |
| Sequential consistency | No | Yes (single global order, not necessarily real-time) | Yes | High |
| Causal consistency | No | Only for causally related ops | Yes | Moderate — needs causality tracking (vector clocks) |
| Read-your-writes / session | No | No | Yes, within a session | Low — session routing/version tracking |
| Eventual consistency | No | No | Not guaranteed | Lowest — no coordination required |

### Choosing a model in practice

The Staff-level skill is not memorizing this table — it's mapping specific
product requirements onto the weakest model that still satisfies them,
because weaker models are cheaper and more available. Concretely:

- An account balance or inventory count that gates a business decision
  (can this order be fulfilled?) generally needs linearizability: an atomic
  conditional write or serializable transaction at a single authority.
  Causal consistency is not enough, because two concurrent withdrawals or
  orders can both succeed and oversell — and the cost of occasionally being
  slow is far lower than the cost of being wrong.
- A user's own profile edits need, at minimum, read-your-writes — anything
  weaker produces a visibly broken-feeling product ("I just changed my
  name and it reverted") even though the underlying data is not
  meaningfully "wrong" in a business sense.
- A "likes" counter or view count is a good candidate for pure eventual
  consistency — nobody is harmed by seeing 1,204 instead of 1,206 for a few
  seconds.
- A chat application's message ordering within one conversation typically
  needs causal consistency (replies must follow the messages they reply
  to) but not linearizability across unrelated conversations.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Linearizability everywhere | Simplest mental model for developers — behaves like a single machine | Highest latency, lowest availability under partition; often needlessly expensive for data that doesn't need it |
| Causal consistency | Correct-feeling ordering for related events without full coordination cost | Requires explicit causality tracking (vector clocks / version vectors), added metadata and complexity |
| Read-your-writes only | Fixes the most user-visible eventual-consistency complaint cheaply | Does not protect against seeing other users' stale data, or against complex multi-step interactions |
| Pure eventual consistency | Lowest latency, highest availability, simplest replication | Requires the application to tolerate (or explicitly reconcile) conflicting and out-of-order writes |

## When you would NOT reach for the strongest model

Defaulting to linearizability across an entire data model is a common
overcorrection once engineers learn how confusing weaker models can be.
The cost is real and continuous: every write (and often every read) now
pays a coordination round trip, even for data where staleness is
completely harmless. The Staff-level default is to start from the weakest
model that satisfies the actual product requirement for *that specific
piece of data*, and move up the spectrum only where a concrete, named
failure mode (double-spending, an invariant violation, a user-visible
"my own edit disappeared" bug) justifies the cost.

## Common Interview Questions

- Define linearizability precisely. How does it differ from sequential
  consistency?
- What is causal consistency, and how does a system determine whether two
  operations are causally related?
- What is read-your-writes consistency, and why is it usually implemented
  via session routing rather than full linearizability?
- Why is "eventual consistency" alone an insufficient description of a
  system's actual guarantees?
- Give an example of data within one product that should use a strong
  consistency model, and data that should use a weak one, with
  justification for each.

## Staff-level Follow-ups

- "A user reports that after updating their shipping address, an order
  placed seconds later shipped to the old address. Which consistency
  guarantee was missing, and how would you fix it without making every
  read in the system linearizable?"
- "You're adding a 'trending now' counter that updates from millions of
  events per second. What consistency model do you pick, and why is
  linearizability the wrong choice here even though it's the 'safest'
  sounding option?"
- "Explain how you'd implement read-your-writes in a system with multiple
  read replicas behind a load balancer, without pinning every client to a
  single replica forever."
- "Walk me through why causal consistency needs more than just timestamps
  to implement correctly." (Expected: leads into vector clocks, chapter 9.)

## Common Mistakes

- Using "strong consistency" and "eventual consistency" as the only two
  points on the spectrum, ignoring causal and session-level models that
  are often the actual right fit.
- Assuming "eventually consistent" implies read-your-writes or monotonic
  reads — it implies neither unless explicitly built in.
- Applying linearizability to an entire system's data model by default,
  rather than choosing per data type based on actual requirements.
- Confusing sequential consistency with linearizability by assuming
  sequential consistency requires real-time ordering.

## Red Flags

- Cannot articulate a consistency model stronger than "eventual" and
  weaker than "strong" (i.e., unaware of causal or session consistency).
- Believes eventual consistency automatically implies a user will always
  see their own writes.
- Defaults every design to the strongest consistency model without
  discussing the latency/availability cost.
- Cannot explain, even at a high level, how a system would track causal
  relationships between operations.

## Key Takeaways

- Consistency is not a binary: linearizability, sequential consistency,
  causal consistency, the session guarantees such as read-your-writes, and
  eventual consistency each make a different, precise promise. Not all of
  them are comparable as stronger or weaker.
- Linearizability is the strongest and most intuitive model but the most
  expensive, because it requires coordination on effectively every
  operation — this is the direct cost side of PACELC's ELC tradeoff.
- Causal consistency preserves the ordering of related events without
  requiring a single global order for unrelated ones, and requires
  explicit causality tracking to implement.
- Read-your-writes/session consistency is a cheap, narrow fix for the most
  common user-visible consistency complaint, and is frequently sufficient
  where full causal or linearizable guarantees are not needed.
- The Staff-level skill is choosing the weakest consistency model that
  satisfies a specific piece of data's actual requirements, per data type,
  rather than picking one model for an entire system.
