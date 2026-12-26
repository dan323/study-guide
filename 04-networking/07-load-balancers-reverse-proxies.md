# Load Balancers and Reverse Proxies (L4 vs. L7)

## Motivation

Chapter 6 covered CDNs as a coarse, cache-oriented way of routing users to
a nearby copy of content. This chapter covers the mechanism that
distributes live, dynamic traffic across a pool of backend servers within
a given location — the load balancer — and the closely related concept of
a reverse proxy sitting in front of backend services generally. The
critical distinction this chapter turns on, and one that's frequently
blurred in casual conversation, is **which network layer a load balancer
operates at**, because that choice determines exactly what information
the load balancer has available to make routing decisions, and therefore
what kinds of routing logic and observability it can and cannot provide.

## Intuition

An L4 (transport-layer) load balancer is a mail sorting facility that
routes based only on the address written on the envelope — it never opens
the envelope, so it can distribute mail extremely fast, but it has no idea
whether the envelope contains a wedding invitation or a bill, and can't
make routing decisions based on the contents.

An L7 (application-layer) load balancer is a mail sorting facility staffed
by clerks who actually open each envelope, read the letter inside, and
route it based on its content — "this one's addressed to the billing
department regardless of what's written on the envelope," "this one
mentions an urgent complaint, prioritize it" — much more capable routing,
at the cost of the extra time it takes to actually open and read every
piece of mail.

## Deep explanation

### L4 load balancing: routing on IP and port alone

A **Layer 4 (transport layer) load balancer** makes routing decisions
using only the information available at the TCP/UDP level: source and
destination IP addresses and ports. It does not inspect, parse, or
understand the application-layer content of the traffic at all —
mechanically, a common approach is to select a backend (via a hashing
function over the connection's IP/port tuple, or round-robin, or least-
connections) once per connection, and forward every subsequent packet for
that same TCP connection to the same chosen backend, without ever looking
inside the TCP payload.

This makes L4 load balancing extremely fast and low-overhead (no need to
parse HTTP headers, no need to even understand that the traffic is HTTP
at all — it works identically for any TCP or UDP-based protocol), which
is precisely why it's the right choice when raw throughput and minimal
added latency matter more than content-aware routing, and it's
protocol-agnostic in a way L7 load balancing structurally cannot be
(an L4 load balancer can distribute traffic for a custom binary protocol,
a database connection, or anything else running over TCP/UDP, without
needing to understand that protocol at all).

Its limitation is exactly what its speed comes from: because it never
looks past the IP/port level, it cannot make routing decisions based on
anything application-specific — it can't route based on a URL path, an
HTTP header, a cookie, or the content of a request, because from its
perspective, that content simply doesn't exist as something it
understands.

### L7 load balancing: routing on application content

A **Layer 7 (application layer) load balancer** terminates the incoming
connection, parses the actual application-layer protocol (typically HTTP),
and makes routing decisions based on its content: the URL path (routing
`/api/orders` to one backend service and `/api/users` to another — the
standard mechanism behind API gateway-style routing in a microservices
architecture), specific headers (routing based on an API version header,
or a feature-flag cookie), or even the request body.

<a id="fig-l7-content-based-routing"></a>
**Figure 4.7.1: an L7 load balancer routing requests by URL path and header content**

```mermaid
flowchart TD
    Client --> L7["L7 load balancer<br/>(terminates connection,<br/>parses HTTP)"]
    L7 -->|"path: /api/orders"| OrdersService["Orders service"]
    L7 -->|"path: /api/users"| UsersService["Users service"]
    L7 -->|"header: canary=true"| CanaryPool["Canary deployment pool"]
```

Because an L7 load balancer terminates the client's connection and opens
a separate connection to the chosen backend, it necessarily involves
more processing overhead per request (parsing HTTP, potentially
decrypting TLS if terminating it at this layer too) than L4's pure
packet-forwarding approach — a direct, explicit latency/flexibility
tradeoff, mirroring nearly every other tradeoff in this book: more
information available for smarter decisions costs more processing time
to extract that information.

L7 load balancing also naturally provides capabilities L4 structurally
cannot: content-based routing (as above), **SSL/TLS termination**
(decrypting HTTPS traffic at the load balancer so backend services
receive plain HTTP, centralizing certificate management — chapter 2 of
this section — in one place rather than every backend service needing to
handle it independently), request/response manipulation (adding or
rewriting headers, compressing responses), and application-aware health
checks (checking not just "is the TCP port open" but "does this specific
HTTP endpoint return a 200 with the expected body," a meaningfully deeper
health signal than L4's connection-level check alone can provide).

### Reverse proxies: the broader concept L7 load balancing specializes

A **reverse proxy** is the more general concept an L7 load balancer is a
specific instance of: any server that sits in front of one or more
backend servers, accepting client requests and forwarding them to an
appropriate backend, from the client's perspective indistinguishable from
the backend service itself (the client only ever talks to the reverse
proxy, never directly to the backend). Load balancing (distributing
traffic across *multiple* equivalent backend instances) is one common
purpose of a reverse proxy, but reverse proxies are also used for purposes
that don't necessarily involve multiple backends at all: TLS termination
in front of a single backend, request/response caching (overlapping
conceptually with chapter 6's CDN discussion, but typically operating at
a single location rather than globally distributed edge locations),
web application firewall functionality (inspecting and filtering
malicious-looking requests before they reach the backend), and API
gateway functionality (authentication, rate limiting, and routing logic
centralized in front of a collection of backend services, directly
relevant to the API design chapters in section 05).

This is why it's worth being precise, in an interview, about the exact
relationship: **every L7 load balancer is a reverse proxy performing load
balancing as one of its functions; not every reverse proxy is a load
balancer.**

### Combining L4 and L7 in a real deployment

Production architectures frequently layer both: an L4 load balancer
sitting at the outermost edge, distributing raw connections across a pool
of L7 load balancers/reverse proxies (which themselves might be simple
horizontally-scaled instances, load-balanced at L4 precisely because
that's cheap and protocol-agnostic), with the L7 layer then performing
the actual content-aware routing to backend services. This combination
gets L4's raw throughput and simplicity for the outermost, highest-volume
tier, while still providing L7's content-aware routing capability at the
tier where it's actually needed and where the additional processing
overhead is proportionally smaller relative to the more targeted traffic
already reaching that tier.

<a id="fig-l4-l7-layered-architecture"></a>
**Figure 4.7.2: an L4 load balancer distributing connections across a pool of L7 load balancers**

```mermaid
flowchart TD
    Client --> L4["L4 load balancer<br/>(fast, protocol-agnostic,<br/>distributes raw connections)"]
    L4 --> L7a["L7 load balancer /<br/>reverse proxy instance A"]
    L4 --> L7b["L7 load balancer /<br/>reverse proxy instance B"]
    L7a -->|"content-aware routing"| Backend1["Backend service 1"]
    L7a -->|"content-aware routing"| Backend2["Backend service 2"]
    L7b -->|"content-aware routing"| Backend1
    L7b -->|"content-aware routing"| Backend2
```

### Load balancing algorithms

Both L4 and L7 load balancers need an algorithm for choosing among
multiple healthy backends, independent of which layer they operate at:

- **Round robin** — cycle through backends in order; simple, assumes
  roughly equal backend capacity and roughly equal request cost.
- **Least connections** — route to whichever backend currently has the
  fewest active connections; better than round robin when request
  processing times vary significantly, since it avoids piling more work
  onto an already-busy backend.
- **Weighted variants** of either — accounting for backends with
  different capacities (a newer, more powerful instance can be weighted
  to receive proportionally more traffic).
- **Consistent-hashing-based routing** — routing based on a hash of some
  request attribute (a client ID, a session ID) so the same client
  consistently reaches the same backend — directly, section 01 chapter
  8's consistent hashing, applied here to distribute *load-balancing
  decisions* rather than *data storage*, useful specifically when a
  backend maintains per-client in-memory state (a session cache, for
  instance) that benefits from a given client's requests consistently
  landing on the same instance, colloquially known as "sticky sessions."

### Health checks and the same undecidability problem

Every load balancer, at either layer, needs to determine which backends
are currently healthy enough to receive traffic — and this is, precisely,
section 01 chapter 3's undecidable "dead or slow" problem, reappearing in
concrete, everyday infrastructure: a health check that's too aggressive
(short timeout, high failure threshold sensitivity) risks removing a
merely-slow-but-healthy backend from rotation unnecessarily (reducing
effective capacity right when the system might already be under strain),
while a health check that's too lenient risks continuing to route traffic
to a genuinely struggling or dead backend for longer than acceptable.
This is the same speed-vs-accuracy tradeoff section 01 chapter 10's
failure detectors formalized, now instantiated as a specific, everyday
load balancer configuration decision (health check interval, timeout,
and failure/success thresholds) rather than an abstract distributed
systems concept.

## Tradeoffs

| | L4 load balancer | L7 load balancer / reverse proxy |
|---|---|---|
| Information available | IP/port only | Full application-layer content (URL, headers, body) |
| Speed/overhead | Very low — no payload parsing | Higher — must terminate connection and parse application protocol |
| Protocol awareness | Protocol-agnostic — works for any TCP/UDP traffic | Typically protocol-specific (usually HTTP/HTTPS) |
| Routing granularity | Per-connection, based on address only | Per-request, based on arbitrary application content |
| TLS termination | Not typically performed here | Commonly performed here, centralizing certificate management |
| Best fit | High-throughput, protocol-agnostic outer tier; non-HTTP protocols | Content-based routing, API gateway functionality, centralized TLS/auth |

## When you would NOT reach for L7 load balancing

If the actual requirement is simply distributing raw TCP/UDP connections
across a homogeneous pool of backends with no need for content-aware
routing (a non-HTTP protocol, or a simple, uniform HTTP service with
short-lived connections and no routing logic needed), introducing an L7
load balancer's additional per-request parsing overhead buys nothing over
a simpler, faster L4 approach. This does not hold for long-lived
connections that carry many requests (HTTP/2, gRPC from chapter 4, long
keep-alive): L4 balances connections, not requests, so a few busy
connections can pile onto one backend while newly added instances sit
idle. Balancing those per request needs L7 or client-side load balancing;
capping connection age only limits how long an imbalance lasts. Reach for
L7 once per-request balancing, content-based routing, TLS termination
centralization, or application-aware health checking are genuine
requirements the traffic pattern actually needs.

## Common Interview Questions

- What's the precise difference between L4 and L7 load balancing, in
  terms of what information each has available?
- Why is an L7 load balancer necessarily slower per-request than an L4
  load balancer, mechanically?
- What's the relationship between a reverse proxy and a load balancer —
  are they the same thing?
- Why would a production architecture layer an L4 load balancer in front
  of a pool of L7 load balancers, rather than choosing just one layer?
- Explain sticky sessions via consistent-hashing-based routing, and when
  you'd want them.
- Why does health checking in a load balancer face the same "dead or
  slow" undecidability problem from section 01 chapter 3?

## Staff-level Follow-ups

- "Your team needs to route traffic to different backend services based
  on URL path, but is currently only using an L4 load balancer. Explain
  why this doesn't work and what needs to change."
- "A load balancer's health check is too aggressive, and a backend
  experiencing a brief GC pause is being removed from rotation
  repeatedly, worsening an already-strained system. Diagnose and propose
  a fix, tying this back to the failure-detection tradeoffs from section
  01."
- "Design the load balancing architecture for a global API serving both
  HTTP traffic and a custom binary protocol over TCP. Where would L4 and
  L7 each fit?"
- "Explain precisely why sticky sessions via consistent hashing might be
  needed for one backend service but not another in the same
  architecture."

## Common Mistakes

- Using "load balancer" and "reverse proxy" interchangeably without
  recognizing that load balancing is one specific function a reverse
  proxy can perform, not a synonym for the whole concept.
- Assuming an L4 load balancer can perform content-based routing.
- Believing L7 load balancing has no meaningful cost relative to L4,
  ignoring the connection-termination and parsing overhead.
- Configuring health checks without considering the same speed/accuracy
  tradeoff that governs failure detectors generally.

## Red Flags

- Cannot explain what information an L4 load balancer has access to
  versus an L7 load balancer.
- Cannot explain why an L7 load balancer must terminate the client
  connection while an L4 load balancer does not need to.
- Unfamiliar with the concept of a reverse proxy as distinct from (and
  broader than) a load balancer specifically.
- Cannot connect load balancer health checking to the general
  failure-detection tradeoffs from section 01.

## Key Takeaways

- L4 load balancers route based only on IP/port information, making them
  fast and protocol-agnostic but incapable of content-aware routing
  decisions.
- L7 load balancers terminate the connection and parse the application
  protocol (typically HTTP), enabling content-based routing, TLS
  termination, and application-aware health checks, at the cost of
  additional per-request processing overhead.
- A reverse proxy is the broader concept: any server sitting in front of
  backend services, of which L7 load balancing is one specific,
  common instance — not every reverse proxy performs load balancing.
- Production architectures frequently layer L4 (outer, high-throughput,
  protocol-agnostic tier) in front of L7 (content-aware routing tier) to
  get the benefits of both.
- Health checking at either layer faces the identical undecidable
  "dead or slow" problem from section 01 chapter 3, and requires the same
  deliberate speed-vs-accuracy tuning as any other failure detector.
