# API Design

## Motivation

Section 04 chapter 4 compared REST and gRPC as competing conventions for
how services communicate. This chapter is about the layer above that
choice: designing the actual shape of an API — its resources, its
operations, its evolution strategy — regardless of which wire protocol
carries it. A system design interview routinely expects a candidate to
sketch the API for the system being designed, and the quality of that
sketch (does it model the actual domain cleanly, does it handle pagination
and versioning sensibly, does it account for the idempotency and
partial-failure concerns raised throughout this book) is a direct,
visible proxy for overall design judgment.

## Intuition

A well-designed API is a well-organized set of drawers in a filing
cabinet, each labeled clearly enough that anyone unfamiliar with the
system can guess, correctly, what's inside and how to interact with it,
without reading a manual. A poorly designed API is a filing cabinet where
finding "cancel this order" requires knowing that it's actually
implemented as `POST /update_order_status_v2` with a specific undocumented
status code — technically possible to use, but only by someone who
already knows the internal implementation, which defeats the entire point
of exposing an interface in the first place.

## Deep explanation

### Resource modeling

REST-style API design (section 04 chapter 4) centers on **resources** —
nouns representing the domain's entities (`orders`, `users`,
`inventory items`) — with operations expressed via HTTP methods applied
to those resources, rather than as arbitrary verb-named endpoints.

```
Resource-oriented (preferred):
  GET    /orders/123          - retrieve order 123
  POST   /orders              - create a new order
  PATCH  /orders/123          - partially update order 123
  DELETE /orders/123          - cancel/remove order 123
  GET    /orders/123/items    - list items belonging to order 123

Verb-oriented (avoid, except where a true action doesn't map to CRUD):
  POST   /getOrder?id=123
  POST   /createNewOrder
  POST   /cancelOrderById
```

The resource-oriented approach isn't a stylistic preference — it directly
buys predictability: once a consumer understands the convention, they can
correctly guess how to interact with a resource they've never used before,
without needing documentation for every single endpoint. Not every
operation maps cleanly onto CRUD, though, and forcing one that doesn't
(e.g., "reactivate a cancelled subscription," which is not simply a field
update) produces awkward APIs — the standard escape hatch is modeling the
action itself as a sub-resource or a clearly-named action endpoint
(`POST /subscriptions/123/reactivate`) rather than distorting a
resource's primary representation to encode a state-transition side
effect.

### Pagination

Any endpoint returning a potentially large collection needs an explicit
pagination strategy — returning an unbounded list is both a performance
hazard for the server (an unindexed or unbounded query against section 03
chapter 4's underlying storage engines) and a poor experience for the
consumer (an enormous, slow response for a request that likely only
needed the first page).

- **Offset-based pagination** (`?offset=100&limit=20`) is the simplest to
  implement and understand, but degrades in two specific, concrete ways
  at scale: the underlying query must typically skip past `offset` rows
  before returning results (increasingly expensive as offset grows, for
  many storage engines' query execution), and it's vulnerable to
  **inconsistency under concurrent writes** — if a row is inserted or
  deleted between two paginated requests, subsequent pages can skip or
  duplicate items relative to what the consumer would have seen from a
  single consistent snapshot, a concrete, API-level instance of section
  01 chapter 5's consistency spectrum.
- **Cursor-based (keyset) pagination** (`?cursor=<opaque-token>`) encodes
  the position to resume from directly in terms of the last-seen item's
  own sort key (e.g., "give me items with an ID greater than X"), avoiding
  the "skip N rows" cost and largely avoiding the concurrent-write
  inconsistency offset-based pagination suffers from (inserts and deletes
  no longer shift later pages, though an item whose sort key is updated
  mid-scan can still be skipped or repeated, and the sort key must be
  unique or carry a unique tie-breaker), at the cost of not
  supporting arbitrary "jump to page 47" access patterns the way
  offset-based pagination superficially appears to (though that
  capability is rarely genuinely needed, and is often illusory even in
  offset-based pagination once concurrent writes are considered).

The right default, worth stating explicitly in an interview, is
cursor-based pagination for any collection that's large, frequently
updated, or exposed publicly — reserving offset-based pagination for
small, relatively static, internal-only collections where its simplicity
outweighs its weaknesses.

### Versioning

An API's contract will need to change over its lifetime, and how that
change is managed determines whether existing consumers break. The
standard strategies:

- **URI versioning** (`/v1/orders`, `/v2/orders`) — explicit and simple
  for consumers to understand, at the cost of potentially needing to
  maintain parallel implementations (or at least parallel routing) for
  multiple versions simultaneously.
- **Header-based versioning** (a custom header or `Accept` media-type
  parameter specifying the desired version) — keeps URIs stable, but is
  less discoverable and easy for consumers to overlook or misconfigure.
- **Additive, backward-compatible evolution** (adding new optional fields,
  never removing or repurposing existing ones — directly the same
  discipline section 04 chapter 4 described for protobuf's field-tag-based
  schema evolution, applied here to a REST/JSON contract by convention
  rather than by an enforced schema) — the preferred default wherever
  possible, because it avoids needing multiple API versions at all for
  many kinds of changes.

The Staff-level judgment worth naming explicitly: **prefer additive,
backward-compatible changes over introducing a new API version whenever
possible**, because every additional live version is a real, ongoing
maintenance and testing burden (multiplying the surface area that must be
kept correct and monitored) — versioning is a necessary tool for genuinely
breaking changes, not a default response to any API evolution.

### Idempotency at the API boundary

Section 02 chapter 3 established that at-least-once delivery, combined
with client-side retries on ambiguous failures (a request that timed out
without a clear success/failure signal — section 01 chapter 3's partial
failure, once again), makes idempotency essential for any
state-mutating operation a client might legitimately retry. At the API
layer, this is commonly exposed via an explicit **idempotency key**: the
client generates a unique key for a given logical operation (not per
network attempt — the same key is reused across retries of the same
logical request) and passes it in a header (`Idempotency-Key: <uuid>`);
the server records which keys it has already processed and returns the
original result for a repeated key rather than re-executing the
operation, exactly the mechanism section 02 chapter 3 described in the
abstract, now named as a specific, standard API design convention
(used, for instance, by major payment processing APIs specifically
because "charge this card" is the textbook operation that must never
silently execute twice due to a client-side retry).

### Error handling and status codes

A well-designed API uses HTTP status codes to convey the *category* of
outcome accurately (2xx success, 4xx client-caused error, 5xx server-
caused error), because this categorization has real, functional
consequences beyond human readability: it's precisely the signal a
well-behaved client's retry logic (section 02 chapter 4's retry-with-
backoff discussion) should key off — retrying a 5xx (which might be
transient) is often reasonable, while retrying most 4xx responses (which
indicate the request itself is malformed or unauthorized) is not, since
they will fail identically every time. The notable exceptions are `429 Too
Many Requests` (retry after waiting, honoring `Retry-After`) and `408
Request Timeout`. An API
returning `200 OK` with an error described only in the response body
defeats this signal entirely, forcing every consumer to parse the
response body just to determine success or failure — a common,
concrete anti-pattern worth naming precisely, not a minor style
preference.

### Rate limiting and API contracts

An API should communicate its rate limits explicitly, typically via
response headers — the widely used but non-standard `X-RateLimit-Limit` and
`X-RateLimit-Remaining` conventions, plus the standard `Retry-After` —
rather than leaving consumers to discover limits only by
being rejected unpredictably — this is a direct extension of chapter 6 of
this section's rate limiting discussion into the API contract itself,
letting well-behaved clients self-regulate proactively rather than
learning limits only through trial and error against a live production
system.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Resource-oriented REST design | Predictable, guessable API surface once the convention is understood | Some genuine actions don't map cleanly to CRUD and need a deliberate escape hatch |
| Cursor-based pagination | Avoids expensive offset skips; stable under concurrent inserts and deletes | No arbitrary "jump to page N"; slightly more complex to implement than offset-based |
| Offset-based pagination | Simple, supports arbitrary page jumps | Expensive at high offsets; inconsistent under concurrent writes |
| Additive, backward-compatible evolution | Avoids maintaining multiple live API versions | Not always possible for genuinely breaking changes |
| Explicit versioning (URI or header) | Handles genuinely breaking changes cleanly | Ongoing maintenance burden of multiple live versions |
| Idempotency keys on mutating endpoints | Makes client retries safe against a truly ambiguous failure | Requires server-side tracking of processed keys, with its own retention/expiration policy |

## When you would NOT over-invest in API design formalism

Not every internal, narrowly-scoped API needs the full weight of this
chapter's conventions — an internal admin tool called by three engineers,
with no external consumers and no plans for public exposure, doesn't
need a formal versioning strategy or exhaustive idempotency-key
infrastructure; the cost of that formalism should be weighed against the
actual number and sophistication of consumers. Reach for the full set of
conventions here specifically for APIs with genuine external, uncoordinated,
or long-lived consumers, where contract stability and predictability
matter because you can't simply coordinate a breaking change with every
caller directly.

## Common Interview Questions

- Design the REST API for [some resource from the system being
  designed], including the core CRUD operations and at least one action
  that doesn't map cleanly to CRUD.
- Compare offset-based and cursor-based pagination, and justify which
  you'd choose for a specific described collection.
- Why is additive, backward-compatible API evolution generally preferable
  to introducing a new API version?
- How would you make a payment-processing endpoint safe against client
  retries after an ambiguous network failure?
- Why does returning `200 OK` with an error in the body undermine a
  client's ability to retry correctly?

## Staff-level Follow-ups

- "A public API's `/items?offset=X&limit=20` endpoint is returning
  duplicate and missing items for consumers paginating through results
  during periods of high write volume. Diagnose and propose a fix."
- "Your team wants to make a breaking change to a widely-used public API.
  Walk through how you'd evaluate whether an additive change is possible
  first, and if not, how you'd version and deprecate the old one."
- "Design the idempotency mechanism for an order-creation endpoint,
  including what happens if two requests with the same idempotency key
  arrive concurrently."
- "Explain why exposing rate limits via response headers is a design
  decision, not just a documentation nicety."

## Common Mistakes

- Designing verb-oriented endpoints (`/getOrder`, `/updateStatus`) instead
  of resource-oriented ones by default.
- Using offset-based pagination for a large, frequently-updated, or
  publicly-exposed collection without acknowledging its consistency and
  performance weaknesses.
- Introducing a new API version for a change that could have been made
  additively and backward-compatibly.
- Returning success status codes with error information hidden in the
  response body.
- Treating idempotency keys as unnecessary for a "simple" mutating
  endpoint without considering client retry behavior on ambiguous
  failures.

## Red Flags

- Cannot explain the difference between offset-based and cursor-based
  pagination, or when each is appropriate.
- Defaults to a new API version for every change rather than considering
  additive evolution first.
- Unfamiliar with idempotency keys as a standard API design convention
  for mutating endpoints.
- Uses HTTP status codes inconsistently or incorrectly relative to their
  actual semantic meaning.

## Key Takeaways

- Resource-oriented API design (nouns as resources, HTTP methods as
  operations) produces a predictable, guessable surface, with clearly
  distinguished escape hatches for actions that don't map cleanly to CRUD.
- Cursor-based pagination avoids the expensive-offset and concurrent-
  write-inconsistency problems of offset-based pagination, and should be
  the default for large, frequently-updated, or public collections.
- Additive, backward-compatible API evolution should be preferred over
  introducing new API versions wherever possible, since every live
  version is an ongoing maintenance burden.
- Idempotency keys at the API boundary are the standard, concrete
  mechanism making section 02 chapter 3's at-least-once-plus-idempotency
  argument actionable for real, client-retriable mutating endpoints.
- HTTP status codes should accurately reflect outcome category, because
  well-behaved clients' retry logic depends on that signal to distinguish
  transient failures worth retrying from permanent ones that aren't.
