# CloudFront

## Motivation

Section 04 chapter 6 already covers what a CDN is and why it exists:
edge locations, the cache-hit/cache-miss tradeoff, TTL versus explicit
invalidation, and the incidental origin-shielding and DDoS-absorption
benefits. CloudFront is AWS's specific implementation of that generic
model, and the Staff-level value here isn't re-explaining what a CDN
does — it's knowing CloudFront's specific configuration surface, because
that surface is exactly where real CloudFront deployments go wrong: a
cache key configured too broadly silently collapses the hit rate to
near zero, an S3 origin left directly public undoes every benefit of
putting a CDN in front of it, and choosing the wrong one of CloudFront's
two edge-compute tiers for a given task either overpays for capability
you didn't need or hits a wall the lighter tier can't clear.

## Intuition

Extending section 04 chapter 6's warehouse analogy to CloudFront's own
mechanics: a distribution's **cache behaviors** are the warehouse's
aisle-by-aisle stocking rules — "electronics get restocked from Factory
A monthly, groceries get restocked from Factory B daily," each aisle
(URL path pattern) routed to its own origin with its own freshness
policy. **Origin access control** is the factory's loading dock
refusing every truck that doesn't carry the warehouse chain's own
badge — no one gets to the factory floor directly, only through the
warehouse network in front of it. A **signed URL** is a dated ticket: it
grants entry to one specific item until a printed expiry time, and
anyone holding a copy can use it as often as they like until then, so
keep the expiry short. After that it is worthless, with nobody needing
to manually revoke it.

## Deep explanation

### Distributions, origins, and cache behaviors

A CloudFront **distribution** is the top-level configuration unit,
pointing at one or more **origins** — an S3 bucket, a custom HTTP
endpoint (an ALB, an on-prem server), or an **origin group** pairing a
primary origin with a failover origin CloudFront switches to
automatically on error. Within one distribution, **cache behaviors**
route different URL path patterns to different origins and apply
different caching rules to each — a single distribution commonly serves
a static asset path from an S3 origin with a long TTL alongside an API
path forwarded, uncached, to an application origin.

<a id="fig-cloudfront-cache-behaviors"></a>
**Figure 6.5.1: one distribution routing different path patterns to different origins with different cache behaviors**

```mermaid
flowchart TD
    User["Requests"] --> Dist["CloudFront distribution"]
    Dist -->|"/static/* - long TTL"| S3["S3 origin"]
    Dist -->|"/api/* - no caching, forwarded"| ALB["ALB origin<br/>(application servers)"]
```

### The cache key: the single most consequential misconfiguration

What actually determines whether two requests for the same path hit the
same cached object is the **cache key** — by default just the request
path, but a cache policy can additionally fold in specific query
strings, headers, or cookies. Getting this wrong in either direction
produces a real, common failure:

<a id="fig-cloudfront-cache-key-width"></a>
**Figure 6.5.2: a narrow cache key maximizes hit rate; an overly wide one fragments the cache toward near-zero hits**

```mermaid
flowchart LR
    subgraph "Narrow key (path only)"
        R1["1,000 requests,<br/>same path"] --> K1["One cache key"] --> Hit1["~99.9% hit rate"]
    end
    subgraph "Wide key (path + all cookies + all headers)"
        R2["1,000 requests,<br/>same path, varying<br/>session cookies"] --> K2["~1,000 distinct<br/>cache keys"] --> Hit2["Near-zero hit rate"]
    end
```

Including too *few* dimensions in the key is a **correctness** bug, not
just a performance one: if the origin's response genuinely varies by a
header, cookie, or query string that isn't part of the cache key (a
locale header, an A/B test cookie), CloudFront will serve one user's
cached response to a different user for whom the origin would have
returned something else. Including too *many* dimensions — most
commonly, forwarding every cookie (including unrelated analytics or
session cookies that don't actually change the response) into the cache
key — fragments the cache into an effectively unique key per request,
collapsing the hit rate toward zero and making the CDN layer nearly
pointless while still paying its latency and cost overhead. The correct
practice is the narrowest cache key that's still wide enough to avoid
serving genuinely different content as if it were the same object — not
"forward everything to be safe," which is the most common way teams
land on the wide-key failure mode above.

### Origin access control: keeping a private origin actually private

When the origin is S3, **Origin Access Control (OAC)** lets the
bucket's own resource-based policy (section 06 chapter 1's
resource-based policy mechanism, applied directly) allow requests only
from that specific CloudFront distribution's identity, signing every
origin request CloudFront makes so S3 can verify it didn't come from
anywhere else. The common, consequential mistake is leaving the S3
bucket itself publicly readable "so CloudFront can reach it" — which
means anyone can also bypass CloudFront entirely and hit the bucket
directly, defeating the cache-hit-rate benefit, any WAF rules attached
to the distribution, and any access logging configured only at the
CloudFront layer. OAC exists precisely so the origin never needs to be
reachable by anything except the one distribution in front of it.

### Invalidation: the generic tradeoff, with CloudFront's specific mechanics

Section 04 chapter 6 already covers the general tradeoff between
TTL-based expiration and explicit purging; CloudFront's own explicit
**invalidation** API takes path patterns to purge, is not instantaneous
(propagation across the full edge network typically takes on the order
of a minute, not zero), and — the CloudFront-specific detail worth
knowing precisely — is billed per invalidation path once a small monthly
free allotment is exhausted. This cost is exactly why **cache-busting
via versioned URLs** (section 04 chapter 6's preferred sidestep for
content whose reference can change) is the practically dominant pattern
at real AWS scale, specifically because it avoids both the propagation
delay and the per-path invalidation cost that explicit purging carries
on this platform.

### Signed URLs and signed cookies: temporary, revocation-free private access

Content that shouldn't be public but still benefits from CDN caching —
paid video, private documents — can be served through **signed URLs**
or **signed cookies**: a policy (which resource, an expiry time,
optionally an IP restriction) is cryptographically signed by the
application, and CloudFront validates that signature and expiry at the
edge before serving the (still cached) object. This is precisely the
same temporary-credential principle section 06 chapter 1 establishes
for STS-issued role credentials, applied to content delivery instead of
API authorization: access expires by construction at a known time,
with nothing to manually revoke.

<a id="fig-cloudfront-signed-url"></a>
**Figure 6.5.3: a signed URL — the edge validates the signature and expiry itself, without a round trip to the origin**

```mermaid
sequenceDiagram
    participant App as Application server
    participant Client
    participant CF as CloudFront edge

    App->>App: sign policy (resource, expiry, private key)
    App->>Client: signed URL
    Client->>CF: GET signed URL
    CF->>CF: validate signature and expiry locally
    CF-->>Client: cached object (if valid and not expired)
```

### Edge compute: CloudFront Functions vs. Lambda@Edge

CloudFront offers two tiers of edge compute, extending section 04
chapter 6's general mention of edge compute into a concrete choice with
its own tradeoff, directly informed by section 06 chapter 3's Lambda
cold-start discussion:

| | CloudFront Functions | Lambda@Edge |
|---|---|---|
| Runtime | Lightweight JavaScript subset | Full Lambda (Node.js/Python) |
| Trigger points | Viewer request/response only | Viewer and origin request/response |
| Latency | Sub-millisecond, no cold start | Subject to Lambda's own cold-start behavior (section 06 chapter 3), especially at origin-facing triggers |
| Capability | Simple: header/cookie manipulation, redirects, request bucketing | Full application logic: calling other services, heavier transforms |
| Cost | Very low | Higher, billed like Lambda plus edge-replication overhead |

The rule of thumb follows directly from that table: reach for
CloudFront Functions for cheap, high-volume, simple viewer-side
manipulation (rewriting a header, A/B-bucketing by cookie), and reserve
Lambda@Edge for cases that genuinely need origin-facing logic or
capability CloudFront Functions' restricted runtime can't express —
defaulting to Lambda@Edge for simple viewer-side work pays for
capability, and cold-start exposure, that isn't being used.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Narrow cache key (path only, or minimal dimensions) | Maximizes hit rate | Incorrect if the origin's response genuinely varies along an excluded dimension |
| Wide cache key (many headers/cookies/query strings) | Correctly separates genuinely distinct responses | Fragments the cache; can collapse hit rate toward zero if over-applied |
| Origin Access Control | Origin unreachable except through CloudFront; consistent caching/WAF/logging | Requires correct bucket-policy configuration; a public bucket bypasses it entirely |
| Explicit invalidation | On-demand, faster than waiting for TTL | Not instantaneous; billed per path past the free tier |
| Versioned/cache-busted URLs | No invalidation cost or propagation delay | Doesn't work for content whose URL/path must stay fixed |
| CloudFront Functions | Cheapest, fastest, no cold start | Restricted runtime, viewer-side triggers only |
| Lambda@Edge | Full application logic, origin-facing triggers | Higher cost, subject to Lambda cold starts |

## When you would NOT put CloudFront in front of something

Content that's genuinely non-cacheable and low-traffic, served
entirely within the same region as its users, gains little from
CloudFront beyond its incidental DDoS-absorption and WAF-integration
benefits — and if those aren't a real concern for the workload either,
the added configuration surface (cache-key correctness, origin access
control, invalidation strategy) is overhead without a matching payoff.
As with every "when you would NOT" section in this handbook, the
question to ask is whether the actual traffic pattern and content
shape justify the mechanism, not whether the mechanism is available.

## Common Interview Questions

- What determines whether two requests hit the same CloudFront cache
  entry, and what happens if that key is configured too narrowly or too
  broadly?
- How does Origin Access Control keep an S3 origin private, and what
  common mistake defeats it?
- Why is versioned/cache-busted URLs often preferred over explicit
  CloudFront invalidation at scale?
- What's the difference between CloudFront Functions and Lambda@Edge,
  and how do you choose between them?
- How do signed URLs grant temporary access to private content without
  requiring manual revocation?

## Staff-level Follow-ups

- "A team forwarded every cookie into their CloudFront cache policy 'to
  be safe' and now sees a near-zero hit rate. Diagnose why, and propose
  the correct cache key."
- "Your S3-backed CloudFront distribution is misconfigured, and users
  are hitting the S3 bucket directly, bypassing your WAF rules. Explain
  how this happened and how OAC prevents it."
- "Design access control for a paid video streaming catalog served
  through CloudFront, where a subscription lapsing should cut off
  access within minutes, not require re-encoding or moving content."
- "You need to add a header-rewrite rule at the viewer-request trigger
  for every request across a high-traffic distribution. Would you use
  CloudFront Functions or Lambda@Edge, and why does the choice matter
  at that volume?"

## Common Mistakes

- Forwarding unnecessary headers, cookies, or query strings into the
  cache key, fragmenting the cache and collapsing the hit rate.
- Leaving an S3 origin bucket publicly readable, allowing direct access
  that bypasses CloudFront's caching, WAF, and logging entirely.
- Treating CloudFront invalidation as instantaneous, or relying on it
  as the default update mechanism instead of versioned URLs.
- Reaching for Lambda@Edge for simple viewer-side logic that CloudFront
  Functions could handle far more cheaply and without cold-start risk.
- Excluding a dimension the origin's response genuinely varies on from
  the cache key, silently serving one user's response to another.

## Red Flags

- Cannot explain what determines a CloudFront cache hit versus a miss
  beyond "the URL."
- Unaware that a public S3 bucket defeats Origin Access Control's
  purpose even if OAC is configured.
- Cannot articulate the tradeoff between CloudFront Functions and
  Lambda@Edge.
- Believes CloudFront invalidation is immediate and free at any volume.
- Cannot explain how a signed URL avoids needing manual access
  revocation.

## Key Takeaways

- The cache key — not just the path — determines cache correctness and
  hit rate; too narrow risks serving stale/wrong content across users,
  too wide collapses the hit rate toward zero.
- Origin Access Control only protects an origin if the origin itself
  also refuses direct access — a public S3 bucket bypasses it
  regardless of CloudFront configuration.
- CloudFront's explicit invalidation is neither instantaneous nor free
  past a small monthly allotment, which is exactly why versioned/
  cache-busted URLs remain the practically dominant update pattern at
  scale.
- Signed URLs and signed cookies extend section 06 chapter 1's
  temporary-credential principle to content delivery: access expires by
  construction, with nothing to manually revoke.
- CloudFront Functions and Lambda@Edge trade capability for cost and
  latency; defaulting to the heavier tier for simple viewer-side logic
  pays for capability and cold-start exposure that isn't needed.
