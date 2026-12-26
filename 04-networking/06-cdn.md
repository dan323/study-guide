# Content Delivery Networks (CDNs)

## Motivation

Section 01 chapter 2 established a hard physical floor: no engineering
effort removes the speed-of-light latency cost of distance. A CDN is the
primary architectural response to that floor for content that can be
served from *somewhere other than* the origin server — instead of trying
to make the trip from a distant origin faster (which physics forbids
beyond a point), a CDN eliminates the trip almost entirely by placing a
copy of the content at a location physically close to the requesting user.
This chapter covers how that placement actually works, what content it
does and doesn't help with, and the specific consistency and invalidation
problems it introduces — which are, once again, a direct application of
section 01 chapter 5's consistency-spectrum reasoning to a caching layer.

## Intuition

Without a CDN, every user request for an image on a website travels all
the way to wherever the origin server physically lives, no matter where in
the world the user is — a user in Singapore requesting an image hosted in
Virginia pays the full transoceanic round-trip latency floor from section
01 chapter 2, every single time. A CDN is a network of local warehouses
positioned near population centers around the world, each pre-stocked with
copies of popular items: a user's request is served from the nearest
warehouse rather than the original, far-away factory, and the factory is
only involved when a warehouse doesn't yet have the item in stock.

## Deep explanation

### Edge locations and points of presence

A CDN operates a large number of **edge locations** (also called points of
presence, or PoPs) distributed geographically close to end users — often
hundreds of locations globally, far more numerous and geographically
dispersed than any single organization's own data centers would typically
be. When a user requests content, DNS-based routing (chapter 5 of this
section's GeoDNS, applied directly) or anycast IP routing directs the
request to whichever edge location is closest (or otherwise best-suited,
by network conditions) to that specific user, rather than always to a
single, fixed origin.

<a id="fig-cdn-edge-locations"></a>
**Figure 4.6.1: origin server populating geographically distributed CDN edge locations**

```mermaid
flowchart TD
    Origin["Origin server<br/>(e.g., Virginia)"]
    Origin -.->|"populates on cache miss"| Edge1["Edge location: Singapore"]
    Origin -.->|"populates on cache miss"| Edge2["Edge location: Frankfurt"]
    Origin -.->|"populates on cache miss"| Edge3["Edge location: São Paulo"]
    UserSG["User in Singapore"] -->|"low-latency local request"| Edge1
    UserDE["User in Germany"] -->|"low-latency local request"| Edge2
    UserBR["User in Brazil"] -->|"low-latency local request"| Edge3
```

The direct, quantifiable benefit is exactly section 01 chapter 2's
propagation-delay math: instead of paying the full round-trip distance to
a single origin, a user pays only the (much shorter) round trip to their
nearest edge location — for a user thousands of kilometers from the
origin, this can mean the difference between a round trip measured in
hundreds of milliseconds and one measured in tens.

### Cache hits, misses, and the origin round trip

An edge location doesn't necessarily hold every piece of content in
advance — on a **cache miss** (content not currently cached at that edge,
or its cached copy has expired), the edge location fetches it from the
origin (or from a regional mid-tier cache, in a multi-tier CDN
architecture), serves it to the requesting user, and caches it locally for
subsequent requests. This means the *first* request for a given piece of
content from any given edge location still pays the full origin round
trip (plus the edge-to-origin distance, which may itself be substantial)
— the latency benefit accrues specifically to repeat requests for
already-cached content, which is why CDNs are most valuable for content
requested repeatedly by many users (popular static assets, widely-viewed
video segments) rather than content requested rarely or uniquely per user.

### What CDNs cache well, and what they don't

CDNs are naturally suited to **static, cacheable content**: images,
CSS/JavaScript bundles, video segments, and other assets that are
identical for every user requesting them and don't change on every
request. They are structurally poorly suited, without substantial
additional complexity, to **dynamic, per-user, or rapidly-changing
content**: a personalized dashboard, a real-time stock price, an
API response reflecting a specific authenticated user's private data —
content that either can't be shared across users at all (personalized
data) or changes too quickly to benefit meaningfully from caching (a
real-time feed).

Modern CDNs have expanded this boundary somewhat via **edge compute**
(running small pieces of application logic directly at the edge location,
closer to the user, rather than only serving static cached bytes) and
techniques like caching a personalized page's static shell while
fetching only the truly dynamic portions from the origin — but the
fundamental distinction (this content is identical for everyone and
therefore cacheable, versus this content is unique per request and
therefore isn't) remains the deciding factor for whether a CDN genuinely
helps a given piece of content, and misapplying a CDN to content that
doesn't actually meet this bar (attempting to cache a highly personalized
API response as if it were a static asset) is a common, consequential
design mistake.

### Cache invalidation: the hard problem, concretely

CDNs inherit, in a very concrete and very common form, the general
cache-consistency problem this book has raised multiple times (section 01
chapter 5, section 04 chapter 5's DNS TTL discussion): once content is
cached at potentially hundreds of edge locations worldwide, updating the
origin's content doesn't automatically update every one of those cached
copies immediately. The two standard approaches, with a direct tradeoff:

- **TTL-based expiration** — cached content is served for a configured
  duration and re-fetched from the origin once expired, exactly like DNS
  TTL (chapter 5 of this section): simple, requires no coordination, but
  means a content update can take up to the full TTL duration to
  propagate to every edge location, and choosing the TTL is the same
  freshness-vs-efficiency tradeoff as everywhere else in this book.
- **Explicit invalidation (cache purging)** — actively instructing the CDN
  to discard a specific cached object (or a whole path/pattern) across
  all edge locations immediately, rather than waiting for natural TTL
  expiration. This gives precise, on-demand control over propagation
  timing but is itself an operation that must fan out to every edge
  location globally (directly, section 01 chapter 2's fan-out and tail-
  latency concerns, applied to a cache-invalidation broadcast rather than
  a read request) — and depending on the CDN provider, a global purge can
  itself take a non-trivial amount of time to fully propagate, meaning
  "purge and immediately assume every edge is updated" is not a safe
  assumption even for explicit invalidation.

A common, effective compromise is **cache busting via versioned URLs** (a
static asset's URL includes a version identifier or content hash — e.g.,
`app.a1b2c3.js` instead of `app.js`) — rather than invalidating a cached
object in place, a content change simply produces a *new* URL that's
guaranteed to be an unconditional cache miss everywhere (no edge location
has ever cached that exact URL before), while the *old* URL's cached
copies remain valid and harmless. Cached HTML and already-open tabs can
still request the old URL, though, so keep old assets deployed for a grace
period, and give the referencing HTML a short TTL (or force revalidation)
so clients pick up the new URL. This sidesteps the invalidation-propagation-timing problem
entirely for content whose reference (a URL) can be changed alongside its
content — a technique that doesn't work for content whose URL must stay
fixed (an API endpoint whose path clients expect to remain stable), where
TTL-based expiration or explicit purging remain necessary.

### CDNs as a security and reliability layer, incidentally

Beyond pure latency reduction, CDNs incidentally provide two additional,
consequential benefits worth naming explicitly: **origin shielding**
(the origin server only needs to handle cache-miss traffic and
invalidation-triggered re-fetches, rather than every single request
globally, meaningfully reducing the load — and therefore the required
capacity and the blast radius of an origin-side incident — the origin
itself needs to handle), and **DDoS absorption** (a CDN's edge network,
being far more numerous and geographically distributed than a typical
origin's own infrastructure, can absorb and filter a large volume of
attack traffic before it ever reaches the origin, a genuine, widely-used
defensive benefit that's frequently a primary, not incidental, reason
organizations adopt a CDN in the first place).

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Long cache TTL at the edge | Maximizes cache hit rate, minimizes origin load and user-perceived latency | Slower propagation of content updates across edge locations |
| Explicit cache purging | Fast, on-demand invalidation without waiting for TTL expiration | Purge propagation itself takes time and isn't instantaneous across all edge locations; adds operational complexity |
| Versioned/cache-busted URLs | Sidesteps invalidation timing entirely for content whose reference can change | Doesn't work for content whose URL/path must remain stable |
| Edge compute for dynamic content | Extends CDN benefits to some personalized/dynamic content | Added complexity; not a substitute for genuine full-page caching benefits on truly static content |

## When you would NOT reach for a CDN

Content that is genuinely unique per request (a fully personalized,
real-time API response with no shared, cacheable component) gains little
or nothing from a CDN, and attempting to force it through a CDN's caching
layer either provides no real benefit or, worse, risks serving one user's
private data to another if caching is misconfigured to treat
personalized responses as if they were shared, cacheable content — a
genuine, serious security failure mode, not merely a performance
non-issue. Reach for a CDN specifically for content that is substantially
shared and cacheable across many requesting users, and be explicit about
which parts of a given page or API genuinely meet that bar versus which
parts need to bypass the CDN entirely or be handled via edge compute with
careful per-user isolation.

## Common Interview Questions

- How does a CDN reduce latency, concretely, tying back to the physical
  latency floor from section 01 chapter 2?
- What happens on a CDN cache miss, and why does the first request for a
  given piece of content not benefit from CDN caching the same way
  subsequent requests do?
- What kinds of content are CDNs poorly suited to cache, and why?
- Compare TTL-based expiration and explicit cache purging as CDN
  invalidation strategies.
- What is cache-busting via versioned URLs, and what specific problem
  does it sidestep?
- Beyond latency reduction, what other benefits do CDNs commonly provide?

## Staff-level Follow-ups

- "Your team just deployed a critical bug fix to a static JavaScript
  bundle, but users worldwide are still seeing the broken version for
  up to an hour. Diagnose why, and propose a deployment practice that
  would have prevented this."
- "A team wants to cache a personalized recommendations API response at
  the CDN layer to reduce origin load. What's the serious risk here, and
  how would you actually achieve some of the latency benefit safely?"
- "Explain why a CDN's origin-shielding benefit can be as operationally
  important as its latency benefit, even for content that isn't
  particularly latency-sensitive."
- "Design the cache invalidation strategy for a content platform where
  editors need published content updates to propagate globally within
  seconds, not the default TTL window."

## Common Mistakes

- Assuming a CDN benefits all content equally, regardless of whether it's
  actually shared/cacheable across users.
- Forgetting that the first request for any given piece of content at a
  given edge location still pays the full origin round trip.
- Treating cache purge as instantaneous across all edge locations
  globally.
- Attempting to cache genuinely personalized or private content at the
  CDN layer without recognizing the data-leakage risk of caching
  misconfiguration.

## Red Flags

- Cannot explain how a CDN reduces latency in terms of the underlying
  physical distance argument from section 01.
- Believes CDN caching benefits dynamic, per-user content the same way it
  benefits static assets.
- Cannot describe the tradeoff between TTL-based expiration and explicit
  purging.
- Unaware of cache-busting via versioned URLs as a standard invalidation
  strategy.

## Key Takeaways

- CDNs reduce latency by serving cached content from edge locations
  physically close to users, directly addressing the speed-of-light
  latency floor established in section 01 chapter 2, rather than trying
  to make the trip to a distant origin faster.
- The first request for any piece of content at a given edge location
  still pays a full origin round trip on a cache miss; the latency
  benefit accrues specifically to repeat requests for already-cached
  content.
- CDNs are naturally suited to static, shared, cacheable content and
  poorly suited to genuinely personalized or rapidly-changing content,
  though edge compute has expanded this boundary somewhat.
- Cache invalidation is the central hard problem, addressed via TTL-based
  expiration (simple, slower propagation), explicit purging (faster,
  still not instantaneous, and operationally more complex), or
  cache-busting via versioned URLs (sidesteps the timing problem entirely
  for content whose reference can change).
- CDNs also provide origin shielding (reducing load and blast radius on
  the origin) and DDoS absorption — benefits that are frequently as
  consequential as the latency reduction itself.
