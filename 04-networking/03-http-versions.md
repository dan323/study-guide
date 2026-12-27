# HTTP/1.1 vs. HTTP/2 vs. HTTP/3

## Motivation

Chapter 1 established TCP's head-of-line blocking as a structural
consequence of its ordering guarantee, and section 01 chapter 2 flagged
connection setup cost (handshakes) as a dominant contributor to
perceived latency for small, frequent requests. The evolution from
HTTP/1.1 to HTTP/2 to HTTP/3 is, almost entirely, the industry's iterative
response to exactly these two problems — and understanding *why* each
version changed what it changed (not just "HTTP/2 is faster") is what
turns this into a Staff-level topic rather than a trivia list of version
numbers.

## Intuition

HTTP/1.1 talking to a server is like a customer at a small shop counter
who can only ask about one item at a time, waiting for the shopkeeper's
full answer before asking about the next — unless the customer opens
several separate lines with several shopkeepers simultaneously (multiple
TCP connections), which is what browsers historically did to get around
this exact limitation.

HTTP/2 is one shopkeeper serving one customer over one line, but now
capable of interleaving answers to several simultaneously-asked questions
in whatever order the answers become ready, all down that single line —
no more waiting for question 1's full answer before question 2 even gets
asked.

HTTP/3 recognizes that the "line" itself (TCP) has a problem: if a single
word gets garbled anywhere in that one line, the *entire* line stalls
until it's fixed, even though the shopkeeper's answer to a completely
different question was ready to deliver in the meantime. HTTP/3 replaces
the single physical line with several independent lines bundled together
under one connection, so a problem on one doesn't stall the others.

## Deep explanation

### HTTP/1.1: one request per connection at a time, and its workarounds

HTTP/1.1 introduced persistent connections (keep-alive) and pipelining as
improvements over HTTP/1.0's default of a new TCP connection per request
(which, per chapter 1 and section 01 chapter 2, means paying the full TCP
handshake — and, with HTTPS, the TLS handshake too — for every single
request, a devastating cost for any page loading dozens of resources).
Keep-alive lets a single TCP connection serve multiple sequential
requests, amortizing that setup cost across them.

But HTTP/1.1 requests over a single connection are still fundamentally
**serial**: the client must receive the complete response to request N
before request N+1's response can be delivered on that same connection
(pipelining allowed sending requests without waiting for prior responses,
but responses still had to come back in the same order they were
requested, and a slow response N still blocked delivery of an already-
ready response N+1 — pipelining's benefit was marginal and it was rarely
enabled in practice due to compatibility issues). The universal
workaround browsers adopted was opening multiple parallel TCP connections
to the same host (historically 6 per host in most browsers) to get some
real parallelism — at the cost of each connection separately paying setup
overhead and separately needing its own congestion window to ramp up
(chapter 1 of this section), meaning the *effective* per-connection
throughput available to any one of those parallel connections is lower
than if all that capacity were concentrated in one connection.

### HTTP/2: multiplexing over one connection

HTTP/2's central innovation is **stream multiplexing**: a single TCP
connection carries multiple independent, interleaved **streams**, each
representing one request/response pair, with data from different streams
broken into frames and interleaved on the wire — the client and server
reassemble each stream's frames back into a complete message independently
of the others. This directly solves HTTP/1.1's application-layer
head-of-line blocking: a slow response on stream 3 no longer blocks
delivery of an already-ready response on stream 5, because they're not
strictly serialized on the connection anymore.

<a id="fig-http1-vs-http2-multiplexing"></a>
**Figure 4.3.1: HTTP/1.1's parallel serial connections versus HTTP/2's single multiplexed connection**

```mermaid
flowchart LR
    subgraph "HTTP/1.1: 6 parallel connections, each serial"
        C1["Conn 1: req A -> resp A -> req B -> resp B"]
        C2["Conn 2: req C -> resp C"]
    end
    subgraph "HTTP/2: 1 connection, multiplexed streams"
        S["Single TCP connection:<br/>frames from streams A, B, C<br/>interleaved and reassembled independently"]
    end
```

HTTP/2 additionally introduced **header compression** (HPACK) — HTTP
headers are often highly repetitive across requests on the same
connection (cookies, user-agent strings, authorization headers repeated
verbatim), and HPACK maintains a shared compression context between
client and server so repeated header values are sent as small references
rather than retransmitted in full every time — a meaningful bandwidth
savings for request-heavy pages with large, repetitive headers. It also
introduced **server push** (letting a server proactively send resources
it anticipates the client will need, without waiting for a separate
request) — a feature that saw limited real-world adoption and has since
been deprecated by major browsers, largely because it proved difficult
to use effectively without over-pushing resources the client already had
cached, a useful, concrete example of a protocol feature that looked good
in theory but didn't hold up against real-world caching behavior in
practice.

### HTTP/2's remaining problem: TCP-level head-of-line blocking

HTTP/2 solves head-of-line blocking at the *application* layer
(multiplexed streams don't block each other logically) but not at the
*transport* layer: all those multiplexed streams still ride on a single
underlying TCP connection, and TCP's own in-order delivery guarantee
(chapter 1 of this section) means that if a single TCP segment is lost,
*every* stream's data is blocked at the transport layer until that
segment is retransmitted and TCP can deliver bytes onward in order — even
though, from the application's perspective, some of those streams' data
had nothing to do with the lost segment. This is a direct, precise
illustration of exactly the head-of-line blocking mechanism chapter 1
described, now surfacing as HTTP/2's principal remaining weakness rather
than something HTTP/2's own multiplexing design could fix, because the
problem lives one layer below, in TCP itself.

### HTTP/3: replacing TCP with QUIC

HTTP/3's core change is using **QUIC** — a transport protocol built on
top of UDP (chapter 1 of this section) rather than TCP — specifically to
eliminate transport-layer head-of-line blocking. QUIC implements its own
reliability (retransmission, loss detection, congestion control, directly
reusing the same principles from chapter 1, reimplemented at the
application/user-space level instead of in the OS kernel's TCP stack) and
ordering. Congestion control still covers the connection as a whole (per
network path), but in-order delivery is scoped **per-stream** (and flow
control applies to each stream as well as to the connection): a lost
packet only stalls the streams whose data it carried, while other streams
on the same QUIC connection continue delivering data, although the loss
still shrinks the congestion window they all share. Other blocking remains:
a stream still waits for its own lost data, and header compression (QPACK)
can make one stream wait for table updates carried on another.

<a id="fig-http2-vs-http3-hol-blocking"></a>
**Figure 4.3.2: a lost TCP segment blocking all HTTP/2 streams versus QUIC isolating loss per stream**

```mermaid
flowchart TD
    subgraph "HTTP/2 over TCP: one lost segment blocks everything"
        L1["Lost TCP segment"] -->|"blocks"| AllStreams["ALL streams wait for<br/>retransmission - TCP doesn't<br/>know about HTTP/2's streams"]
    end
    subgraph "HTTP/3 over QUIC: loss is scoped per-stream"
        L2["Lost packet on Stream A"] -->|"blocks only"| StreamA["Stream A waits"]
        StreamB["Stream B - unaffected,<br/>continues delivering"]
        StreamC["Stream C - unaffected,<br/>continues delivering"]
    end
```

QUIC brings several additional, consequential benefits directly connected
to earlier chapters: because it's built on UDP, connection establishment
can combine the transport and TLS handshakes into a single combined
round trip (QUIC mandates TLS 1.3, chapter 2 of this section, integrated
directly into its own handshake rather than layered on top separately),
reducing setup to effectively 1 RTT total (versus TCP+TLS 1.3's separate
1+1 RTTs), with 0-RTT resumption available for returning clients under
the same replay caveats chapter 2 described. QUIC also supports
**connection migration**: because a QUIC connection is identified by a
connection ID rather than the traditional TCP 4-tuple (source/destination
IP and port), a client changing networks (switching from WiFi to cellular,
for instance) can continue an existing QUIC connection without a full
reconnect, something TCP structurally cannot do because a TCP connection
is inherently tied to that specific IP/port 4-tuple.

The cost of moving reliability and congestion control out of the kernel's
highly-optimized TCP stack and into user-space QUIC implementations is
real, if diminishing over time: QUIC processing has historically been
more CPU-intensive per byte than kernel-level TCP (though this gap has
narrowed significantly with optimized implementations and, increasingly,
kernel or hardware offload support), and some restrictive network
environments (corporate firewalls, certain mobile carrier networks)
have historically throttled or blocked UDP traffic more aggressively than
TCP, occasionally forcing a fallback to HTTP/2 over TCP for those clients
— a real, practical deployment consideration, not merely a theoretical
one.

## Tradeoffs

| | HTTP/1.1 | HTTP/2 | HTTP/3 |
|---|---|---|---|
| Transport | TCP, one connection often paired with several parallel connections | TCP, single multiplexed connection | QUIC over UDP, multiplexed with per-stream loss isolation |
| Head-of-line blocking | Application-layer, serial per connection | Solved at application layer; remains at TCP transport layer | Solved at both layers via per-stream QUIC delivery |
| Setup latency | TCP + TLS handshakes per new connection | Same, but amortized across many multiplexed requests on one connection | Combined transport + TLS handshake, ~1 RTT; 0-RTT for resumption |
| Header overhead | Full headers every request | HPACK compression | QPACK compression (HPACK adapted for out-of-order stream delivery) |
| Connection migration | Not possible (tied to IP/port 4-tuple) | Not possible (still TCP) | Supported via connection ID, surviving network changes |
| Deployment friction | Universal support | Universal support | Some restrictive networks throttle/block UDP, forcing fallback |

## When you would NOT reach for HTTP/3 as a default assumption

HTTP/3's benefits are most pronounced on lossy or high-latency networks
(mobile, satellite, long-haul international links) where TCP's transport-
level head-of-line blocking and slower handshake actually bite — on a
low-latency, low-loss local network (internal service-to-service traffic
within one data center, for instance), the difference between HTTP/2 and
HTTP/3 is often negligible, and the added operational complexity of QUIC
support (and its occasional network-compatibility friction) may not be
worth adopting for internal, non-internet-facing traffic where gRPC over
HTTP/2 (chapter 4 of this section) is often already the standard,
well-understood choice.

## Common Interview Questions

- Why did browsers historically open multiple parallel TCP connections
  per host under HTTP/1.1, and what was the cost of doing so?
- What is HTTP/2's stream multiplexing, and what specific problem does it
  solve?
- Why does HTTP/2 still suffer from head-of-line blocking despite solving
  it at the application layer?
- What is QUIC, and how does it eliminate transport-layer head-of-line
  blocking that HTTP/2 over TCP cannot?
- What is QUIC connection migration, and why can't TCP provide the same
  capability?
- In what scenario would HTTP/2 remain a perfectly reasonable choice over
  HTTP/3?

## Staff-level Follow-ups

- "A mobile client on a lossy cellular network is experiencing much worse
  page load performance than desktop clients on the same HTTP/2-based
  API. Explain the likely mechanism, and how migrating to HTTP/3 would
  help specifically."
- "Your internal service mesh uses gRPC over HTTP/2 for all
  service-to-service calls within one data center. Make the case for (or
  against) migrating to HTTP/3 for this specific traffic."
- "Explain, precisely, why QUIC's per-stream loss isolation is not simply
  'a feature of HTTP/3' but a direct consequence of moving off TCP
  entirely."
- "A corporate network is blocking UDP traffic, breaking HTTP/3 for
  affected users. What's the expected fallback behavior, and why does
  this represent a real deployment risk worth planning for?"

## Common Mistakes

- Describing HTTP/2 as having "solved head-of-line blocking" without the
  caveat that the transport-layer blocking (from TCP) remains.
- Treating HTTP/3's benefits as uniformly significant regardless of
  network conditions, rather than recognizing they're most pronounced on
  lossy/high-latency links.
- Assuming HTTP/3 has no deployment tradeoffs (UDP throttling/blocking on
  restrictive networks, historically higher CPU cost per byte).
- Conflating HTTP/2's server push (largely deprecated) with its still-
  relevant multiplexing and header compression features.

## Red Flags

- Cannot explain the specific mechanism by which HTTP/2 still suffers
  head-of-line blocking despite application-layer multiplexing.
- Cannot describe what QUIC is or how it relates to UDP and TCP.
- Unaware of connection migration as a QUIC-specific capability TCP
  cannot provide.
- Recommends HTTP/3 universally without any acknowledgment of its
  deployment tradeoffs.

## Key Takeaways

- HTTP/1.1's serial request/response model per connection forced browsers
  into opening multiple parallel TCP connections, each separately paying
  handshake and congestion-window ramp-up costs.
- HTTP/2's stream multiplexing solves head-of-line blocking at the
  application layer by interleaving multiple logical streams over one
  TCP connection, but transport-layer head-of-line blocking remains,
  because TCP's in-order delivery guarantee applies to the connection as
  a whole, not per HTTP/2 stream.
- HTTP/3 replaces TCP with QUIC (built on UDP), applying ordered delivery
  per-stream rather than per-connection (while congestion control stays
  shared across the connection), eliminating transport-
  layer head-of-line blocking and combining transport and TLS 1.3
  handshakes into roughly one round trip.
- QUIC's connection-ID-based identity (rather than TCP's IP/port 4-tuple)
  enables connection migration across network changes, something TCP
  cannot structurally provide.
- HTTP/3's benefits are most pronounced on lossy or high-latency networks;
  it introduces real deployment tradeoffs (UDP throttling on some
  networks, historically higher per-byte processing cost) that make it
  not universally the obvious default over HTTP/2 for every context.
