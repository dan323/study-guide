# Rate Limiting Algorithms

## Motivation

Every system exposed to the outside world (and, frequently, to its own
internal callers) needs a way to bound how much traffic a given client can
send in a given window — protecting the system from being overwhelmed by
a single misbehaving or malicious caller, and providing fair, predictable
resource allocation across many legitimate callers. This chapter is about
the specific algorithms used to make that bound precise and enforceable,
because "add rate limiting" is not one mechanism — different algorithms
make meaningfully different tradeoffs around burstiness, memory cost, and
precision, and choosing among them is a recurring, concrete system design
interview question.

## Intuition

Imagine a nightclub bouncer enforcing "at most 100 people inside at any
time." A **token bucket** approach is handing out a fixed number of
wristbands that refill at a steady rate — if the bucket of wristbands is
full, several people can enter in a quick burst all at once; if it's
empty, people wait for a new wristband to become available, refilling
gradually over time. A **fixed window** approach is a much blunter rule:
"at most 100 people between 9:00 and 10:00, then the counter resets to
zero at 10:00 sharp" — which has an obvious loophole: 100 people could
enter in the last second before 10:00, and another 100 in the first
second after, letting 200 people effectively enter within two seconds
straddling the boundary, even though the stated rule was "100 per hour." A
**sliding window** approach fixes this specific loophole by continuously
looking back exactly one hour from *right now*, rather than resetting at
a fixed clock boundary.

## Deep explanation

### Fixed window counter

The simplest algorithm: divide time into fixed windows (e.g., one-minute
buckets aligned to clock boundaries), maintain a counter per window, and
reject requests once the counter for the current window exceeds the
limit, resetting the counter to zero at each window boundary.

<a id="fig-fixed-window-counter"></a>
**Figure 5.6.1: fixed window counter resetting at clock boundaries**

```mermaid
flowchart LR
    subgraph "Fixed window: 100 requests/minute"
        W1["00:00-00:59<br/>counter resets to 0<br/>at each boundary"]
        W2["01:00-01:59"]
    end
```

Its weakness is exactly the boundary-straddling burst problem the
intuition described: a client can send 100 requests in the last instant of
one window and another 100 in the first instant of the next, achieving an
effective rate of 200 requests within a very short span — twice the
intended limit — purely because both bursts individually fall within
their own window's separate counter. This is simple and cheap to
implement (a single counter per client per window, easily stored in
something like Redis with a TTL matching the window — section 03 chapter
7, directly) but is the least precise of the algorithms covered here.

### Sliding window log

Store a timestamp for every individual request a client has made within
the trailing window, and on each new request, count how many stored
timestamps fall within the last `window_size` seconds from now,
discarding older ones. This gives an exact, precise rate limit with no
boundary-straddling loophole — it genuinely enforces "at most N requests
in any trailing window of duration T," continuously, not just at fixed
clock boundaries.

The cost is memory: storing a timestamp per request (rather than a single
counter) means memory usage scales with the actual request rate, which
can become significant for high-volume clients or a system rate-limiting
many clients simultaneously — a direct, concrete tradeoff between
precision and storage cost, and the reason this exact approach is rarely
used unmodified at very large scale.

### Sliding window counter (a practical compromise)

A commonly used approximation that gets most of the sliding window log's
precision at a fraction of its memory cost: maintain fixed-window counters
(as in the simple fixed-window approach) but, when checking the current
request, compute a weighted estimate combining the current window's count
with a proportional fraction of the *previous* window's count, based on
how far into the current window the request falls.

```
Example: 100 requests/minute limit. Currently 15 seconds into the
current minute window (25% of the way through). Previous window had
80 requests; current window has 20 so far.

Estimated count = current_window_count
                + previous_window_count x (fraction of previous
                  window still "overlapping" the trailing view)
                = 20 + 80 x (1 - 0.25)
                = 20 + 60
                = 80

If a new request would push this estimate above 100, reject it.
```

This is an approximation (it assumes requests were evenly distributed
across the previous window, which isn't always true), but it's
dramatically cheaper than storing every individual timestamp while still
substantially reducing the fixed window's boundary-straddling burst
problem — a good, practical default for high-volume systems where the
sliding window log's per-request storage cost is prohibitive.

### Token bucket

A bucket holds up to a maximum number of tokens (the burst capacity),
refilling at a steady rate (the sustained rate limit). Each incoming
request consumes one token if available; if the bucket is empty, the
request is rejected (or delayed, in some implementations). This is
precisely the mechanism intuited in the opening analogy, and it
deliberately, explicitly allows **bursting**: a client that hasn't made
requests recently can spend its entire accumulated bucket of tokens in a
single instant, then must wait for tokens to refill at the steady rate —
this is often exactly the desired behavior (a client's typical usage
pattern is bursty, not perfectly smooth, and a rate limiter that
rejected all bursts even from an otherwise well-behaved, low-average-rate
client would be needlessly restrictive).

<a id="fig-token-bucket-refill"></a>
**Figure 5.6.2: token bucket capacity, refill rate, and request consumption**

```mermaid
flowchart TD
    Bucket["Token bucket: capacity 20,<br/>refill rate 5 tokens/second"]
    Bucket -->|"request consumes 1 token<br/>if available"| Allow["Request allowed"]
    Bucket -->|"bucket empty"| Reject["Request rejected/delayed"]
    Refill["Tokens added continuously<br/>at the refill rate,<br/>up to the capacity ceiling"] --> Bucket
```

Token bucket's two independent parameters — bucket capacity (maximum
allowed burst) and refill rate (sustained long-term rate) — are precisely
what let it express both concerns explicitly and separately, unlike a
fixed or sliding window's single count-per-duration parameter, which
conflates burst tolerance and sustained rate into one number. This
flexibility, plus its cheap, constant-memory-per-client implementation
(just two numbers per client: current token count and last refill
timestamp), is why token bucket (or its close mathematical relative,
**leaky bucket**, which smooths bursts into a constant output rate rather
than allowing them through directly) is the most commonly used algorithm
in production rate limiters, including at major cloud providers and API
gateways.

### Leaky bucket, briefly

The leaky bucket algorithm is token bucket's mirror image conceptually:
requests are added to a queue (the "bucket") and processed ("leaked out")
at a constant, steady rate, regardless of how bursty their arrival was —
if the queue is full when a new request arrives, it's rejected. This
enforces a genuinely smooth, constant *output* rate (useful when the
downstream system being protected needs steady, predictable load rather
than tolerating bursts at all), in contrast to token bucket's explicit
allowance for bursty output up to the bucket capacity — the choice
between them is precisely a question of whether bursty traffic is
acceptable to pass through, or whether it needs to be smoothed before
reaching whatever's downstream.

### Distributed rate limiting

Every algorithm above assumes a single, authoritative counter or bucket
state — straightforward for a single-instance rate limiter, but a real
system's rate limiting is typically enforced across many instances of a
service, all needing to share and agree on a client's current usage
state. This reintroduces exactly section 01's distributed systems
concerns: a naive implementation storing state independently per instance
(each instance tracking its own local count) under-enforces the limit
(a client could send N requests to each of M instances, achieving M×N
total throughput against an intended limit of N), while a fully
centralized, synchronously-consulted shared counter (commonly implemented
in Redis, using its atomic `INCR`/Lua-scripted operations — section 03
chapter 7, directly, to avoid the read-modify-write race from section 01
chapter 1) reintroduces a single point of coordination and a network round
trip on every rate-limit check, directly the PACELC latency-vs-
consistency tradeoff (section 01 chapter 4) applied here: a perfectly
precise, globally-consistent rate limit costs a coordination round trip
per check, while an approximate, locally-cached-and-periodically-
synchronized limit is cheaper but permits some degree of over-limit
traffic during the synchronization lag.

## Tradeoffs

| Algorithm | Precision | Memory cost | Burst handling | Best fit |
|---|---|---|---|---|
| Fixed window counter | Low — boundary-straddling burst loophole | Very low (one counter per window) | Poor — allows up to 2x limit at boundaries | Simple, low-stakes rate limiting where imprecision is tolerable |
| Sliding window log | Exact | High — scales with request volume | Precise, no loophole | Low-to-moderate volume, where exactness matters and memory cost is acceptable |
| Sliding window counter | Approximate, close to exact | Low (two counters) | Good approximation of exact sliding window | High-volume systems needing good precision at low memory cost |
| Token bucket | Exact for its own semantics (burst + sustained rate) | Very low (two values per client) | Explicit, tunable burst allowance | The common default for API rate limiting |
| Leaky bucket | Exact for its own semantics (smoothed output) | Low-moderate (queue-based) | Smooths bursts into constant output | Protecting a downstream system that needs steady, non-bursty load |

## When you would NOT reach for the most precise algorithm available

Sliding window log's exactness is rarely worth its memory cost at real
scale — for the overwhelming majority of rate limiting needs, a token
bucket (or sliding window counter approximation) provides more than
sufficient precision at a fraction of the storage cost, and reaching for
the theoretically most precise algorithm by default, rather than the
cheapest one that satisfies the actual requirement, is a common
over-engineering mistake. Reserve exact sliding-window-log-style precision
for genuinely low-volume, high-stakes scenarios where the memory cost is
negligible and the precision genuinely matters.

## Common Interview Questions

- Explain the boundary-straddling burst problem in fixed window counters,
  concretely.
- Compare sliding window log and sliding window counter — what does the
  counter approximate, and at what memory savings?
- Explain token bucket, including why its two parameters (capacity and
  refill rate) let it express burst tolerance and sustained rate
  independently.
- What's the difference between token bucket and leaky bucket?
- How would you implement rate limiting correctly across multiple
  instances of a service, and what tradeoff does that introduce?

## Staff-level Follow-ups

- "A client is achieving roughly double your stated rate limit by timing
  requests around window boundaries. Diagnose the algorithm flaw and
  propose a fix."
- "Design a distributed rate limiter for an API gateway running 50
  instances behind a load balancer, and explain the precision/latency
  tradeoff in your design."
- "Your team wants to allow occasional bursts from well-behaved clients
  while still enforcing a sustained long-term rate limit. Which algorithm
  fits, and how would you tune its parameters?"
- "Explain why a leaky bucket, not a token bucket, would be the right
  choice for smoothing traffic before it reaches a downstream system that
  degrades badly under bursty load."

## Common Mistakes

- Implementing a naive fixed window counter without recognizing the
  boundary-straddling burst loophole.
- Choosing sliding window log for a high-volume system without
  considering its per-request memory cost.
- Conflating token bucket and leaky bucket, which make opposite choices
  about whether bursts pass through or get smoothed.
- Implementing per-instance local rate limiting in a horizontally-scaled
  service without recognizing it under-enforces the intended global
  limit.

## Red Flags

- Cannot explain the fixed window counter's boundary-straddling weakness.
- Cannot describe token bucket's two independent parameters or why they
  matter separately.
- Confuses token bucket and leaky bucket's burst-handling behavior.
- Proposes a rate limiter design without addressing how state is shared
  correctly across multiple service instances.

## Key Takeaways

- Fixed window counters are cheap but allow up to double the intended
  rate at window boundaries, due to independent, non-overlapping counters
  resetting at fixed clock times.
- Sliding window log is exact but memory-expensive at scale; sliding
  window counter approximates it closely at a fraction of the memory
  cost, and is the practical default where high precision at low cost is
  needed.
- Token bucket separately expresses burst tolerance (bucket capacity) and
  sustained rate (refill rate), making it the most commonly used
  algorithm for real-world API rate limiting; leaky bucket instead
  smooths bursty input into a constant output rate.
- Distributed rate limiting across multiple service instances
  reintroduces PACELC's latency-vs-consistency tradeoff: a precise,
  globally shared counter costs a coordination round trip per check,
  while a locally approximated one is cheaper but permits some
  over-limit traffic during synchronization lag.
- Choosing the cheapest algorithm that satisfies the actual precision
  requirement, rather than defaulting to the most exact one available, is
  the correct engineering default.
