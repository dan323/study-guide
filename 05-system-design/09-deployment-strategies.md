# Deployment Strategies: Blue-Green, Canary, Rolling

## Motivation

Chapter 8 drew a sharp distinction between deploying code and releasing a
feature. This chapter is about the deployment half of that distinction on
its own terms: given that new code must, at some point, actually replace
old code running in production, how do you do that safely — minimizing
the window of risk, limiting the blast radius if the new code is broken,
and ideally never causing user-visible downtime in the process? These
strategies are a direct, practical application of nearly every idea this
book has built: health checking (section 01 chapter 10), load balancing
(section 04 chapter 7), and the same speed-vs-safety tradeoffs that have
recurred in every prior chapter.

## Intuition

Rolling deployment is replacing a fleet of delivery trucks one at a time,
pulling each one out of service, swapping its engine, and putting it back
on the road before moving to the next — the fleet keeps operating
throughout, at slightly reduced capacity, and if the new engine design
turns out to be faulty, you've already got several trucks out there with
it before you'd necessarily notice.

Blue-green deployment is having two complete, identical fleets — one
active on the road (blue), one parked and freshly fitted with the new
engine design (green) — and switching all traffic from blue to green in
one instant, keeping the old fleet parked and ready to instantly resume
if anything goes wrong.

Canary deployment is sending exactly one truck with the new engine out on
a single, carefully watched route first, and only committing the rest of
the fleet to the new design once that one truck has proven itself over a
real trip — named directly after canaries once used in coal mines as an
early warning system for dangerous gas, since a canary would show
distress before it became dangerous for the miners themselves.

## Deep explanation

### Rolling deployment

New instances running the updated version are brought up gradually,
replacing old instances one at a time (or in small batches), with the
load balancer (section 04 chapter 7) directing traffic only to instances
that are currently healthy and ready — meaning at any given moment during
the rollout, a mix of old and new versions are simultaneously serving live
traffic.

<a id="fig-rolling-deployment-progression"></a>
**Figure 5.9.1: rolling deployment replacing instances one at a time**

```mermaid
flowchart LR
    subgraph "Rolling deployment progression"
        T1["t0: [old, old, old, old]"] --> T2["t1: [new, old, old, old]"]
        T2 --> T3["t2: [new, new, old, old]"]
        T3 --> T4["t3: [new, new, new, old]"]
        T4 --> T5["t4: [new, new, new, new]"]
    end
```

This is the most resource-efficient strategy — it never requires
provisioning a full duplicate fleet of infrastructure, since old instances
are replaced in place rather than run alongside a complete second copy —
but it introduces a real, often underappreciated complexity: **for the
entire duration of the rollout, both the old and new versions are live
simultaneously**, meaning they must both be able to correctly handle
whatever's shared between them — the same database schema, the same
message formats on a shared queue (directly, section 02 chapter 6's
event-schema-versioning discussion), the same API contract between
services. A rolling deployment that doesn't account for this — say,
migrating a database column in a way the *old* version's code can't
handle, deployed simultaneously with new code that requires the new
column — will fail unpredictably for whichever fraction of requests
happen to land on old instances during the rollout window, a subtle,
easy-to-miss failure mode specifically because it's intermittent and
timing-dependent rather than consistently reproducible.

Rollback during a rolling deployment means reversing the same gradual
process — again replacing instances one at a time, back to the old
version — which takes real time proportional to the fleet size, a genuine
cost if a serious problem is discovered partway through.

### Blue-green deployment

Two complete, independent environments are maintained: **blue** (the
currently live, serving version) and **green** (the new version,
deployed in full but not yet receiving production traffic). Once green is
fully deployed and verified healthy, traffic is switched from blue to
green — typically via a load balancer or router change (section 04
chapter 7) — all at once, or very close to it. A DNS change (section 04
chapter 5) is a much weaker switch: cached records and open connections
keep reaching the old environment, both at cutover and at rollback.

<a id="fig-blue-green-cutover"></a>
**Figure 5.9.2: blue-green deployment with instant traffic cutover**

```mermaid
flowchart TD
    LB["Load balancer / router"]
    Blue["Blue environment<br/>(currently live - old version)"]
    Green["Green environment<br/>(new version, fully deployed,<br/>not yet receiving traffic)"]
    LB -->|"before cutover"| Blue
    LB -.->|"instant cutover"| Green
```

The major benefit is an **instant, complete rollback path** (when the
switch happens at the load balancer or router, not through DNS): if the new
version misbehaves after cutover, traffic is switched back to blue
immediately, which is still fully running and warm (not scaled down or
torn apart) — dramatically faster than a rolling deployment's gradual
reversal. The major cost is running two complete, full-scale
environments simultaneously (at least during the deployment/verification
window), meaning roughly double the infrastructure cost for that period —
and, just like rolling deployment, if blue and green share a datastore
(the common case, since duplicating a full production database for every
deployment is rarely practical), schema and data-format changes must
remain compatible with *both* versions until the cutover is fully
committed and blue is decommissioned, exactly the same shared-state
compatibility concern rolling deployments face, just compressed into a
shorter window.

### Canary deployment

A small fraction of traffic (or a small subset of instances) is routed to
the new version first, while the large majority continues on the old,
proven version — directly, this is the infrastructure-level analog to
chapter 8's percentage-based feature-flag rollout, applied to an entire
deployed version rather than a specific application-level flag. The new
version's behavior (error rates, latency, business metrics) is closely
monitored on this limited exposure; if it looks healthy, the fraction
receiving the new version is gradually increased until it reaches 100%,
and if problems are detected, the canary is rolled back while only a
small fraction of traffic was ever exposed to the issue.

<a id="fig-canary-staged-rollout"></a>
**Figure 5.9.3: canary deployment staged traffic increase with rollback path**

```mermaid
flowchart LR
    Stage1["Stage 1: 5% traffic -> new version<br/>95% -> old version"] -->|"monitor, looks healthy"| Stage2["Stage 2: 25% -> new"]
    Stage2 -->|"monitor, looks healthy"| Stage3["Stage 3: 100% -> new"]
    Stage1 -.->|"problem detected"| Rollback["Roll back - only 5% of<br/>traffic was ever affected"]
```

Canary deployment's key advantage over blue-green's all-at-once cutover is
precisely this **limited blast radius during the riskiest phase** — a bug
that only manifests under real production traffic patterns (a category of
bug that no amount of pre-production testing reliably catches, since
synthetic test traffic rarely perfectly replicates real usage) affects
only a small, deliberately bounded fraction of real users before being
caught, rather than affecting everyone simultaneously the instant a
blue-green cutover completes. The cost is a longer overall rollout
timeline (multiple monitored stages rather than one instant switch) and
the same requirement as the other two strategies: old and new versions
coexist and must remain compatible with shared state for the duration of
the staged rollout.

### Choosing among them

| | Rolling | Blue-Green | Canary |
|---|---|---|---|
| Infrastructure cost during rollout | Lowest (no full duplicate environment) | Highest (full duplicate environment) | Low-moderate (small extra capacity for the canary fraction) |
| Rollback speed | Slow (gradual reversal) | Fastest (instant traffic switch back) | Fast (reduce canary fraction to zero) |
| Blast radius if new version is broken | Grows gradually as rollout proceeds | Full, all at once, the instant cutover completes | Deliberately bounded to a small fraction throughout the riskiest early phase |
| Overall rollout duration | Moderate | Fast (single cutover, after full deployment) | Slowest (multiple monitored stages) |
| Old/new compatibility requirement | Required for the rollout's duration | Required until blue is decommissioned | Required for the rollout's (longer) duration |

The deciding factors, worth stating explicitly rather than picking a
strategy by habit: how expensive is doubling infrastructure temporarily
(favoring rolling or canary over blue-green if cost-sensitive), how
critical is instant rollback capability (favoring blue-green if a
prolonged partial-rollback window is unacceptable for this specific
system), and how much does real production traffic behavior matter for
catching this specific class of bug (favoring canary for changes whose
risk is hard to fully assess via pre-production testing alone).

### The shared thread: health checks and automated rollback

All three strategies depend on the same underlying capability: reliably
determining whether the new version is actually healthy before
proceeding further — directly, section 04 chapter 7's load balancer
health checks and section 01 chapter 10's failure detection, applied here
to decide "should the rollout proceed to the next stage, or should it
automatically roll back." A rollout gated only on shallow health checks
(is the process running, is the port open) can proceed past a version
that's technically alive but functionally broken (returning wrong data,
silently failing a specific business operation); a robust deployment
pipeline uses deeper, business-metric-aware health signals (error rate,
latency percentiles, specific functional smoke tests) to gate progression
automatically, rather than relying solely on a human watching a dashboard
and manually deciding when to proceed or roll back.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Rolling deployment | Lowest infrastructure cost, no full duplicate environment | Slower rollback; old and new versions coexist for the entire rollout |
| Blue-green deployment | Fastest, most complete rollback path | Highest temporary infrastructure cost; all-at-once exposure to any bug not caught pre-cutover |
| Canary deployment | Smallest blast radius during the riskiest early phase; catches real-production-traffic bugs before full exposure | Longest overall rollout timeline; requires careful, ideally automated, monitoring at each stage |
| Automated, metric-aware rollout gating | Removes reliance on a human noticing a problem in time | Requires investing in the right health/business metrics and automation upfront |

## When you would NOT reach for canary or blue-green

For low-risk, frequently-deployed, easily-revertible internal services
with a fast, reliable deployment pipeline and low blast radius even in
the worst case, the added complexity of canary staging or a full
duplicate blue-green environment may not be justified — a straightforward
rolling deployment, backed by good automated tests and quick rollback
tooling, is often sufficient. Reserve blue-green's infrastructure cost and
canary's extended timeline for genuinely high-stakes, high-traffic,
hard-to-fully-test-in-advance changes where the extra safety margin is
worth the extra cost or time.

## Common Interview Questions

- Compare rolling, blue-green, and canary deployments in terms of
  rollback speed, infrastructure cost, and blast radius.
- Why must old and new versions remain compatible with shared state
  during any of these deployment strategies?
- What specific class of bug does canary deployment catch that
  pre-production testing typically cannot?
- Why is blue-green's rollback faster than a rolling deployment's, and
  what does that speed cost in infrastructure?
- What kind of health checks are needed to safely automate a canary
  rollout's progression?

## Staff-level Follow-ups

- "A rolling deployment failed intermittently for a fraction of requests
  during rollout, but passed all pre-production tests. Diagnose the
  likely cause, tying it to what must remain compatible during a rolling
  deployment."
- "Your team is deciding between blue-green and canary for a
  high-stakes payment service migration. Make the case for each, and
  recommend one."
- "Design an automated rollout gating system for a canary deployment,
  including what specific signals would trigger an automatic rollback
  versus progression to the next stage."
- "Explain why doubling infrastructure cost during a blue-green
  deployment might be worth it for one system and not worth it for
  another, using concrete criteria."

## Common Mistakes

- Assuming a rolling deployment has no compatibility requirement between
  old and new versions, since replacement happens "one at a time."
- Choosing blue-green by default without considering its temporary
  doubled infrastructure cost against the actual need for instant
  rollback.
- Gating canary rollout progression only on shallow health checks (is the
  process alive) rather than business-relevant metrics that would catch
  a functionally broken but technically running new version.
- Treating deployment strategy choice as independent of feature flags
  (chapter 8), rather than recognizing they compose as complementary risk
  controls.

## Red Flags

- Cannot explain why old and new versions must remain compatible with
  shared state during any of these strategies.
- Cannot articulate what canary deployment specifically catches that
  blue-green's all-at-once cutover does not.
- Recommends one deployment strategy universally without discussing
  cost, rollback speed, and blast-radius tradeoffs for the specific
  system in question.
- Unaware that rollout progression should be gated on meaningful health/
  business metrics, not just process liveness.

## Key Takeaways

- Rolling deployment is the most resource-efficient strategy but has the
  slowest rollback and requires old and new versions to coexist and
  remain compatible with shared state for the entire rollout duration.
- Blue-green deployment provides the fastest, most complete rollback path
  by maintaining two full environments and switching traffic instantly,
  at the cost of temporarily doubled infrastructure and an all-at-once
  exposure to any bug not caught before cutover.
- Canary deployment deliberately bounds blast radius by exposing only a
  small, gradually increasing fraction of traffic to the new version
  first, catching real-production-traffic bugs that pre-production
  testing typically misses, at the cost of a longer overall rollout
  timeline.
- All three strategies depend on reliable, ideally automated, health and
  business-metric gating to safely decide whether to progress or roll
  back — a direct application of this book's failure-detection and load-
  balancer health-check discussions.
- Deployment strategy (how new code reaches production) and feature flags
  (chapter 8, whether that code's functionality is actually exposed to
  users) are complementary, independently useful risk controls, not
  competing alternatives.
