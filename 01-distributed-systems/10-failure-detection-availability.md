# Failure Detection and Availability

## Motivation

Chapter 3 established the theoretical problem: you cannot perfectly
distinguish a dead node from a slow one. This closing chapter of the
distributed systems foundation covers the practical engineering built on
top of that impossibility — how real systems actually detect failure well
enough to operate, how that detection mechanism scales to large clusters,
and how to reason quantitatively about availability once you accept that
failure detection, consensus, and replication all have imperfect,
probabilistic edges rather than clean guarantees.

This is the chapter where the abstract results from earlier chapters turn
into numbers you can compute — availability percentages, expected
detection time, false-positive rates — because Staff-level conversations
about reliability are ultimately about defending specific numbers (an
SLA, an error budget, a failover time) with a coherent model, not vague
assurances that "the system is designed to be highly available."

## Intuition

A heartbeat monitor is exactly what it sounds like: each node periodically
announces "I'm still here," and everyone else pays attention to the
absence of that announcement as their signal something might be wrong. The
entire engineering problem is calibration: announce too rarely, and it
takes a long time to notice real failures; announce too often, and you
flood the network with heartbeat traffic and false-alarm on nodes that are
just briefly slow. Every failure detection mechanism in production
distributed systems is some refinement of this same basic idea, tuned to
sit at a specific, deliberate point on the speed-versus-accuracy tradeoff
chapter 3 already told you can't be eliminated, only chosen.

## Deep explanation

### Basic heartbeating and its limits

The simplest failure detector: node A sends node B a heartbeat every
interval `T`; if B doesn't receive a heartbeat within some timeout
`T_timeout > T`, B suspects A has failed. This works, but a single fixed
timeout has to be chosen without knowing, in advance, the actual
distribution of real network delays — set it too tight relative to normal
jitter, and you get false positives (correctly-alive nodes wrongly
suspected, risking split-brain per chapter 3); set it too loose, and real
failures take needlessly long to detect, directly hurting availability
during genuine outages.

### Phi-accrual failure detection

The **phi-accrual failure detector** (Hayashibara et al., 2004), used
prominently in systems like Cassandra, replaces the binary "alive/dead"
threshold with a continuously valued **suspicion level** (φ), computed from
the historical distribution of heartbeat inter-arrival times rather than a
single fixed cutoff.

The mechanism: the detector maintains a sliding window of recent
inter-arrival times between heartbeats from a given node, and estimates
their distribution (commonly modeled as roughly normal, though
implementations vary). When a heartbeat is late, φ is computed as
(informally) the log-scaled probability that the current gap is
consistent with that node's normal, previously observed heartbeat
behavior — a small φ means "this gap is unremarkable given how this node
usually behaves," a large φ means "this gap is now extremely unlikely if
the node were actually still alive and just following its normal pattern."

<a id="fig-phi-accrual-pipeline"></a>
**Figure 1.10.1: phi-accrual failure detection pipeline from heartbeat history to suspicion**

```mermaid
flowchart TD
    A["Node's historical heartbeat<br/>inter-arrival times"] --> B["Estimate distribution<br/>(mean, variance)"]
    B --> C["Current gap since<br/>last heartbeat"]
    C --> D["Compute phi: how unlikely<br/>is this gap, given history?"]
    D --> E{"phi exceeds<br/>application-chosen<br/>threshold?"}
    E -->|Yes| F["Suspect node as failed"]
    E -->|No| G["Continue waiting"]
```

The key advantage over a fixed timeout: **the threshold for "suspect this
node" is expressed in the same continuously-scaled unit regardless of a
given node's normal jitter characteristics**, and different parts of the
system can choose different φ thresholds for the same underlying detector
output depending on how they want to trade detection speed against false
positives — a component that needs to react fast and can tolerate
occasional false positives (e.g., proactively routing traffic away from a
possibly-struggling node) can use a low threshold, while a component
where false positives are expensive (e.g., triggering a full leader
election) can use a higher threshold, all fed by the same underlying
observed heartbeat data. This decouples "how do we estimate liveness" from
"how aggressively do we want to act on that estimate," which a single
fixed timeout cannot do.

### Gossip-based and scalable membership: SWIM

Heartbeating every node directly with every other node doesn't scale — a
naive all-to-all heartbeat scheme requires O(N²) messages per round across
an N-node cluster, which becomes a real bottleneck well before you reach
even a few thousand nodes. **SWIM** (Scalable Weakly-consistent
Infection-style process group Membership, Das, Gupta, Motivala, 2002) is
the standard protocol addressing this, and its structure is worth knowing
precisely because "how would this scale to 10,000 nodes" is a very common
Staff-level follow-up to any heartbeating design.

SWIM decomposes into two mechanisms:

1. **Random probing with indirect checks.** Instead of every node
   heartbeating every other node, each node periodically picks *one*
   random other member to probe directly. If that member doesn't respond,
   rather than immediately declaring it dead, the prober asks a small
   number of *other* random members to probe it indirectly on its behalf
   (in case the failure was actually a problem with the direct path
   between just those two specific nodes, not the target member itself —
   directly addressing the fact that "A can't reach B" doesn't
   necessarily mean B is down; it might mean the A–B path specifically is
   degraded even though B is reachable from elsewhere). Only if none of the
   indirect probes succeed either is the member marked as suspected.

<a id="fig-swim-indirect-probe"></a>
**Figure 1.10.2: SWIM's indirect probe via helper nodes after a direct probe times out**

```mermaid
sequenceDiagram
    participant A as Node A (prober)
    participant B as Node B (target)
    participant C as Node C (helper)
    participant D as Node D (helper)

    A->>B: direct probe
    Note over A: no response within timeout
    A->>C: please probe B on my behalf
    A->>D: please probe B on my behalf
    C->>B: indirect probe
    D->>B: indirect probe
    Note over A,D: If B responds to C or D,<br/>A learns B is alive - the A-B<br/>path specifically was the problem.<br/>If B responds to neither, A marks B suspected.
```

2. **Gossip-style dissemination.** Rather than a central coordinator
   tracking membership, information about suspected or confirmed failures
   (and about new members joining) is disseminated by piggybacking on the
   regular probe/ack messages nodes are already exchanging — each message
   carries a small amount of membership-update "gossip" alongside its
   normal payload, spreading information exponentially fast through the
   cluster (similar to how an infection spreads through a population,
   which is where the "infection-style" in SWIM's name comes from) without
   requiring O(N²) dedicated messages.

This combination gives SWIM constant-ish per-node message load regardless
of cluster size (each node still only actively probes a small, fixed
number of peers per round) while still propagating failure information to
the whole cluster in roughly logarithmic time — the standard way large
distributed systems (service meshes, gossip-based cluster membership in
databases and coordination systems) solve failure detection at scale
without falling back to a single central health-check authority that would
itself become both a bottleneck and a single point of failure.

### Suspicion mechanism and avoiding premature declaration

Directly marking a non-responding node "dead" the instant probes fail is
risky — per chapter 3, this is exactly the false-positive/split-brain
danger. SWIM (and similar protocols) typically add an intermediate
**suspected** state: a node that fails both direct and indirect probes is
marked suspected and this is gossiped to the cluster, but it is only
escalated to confirmed-dead after remaining unresponsive for an additional
grace period (during which, notably, the suspected node itself, if it's
actually alive and simply experienced a transient issue, can proactively
refute the suspicion by successfully responding to any probe or otherwise
being observed alive, clearing the suspicion before it escalates). This
extra state is a direct, practical application of the same idea behind
phi-accrual detection: don't collapse "unresponsive right now" and
"confirmed gone" into a single instantaneous binary decision, because
doing so trades away exactly the accuracy/speed tunability that chapter
3's failure-detector theory says is the only real lever you have.

### Quantifying availability

Once you accept that individual components fail with some probability,
availability becomes a number you can actually compute, and Staff
interviews frequently expect you to do simple versions of this math live.

**Availability as a percentage of uptime** is usually expressed in "nines":

| Availability | Downtime per year | Downtime per month |
|---|---|---|
| 99% ("two nines") | ~3.65 days | ~7.3 hours |
| 99.9% ("three nines") | ~8.77 hours | ~43.8 minutes |
| 99.95% | ~4.38 hours | ~21.9 minutes |
| 99.99% ("four nines") | ~52.6 minutes | ~4.4 minutes |
| 99.999% ("five nines") | ~5.26 minutes | ~26.3 seconds |

**Combining component availabilities** depends critically on whether
components are in **series** (the whole system depends on *every*
component working — overall availability is the *product* of individual
availabilities, and therefore always lower than the least available
component) or in **parallel/redundant** (the system works if *at least
one* of several redundant components works — overall availability is
much higher than any individual component, following `1 - (probability
all redundant copies fail simultaneously)`).

```
Series (dependent components, e.g., a request that must pass
through a load balancer AND an app server AND a database, each
independently, for the request to succeed):

  A_total = A_1 × A_2 × A_3
  Example: 99.9% × 99.9% × 99.9% ≈ 99.7% — worse than any single component.

Parallel (redundant components, e.g., 3 independent replicas,
any one of which can serve the request):

  A_total = 1 - (1 - A)^n
  Example, with A = 99% per replica, n = 3:
  A_total = 1 - (0.01)^3 = 1 - 0.000001 = 99.9999%
```

This is precisely why a system's *overall* availability is often
dramatically worse than any individual component's stated availability
once you account for how many components sit in series on the critical
path of a single request (this ties directly back to chapter 2's fan-out
discussion — the same structural fact that made tail latency compound
across dependencies makes availability compound across dependencies too),
and why redundancy specifically targeted at the components with the
lowest individual availability (rather than uniformly everywhere) is the
highest-leverage way to raise overall system availability.

### SLIs, SLOs, and SLAs, briefly

(Covered in depth in the observability chapters — introduced here because
availability numbers are meaningless without a defined measurement.) A
**Service Level Indicator (SLI)** is the actual measured metric (e.g.,
fraction of requests completing successfully within 200ms). A **Service
Level Objective (SLO)** is the internal target for that metric (e.g.,
99.9% of requests within 200ms, measured over a rolling 30 days). A
**Service Level Agreement (SLA)** is an external, often contractual,
commitment — typically set looser than the internal SLO, so that normal
operational variance doesn't trigger contractual penalties. The
availability math above is what lets you set an SLO that's actually
achievable given your architecture, rather than picking a number that
sounds good and discovering later it was never architecturally possible.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Fixed heartbeat timeout | Simple to implement and reason about | Poorly calibrated to any specific node's normal jitter; forces a single global speed/accuracy tradeoff for the whole cluster |
| Phi-accrual detection | Tunable, continuously-scaled suspicion level; different consumers can choose different thresholds from the same underlying signal | More complex to implement; requires maintaining a per-node statistical model |
| All-to-all heartbeating | Simple, direct | O(N²) message overhead — doesn't scale past a few hundred nodes |
| SWIM-style gossip + indirect probing | Scales to very large clusters with roughly constant per-node load | More complex protocol; failure information propagates in expected logarithmic time, not instantly |
| Redundancy targeted at lowest-availability components | Largest availability gain per dollar/complexity spent | Requires knowing which components are actually weakest — uniform redundancy everywhere is wasteful |

## When you would NOT reach for gossip-based failure detection

SWIM-style gossip protocols solve a scaling problem that only matters at
real scale — for a cluster of 3–10 nodes, plain heartbeating (or even
relying on a coordination service like the one underlying chapter 6's
consensus discussion) is simpler, easier to operate, and entirely
sufficient; the O(N²) message cost that motivates gossip protocols is
negligible at that size. Reach for gossip-based membership specifically
once cluster size is large enough that direct heartbeating's message
overhead or a central coordinator's load becomes a genuine, measured
bottleneck — not as a default "this is how real distributed systems do
it" choice regardless of scale.

## Common Interview Questions

- Why is a single fixed heartbeat timeout a poor failure detector, and what
  does phi-accrual detection do differently?
- Why doesn't all-to-all heartbeating scale, and how does SWIM address
  this?
- What is the purpose of an indirect probe in SWIM, specifically?
- Given component availabilities and whether they're in series or
  parallel, compute the overall system availability.
- Why can overall system availability be lower than every individual
  component's stated availability?
- What's the difference between an SLI, an SLO, and an SLA?

## Staff-level Follow-ups

- "Your service depends on 5 downstream services in series, each with
  99.9% availability. What's your service's theoretical maximum
  availability, and what would you do about it?"
- "You're scaling a heartbeat-based membership system from 50 nodes to
  5,000. What breaks first, and how would you redesign it?"
- "A node is intermittently slow to heartbeat due to GC pauses, not
  actual failure, and your fixed-timeout detector keeps flapping it in and
  out of the cluster. How does phi-accrual detection, or an explicit
  'suspected' state with a grace period, address this specifically?"
- "Marketing wants to advertise 99.99% uptime. Walk me through how you'd
  determine whether your current architecture can actually support that
  SLA, using the availability math from this chapter."

## Common Mistakes

- Treating a fixed heartbeat timeout as an adequate failure detector for a
  production system without discussing its false-positive/false-negative
  tradeoff.
- Proposing all-to-all heartbeating for a large cluster without
  recognizing the O(N²) message cost.
- Multiplying availabilities when components are actually redundant
  (parallel), or adding them when they're actually in series — getting the
  series/parallel math backwards.
- Quoting a system's availability as if it were a single fixed property,
  rather than something that depends on the specific chain of dependencies
  a given request actually traverses.

## Red Flags

- Cannot explain why a fixed timeout is a blunt instrument compared to a
  continuously-scaled suspicion measure.
- Unfamiliar with the scaling problem of all-to-all heartbeating and any
  mitigation for it.
- Cannot perform basic series/parallel availability arithmetic when given
  concrete numbers.
- Conflates SLI, SLO, and SLA, or cannot explain why an SLA is typically
  set looser than the internal SLO.

## Key Takeaways

- Failure detection is fundamentally probabilistic, not binary — the best
  detectors (phi-accrual, SWIM's suspected state) make the speed/accuracy
  tradeoff explicit and tunable rather than pretending it can be eliminated
  with a cleverer fixed threshold.
- All-to-all heartbeating doesn't scale past small clusters; SWIM's
  combination of random direct/indirect probing and gossip-based
  dissemination gives roughly constant per-node overhead regardless of
  cluster size.
- An intermediate "suspected" state, with a grace period allowing
  self-refutation, avoids collapsing "unresponsive right now" and
  "confirmed failed" into a single premature decision.
- Availability compounds multiplicatively across components in series and
  compounds favorably across redundant components in parallel — the same
  structural fact that makes fan-out amplify tail latency (chapter 2) also
  makes it degrade overall availability unless redundancy is deliberately
  targeted at the weakest links.
- SLOs should be derived from an actual availability model of your
  architecture's dependency chain, not chosen aspirationally and hoped
  for.
