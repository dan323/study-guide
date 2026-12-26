# Circuit Breakers, Bulkheads, Retries, and Backoff

## Motivation

Section 01 chapter 3 established partial failure as the defining trait of
distributed systems: some components fail while others keep working, often
without the caller being able to tell which. This chapter covers the
concrete, standard patterns applications use to survive that reality
gracefully — not by preventing failure (impossible) but by containing its
blast radius and responding to it deliberately, rather than letting one
struggling dependency silently drag down every service that calls it.
These patterns (circuit breakers, bulkheads, retries with backoff) are
some of the most frequently probed system design and coding topics at the
Staff level, precisely because they're the concrete mechanisms behind "how
do you keep the rest of the system healthy when one dependency starts
failing."

## Intuition

Imagine a service calling a downstream dependency that's begun responding
extremely slowly. Without any protection, every request to that service
that needs the slow dependency ties up a thread (or connection, or
resource) waiting on it — and if enough requests pile up waiting, the
calling service itself runs out of capacity and becomes unresponsive too,
even though its own logic is perfectly healthy. This is **cascading
failure**: one struggling component drags down every component that calls
it, which in turn drags down everything that calls *those*, and so on —
precisely the tail-latency-amplification mechanism from section 01
chapter 2, but manifesting as an outright outage rather than merely
elevated latency, because enough piled-up, stuck work eventually exhausts
a finite resource (threads, connections, memory) rather than just slowing
things down.

A circuit breaker is an electrician's circuit breaker, borrowed directly:
when a downstream dependency is clearly failing, stop sending it requests
entirely for a while, protecting both the caller (no more piling up work
waiting on a doomed request) and the callee (no more traffic hitting a
system that's already struggling, giving it room to recover). A bulkhead
is a ship's watertight compartment: if one section floods, sealing it off
means the rest of the ship stays afloat, rather than the flooding spreading
unchecked through the whole hull.

## Deep explanation

### Retries and backoff

The most basic resilience mechanism — retrying a failed request — is
already a double-edged tool covered in this book's messaging section
(section 02 chapter 4): a naive immediate retry can worsen an already-
struggling dependency by adding more load exactly when it's least able to
handle it, and synchronized retries across many callers can produce a
thundering herd (section 01 chapter 1's livelock pattern, reintroduced at
the retry layer). The standard fix, restated here in the context of
service-to-service calls specifically: **exponential backoff with
jitter** — waiting progressively longer between attempts, with
randomization to prevent many callers from retrying in lockstep.

```
attempt 1: immediate
attempt 2: wait ~1s + random jitter
attempt 3: wait ~2s + random jitter
attempt 4: wait ~4s + random jitter
...capped at some maximum backoff duration and a maximum retry count
```

A critical, frequently-missed refinement: retries should only be attempted
for failures that are plausibly transient (network timeouts, 503s — 
section 05 chapter 3's status-code-driven retry logic, applied here) and
never for failures indicating the request itself is invalid (most 400-class
errors will fail identically on every retry; `429`, after the `Retry-After`
delay, and `408` are the exceptions) — and, per section 02 chapter
3, retried operations must be idempotent, or the retry itself becomes a
correctness bug (a payment charged twice because a timed-out request
actually succeeded server-side before the client gave up and retried).

### Circuit breakers

A circuit breaker wraps calls to a dependency and tracks their success/
failure rate, moving between three states:

<a id="fig-circuit-breaker-states"></a>
**Figure 5.7.1: circuit breaker state transitions between closed, open, and half-open**

```mermaid
stateDiagram-v2
    [*] --> Closed
    Closed --> Open: failure rate exceeds threshold
    Open --> HalfOpen: timeout elapses
    HalfOpen --> Closed: trial request succeeds
    HalfOpen --> Open: trial request fails
```

- **Closed** — the normal state; requests flow through to the dependency
  as usual, with the breaker passively monitoring the success/failure
  rate.
- **Open** — once failures exceed a configured threshold (e.g., more than
  50% of the last 20 requests failed), the breaker "trips" and starts
  **failing fast**: subsequent calls are rejected immediately, without
  even attempting to reach the struggling dependency, for a configured
  timeout period. This is the core protective mechanism — it stops
  piling up waiting work against a dependency that's already failing, and
  gives that dependency breathing room to recover rather than continuing
  to receive full traffic while struggling.
- **Half-open** — after the timeout elapses, the breaker allows a small
  number of trial requests through to test whether the dependency has
  recovered. If they succeed, the breaker closes again (resuming normal
  traffic); if they fail, it reopens (waiting through another timeout
  period before trying again).

This is a direct, practical, application-level instance of section 01
chapter 3's undecidable "dead or slow" problem: a circuit breaker doesn't
actually know whether the dependency is truly down or just temporarily
overloaded, and its failure-rate threshold and timeout duration are
exactly the same speed-vs-accuracy tuning knobs as any failure detector
(section 01 chapter 10) — trip too eagerly (a low threshold, a short
observation window), and you risk unnecessarily failing fast on a
dependency that was actually recovering or merely briefly blipping; trip
too conservatively, and you delay the protective benefit until real,
sustained damage has already accumulated.

### Bulkheads

A **bulkhead** isolates resources (thread pools, connection pools —
section 04 chapter 8, directly — or entire process/container instances)
allocated to different downstream dependencies or different classes of
work, so that one dependency's failure or slowness exhausts only the
resources allocated to it, not the resources shared by everything else the
service does. Without bulkheading, a single slow dependency can exhaust a
service's *entire* shared thread pool (every incoming request thread
ends up blocked waiting on the slow dependency), starving unrelated
requests that don't even depend on the struggling component — a single
point of failure spreading blast radius across functionality that should
have been entirely unaffected.

<a id="fig-bulkhead-thread-pools"></a>
**Figure 5.7.2: shared thread pool starvation versus isolated bulkheaded pools**

```mermaid
flowchart TD
    subgraph "Without bulkheads: one shared thread pool"
        Shared["Shared pool: 100 threads"]
        Shared -->|"slow dependency A<br/>ties up 90 threads"| StuckA["90 threads blocked on A"]
        Shared -->|"only 10 threads left<br/>for everything else,<br/>including unrelated work"| Starved["Requests for unrelated<br/>dependency B also starve"]
    end
    subgraph "With bulkheads: isolated pools per dependency"
        PoolA["Pool for dependency A: 30 threads"]
        PoolB["Pool for dependency B: 30 threads"]
        PoolC["Pool for other work: 40 threads"]
        PoolA -->|"exhausted by slow A"| ContainedA["Only A's callers affected"]
        PoolB -->|"unaffected"| HealthyB["B continues serving normally"]
    end
```

Bulkheading trades some resource utilization efficiency (a dependency's
dedicated pool sits partially idle while it's healthy, capacity that
could otherwise have been shared) for a real, concrete reliability
guarantee: a failure in one dependency cannot, by construction, exhaust
resources dedicated to another — precisely the same logic behind
section 01 chapter 3's Byzantine-vs-crash-fault-tolerance tradeoff and
section 03 chapter 1's ACID-vs-BASE per-data-type judgment: paying a
deliberate, bounded cost upfront to structurally prevent a much larger,
unbounded cost from occurring later.

### Combining the patterns

These three patterns compose, and production resilience libraries
typically implement all of them together: a call to a downstream
dependency is wrapped in a bulkheaded resource pool (limiting how much of
the service's total capacity that dependency can consume even in the
worst case), guarded by a circuit breaker (which fails fast once that
dependency is clearly struggling, rather than continuing to exhaust the
bulkheaded pool on doomed requests), with retries (using backoff and
jitter, and only for idempotent operations and transient-looking
failures) applied to individual attempts while the circuit remains
closed.

<a id="fig-resilience-patterns-combined"></a>
**Figure 5.7.3: request flow through bulkhead, circuit breaker, and retry layers**

```mermaid
flowchart LR
    Request["Incoming request"] --> Bulkhead["Bulkheaded resource pool<br/>(bounds max impact)"]
    Bulkhead --> Breaker["Circuit breaker<br/>(fails fast if struggling)"]
    Breaker -->|"circuit closed"| Retry["Retry with backoff + jitter<br/>(idempotent, transient failures only)"]
    Retry --> Dependency["Downstream dependency"]
    Breaker -->|"circuit open"| FastFail["Immediate failure/fallback -<br/>no resource consumed waiting"]
```

### Fallbacks and graceful degradation

A circuit breaker's "fail fast" response is rarely the complete answer by
itself — the calling service still needs to decide what to actually do
when a dependency is unavailable. The standard options, in increasing
order of sophistication: return an explicit error to the caller
(acceptable when the dependency's data is essential and there's no
reasonable substitute); return a cached, possibly stale value (directly,
chapter 4 of this section's caching strategies, now used specifically as
a degraded-mode fallback rather than a primary performance optimization);
or return a simplified, reduced-functionality response (a product page
that omits personalized recommendations, still showing the essential
product details, if the recommendation service is unavailable) — this
last option, **graceful degradation**, is frequently the difference
between a dependency failure causing a total outage versus causing a
minor, contained, user-visible reduction in functionality, and designing
explicitly for it (deciding in advance which parts of a response are
essential versus optional-and-degradable) is a genuine, concrete Staff-
level system design consideration.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Circuit breaker | Stops piling up work against a failing dependency; gives it room to recover | Adds another tunable failure-detection mechanism with the same speed-vs-accuracy tradeoff as any failure detector |
| Bulkheads | Contains one dependency's failure to its own allocated resources | Some resource utilization efficiency lost to dedicated, sometimes-idle allocations |
| Retries with backoff + jitter | Recovers transparently from transient failures | Adds latency to the eventually-successful case; requires idempotent operations to be safe |
| Graceful degradation / fallback | Converts a total outage into a partial, contained degradation | Requires deliberate upfront design of what's essential vs. optional in every response |

## When you would NOT reach for a circuit breaker

For calls to a dependency with an extremely reliable track record and low
call volume, the added complexity of a circuit breaker (tuning its
thresholds, monitoring its state transitions, testing its half-open
recovery behavior) may not be worth it relative to simple, bounded
timeouts and a small number of retries. Circuit breakers earn their
complexity specifically for calls to dependencies that are failure-prone
enough, or called frequently enough, or critical enough to the caller's
own health, that cascading failure is a genuine risk worth explicitly
defending against.

## Common Interview Questions

- Explain cascading failure and how it relates to section 01 chapter 2's
  tail-latency-amplification discussion.
- Walk through a circuit breaker's three states and what triggers each
  transition.
- Why is a circuit breaker's threshold tuning the same kind of tradeoff
  as a failure detector's speed-vs-accuracy tuning?
- What is a bulkhead, and what specific failure mode does it prevent that
  a circuit breaker alone does not?
- Why must retried operations be idempotent, and what happens if they
  aren't?
- What is graceful degradation, and how does it differ from simply
  failing fast?

## Staff-level Follow-ups

- "A single slow downstream dependency caused your entire service to
  become unresponsive, even for requests that didn't depend on it.
  Diagnose the missing pattern and propose a fix."
- "Your circuit breaker is flapping — rapidly opening and closing — under
  a specific failure pattern. Walk through what's likely happening and
  how you'd retune it."
- "Design the resilience strategy (retries, circuit breaking, bulkheading,
  fallback behavior) for a service that calls three downstream
  dependencies of varying criticality and reliability."
- "Explain why a retry policy that's safe for a read operation might be
  dangerous for a specific write operation, and what would need to change."

## Common Mistakes

- Retrying non-idempotent operations without considering the correctness
  risk of duplicate execution.
- Sharing one resource pool across calls to multiple independent
  dependencies, allowing one to starve the others.
- Tuning a circuit breaker's threshold without considering the tradeoff
  between premature tripping and delayed protection.
- Treating "fail fast" as a complete resilience strategy without
  designing an actual fallback or degraded response.

## Red Flags

- Cannot explain cascading failure or why a shared resource pool makes it
  worse.
- Cannot describe a circuit breaker's three states or what triggers each
  transition.
- Unfamiliar with bulkheads as a distinct pattern from circuit breaking.
- Proposes retries without any mention of idempotency or backoff/jitter.

## Key Takeaways

- Cascading failure occurs when a struggling dependency ties up a
  caller's finite resources (threads, connections) waiting on it, which in
  turn can exhaust that caller's own capacity and propagate the failure
  further upstream.
- Circuit breakers fail fast once a dependency's failure rate crosses a
  threshold, protecting both the caller (no more piled-up waiting work)
  and the struggling dependency (reduced load during recovery) — their
  threshold/timeout tuning faces the same speed-vs-accuracy tradeoff as
  any failure detector.
- Bulkheads isolate resources per dependency so one dependency's failure
  can only exhaust its own allocated capacity, not resources shared by
  unrelated work — trading some idle-capacity efficiency for a structural
  containment guarantee.
- Retries must use backoff with jitter to avoid worsening an already-
  struggling dependency or triggering synchronized retry storms, and must
  be restricted to idempotent operations and plausibly-transient failures.
- Graceful degradation — falling back to cached or reduced-functionality
  responses rather than an outright error — converts a dependency failure
  into a contained, partial degradation instead of a total outage, and
  requires deliberately designing in advance which parts of a response
  are essential versus optional.
