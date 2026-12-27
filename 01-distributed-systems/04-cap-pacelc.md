# CAP Theorem and PACELC

## Motivation

Chapter 3 ended with network partitions forcing an explicit choice: when a
subset of nodes can't reach another subset, do you keep serving requests on
both sides (risking divergent data) or refuse to serve on at least one side
(preserving a single consistent view at the cost of availability)? This
chapter formalizes that choice, names it precisely, and — just as
importantly — corrects the ways it is routinely misquoted in interviews and
in casual engineering conversation.

CAP is one of the most cited and least precisely understood results in
distributed systems. Staff-level candidates are expected not just to state
it, but to explain its actual scope (it says something very narrow, about
behavior *during a partition*, not a general three-way tradeoff you're
always making), and to know PACELC, the extension that fixes CAP's biggest
blind spot: it says nothing about what happens when the network is fine.

## Intuition

Imagine two bank branches of the same institution, connected by a phone
line so tellers can confirm balances with each other before approving a
withdrawal. One day, the phone line goes down. A customer walks into branch
A and asks to withdraw the account's entire balance.

The manager at branch A has exactly two choices:

1. **Refuse to process the withdrawal** until the phone line is restored,
   because branch A can't confirm the customer hasn't already withdrawn
   everything at branch B. (Consistency preserved, availability lost — for
   this request, right now.)
2. **Approve the withdrawal anyway**, trusting the last known balance, and
   reconcile with branch B once the line is back up. (Availability
   preserved, consistency at risk — if the customer did the same thing at
   branch B, the bank has now paid out twice what the account held.)

There is no third option that lets branch A both serve the customer *and*
guarantee correctness relative to branch B, *while the phone line is down*.
That constraint — only while the phone line is down — is the entire scope
of CAP, and it's the detail most casual explanations drop.

## Deep explanation

### What CAP actually claims

The CAP theorem, first stated informally by Eric Brewer (2000) and later
formally proven by Gilbert and Lynch (2002), concerns three properties of a
distributed data store:

- **Consistency (C)** — here meaning *linearizability*: every read
  receives either the most recent write's value or an error — it behaves
  as if there were only one copy of the data, updated atomically. (This is
  a much stronger, narrower meaning of "consistency" than the C in ACID —
  conflating them is one of the most common interview mistakes, and worth
  flagging explicitly if an interviewer uses the word ambiguously.)
- **Availability (A)** — every request to a non-failing node receives a
  (non-error) response, without guarantee that it contains the most recent
  write.
- **Partition tolerance (P)** — the system continues to operate despite an
  arbitrary number of messages being dropped or delayed between nodes.

Gilbert and Lynch's proof shows: **when a network partition occurs, a
system must choose between consistency and availability — it cannot
provide both.** If two nodes cannot communicate and both receive a write to
the same key, either one of them rejects the write (or the read) to
preserve consistency, or both accept it and the system is no longer
consistent.

<a id="fig-cap-partition-choice"></a>
**Figure 1.4.1: during a partition, a system must choose CP or AP**

```mermaid
flowchart TD
    P["Network partition occurs"] --> Choice{"System must choose"}
    Choice -->|"Reject writes/reads on<br/>the minority/unreachable side"| CP["CP: Consistent,<br/>not available during partition"]
    Choice -->|"Accept writes/reads on<br/>both sides independently"| AP["AP: Available,<br/>not consistent during partition"]
```

The diagram shows the usual illustration, not a classification of every
system. The choice can differ between reads and writes, and many real
configurations provide neither linearizability nor CAP's strict
availability.

### The most common misreading: "pick two of three"

The "pick two of three" mnemonic — CA, CP, or AP — is the version most
engineers half-remember, and it is subtly wrong in an important way:
**partition tolerance is not optional** for any system that spans more than
one node connected by an unreliable network — which, per chapter 3, is
every real network. A single-node database is trivially CA (no partition
is possible because there's nothing to partition from), but the instant you
have two nodes talking over a network that can drop packets, partitions
are a *when*, not an *if*. So "CA" is not a real design choice for a
distributed system — it's what you get by not being distributed. The
actual choice practitioners face is only between CP and AP, and only
*during* an active partition — which is why treating CAP as something you
tune all the time, rather than something that only bites during the rare
window when a partition is actually happening, is the second most common
misreading.

### Why "consistency" here is not what most engineers assume

Engineers coming from relational databases hear "C" and think of ACID's
consistency (application-defined invariants always hold — e.g., a foreign
key always references an existing row). CAP's C is different and stricter:
it's about the *recency* of what a read returns relative to the most recent
acknowledged write, as if the whole system were a single copy of the data.
A system can maintain every ACID invariant on each individual replica and
still fail CAP-consistency, because CAP-consistency is fundamentally about
cross-node agreement on the latest value, not about intra-node data
integrity. Being explicit about this distinction, unprompted, is a strong
Staff-level signal.

### PACELC: CAP's missing half

CAP only describes system behavior **during a partition**. It says
nothing about the vastly more common case: the network is fine, no
partition is happening, and yet the system *still* has to make a tradeoff,
this time between latency and consistency. Daniel Abadi proposed PACELC
(2010) precisely to name this second, always-present tradeoff:

```
if Partition:
    choose Availability or Consistency      (this is CAP)
else (Else, i.e. normal operation):
    choose Latency or Consistency           (this is the "ELC" part)
```

The reasoning: even with a perfectly healthy network, achieving strong
consistency across replicas (e.g., synchronously waiting for a quorum of
replicas — or all of them — to acknowledge a write before returning success
to the client) costs latency, because the client-visible operation now has
to wait on a round trip to other nodes, potentially in other regions (see
chapter 2's latency floor). A system can instead return as soon as *one*
node (the one the client talked to) has the write, propagating to other
replicas asynchronously — lower latency, but a read hitting a different
replica milliseconds later might return stale data.

<a id="fig-pacelc-latency-consistency"></a>
**Figure 1.4.2: PACELC's normal-operation tradeoff between latency and consistency**

```mermaid
flowchart TD
    Op["Every operation, every single time,<br/>partition or not"] --> Tradeoff{"Latency vs. Consistency"}
    Tradeoff -->|"Wait for quorum/all replicas<br/>before acknowledging"| StrongC["Strong consistency,<br/>higher latency"]
    Tradeoff -->|"Acknowledge after local write,<br/>replicate asynchronously"| LowL["Low latency,<br/>eventual consistency"]
```

This is the far more consequential tradeoff in day-to-day system design,
because partitions are rare (hopefully — minutes per year for a
well-run multi-region deployment) while every single request incurs the
latency/consistency tradeoff, all the time. A Staff Engineer designing a
new service spends far more of their tradeoff-reasoning budget on ELC than
on CAP, precisely because ELC is the tradeoff you're making on every
request, not just during rare partition windows.

### Classifying real systems under PACELC

| System (illustrative configuration) | During partition | Normal operation |
|---|---|---|
| Single-region relational database with synchronous replica | CP (rejects writes if it can't reach the sync replica) | EC (waits for replica ack — higher latency, strong consistency) |
| Leaderless store configured for quorum reads/writes (R+W>N) | Tunable — can be configured CP or AP-leaning per operation | EC-leaning (quorum wait adds latency vs. reading from one node) |
| Leaderless store configured for single-node reads/writes (R=1, W=1) | AP (keeps serving on both sides of a partition) | EL (fast, but reads may return stale data) |
| Multi-region active-active store with async cross-region replication | AP (each region keeps serving independently) | EL (each region answers locally without waiting on distant regions) |

The exact classification depends on configuration, not just the product
name — many modern databases let you tune consistency level per query
(e.g., choosing how many replicas must acknowledge a write, or whether a
read is allowed to return a possibly-stale local value), which means "is
this database CP or AP" is often the wrong question; the right question is
"how is *this specific operation* configured, and what does that imply?"

One caveat on the quorum row: R+W>N only guarantees that read and write
quorums overlap. By itself it does not give the linearizability that CAP's
"C" means — sloppy quorums, concurrent writes, and partially failed writes
can all still produce stale or inconsistent reads.

### Why this matters for interview-style reasoning

A very common Staff-level prompt is some variant of "design a system that
needs to handle both financial transactions and activity-feed updates."
The correct answer is not "pick CP or AP for the whole system" — it's
recognizing that different data within the same product has different
tradeoff requirements: account balance mutations plausibly need CP/EC
(reject rather than risk double-spending), while a social activity feed can
comfortably be AP/EL (showing a slightly stale feed is a far smaller
problem than an unavailable app). Treating CAP/PACELC as a single global
knob for an entire system, rather than a per-data-type or per-operation
decision, is a common and telling mistake.

## Tradeoffs

| Choice | Gains | Costs | Fits |
|---|---|---|---|
| CP (reject during partition) | No divergent/stale data ever returned | Reduced availability exactly when a partition happens | Financial ledgers, inventory counts, anything where a wrong answer is worse than no answer |
| AP (serve on both sides during partition) | Always responsive, even mid-partition | Risk of conflicting writes needing reconciliation after healing | Social feeds, presence indicators, shopping carts, anything where staleness is tolerable and availability matters more |
| EC (wait for strong consistency in normal operation) | Every read reflects the latest write | Added latency on every request, even with a healthy network | Coordination data (leader election state, config), anything where an inconsistent read causes real harm |
| EL (return fast, replicate async in normal operation) | Lower latency on the common path | Reads may return stale data, even absent any partition | High read volume with tolerance for slight staleness (product catalogs, view counts, most read-heavy APIs) |

## When you would NOT reach for strong consistency by default

Defaulting every read path to strong consistency (waiting for a quorum or
for a synchronous replica) is one of the most common over-engineering
mistakes in system design interviews and in real architecture reviews: it
adds latency to every request in exchange for a guarantee that most read
paths (view counts, activity feeds, non-critical dashboards) don't actually
need. The Staff-level move is to ask, for each *specific* piece of data,
"what actually breaks if this read is a few hundred milliseconds stale?" —
and reserve strong consistency for the narrow set of operations where the
answer is "money is lost" or "an invariant the business depends on is
violated."

## Common Interview Questions

- State the CAP theorem precisely — what are C, A, and P, and what exactly
  does the theorem claim?
- Why is "CA" not a meaningful choice for a genuinely distributed system?
- How is CAP's "Consistency" different from ACID's "Consistency"?
- What does PACELC add that CAP doesn't cover?
- Give an example of two different pieces of data within the same product
  that should sit on opposite sides of the AP/CP line.
- Is a specific named database CP or AP? (Expected: push back on the
  premise — it depends on configuration, not just the product.)

## Staff-level Follow-ups

- "You're designing a multi-region order-processing system. Which parts of
  the data model need CP/strong consistency, and which can be AP/eventually
  consistent? Justify each choice."
- "A partition just healed and you have conflicting writes to the same
  record from two regions. Walk me through your reconciliation strategy,
  and what determines which write 'wins.'"
- "Your team wants to add synchronous cross-region replication to reduce
  the chance of data loss. What does this cost on the latency side, and how
  would you quantify whether it's worth it?"
- "Explain why partitions are rare but the latency/consistency tradeoff is
  constant, and why that changes where you spend your design effort."

## Common Mistakes

- Reciting "pick two of three" as if CA were a real, available option for
  a multi-node system.
- Conflating CAP's linearizability-based consistency with ACID consistency
  (application invariants).
- Treating CAP/PACELC as a single global choice for an entire system rather
  than a per-operation or per-data-type decision.
- Forgetting that CAP only describes behavior during an active partition,
  and ignoring PACELC's latency/consistency tradeoff that applies at all
  other times.
- Naming a specific database product and asserting it is "CP" or "AP" as an
  absolute, ignoring that most systems are configurable per-operation.

## Red Flags

- Cannot state what happens to a system during a partition beyond reciting
  the acronym.
- Believes CA is achievable for a real multi-node distributed system.
- Cannot explain PACELC or acknowledge that a latency/consistency tradeoff
  exists even when there's no partition.
- Applies one consistency model to an entire system design without
  considering that different data may need different tradeoffs.

## Key Takeaways

- CAP applies narrowly: during an active network partition, a system must
  choose between consistency (reject requests it can't verify are current)
  and availability (serve requests that might be stale or conflicting).
- Partition tolerance isn't a choice for a genuinely distributed system —
  it's a fact of operating over an unreliable network — so the real
  decision is CP vs. AP, and only during partitions.
- PACELC covers the more common case: even absent a partition, a system
  trades latency against consistency on every operation, because achieving
  strong consistency requires waiting on other nodes.
- CAP's "Consistency" (linearizability, a cross-node recency guarantee) is
  a different and stricter concept than ACID's "Consistency"
  (application-level invariants) — conflating them is a common and
  telling mistake.
- The right level of granularity for this tradeoff is per-operation or
  per-data-type, not per-system: different data within the same product
  legitimately warrants different points on the CP/AP and EC/EL spectrum.
