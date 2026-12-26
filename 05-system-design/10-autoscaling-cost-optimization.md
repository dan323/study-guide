# Autoscaling and Cost Optimization

## Motivation

Every chapter in this section has assumed a fixed amount of infrastructure
capacity and reasoned about how to use it well. This closing chapter
addresses the question of *how much* capacity to actually provision, at
any given moment — a question with two opposing failure modes: too little
capacity means the system falls over under real load (violating the
availability math from section 01 chapter 10), and too much capacity means
paying, continuously, for resources that sit idle. Autoscaling is the
mechanism that adjusts capacity to actual demand automatically, and cost
optimization is the broader discipline of ensuring that adjustment (and
every other capacity decision) reflects genuine economic tradeoffs, not
just technical ones — a dimension every earlier chapter's "when would you
NOT do this" sections have gestured at, and this chapter makes explicit.

## Intuition

Running a fixed, large amount of infrastructure at all times to handle
peak load is like a retail store permanently staffing for its busiest hour
of its busiest day of the year, every single hour of every single day —
technically guarantees enough staff during the rush, but means paying for
mostly-idle staff the overwhelming majority of the time. Autoscaling is
hiring temporary staff automatically as the store gets busier and letting
them go as it quiets down, matching staffing to actual, current demand
rather than to the theoretical maximum.

## Deep explanation

### What triggers a scaling decision

Autoscaling systems make scale-up or scale-down decisions based on
observed metrics against configured thresholds — the most common being
CPU utilization, memory utilization, request queue depth, or a custom
application-level metric (requests per second, active connections). The
choice of metric matters enormously and is a common, consequential
mistake: **CPU utilization is a poor proxy for actual user-facing load**
for many workloads — an I/O-bound service (spending most of its time
waiting on a database or downstream call, directly the thread-pool sizing
consideration from section 01 chapter 11's Java concurrency discussion)
can be completely saturated in terms of concurrent requests and queueing
delay while showing low CPU utilization, because the bottleneck is
elsewhere entirely. Scaling decisions should be driven by a metric that
actually reflects the resource genuinely constraining the system's
capacity to serve more load — which requires knowing, specifically, what
that constraint is for a given service, not defaulting to CPU because it's
the most commonly available metric.

### Reactive scaling and its inherent lag

Standard autoscaling is **reactive**: it observes a metric crossing a
threshold, then provisions additional capacity — and this provisioning
itself takes real, non-zero time (booting a new instance, warming up an
application process, passing health checks before the load balancer,
section 04 chapter 7, starts routing traffic to it). This lag means
reactive autoscaling structurally cannot respond instantaneously to a
sudden load spike — there is an unavoidable window between "load
increased" and "new capacity is actually serving traffic," during which
existing capacity must absorb the full spike alone.

<a id="fig-reactive-scaling-lag"></a>
**Figure 5.10.1: reactive autoscaling pipeline from load increase to traffic routing**

```mermaid
flowchart LR
    A["Load increases"] --> B["Metric crosses<br/>scale-up threshold"]
    B --> C["New instance<br/>provisioned"]
    C --> D["Instance boots,<br/>warms up"]
    D --> E["Passes health check<br/>(section 04 ch. 7)"]
    E --> F["Load balancer begins<br/>routing traffic to it"]
    F -.->|"real, non-zero lag<br/>from A to F"| A
```

This is precisely why the peak-versus-average distinction from chapter 2
of this section matters operationally, not just for interview capacity
math: a system relying purely on reactive autoscaling for a sudden,
sharp traffic spike (a flash sale, a viral event) needs either
**predictive/scheduled scaling** (pre-provisioning capacity ahead of a
known or forecasted spike, based on historical patterns or a planned
event, rather than waiting to react to it) or enough existing headroom
and the resilience patterns from chapter 7 of this section (circuit
breakers, bulkheads, graceful degradation) to survive the reactive lag
window without cascading failure.

### Horizontal vs. vertical scaling

**Vertical scaling** increases the capacity of existing instances
(more CPU, more memory on the same machines); **horizontal scaling**
adds more instances of the same size. Vertical scaling is simpler
(no need to handle distributing load across more instances, no
partitioning concerns) but has a hard ceiling (a single machine's maximum
possible specification) and typically requires downtime or at least a
disruptive resize operation, while horizontal scaling has no comparable
ceiling (limited only by how well the workload actually parallelizes
across instances — section 01 chapter 8's partitioning concerns apply
directly here for any stateful component) and can typically be done
without disruption, assuming the load balancing (section 04 chapter 7)
and any shared-state considerations (session affinity, connection
pooling — section 04 chapter 8) are correctly handled.

Horizontal scaling's applicability depends heavily on whether the
workload is genuinely **stateless** at the instance level — a stateless
application server (section 01 chapter 8's partitioning logic already
covers the stateful case, and it's a meaningfully harder problem) can be
scaled horizontally by simply adding more identical instances behind a
load balancer, with no coordination needed between them beyond what the
load balancer itself provides.

### Predictive and scheduled scaling

For workloads with predictable patterns — a daily traffic curve
(business-hours peak, overnight trough), a known scheduled event (a
product launch, a marketing campaign) — **scheduled scaling** (pre-
provisioning capacity ahead of a known time, rather than waiting for a
reactive metric threshold) avoids the reactive-lag problem entirely for
predictable load changes, at the cost of requiring that predictability
to actually hold (a scheduled scale-up based on a wrong forecast either
wastes money provisioning capacity that isn't needed, or fails to
anticipate a spike that doesn't match the historical pattern). Some
autoscaling systems support genuinely **predictive scaling** — forecasting
near-future demand from recent trends (a form of time-series prediction)
rather than relying purely on either a fixed schedule or reactive
thresholds — trading some forecast-accuracy risk for reduced reactive lag
on load changes that follow a learnable pattern.

### Cost optimization as a first-class design concern

Every tradeoff decision this book has covered has an economic dimension
that a Staff Engineer is expected to reason about explicitly, not treat as
someone else's problem:

- **Right-sizing** — provisioning instances (or database tiers, or cache
  sizes) matched to actual measured resource needs rather than a
  conservative, oversized default "just in case" — a direct, concrete
  application of the "when would you NOT" discipline this book has
  emphasized in nearly every chapter: excess capacity provisioned out of
  caution, without measurement, is a continuous, often invisible cost
  that compounds over the lifetime of a system.
- **Spot/preemptible instances** — using substantially cheaper, but
  interruptible-on-short-notice, compute capacity for workloads that can
  tolerate interruption (batch processing, stateless horizontally-scaled
  services with sufficient redundancy, CI/CD build agents) — trading
  guaranteed availability for a significant cost reduction, appropriate
  specifically for workloads where an occasional, short-notice
  interruption is a tolerable, recoverable event rather than a
  correctness or availability crisis.
- **Reserved capacity / committed use discounts** — committing to a
  baseline level of capacity in advance (in exchange for a substantial
  discount over on-demand pricing) for the portion of load that is
  reliably, predictably always needed, while using on-demand or
  autoscaled capacity only for the variable portion above that reliable
  baseline — directly mirroring the general principle of matching the
  pricing/commitment model to the actual shape of demand, rather than
  paying on-demand rates for load that's actually entirely predictable
  and steady.
- **Storage tiering** — moving infrequently-accessed data to cheaper,
  higher-latency storage tiers (directly relevant to section 06's cloud
  storage chapters) rather than keeping all data, regardless of access
  frequency, on the most expensive, lowest-latency tier by default.
- **Scaling down aggressively, not just up** — a common, asymmetric
  mistake is tuning autoscaling to react quickly to load increases (to
  avoid availability risk) while being much more conservative about
  scaling back down (out of caution, or simply because nobody prioritized
  it) — silently leaving unnecessary capacity running, and therefore
  being paid for, well after load has actually subsided. Cost-conscious
  autoscaling configuration treats scale-down responsiveness as
  deliberately as scale-up responsiveness, not as an afterthought.
  "Aggressive" still needs guard rails: a stabilization window or cooldown
  so capacity doesn't flap (the Kubernetes HPA defaults to 300 seconds for
  scale-down), and connection draining so removed instances finish their
  in-flight requests.

### The tradeoff underneath all of this

Every one of these techniques is a specific instance of the same general
principle repeated throughout this book: **matching the cost/guarantee
tradeoff to the actual, specific need of the workload**, rather than
applying one conservative, expensive default everywhere. A system design
interview that never discusses cost is missing a dimension Staff
Engineers are explicitly expected to reason about — capacity, reliability,
and cost are not independent axes to be maximized separately; they are a
single, joint tradeoff space, and the correct answer to "how much capacity
should this system have" is never simply "as much as possible," any more
than the correct consistency model (section 01 chapter 5) is always the
strongest one available.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Reactive autoscaling | Adapts automatically to actual observed load | Structural lag between load change and new capacity being live |
| Scheduled/predictive scaling | Eliminates reactive lag for predictable load patterns | Wrong forecasts either waste money or fail to anticipate real spikes |
| Horizontal scaling | No comparable ceiling to vertical scaling; typically non-disruptive | Requires the workload to be parallelizable, and stateful components need explicit partitioning (section 01 chapter 8) |
| Vertical scaling | Simpler, no distribution/coordination concerns | Hard ceiling; typically disruptive to resize |
| Spot/preemptible instances | Substantial cost reduction | Only appropriate for interruption-tolerant workloads |
| Aggressive scale-down tuning | Avoids paying for unneeded idle capacity | Requires the same care in tuning as scale-up, to avoid prematurely removing capacity still needed |

## When you would NOT reach for aggressive autoscaling

For workloads with genuinely flat, predictable demand and little
variability, the operational complexity of a finely-tuned autoscaling
system may not be worth it relative to simply provisioning a fixed,
right-sized amount of capacity — autoscaling earns its complexity
specifically for workloads with real, meaningful demand variability where
the cost savings (or availability protection) from dynamically adjusting
capacity outweigh the engineering effort of building and tuning the
scaling logic correctly.

## Common Interview Questions

- Why is CPU utilization often a poor metric to drive autoscaling
  decisions, and what would you use instead for an I/O-bound service?
- What is the structural lag in reactive autoscaling, and how would you
  design around it for a predictable traffic spike?
- Compare horizontal and vertical scaling, and explain why stateful
  components complicate horizontal scaling specifically.
- When would you use spot/preemptible instances, and what workload
  characteristics make them appropriate?
- Why should scale-down responsiveness be tuned as deliberately as
  scale-up responsiveness?

## Staff-level Follow-ups

- "Your service's autoscaler is CPU-based, but it's an I/O-bound service
  that's clearly struggling under load while CPU utilization stays low.
  Diagnose the mismatch and propose a fix."
- "A predictable, scheduled marketing event caused a service outage
  because reactive autoscaling couldn't provision capacity fast enough.
  Design a fix that doesn't rely purely on reacting faster."
- "Your team's cloud bill has grown significantly, and you suspect
  autoscaling is part of the cause. Walk through what you'd investigate,
  connecting it to the asymmetric scale-up/scale-down tuning problem."
- "Design the scaling and cost strategy for a workload with a steady
  daily baseline plus unpredictable viral spikes. What combination of
  techniques from this chapter would you use, and why?"

## Common Mistakes

- Defaulting to CPU utilization as the autoscaling metric without
  checking whether it actually reflects the workload's real bottleneck.
- Relying purely on reactive autoscaling for known, predictable traffic
  spikes instead of using scheduled/predictive scaling.
- Tuning scale-up aggressively but leaving scale-down conservative or
  unconfigured, silently paying for unneeded capacity.
- Treating cost as an operations-team concern disconnected from
  architectural decisions, rather than a first-class design dimension.

## Red Flags

- Cannot explain why CPU utilization can be a misleading autoscaling
  metric for I/O-bound workloads.
- Unaware of the structural lag inherent in reactive autoscaling.
- Cannot articulate why stateful components complicate horizontal scaling
  in a way stateless components don't.
- Never raises cost as a consideration anywhere in a system design
  discussion.

## Key Takeaways

- Autoscaling should be driven by a metric that genuinely reflects the
  workload's actual constraining resource — CPU utilization is a common
  default but is frequently the wrong signal for I/O-bound workloads.
- Reactive autoscaling has a structural provisioning lag that cannot
  respond instantaneously to sudden load spikes; predictable spikes are
  better handled with scheduled or predictive scaling, and unpredictable
  ones need sufficient headroom plus the resilience patterns from chapter
  7 of this section.
- Horizontal scaling has no comparable ceiling to vertical scaling and is
  typically non-disruptive, but requires the workload to parallelize well
  and requires explicit partitioning strategy (section 01 chapter 8) for
  any stateful component.
- Cost optimization techniques (right-sizing, spot instances, reserved
  capacity, storage tiering, deliberate scale-down tuning) are all
  instances of the same general principle this book has emphasized
  throughout: match the cost/guarantee tradeoff to the workload's actual,
  specific need rather than defaulting to the most conservative, expensive
  option everywhere.
- Cost is a first-class dimension of system design, alongside capacity and
  reliability, not an afterthought or someone else's concern — a
  well-rounded Staff-level design discussion addresses it explicitly.
