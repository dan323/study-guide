# Failure Models

## Motivation

Chapter 2 established that the network imposes a hard latency floor and
that packets can be delayed, lost, or duplicated. This chapter asks the
harder question that every distributed system eventually has to answer:
**when a remote node stops responding, what actually happened to it, and
can you tell?**

This sounds like a simple question. It is not. It is arguably the single
most important open question in distributed systems, and getting it wrong
— quietly assuming an answer without realizing you've assumed anything —
is the root cause of an enormous fraction of production incidents:
split-brain clusters, duplicate payment processing, data corruption from
two nodes both believing they're the leader, and "impossible" bugs that
only reproduce under real network conditions and never in a unit test.

A Staff Engineer is expected to know, cold, that **you cannot distinguish
a slow node from a dead node using only message timeouts** — and to
understand what that impossibility actually forces every real system to
do about it. This chapter builds the vocabulary (crash-stop, crash-recovery,
omission, Byzantine failure) and the core impossibility result (FLP) that
every consensus algorithm in later chapters is built to work around, not
solve.

## Intuition

Imagine you text a colleague and get no reply for ten minutes. What
happened? Any of the following is consistent with what you observed:

- They're in a meeting and haven't looked at their phone (the message
  arrived, they're just slow to respond).
- Their phone died (they never saw the message, and can't respond even
  when they do see it later).
- Their phone has no signal (the message never arrived at all).
- They replied, but their message got stuck and hasn't reached you yet.
- They replied twice because they thought the first reply didn't send,
  and both are about to arrive.

From your side — the only side you actually observe — every one of these
looks identical: silence, followed by either a reply or nothing at all.
You cannot tell, from the outside, *why* there's silence, and critically,
you cannot even reliably tell *when* to give up waiting, because "they'll
reply in eleven minutes" and "they will never reply" are indistinguishable
until the eleventh minute has passed — and if you don't know the true
bound in advance, you can never be fully sure you've waited long enough.

This is not a contrived analogy. It is a precise statement of the central
problem in distributed failure detection: **absence of a response is not
information about the type of failure — you only get to observe silence,
and silence is consistent with every failure mode there is.**

## Deep explanation

### The failure models

Distributed systems literature classifies failures by how "badly behaved"
a faulty component is allowed to be. They are presented here from the most
restrictive assumption to the most permissive. Treat the order as a
teaching progression, not as strict containment between every neighbor:
crash-recovery adds the problem of lost state, and timing failures only
mean something once you assume time bounds. Byzantine failure is the one
that covers all the others.

<a id="fig-failure-model-hierarchy"></a>
**Figure 1.3.1: failure models, from crash-stop to Byzantine**

```mermaid
flowchart TD
    A["Crash-stop"] --> B["Crash-recovery"]
    B --> C["Omission<br/>(send/receive omission)"]
    C --> D["Timing<br/>(performance failures)"]
    D --> E["Byzantine<br/>(arbitrary/malicious)"]
    A -.->|"easiest to reason about"| A
    E -.->|"hardest to tolerate,<br/>most general"| E
```

**Crash-stop**: a node fails by halting, and once halted, never performs
another action, ever. It doesn't restart, doesn't send corrupted messages,
doesn't do anything — it just silently stops. (The related term
*fail-stop* usually adds that others can reliably detect the halt.) This is the simplest model
and the one most textbook consensus proofs start with, but it's also
unrealistic: real machines reboot, real processes get restarted by an
orchestrator like Kubernetes, and "permanently gone" is rarely actually
true.

**Crash-recovery**: a node can crash and later come back, but when it does,
it may have lost some state (anything not durably persisted before the
crash) and needs to reconcile with the rest of the system. This is the
realistic default assumption for most production systems — a process
restarted by a supervisor, a VM rebooted after a host failure, a
Kubernetes pod rescheduled onto a new node. Crash-recovery is strictly
harder to handle than crash-stop because the system must account for a
node returning with amnesia about anything it hadn't flushed to durable
storage, and potentially attempting to redo work it had already done (or
already promised not to redo) before the crash. This is precisely why
write-ahead logs, durable commit points, and idempotency all matter — they
exist to make crash-recovery safe.

**Omission failures**: a node is alive and otherwise functioning correctly,
but specific messages are dropped — either it fails to send a message it
should have sent (**send omission**), or it fails to receive/process a
message sent to it (**receive omission**). The node itself hasn't crashed;
individual messages are just silently swallowed, by a flaky NIC, a
misconfigured firewall rule, a network partition that only affects some
paths, or an overloaded receive buffer that drops packets.

**Timing failures**: a node computes correct results but violates timing
assumptions — it responds, but later than some presumed bound, or its
local clock drifts out of sync with real time. In an **asynchronous
system model** (no bound on message delay or processing time — the
standard, conservative assumption for reasoning about the internet), there
technically are no timing failures because there's no timing guarantee to
violate in the first place. In a **synchronous system model** (known
bounds on message delay and processing time — appropriate for, say, a
real-time embedded control system, but not for cross-datacenter traffic on
the public internet), a response that arrives after the bound is a timing
failure. Most distributed systems designed for the internet correctly
assume the asynchronous model, precisely because you cannot bound network
delay in practice — that assumption then flows straight into the FLP
result below.

**Byzantine failures**: the most general and hardest to tolerate — a
faulty node can do *anything*, including sending different, contradictory
information to different peers, deliberately lying, replaying old
messages, or actively colluding with other faulty nodes to subvert the
protocol. The name comes from the "Byzantine Generals Problem" (Lamport,
Shostak, Pease, 1982): several generals surrounding a city must agree on a
coordinated attack-or-retreat plan by exchanging messengers, but some
generals might be traitors sending conflicting orders to different peers.
Byzantine fault tolerance (BFT) is required whenever you cannot trust that
every participant is even trying to follow the protocol correctly — the
canonical case being public blockchains, where arbitrary, potentially
adversarial parties participate with no vetting. Most internal
infrastructure (a company's own Kafka cluster, its own Postgres replicas)
reasonably assumes non-Byzantine (crash-recovery or omission) failures,
because the company controls and trusts the code running on every node —
the failure is a bug or hardware fault, not an adversary. This is why BFT
protocols (like PBFT) are dramatically more expensive — needing 3f+1 nodes
to tolerate f faulty ones, versus 2f+1 for crash-fault-tolerant consensus —
and why reaching for BFT inside a trusted internal cluster is usually
solving a problem you don't have, at a cost you didn't need to pay.

### Why you can't tell a slow node from a dead one

Here is the concrete version of the intuition above. Suppose node A sends
a message to node B and waits for a reply. After some interval passes with
no reply, A must decide: is B dead, or just slow?

<a id="fig-slow-vs-dead-node"></a>
**Figure 1.3.2: node A cannot distinguish a slow B from a dead B after a timeout**

```mermaid
sequenceDiagram
    participant A as Node A
    participant N as Network
    participant B as Node B

    A->>N: request
    Note over N: message delayed, or B is slow,<br/>or B crashed, or reply was lost —<br/>all indistinguishable from A's view
    N--xA: (nothing arrives within timeout)
    Note over A: A must now guess.<br/>Guessing "dead" when B is<br/>merely slow risks acting on<br/>a wrong assumption (e.g. electing<br/>a new leader while the old one<br/>is still alive and still acting).
```

If A guesses "B is dead" and takes over B's role (say, becomes the new
leader), but B was actually just slow and B is still convinced *it* is the
leader, you now have two nodes simultaneously believing they're in charge
— a **split-brain** scenario, and one of the most damaging classes of bugs
in distributed systems, because both nodes will happily accept writes,
and reconciling two divergent histories after the fact may be impossible
without data loss.

The only tool a node has to decide "how long is too long" is a timeout —
and because the network is asynchronous (no bound on delay), *any finite
timeout can be wrong*: choose it too short, and you'll misclassify a
merely-slow node as dead (a false positive, risking split-brain); choose it
too long, and a genuinely dead node's failure takes correspondingly longer
to detect and recover from (reduced availability). There is no timeout
value that eliminates this tradeoff — you can only choose where on the
tradeoff curve to sit, and that choice is a first-class architectural
decision, not an implementation detail.

### The FLP impossibility result

Before stating the result, one term needs a working definition, since the
rest of this chapter — and a large fraction of the rest of this book —
leans on it without pausing to re-explain it each time: **consensus** is
the problem of getting a set of distributed processes to agree on a single
value or decision, despite failures and message delays, such that every
process that decides, decides *the same* value, and every correct process
eventually decides *something*. Electing a single leader, agreeing on the
next entry in a replicated log, and committing a distributed transaction
are all specific instances of this one underlying problem. The mechanisms
real systems use to actually solve it — Raft and Paxos — are the subject
of chapter 6 of this section; what this chapter needs first is a negative
result that constrains *any* possible solution, before you've seen what a
solution even looks like.

In 1985, Fischer, Lynch, and Paterson proved a result (widely known by
their initials, "FLP") that formalizes exactly this problem: **in a
purely asynchronous system where messages can be arbitrarily delayed (but
not lost or corrupted), no deterministic protocol can guarantee that a set
of processes will ever reach consensus, even if only a single process may
crash.** The word *deterministic* matters: randomized protocols (Ben-Or's,
for example) get around the result by settling for termination with
probability 1 instead of guaranteed termination.

The intuitive shape of the proof: in an asynchronous system, you can never
distinguish "that process is dead" from "that process's next message is
just taking a very long time to arrive," because there's no bound on
message delay by assumption. Any proposed consensus algorithm can therefore
always be kept from terminating by an adversarial scheduler that
selectively delays exactly the messages that would let the algorithm
converge — always making it *look* like progress is about to happen while
never actually letting it complete. The result doesn't say consensus is
impossible in practice (real systems reach consensus constantly, and do so
safely) — it says you cannot have a deterministic algorithm that is
simultaneously:

1. **Safe** — never produces an incorrect result (no two nodes ever decide
   differently).
2. **Live** — always eventually terminates with a decision.
3. **Fault-tolerant** — tolerates even a single crash failure.
4. **Fully asynchronous** — makes no timing assumptions whatsoever.

Every real consensus system (Paxos, Raft, both covered in a later chapter)
resolves this by relaxing exactly one of these four guarantees — almost
always **liveness**: they remain safe under all conditions and tolerate
crash failures, but they only guarantee termination under sufficiently
good network conditions (a "partially synchronous" model, formalized by
Dwork, Lynch, and Stockton — the practical assumption that the network
behaves asynchronously in the worst case but is synchronous "eventually" or
"most of the time"). This is precisely why Raft and Paxos can, in
principle, fail to make progress during a sufficiently adversarial or
pathological pattern of message delays (this is not just theoretical — it
is why real Raft/Paxos clusters use randomized election timeouts, which
exist specifically to make the adversarial non-terminating scenario from
the FLP proof vanishingly unlikely in practice, even though it can't be
ruled out in principle).

The Staff-level takeaway is not "memorize the FLP proof." It's this: **any
claim that a distributed algorithm "always terminates quickly and is
always correct even under crash failures" should immediately make you ask
what timing assumption is smuggled in.** There is no free lunch here — it
is a proven impossibility, not an engineering gap waiting to be closed by
a cleverer algorithm.

### Failure detectors

Since you can't perfectly distinguish "dead" from "slow," production
systems don't try to answer that question with certainty. Instead, every
node runs a local **failure detector**: a component that watches
heartbeats or responses from every other node and maintains, for each one,
a simple output that it updates over time — **suspected** ("I currently
believe this node may be dead") or **not suspected** ("I currently believe
it's alive"). That flag is all "wrongly suspected" refers to: a process
that is, in fact, still alive and functioning correctly, but whose flag
currently reads *suspected* anyway — a false alarm, mechanically no
different from a smoke detector going off because of burnt toast rather
than an actual fire.

Chandra and Toueg (1996) formalized what makes a failure detector *useful*
as two properties, which any real implementation has to trade off against
each other:

- **Completeness**: every process that actually crashes eventually gets
  permanently marked *suspected* by every correct process. (You don't miss
  real failures forever — the smoke detector always eventually goes off
  for an actual fire.)
- **Accuracy**: a process that's still correct is never (or rarely, or —
  for the weaker, more achievable classes — only for a bounded stretch of
  time, or only finitely many times) marked *suspected*. (The smoke
  detector doesn't keep going off for burnt toast forever.)

No failure detector can give you perfect completeness *and* perfect
accuracy in an asynchronous system — building one that did would let you
solve consensus in a way FLP already proved impossible. So every real
failure detector picks a point on this completeness/accuracy tradeoff
instead, which is exactly the timeout-tuning tradeoff from earlier in this
chapter, now given a formal name. Chandra and Toueg's key result is that
you don't actually need perfect accuracy to build working consensus on top
of a failure detector — a weaker, achievable guarantee they called ◇W
("eventually weak": informally, after some unknown point in time, false
alarms stop happening for at least one correct process, permanently)
combined with completeness already suffices. This is the theoretical
justification for why real systems can get away with heuristic,
occasionally-wrong failure detectors (heartbeat timeouts, phi-accrual
scoring) and still build correct consensus on top of them — the failure
detector doesn't need to be perfect, it only ever needs to eventually stop
crying wolf about at least one process.

In practice, this shows up as heartbeating (chapter 10 in this directory
covers this in depth) with adaptive timeouts — rather than a single fixed
timeout, systems like Cassandra's **phi-accrual failure detector** compute
a continuous suspicion level based on the historical distribution of
heartbeat inter-arrival times, rather than a hard binary "alive/dead" cutoff
based on one fixed threshold. This doesn't escape the fundamental
impossibility — it just makes the accuracy/speed tradeoff tunable and
statistically grounded rather than an arbitrary magic number.

### Partial failure: the defining trait of distributed systems

There's a deeper reason this chapter matters beyond consensus algorithms
specifically. A single-machine program either works or it crashes — it
doesn't "half-crash." A distributed system's defining, unavoidable
characteristic is **partial failure**: some nodes work, some don't, and —
this is the important part — *the caller often cannot tell which is which*.
A request can fail in every one of these ways, all indistinguishable from
the client's point of view without additional protocol design:

<a id="fig-partial-failure-paths"></a>
**Figure 1.3.3: five indistinguishable ways a client request can fail to complete**

```mermaid
flowchart TD
    Req["Client sends request"] --> A["Request never left the client<br/>(local failure before send)"]
    Req --> B["Request lost in transit<br/>(never reached server)"]
    Req --> C["Request arrived, server crashed<br/>before processing"]
    Req --> D["Request arrived, server processed it,<br/>reply lost in transit"]
    Req --> E["Request arrived, processed,<br/>reply sent, client's timeout<br/>fired just before it arrived"]
```

Notice that in cases C through E, the operation may or may not have
actually been executed on the server, and the client genuinely cannot tell
which. This single fact — that a timeout tells you "no confirmed success,"
never "confirmed failure" — is the entire reason **idempotency** matters so
much in distributed systems (covered in depth in the messaging chapters):
if a client can't tell whether its request succeeded, its only safe options
are to design the operation so that retrying it is harmless (idempotent),
or to accept the operation might execute zero, one, or more than one time
and build reconciliation on top of that reality. There is no third option
where you simply "make the network reliable enough that this doesn't
happen" — partial failure is structural, not a symptom of insufficiently
good infrastructure.

### Network partitions

A **network partition** is the specific, especially important case of
omission failure where a subset of nodes can't communicate with another
subset (or with a client), while both subsets remain internally healthy
and able to communicate among themselves. From inside either partition,
things look almost identical to "the other side crashed" — except that
unlike a crash, both halves are still very much alive, still accepting
requests, and — if not designed against it — still willing to make
decisions independently, which is exactly how split-brain happens.

<a id="fig-network-partition-two-groups"></a>
**Figure 1.3.4: a 2-node partition and a 1-node partition unable to reach each other**

```mermaid
flowchart LR
    subgraph Partition A
        A1[Node 1] <--> A2[Node 2]
    end
    subgraph Partition B
        B1[Node 3]
    end
    A1 -.->|network partition - no path| B1
    A2 -.->|network partition - no path| B1
```

If Partition A (2 nodes) and Partition B (1 node) both continue accepting
writes independently, you get two diverging versions of your data that
must somehow be reconciled once the partition heals — and depending on the
operation (an inventory decrement, a financial transaction, an account
balance), reconciliation may not have a correct answer; you may have to
choose which write "wins" and simply lose the other, or merge them with
application-specific logic. This is precisely the scenario the CAP
theorem (next chapter) formalizes: during a partition, a system must choose
between remaining fully available (both partitions keep serving) at the
cost of consistency, or remaining consistent at the cost of availability
(one or both partitions refuse to serve until the partition heals). There
is no third option that gives you both during an actual partition — that's
not an engineering shortcoming, it's what "partition" means.

## Tradeoffs

| Failure model assumed | What it buys you | What it costs | When it's the right assumption |
|---|---|---|---|
| Crash-stop | Simplest protocols and proofs | Unrealistic — real nodes restart | Rarely appropriate directly; useful mainly as a teaching/proof simplification |
| Crash-recovery | Matches reality (processes do restart) | Must handle state loss and re-synchronization on recovery | Default assumption for almost all production distributed systems |
| Omission | Handles flaky links / dropped messages without assuming full node death | More complex protocols (must handle partial connectivity) | Systems spanning multiple network paths, data centers, or providers |
| Byzantine (BFT) | Tolerates malicious or arbitrarily corrupted nodes | 3f+1 nodes needed vs. 2f+1 for crash-fault tolerance; much higher message complexity and latency | Untrusted, adversarial, or multi-organization environments (public blockchains, multi-party systems with no shared trust root) |

## When you would NOT reach for Byzantine fault tolerance

BFT protocols solve a specific, expensive problem: agreement in the
presence of participants that might actively lie. Inside a single
organization's infrastructure — your own database replicas, your own
Kafka brokers, your own microservices — the trust model is "we deployed
this code, we control the machines, failures are bugs or hardware faults,
not adversaries." Reaching for PBFT-style consensus inside that trust
boundary buys you protection against a threat (malicious insiders
controlling your own infrastructure) that, for most companies, is either
already handled by other controls (access management, code review, deploy
pipelines) or isn't the actual threat model at all — and you pay for it in
extra replicas, extra round trips, and substantially more operational
complexity. Reserve BFT for genuinely adversarial or zero-trust multi-party
settings; use crash-fault-tolerant consensus (Raft/Paxos) everywhere else.

## Common Interview Questions

- Why can't a node reliably tell whether a peer has crashed or is merely
  slow?
- Explain the difference between crash-stop, crash-recovery, omission, and
  Byzantine failure models.
- What does the FLP impossibility result actually say, and what does it not
  say?
- Which of safety, liveness, fault tolerance, or full asynchrony do real
  consensus systems like Raft give up, and why that one specifically?
- What is a network partition, and why does it force a choice between
  consistency and availability?
- Why does idempotency matter given that a client can't always tell if its
  request succeeded?
- Why would a system choose Byzantine fault tolerance over crash-fault
  tolerance, and what does that choice cost?

## Staff-level Follow-ups

- "Your on-call detects a suspected split-brain in a leader-elected cluster
  — two nodes both believe they're the leader. Walk me through how this
  could happen even with a 'working' failure detector, and how you'd design
  the system to make it recoverable rather than catastrophic."
- "A teammate proposes shortening a health-check timeout from 30s to 2s to
  detect failures faster. What's the actual tradeoff, and what would you
  want to see measured before agreeing?"
- "Explain why 'exactly-once delivery' is a misleading phrase given
  everything in this chapter, and what guarantee a system can actually
  provide instead."
- "When, if ever, would you introduce BFT consensus into an internal
  system your company fully controls? Make the case against it first."

## Common Mistakes

- Treating a request timeout as proof that the operation didn't happen on
  the server.
- Assuming a shorter timeout is strictly "safer" without acknowledging the
  false-positive (split-brain) risk it introduces.
- Conflating "the network is asynchronous" with "the network is always
  slow" — asynchronous means *unbounded*, not merely high-latency.
- Reaching for Byzantine fault tolerance inside a fully trusted internal
  environment where crash-fault tolerance is sufficient and far cheaper.
- Believing FLP means "distributed consensus doesn't work in practice" —
  it means no deterministic algorithm can guarantee both safety and termination in a
  purely asynchronous model; real systems relax the asynchrony assumption,
  not the safety guarantee.

## Red Flags

- Cannot explain why distinguishing a dead node from a slow one is
  fundamentally hard, not just an engineering inconvenience.
- Unfamiliar with the concept of partial failure as the defining trait of
  distributed (versus single-machine) systems.
- Cannot name or describe network partitions and their consequence for
  availability/consistency tradeoffs.
- Proposes "just make the timeout longer" or "just make it shorter" as a
  complete answer without acknowledging the tradeoff on the other axis.
- Cannot distinguish when Byzantine fault tolerance is actually necessary
  from when crash-fault tolerance suffices.

## Key Takeaways

- You cannot distinguish a slow node from a dead one using message timeouts
  alone — this is a structural property of asynchronous networks, not a
  gap in current tooling.
- Failure models range from crash-stop (simplest, least
  realistic) through crash-recovery, omission and timing to Byzantine (most
  general, most expensive to tolerate); most production systems should
  assume crash-recovery, not Byzantine, unless operating in a genuinely
  adversarial or zero-trust environment.
- The FLP impossibility result proves that no deterministic algorithm can
  simultaneously guarantee safety, liveness, fault tolerance, and full asynchrony; real
  consensus systems relax liveness under worst-case conditions while
  preserving safety always.
- Failure detectors provide a best-effort, tunable tradeoff between
  detection speed and false-positive rate — they don't and can't eliminate
  the underlying uncertainty.
- Partial failure — some parts of a system fail while others keep working,
  often without the caller being able to tell which — is the defining
  characteristic that separates distributed systems from single-machine
  programs, and is the root justification for idempotency and
  reconciliation-based designs throughout the rest of this book.
- Network partitions are not a rare edge case to design around later —
  they are a first-class, expected condition that every distributed system
  must have an explicit, deliberate answer for.
