# Networking, Latency, and Bandwidth

## Motivation

Chapter 1 ended on a specific claim: within a process, shared memory plus an
atomic CPU instruction gives you cheap, strong guarantees; across a network,
you don't get those for free. This chapter makes precise what the network
actually takes away, because "the network is slow and unreliable" is not
a useful engineering statement until you can quantify *how* slow, *how*
unreliable, and — critically — *which of those two problems you're actually
looking at* when a system misbehaves.

Staff engineers are expected to be able to look at a latency budget and
immediately know whether a proposed architecture is physically possible.
If a product requirement says "global write acknowledgment in under 50ms"
and your data model requires a round trip between us-east and ap-southeast,
you should be able to say, immediately and from memory, that the speed of
light alone makes that impossible — before anyone writes a line of code.
That kind of judgment comes from internalizing the actual numbers in this
chapter, not from vague intuition that "far away is slower."

## Intuition

Two numbers dominate networked systems, and they are not the same number,
they don't trade off against each other in the way people assume, and
confusing them is one of the most common architecture mistakes made by
engineers who have not been forced to think about networks carefully.

**Bandwidth** is how much data you can push through the pipe per unit time —
think of it as the diameter of a pipe carrying water. A wider pipe moves
more water per second.

**Latency** is how long it takes a single drop of water to travel from one
end of the pipe to the other — a property of the pipe's *length* and the
*speed* water travels through it, essentially independent of the pipe's
diameter.

Here is the insight that trips people up: making the pipe wider (more
bandwidth) does *nothing* to how long a single drop takes to arrive
(latency). You can have a pipe wide enough to move an ocean per second, and
a single drop entering one end still takes exactly as long to reach the
other end. This is why adding a 10-gigabit link between two data centers on
opposite sides of the planet does not make a single round-trip request feel
faster — it only lets you push more requests through concurrently. Latency
is bounded by physics (distance and the speed of light in fiber); bandwidth
is bounded by engineering (how many parallel fibers, how good your
compression, how efficient your protocol).

## Deep explanation

### The two numbers, precisely

**Bandwidth** — measured in bits per second (Mbps, Gbps) — is the rate at
which a link can carry data.

**Latency** — measured in time (µs, ms) — is the time for one unit of data
(often a single packet, or the first byte of a response) to travel from
sender to receiver.

A third derived quantity matters as much as either: **bandwidth-delay
product** (BDP).

The plain-English version, before the formula: go back to the pipe analogy
above. At any instant, some amount of water is physically *inside* the pipe
— it has left the sender but hasn't yet arrived at the receiver. BDP is the
size of that "currently in the pipe" quantity. It answers a specific,
practical question: **how much data has to be sent, and not yet
acknowledged, to keep this link continuously full, given how long a round
trip actually takes?** A link doesn't stay saturated just because it's wide
(high bandwidth) — it stays saturated only if the sender always has enough
data already in flight to cover the time it takes for the first
acknowledgment of that data to come back. Send less than that amount, and
the pipe runs dry between acknowledgments no matter how wide it is; the
"extra" capacity simply goes unused, sitting idle while the sender waits.

Formally:

```
BDP = bandwidth × RTT
```

This is the number that determines how large a TCP send/receive window
needs to be to keep a high-bandwidth, high-latency link (a "long fat
network," in RFC 1072's terminology) fully utilized. If your window is
smaller than the BDP, you are leaving bandwidth on the table no matter how
fast the link physically is, because the sender runs out of "unacknowledged
data it's allowed to have outstanding" and has to stall waiting for
acknowledgments that themselves take a full RTT to arrive.

Worked example, with the bits-to-bytes conversion made explicit (a common
place to trip up, since bandwidth is quoted in bits/sec but window sizes are
usually quoted in bytes):

```
1 Gbps link, 80ms RTT (roughly US-to-Europe over the internet)

BDP (bits)  = 1,000,000,000 bits/sec × 0.080 sec = 80,000,000 bits
BDP (bytes) = 80,000,000 bits ÷ 8                = 10,000,000 bytes ≈ 10 MB

If your TCP window (or application-level flow control window) caps
outstanding unacknowledged data at, say, 64 KB, you can never use more
than 64,000 bytes / 10,000,000 bytes ≈ 0.64% of the link's actual
capacity, regardless of how fast the link is.
```

The same calculation as a reusable function, for when this needs to be more
than a one-off back-of-envelope estimate:

<a id="fig-python-bdp-calculator"></a>
**Example 1.2.1: Python — computing the bandwidth-delay product and a window's utilization of it**

```python
def bandwidth_delay_product_bytes(bandwidth_bps: float, rtt_seconds: float) -> float:
    """Bytes that must be in flight, unacknowledged, to keep a link saturated."""
    bits_in_flight = bandwidth_bps * rtt_seconds
    return bits_in_flight / 8  # bits -> bytes


# 1 Gbps link, 80ms RTT
bdp_bytes = bandwidth_delay_product_bytes(1_000_000_000, 0.080)
print(bdp_bytes)  # 10_000_000.0 bytes (~10 MB)

# What fraction of that a 64 KB window actually uses:
window_bytes = 64_000
print(f"{window_bytes / bdp_bytes:.2%}")  # 0.64%
```

This single formula explains a huge class of "why is my cross-region
transfer so slow even though we provisioned a huge pipe" incidents, and
Staff-level candidates are expected to reach for it immediately.

### Why latency is bounded by physics, not engineering

Light in vacuum travels at ~300,000 km/s. Light in fiber-optic cable travels
at roughly 2/3 of that, about 200,000 km/s, because of the refractive index
of glass. This gives a hard floor:

```
One-way latency floor (fiber) ≈ distance / 200,000 km/s

New York to London: ~5,585 km → ~28 ms one-way → ~56 ms round trip, minimum
New York to Sydney: ~15,990 km → ~80 ms one-way → ~160 ms round trip, minimum
```

These are *floors*. Real-world round trips are always higher — typically
1.5–3x the physical floor — because of routing (traffic rarely takes the
geodesic path; it's routed through internet exchange points and peering
agreements that add distance), switching and router queuing delay at every
hop, and protocol overhead (TCP handshake, TLS handshake) before the first
byte of application data even moves.

The Staff-level implication: **no amount of engineering — no better code,
no faster database, no bigger instance — will get you below the speed-of-
light floor for a given distance.** If a requirement is physically
impossible given the distance involved, the only real levers are (a) don't
cross that distance for the operations that need to be fast (replicate data
closer to where it's read, or accept a weaker consistency model so the
"far" round trip isn't on the critical path), or (b) relax the latency
requirement.

### Where else latency comes from, and why it compounds

Physical propagation delay is often the smallest contributor to what an
application actually experiences. The full latency budget for a single
request typically looks like:

<a id="fig-latency-budget-chain"></a>
**Figure 1.2.1: where a single request's latency budget actually goes**

```mermaid
flowchart LR
    A["DNS resolution<br/>(0 if cached, else 10-100ms)"] --> B["TCP handshake<br/>(1 RTT)"]
    B --> C["TLS handshake<br/>(1-2 RTT depending on version)"]
    C --> D["Propagation delay<br/>(distance / speed of light in fiber)"]
    D --> E["Queuing delay at each hop<br/>(routers, switches, load balancers)"]
    E --> F["Server-side processing<br/>(app logic, DB queries)"]
    F --> G["Response propagation back<br/>(same distance again)"]
```

Two consequences follow directly from this chain, and both are classic
interview probes:

1. **Connection setup cost dominates for small requests.** A TCP handshake
   is 1 RTT before any application data moves. TLS 1.2 adds up to 2 more
   RTTs (TLS 1.3 reduced this to 1 RTT, or 0-RTT for session resumption —
   one of the concrete reasons TLS 1.3 matters operationally, not just
   cryptographically). If your payload is a 200-byte API call to a service
   3 RTTs away, you might spend 3 RTTs on setup and 1 RTT on the actual
   request — 75% overhead. This is exactly why HTTP keep-alive, connection
   pooling, and HTTP/2 multiplexing exist: paying the setup cost once and
   amortizing it across many requests.
2. **Queuing delay, not propagation delay, is usually what spikes under
   load.** Propagation delay for a fixed route is constant. Queuing delay at
   a congested router, an overloaded load balancer, or a saturated thread
   pool grows non-linearly as utilization approaches 100% (this is
   formalized by queuing theory — see the M/M/1 queue result that expected
   wait time approaches infinity as utilization approaches 1). This is why
   p99 latency can explode while p50 stays flat: a system operating at 85%
   CPU utilization looks fine on average while its queue length — and
   therefore tail latency — is already growing steeply.

### Tail latency and why averages lie

A single request to a modern backend often fans out to dozens of
downstream calls (a search request might hit a query service, an ads
service, a personalization service, and a ranking service, in parallel).
If each downstream call has a p99 latency of 100ms (i.e., 1% of calls take
that long or longer), and your request fans out to 50 such calls in
parallel, the probability that *at least one* of those 50 calls hits its
p99 is:

```
P(at least one slow) = 1 - P(none slow)
                     = 1 - (0.99)^50
                     ≈ 1 - 0.605
                     ≈ 39.5%
```

Nearly 40% of aggregate requests will be gated by at least one slow
downstream call, even though each individual dependency is "only" slow 1%
of the time. This is the **tail latency amplification** problem, described
in the widely cited paper "The Tail at Scale" (2013), and it
is one of the most consequential findings in production distributed systems
engineering: *fan-out makes tail latency the dominant latency, not the
exception.* The standard mitigations — hedged requests (send a duplicate
request to a second replica if the first hasn't responded within some
threshold, and take whichever returns first), tied requests (send to two
replicas at once, each copy naming the other, so that whichever starts
executing first cancels its peer's still-queued copy), and setting
aggressive per-hop timeouts with strict deadline propagation — exist
specifically because averaging or even p50/p95 thinking badly
under-describes fan-out systems.

<a id="fig-hedged-vs-tied-requests"></a>
**Figure 1.2.2: hedged vs. tied requests**

```mermaid
sequenceDiagram
    participant C as Client
    participant A as Replica A
    participant B as Replica B

    Note over C,B: Hedged request
    C->>A: request
    Note over C: wait threshold elapses,<br/>A hasn't responded yet
    C->>B: duplicate request fires
    B-->>C: response (first to return)
    A--)C: late response - discarded
    Note over C,B: Tied request
    C->>A: request (tied to B)
    C->>B: request (tied to A), sent immediately, not after a delay
    Note over B: B starts executing first
    B->>A: cancel - drop your queued copy
    B-->>C: response
```

The distinction that matters operationally: a hedge fires only *after*
waiting a bit, so it adds load just for the slow requests, but the first
replica's work is wasted once the hedge wins. A tied request queues on both
replicas from the start, and the replicas cancel each other when one of them
starts executing, so duplicate execution is rare (both can start within the
time the cancel message takes to arrive) — at the cost of every replica
having to support that cross-server cancellation. A minimal hedging
implementation, to make the mechanism concrete:

<a id="fig-go-hedged-request"></a>
**Example 1.2.2: Go — a hedged-request implementation racing a backup call after a delay threshold**

```go
func hedgedGet(
    ctx context.Context,
    primary, backup func(context.Context) (Response, error),
    hedgeDelay time.Duration,
) (Response, error) {
    ctx, cancel := context.WithCancel(ctx)
    defer cancel() // cancels whichever call doesn't win

    type result struct {
        resp Response
        err  error
    }
    results := make(chan result, 2)

    go func() {
        resp, err := primary(ctx)
        results <- result{resp, err}
    }()

    select {
    case r := <-results:
        return r.resp, r.err // primary answered before the hedge fired
    case <-time.After(hedgeDelay):
        go func() {
            resp, err := backup(ctx)
            results <- result{resp, err}
        }()
    }

    r := <-results // whichever of primary/backup returns first now
    if r.err != nil {
        r = <-results // that one failed; the other may still succeed
    }
    return r.resp, r.err
}
```

### Bandwidth: where it actually constrains you

Bandwidth becomes the binding constraint in different scenarios than
latency does — mainly bulk data transfer (backups, replication of large
datasets, video/media delivery, log shipping) rather than typical
request/response APIs, where payloads are small enough that latency, not
bandwidth, dominates the user-perceived time.

The practical governing relationship for how fast you can move a given
amount of data:

```
transfer_time ≈ data_size / min(bandwidth, window / RTT)
```

This is why large data transfers between regions benefit from **parallel
streams** (opening multiple TCP connections to use more of the available
bandwidth when a single connection's window can't reach the BDP) and why
tools like `rsync`, S3 multipart upload, and BitTorrent-style chunked
transfer exist: a single stream constrained by TCP's congestion control and
window size often can't saturate a genuinely fast, high-latency link, even
though the link has plenty of raw bandwidth.

### Packet loss, retransmission, and why loss hurts more over long distances

TCP's reliability guarantee — that bytes arrive in order and without gaps —
is built by detecting loss (via missing acknowledgments or duplicate ACKs)
and retransmitting. The cost of a lost packet is not just "resend it" — it's
"wait roughly one RTT to notice it's missing, then resend it, then wait
another RTT (or more, depending on the congestion control algorithm's
response) to confirm it arrived." On a low-latency LAN link (RTT ~0.1ms),
this is nearly free. On a high-latency WAN link (RTT ~150ms), a single lost
packet costs 150-300ms — and loss-based congestion control (classic Reno,
CUBIC) additionally *reduces its sending rate* in response to detected loss,
on the assumption that loss usually signals congestion. (BBR instead models
the path's bandwidth and RTT: BBRv1 does not treat loss as a congestion
signal, and later versions react to it only partly.) This
means **the same percentage packet loss degrades throughput far more
severely on high-latency links than on low-latency ones** — a fact that
directly explains why intercontinental links "feel" disproportionately bad
under even modest loss, and why protocols like QUIC (used by HTTP/3) were
designed to decouple loss recovery from head-of-line blocking and to make
loss-based congestion signals less punishing.

### Sequence: a full request across a WAN, annotated

<a id="fig-wan-request-sequence"></a>
**Figure 1.2.3: first-byte latency breakdown for a fresh WAN connection**

```mermaid
sequenceDiagram
    participant C as Client (US-East)
    participant S as Server (EU-West)

    Note over C,S: Assume 40ms one-way propagation delay (~80ms RTT floor)

    C->>S: SYN
    S->>C: SYN-ACK
    C->>S: ACK
    Note over C,S: TCP handshake: 1 RTT (~80ms)

    C->>S: ClientHello
    S->>C: ServerHello, Certificate, Finished
    C->>S: Finished
    Note over C,S: TLS 1.3 handshake: 1 RTT (~80ms)

    C->>S: HTTP GET /resource
    Note over S: Server processing: 15ms
    S->>C: HTTP 200 + body
    Note over C,S: Request/response: 1 RTT + processing (~95ms)

    Note over C,S: Total first byte: ~255ms<br/>~240ms of it is propagation (3 RTTs).<br/>2 of those RTTs are connection setup,<br/>avoidable by reusing the connection.
```

This is precisely why connection reuse (keep-alive), TLS session
resumption, and HTTP/2 or HTTP/3 multiplexing are not micro-optimizations —
they eliminate 2 of the 3 RTTs shown above for every request after the
first on a given connection, which for a chatty API can be the difference
between "acceptable" and "unusable" over a WAN.

## Tradeoffs

| Decision | Reduces | Costs | When it's worth it |
|---|---|---|---|
| Deploy replicas closer to users (multi-region) | Propagation latency for reads/writes local to that region | Operational complexity, data consistency tradeoffs across regions (see CAP/PACELC, chapter 4) | User-facing latency-sensitive paths with a global user base |
| Increase TCP/application window size to match BDP | Under-utilization of high-bandwidth long-distance links | Memory buffer cost on both ends; more data in flight if a retransmit is needed | Bulk transfer over long-haul WAN links |
| Hedged/tied requests | Tail latency from fan-out | Extra load on downstream services (duplicate requests) | High fan-out systems where p99 dominates user experience |
| Connection pooling / keep-alive | Repeated handshake RTTs | Idle connections consume server-side resources (file descriptors, memory) | Any service making repeated calls to the same downstream |
| Aggressive per-hop timeouts + deadline propagation | Wasted work on requests whose caller has already given up | Requires every service in the call graph to participate correctly | Any deep fan-out call graph — this is table stakes at Staff level |

## When you would NOT reach for these mitigations

Hedged requests and hyper-aggressive timeouts are not free: hedging
duplicates load on downstream services, which is dangerous if that
downstream is already near capacity — hedging under load can turn a
localized slowdown into a self-inflicted overload cascade. Multi-region
replication is not worth the consistency and operational complexity for
internal, low-traffic, latency-insensitive services — don't multi-region
an admin dashboard used by 20 employees in one timezone. The right default
is to measure your actual latency budget and your actual fan-out factor
before reaching for these techniques; they solve real problems but are
not zero-cost defaults.

## Common Interview Questions

- What's the difference between latency and bandwidth, and why doesn't
  increasing bandwidth reduce latency?
- Given a link's bandwidth and RTT, compute the bandwidth-delay product and
  explain what it means for TCP window sizing.
- Why is the speed-of-light latency floor between two specific cities
  relevant to whether a proposed architecture can meet a given SLA?
- Explain tail latency amplification in a fan-out system, with the
  probability math, and describe at least two mitigations.
- Why does the same percentage of packet loss hurt a high-latency
  connection more than a low-latency one?
- Why do HTTP keep-alive and HTTP/2 multiplexing matter more over a WAN
  than over a LAN?

## Staff-level Follow-ups

- "Product wants a global write acknowledged in under 50ms for users in
  both Virginia and Singapore. Is this achievable, and if not, what are the
  actual options?" (Expected: recognize the physical impossibility given
  distance, and pivot to discussing relaxed consistency, regional writes
  with async replication, or redefining what "acknowledged" means.)
- "Your search service fans out to 40 downstream services. p50 for the
  whole request is fine, but p99 is 8x your slowest individual dependency's
  p99. Why, and what would you change?"
- "A partner integration over a transoceanic link is transferring data at
  a fraction of the provisioned bandwidth. Walk me through your debugging
  process." (Expected: reach for BDP vs. window size before blaming the
  network provider.)
- "You're deciding whether to add hedged requests to a critical path. What
  do you need to know about the downstream service before doing this?"

## Common Mistakes

- Assuming a bigger pipe (more bandwidth) will fix a latency problem.
- Quoting only average latency in a design discussion without addressing
  tail latency, especially in a system with meaningful fan-out.
- Proposing a cross-region synchronous call on a hot path without checking
  the physical latency floor first.
- Treating packet loss as a fixed, distance-independent cost rather than
  recognizing it compounds worse over high-RTT links.
- Recommending hedged requests or retries without considering the added
  load they place on an already-struggling downstream.

## Red Flags

- Cannot explain the difference between latency and bandwidth in concrete
  terms, or conflates the two under a single word like "speed."
- Cannot estimate, even roughly, the round-trip latency floor between two
  named geographic regions.
- Proposes solving latency problems purely with "more servers" or "more
  bandwidth" without considering propagation delay or tail amplification.
- Unfamiliar with why connection reuse and multiplexing matter for
  perceived latency.

## Key Takeaways

- Latency and bandwidth are independent quantities: latency is bounded by
  physical distance and the speed of light in fiber; bandwidth is bounded
  by engineering capacity. Improving one does not improve the other.
- The bandwidth-delay product determines how much data can be in flight at
  once, and undersized windows silently waste available bandwidth on
  high-latency links.
- Real-world request latency is often dominated by the extra round trips of
  connection setup (TCP + TLS handshakes) and by queuing delay under load,
  far more than by the single request/response round trip itself,
  especially for small, frequent requests.
- Fan-out amplifies tail latency: a request touching many downstream
  dependencies is gated by the slowest of them, so p99-of-one becomes
  p50-of-many. This is why tail latency, not average latency, is the
  Staff-level metric that matters for fan-out-heavy architectures.
- Packet loss costs disproportionately more on high-latency links, because
  retransmission cost scales with RTT and loss-based congestion control
  reacts to loss by reducing throughput.
- No amount of software engineering removes the speed-of-light floor for a
  given distance — the only real levers are moving data/computation closer
  to where it's needed, or relaxing the requirement that made the distance
  matter.
