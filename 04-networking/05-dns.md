# DNS Resolution and Failure Modes

## Motivation

Every chapter in this section so far has assumed a client already knows
the IP address it's connecting to. DNS (the Domain Name System) is the
mechanism that gets it there — translating a human-readable name into the
address actually needed to route the section 01 chapter 2 latency and
chapter 1 transport-layer machinery into action. DNS is trivial when it
works and catastrophic when it doesn't, precisely because it sits
*before* every other layer of the stack: a DNS failure means a client
never even gets to attempt a TCP handshake, and a huge fraction of
real-world "the site is down" incidents are, on investigation, actually
DNS problems rather than the application or infrastructure they initially
appear to implicate.

## Intuition

DNS is a hierarchical, distributed phone book. Nobody keeps the entire
world's phone numbers in one place — instead, there's a top-level
directory that tells you which regional directory to check for a
particular area code, which in turn tells you which local directory to
check, which finally gives you the actual number. Each layer only needs
to know enough to point you to the next, more specific layer — no single
system has to hold or serve the entire dataset at once, and each layer can
be **cached** locally once looked up, so you don't have to repeat the
entire multi-step lookup every single time you want to call the same
person again.

## Deep explanation

### The resolution hierarchy

A DNS lookup for `www.example.com` proceeds through a hierarchy of
authorities, each responsible for a narrower part of the name:

<a id="fig-dns-resolution-hierarchy"></a>
**Figure 4.5.1: a client's DNS query walking from root to TLD to authoritative nameserver**

```mermaid
sequenceDiagram
    participant C as Client (resolver)
    participant Root as Root nameserver
    participant TLD as .com TLD nameserver
    participant Auth as example.com authoritative nameserver

    C->>Root: where is .com?
    Root-->>C: ask the .com TLD servers
    C->>TLD: where is example.com?
    TLD-->>C: ask example.com's authoritative servers
    C->>Auth: what is www.example.com's address?
    Auth-->>C: 93.184.216.34
```

In practice, most clients don't perform every one of these steps
themselves — they query a **recursive resolver** (often provided by an
ISP, a public service, or an organization's own infrastructure) that
performs this full walk on the client's behalf and returns just the final
answer, caching the result so subsequent queries for the same or related
names can be answered instantly from cache without repeating the walk.

### Caching and TTL: the direct tradeoff

Every DNS record carries a **TTL (time to live)**, specifying how long
resolvers are permitted to cache it before re-querying the authoritative
source. This is a direct, explicit instance of the same latency-vs-
freshness tradeoff covered throughout this book (section 01 chapter 5's
consistency spectrum, applied here to name resolution specifically): a
**long TTL** means most lookups are served instantly from cache
(minimizing the lookup latency that would otherwise precede every new
connection, directly relevant to section 01 chapter 2's latency
accounting) but means a change to the record (e.g., pointing a domain at a
new IP address during a migration or failover) takes correspondingly
longer to propagate to clients still holding a stale cached value — some
clients may continue directing traffic to the old address for the entire
remaining TTL window, even after the authoritative record has changed.
The TTL is not an upper bound, either: already-open (pooled or
keep-alive) connections never re-resolve the name, and some runtimes and
resolvers cache answers longer than the TTL says. Cap connection
lifetime, and decommission an old endpoint based on the traffic it is
still receiving, not on the clock.
A **short TTL** propagates changes faster but means every resolver must
re-query the authoritative servers far more often, increasing both
lookup latency exposure and load on the authoritative infrastructure.

This is precisely why teams planning a DNS-based failover or migration
deliberately **lower the TTL in advance** of the actual cutover (giving
caches time to expire the old, long-TTL value and replace it with the new
short-TTL one before the change is actually needed), rather than lowering
it at the moment of failover — lowering it only at the moment of need
does nothing for clients that already cached the record under the old,
longer TTL, which will keep serving the stale value for at least however
much of that longer window remains.

### DNS as a load-balancing and traffic-steering mechanism

Beyond simple name-to-address translation, DNS is commonly used as a
coarse-grained routing and load-balancing layer: **round-robin DNS**
returns a different IP address (or a rotated order of several addresses)
on successive queries, spreading traffic across multiple servers without
requiring any single load balancer in the traffic path; **GeoDNS**
returns different addresses depending on the querying resolver's
apparent geographic location, directing users to a nearby data center or
CDN edge node (directly minimizing the propagation-delay floor from
section 01 chapter 2, by routing users to the physically closest
available endpoint before any connection is even established).

The critical limitation of DNS-based load balancing and failover, worth
stating precisely: DNS has **no visibility into whether the address it
just returned is actually healthy** at the moment a client queries it —
health checking, if any, happens on the DNS provider's side, deciding
which addresses to serve, but a client that already cached a now-unhealthy
address will keep using it at least until that record's TTL expires (and
often longer), regardless of what health checks are doing server-side in
the meantime. This is exactly
why DNS-based failover, however useful as one layer of a resilience
strategy, is not a substitute for actual health-checking, connection-level
load balancing (chapter 7 of this section) that can react to a specific
backend's health on every single request, in real time, rather than only
at the granularity of a DNS TTL window.

### Failure modes

DNS failures are disproportionately severe precisely because DNS sits in
front of everything else: if DNS resolution fails, the client never even
attempts the TCP handshake (chapter 1) or TLS handshake (chapter 2), and
from the user's perspective, a working, healthy application server is
completely indistinguishable from a broken one — both simply "don't load."
Concrete failure modes worth knowing precisely:

- **Authoritative nameserver outage** — if all of a domain's authoritative
  nameservers become unreachable, resolvers with an already-cached, unexpired
  record continue working fine (masking the outage entirely for those
  clients), while resolvers needing a fresh lookup (an expired cache entry,
  or a client that's never queried this name before) fail outright — a
  concrete, common instance of section 01 chapter 3's partial-failure
  argument, where whether a given client experiences the outage at all
  depends entirely on the unpredictable state of its local cache.
- **DNS propagation delay** — the TTL-governed delay discussed above,
  frequently misunderstood in incident response as "DNS is broken" when
  the record has actually already correctly changed at the authoritative
  source and the issue is simply waiting out already-cached, stale values
  at various resolvers around the internet.
- **DNS amplification attacks** — an attacker sends a small DNS query with
  a spoofed source IP address (the victim's), to a resolver that returns a
  much larger response, all directed at the victim — an application of
  DNS's inherent request/response size asymmetry as a denial-of-service
  vector, worth knowing as a named, real threat pattern even if defending
  against it operationally sits more with network/infrastructure teams
  than application teams.
- **DNSSEC and its absence** — ordinary DNS responses are not
  cryptographically signed, meaning a resolver has no built-in way to
  verify a response actually came from the legitimate authoritative
  source rather than a spoofed or tampered one (a **DNS cache poisoning**
  or **DNS spoofing** attack). DNSSEC adds cryptographic signatures to DNS
  records, letting a resolver verify a chain of trust back to the root —
  directly analogous to chapter 2's TLS certificate chain of trust, but
  protecting the integrity of the *name resolution* step itself rather
  than the subsequent connection, and its adoption remains meaningfully
  incomplete across the internet, a genuine, ongoing gap worth being
  aware of rather than assuming is universally solved.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Long TTL | Most lookups served instantly from cache; less load on authoritative servers | Slow propagation of changes; stale cached values persist for the full TTL window, sometimes longer |
| Short TTL | Fast propagation of changes (failover, migration) | More frequent re-queries, more load on authoritative infrastructure, more lookup latency exposure |
| DNS-based load balancing/failover | Simple, requires no additional traffic-path infrastructure | No real-time health awareness at the client's cached-record granularity; can route to an already-unhealthy target until the TTL expires or longer |
| DNSSEC | Cryptographic verification of DNS response authenticity | Incomplete internet-wide adoption; added operational complexity for signing and key management |

## When you would NOT rely on DNS alone for failover

DNS-based failover is a reasonable first layer for steering traffic away
from a failed region or data center, but because clients can't be relied
on to react even as fast as the record's TTL, and DNS has no per-request
health awareness, relying on it as the *sole* failover mechanism for
anything requiring fast, reliable failure recovery is a mistake — pair it
with connection-level health-checked load balancing (chapter 7 of this
section) for the actual fast-reacting failover behavior, and treat
DNS-level changes as a coarser, slower-acting traffic-steering layer on
top.

## Common Interview Questions

- Walk through the DNS resolution hierarchy from a client's initial query
  to the final answer.
- What is TTL, and why is the tradeoff between long and short TTLs
  identical in spirit to the consistency-vs-latency tradeoffs discussed
  elsewhere in this book?
- Why would a team lower a DNS record's TTL well in advance of a planned
  migration, rather than at the moment of cutover?
- What's the critical limitation of DNS-based load balancing or failover,
  precisely?
- What is DNSSEC, and what specific threat does it defend against that
  ordinary DNS does not?

## Staff-level Follow-ups

- "Your team just failed over a service to a new region by updating a DNS
  record, but a meaningful fraction of users are still hitting the old,
  now-decommissioned region an hour later. Diagnose exactly why, and what
  you should have done differently in advance."
- "Explain why 'the site is down' incidents are disproportionately likely
  to actually be DNS issues, tying this back to where DNS sits in the
  overall connection-establishment sequence."
- "Design a resilient failover strategy for a global service, and
  explain specifically what DNS-based steering can and cannot provide on
  its own."
- "What's the practical difference between DNS resolution failing outright
  versus DNS resolution succeeding but propagating a stale value — how
  would each present differently to affected users?"

## Common Mistakes

- Treating DNS TTL as an arbitrary configuration detail rather than a
  direct instance of the latency-vs-freshness tradeoff seen throughout
  this book.
- Assuming DNS-based load balancing provides real-time health awareness
  equivalent to a connection-level load balancer.
- Failing to lower TTL in advance of a planned migration, and being
  surprised that a same-moment TTL change doesn't help clients that
  already cached the old value.
- Assuming DNSSEC adoption is universal, when meaningful gaps remain
  across the internet.

## Red Flags

- Cannot explain the DNS resolution hierarchy or the role of a recursive
  resolver.
- Cannot articulate why long and short TTLs represent a genuine tradeoff,
  not just a configuration knob with an obviously correct default.
- Unaware of the fundamental limitation of DNS-based failover (no
  per-request health awareness at the client's cache granularity).
- Cannot explain what DNSSEC protects against.

## Key Takeaways

- DNS resolution is a hierarchical, cacheable lookup process, and because
  it precedes every other connection-establishment step (TCP, TLS), a DNS
  failure is often indistinguishable from an application failure to the
  end user, despite being a completely different root cause.
- TTL governs a direct tradeoff between lookup performance (long TTL,
  more caching) and change-propagation speed (short TTL, faster
  updates) — exactly the same shape of tradeoff as the consistency
  spectrum covered in section 01 chapter 5, applied to name resolution.
- DNS-based load balancing and failover (round-robin DNS, GeoDNS) is
  useful but fundamentally limited by TTL-bound caching and a lack of
  real-time, per-request health awareness — it should be paired with,
  not substituted for, connection-level health-checked load balancing.
- DNS failures and propagation delays are common, underappreciated root
  causes of "the site is down" incidents, and diagnosing them correctly
  requires understanding exactly where DNS sits in the connection
  sequence.
- DNSSEC adds cryptographic verification of DNS response authenticity,
  directly analogous to TLS's certificate chain of trust but scoped to
  the resolution step itself — its adoption remains meaningfully
  incomplete across the internet.
