# gRPC vs. REST

## Motivation

Chapter 3 covered how HTTP itself evolved to reduce transport-level
overhead. This chapter covers the layer above HTTP — the API design and
serialization conventions services use to actually communicate — comparing
REST (the dominant convention for public and many internal APIs) against
gRPC (a specific RPC framework built directly on HTTP/2). The choice
between them is a recurring Staff-level system design question because it
touches performance (serialization format, multiplexing), developer
ergonomics (schema enforcement, code generation), and organizational
concerns (public API compatibility, cross-team contract stability) all at
once — and a strong answer addresses all three, not just "gRPC is faster."

## Intuition

REST is a general conversational convention: "to look something up, ask
politely with a GET; to create something, use POST" — a loose set of
agreed idioms mapped onto HTTP's existing verbs and status codes, with the
actual message format (usually JSON) left flexible and human-readable.
Anyone with a web browser or a basic HTTP client can poke at a REST API
and roughly understand what's happening just by reading it.

gRPC is a much more formal contract: before any conversation happens, both
parties agree on an exact, typed schema for every possible request and
response (defined in a `.proto` file), and messages are exchanged in a
compact binary format that's fast to produce and parse but is not
human-readable without a decoder — trading REST's improvisational
readability for strict, machine-checked correctness and substantially
better performance.

## Deep explanation

### REST: resource-oriented, HTTP-verb-based, typically JSON

REST (Representational State Transfer) is an architectural style, not a
protocol — it's built directly on top of standard HTTP methods (GET,
POST, PUT, PATCH, DELETE) mapped onto operations on named **resources**
(URLs representing nouns — `/orders/123`, not verbs), typically
serializing request and response bodies as JSON. Its major strengths are
almost entirely about accessibility and flexibility: JSON is
human-readable and universally supported by virtually every programming
language and tool without special code generation, HTTP is understood by
every piece of network infrastructure (proxies, load balancers, browsers,
caching layers) without special handling, and the loose, convention-based
contract (there's no single universally enforced schema format, though
OpenAPI/Swagger specifications are a common voluntary addition) makes it
easy to evolve informally and easy for a human to explore and debug
directly via a browser or `curl`.

Its weaknesses are the direct inverse of those strengths: JSON's
text-based, self-describing format (repeating field names in every
message) is meaningfully larger and slower to parse than a compact binary
format for the same logical data, there's no built-in, universally
enforced schema, so contract violations (a field renamed, a type changed)
are typically caught only at runtime rather than at compile time unless a
team separately adopts and enforces an OpenAPI spec, and REST's typical
usage pattern (one HTTP request per RPC-style call, historically over
HTTP/1.1 before HTTP/2 adoption became universal) inherits whatever
version of HTTP it's built on.

### gRPC: schema-first, binary, built on HTTP/2

gRPC is a specific RPC (Remote Procedure Call) framework built directly on
HTTP/2 (chapter 3 of this section), using **Protocol Buffers (protobuf)**
as its default serialization format and interface definition language.
A service's entire API contract is defined upfront in a `.proto` file —
every method, every request and response message's exact fields and
types — from which client and server code (in whichever supported
language each side uses) is **generated automatically**, giving both
sides a strongly-typed, compile-time-checked interface rather than a
runtime-checked, informally-documented one.

<a id="fig-protobuf-order-service-schema"></a>
**Example 4.4.1: Protobuf — a `.proto` service definition generating typed client/server code**

```protobuf
syntax = "proto3";

service OrderService {
  rpc GetOrder(GetOrderRequest) returns (Order);
  rpc StreamOrderUpdates(GetOrderRequest) returns (stream OrderUpdate);
}

message GetOrderRequest {
  string order_id = 1;
}

message Order {
  string order_id = 1;
  string status = 2;
  double total = 3;
}

message OrderUpdate {
  string order_id = 1;
  string status = 2;
}
```

Protobuf's binary wire format encodes fields by a small numeric tag
(rather than a repeated field name string, as JSON does) and uses
compact, type-specific binary encodings — producing messages that are
both smaller on the wire and dramatically faster to serialize/deserialize
than the equivalent JSON, a meaningful, measurable performance advantage
at high request volumes or for large messages, directly reducing both
bandwidth usage (section 01 chapter 2) and CPU cost per request.

Because gRPC is built directly on HTTP/2, it gets stream multiplexing
(chapter 3 of this section) for free, and extends it into four distinct
**calling patterns** beyond REST's implicit single-request/single-response
model:

- **Unary** — one request, one response (the REST-equivalent pattern).
- **Server streaming** — one request, a stream of responses (e.g.,
  subscribing to live order status updates).
- **Client streaming** — a stream of requests, one final response (e.g.,
  uploading a large file in chunks, receiving one confirmation at the
  end).
- **Bidirectional streaming** — both sides stream independently and
  concurrently over the same call, directly leveraging HTTP/2's
  full-duplex multiplexed streams — genuinely difficult to express
  cleanly with REST's request/response model without falling back to a
  separate mechanism entirely (WebSockets, Server-Sent Events).

### The real tradeoff: strict contracts vs. broad accessibility

The deepest, most consequential difference is not raw performance — it's
**who gRPC's strict, generated-code contract is actually good for**, and
where it becomes a liability. A strongly-typed, compile-time-checked
contract, generated automatically for both client and server, is
extremely valuable **within an organization**, for service-to-service
communication between teams that can coordinate schema changes and both
regenerate code from an updated `.proto` file — this is precisely why
gRPC has become the standard choice for internal microservice
communication at many large engineering organizations, where the
performance gains (lower serialization overhead at high internal request
volumes) and the compile-time safety (catching a breaking schema change
before it reaches production, rather than discovering it at runtime)
both matter enormously at scale.

That same strict contract is a liability for **public-facing APIs**
consumed by external, uncoordinated third parties: gRPC requires
generated client code (not every language/environment has equally mature
tooling, and browser support historically required a translation proxy,
grpc-web, because browsers can't natively speak raw HTTP/2 gRPC framing),
it's not human-readable or explorable with a browser or `curl` the way
REST is, and external consumers cannot regenerate their client code the
instant your team changes a `.proto` file the way an internal team can —
external API compatibility requirements are far stricter and far less
forgiving of this kind of tight coupling. This is precisely why REST
(or, increasingly, GraphQL for certain use cases) remains the dominant
choice for public APIs even at organizations that use gRPC pervasively
internally — the two are frequently used **together**, at different
boundaries of the same system, rather than one replacing the other
system-wide.

<a id="fig-rest-edge-grpc-internal"></a>
**Figure 4.4.1: REST at the public edge gateway fronting internal service-to-service gRPC calls**

```mermaid
flowchart LR
    Public["External clients<br/>(browsers, third-party integrators,<br/>uncoordinated consumers)"] -->|"REST / JSON over HTTPS -<br/>accessible, loosely coupled,<br/>human-debuggable"| Gateway["API Gateway"]
    Gateway -->|"gRPC -<br/>strict typed contract,<br/>high performance"| ServiceA["Internal Service A"]
    ServiceA -->|"gRPC"| ServiceB["Internal Service B"]
    ServiceB -->|"gRPC"| ServiceC["Internal Service C"]
```

### Schema evolution

Protobuf's field-numbering scheme (each field has an explicit numeric tag,
not just a name) is specifically designed to support safe, backward- and
forward-compatible schema evolution: adding a new field with a new tag
number doesn't break old clients that don't know about it (they simply
ignore unrecognized fields), and removing a field (rather than reusing its
tag number for something else, which protobuf explicitly warns against)
is safe as long as old clients don't still depend on it. This gives gRPC a
disciplined, built-in schema evolution story that's stricter and more
explicit than REST's typical informal convention of "just add new
optional JSON fields and hope old clients ignore what they don't
recognize" — though REST *can* achieve similar compatibility with
discipline, gRPC's schema forces the discipline rather than leaving it to
convention.

## Tradeoffs

| | REST (JSON over HTTP) | gRPC (protobuf over HTTP/2) |
|---|---|---|
| Serialization | Text-based JSON — human-readable, larger, slower to parse | Compact binary protobuf — smaller, faster, not human-readable without tooling |
| Contract enforcement | Informal by default (OpenAPI optional); runtime-checked | Strict, schema-first, compile-time-checked via generated code |
| Accessibility | Explorable with a browser or `curl`; broad tooling support | Requires generated client code; browser support needs a translation proxy |
| Calling patterns | Single request/response (streaming needs separate mechanisms like WebSockets) | Unary, server streaming, client streaming, bidirectional streaming, all natively |
| Best fit | Public APIs, third-party integrations, broad/uncoordinated consumers | Internal service-to-service communication within an organization, performance-sensitive or streaming-heavy calls |

## When you would NOT reach for gRPC

Adopting gRPC for a public-facing API consumed by external, uncoordinated
third parties imports real friction — client tooling requirements, lack
of browser-native support, and a much less forgiving posture toward tight
coupling between your schema changes and every consumer's generated code
— for a performance benefit that, for most public APIs (which are
typically not making millions of tightly-coupled internal calls per
second), doesn't outweigh REST's accessibility advantages. Reach for gRPC
specifically for internal, high-volume, or streaming-heavy
service-to-service communication where both ends of the contract are
under your organization's control.

## Common Interview Questions

- What are the core structural differences between REST and gRPC, beyond
  "gRPC is faster"?
- Why is protobuf's binary format faster to serialize/deserialize than
  JSON, mechanically?
- What are gRPC's four calling patterns, and what does bidirectional
  streaming enable that REST cannot express natively?
- Why is gRPC a poor fit for public-facing APIs, even though it
  outperforms REST for internal service-to-service calls?
- How does protobuf's field-numbering scheme support safe schema
  evolution?

## Staff-level Follow-ups

- "Your organization is debating migrating all internal service-to-service
  communication from REST to gRPC. Make the case for and against,
  including what would need to change organizationally, not just
  technically."
- "You're designing a public API for third-party integrators alongside an
  internal gRPC-based service mesh. Design the boundary between them and
  justify where the translation happens."
- "A team wants to expose a gRPC API directly to browser-based clients.
  What's the practical obstacle, and how would you address it?"
- "Explain how protobuf's schema evolution rules would handle removing a
  field that some older clients still expect to receive."

## Common Mistakes

- Reducing the REST-vs-gRPC decision to "gRPC is objectively better/faster"
  without acknowledging the accessibility and coupling tradeoffs for
  public APIs.
- Assuming gRPC's binary format is simply "JSON but compressed" rather
  than understanding protobuf's field-tag-based encoding and schema-first
  design.
- Proposing gRPC for a public, third-party-facing API without addressing
  browser compatibility and the tighter coupling it imposes on external
  consumers.
- Treating REST and gRPC as mutually exclusive choices for an entire
  organization, rather than recognizing they're commonly used together at
  different system boundaries.

## Red Flags

- Cannot explain why protobuf serializes and deserializes faster than
  JSON.
- Unfamiliar with gRPC's streaming calling patterns beyond simple
  unary request/response.
- Recommends gRPC for a public-facing API without any caveat about
  accessibility or coupling.
- Cannot explain why an organization might use both REST and gRPC
  simultaneously, at different boundaries.

## Key Takeaways

- REST is an architectural convention over HTTP using human-readable JSON
  and informal (or optionally OpenAPI-documented) contracts, prioritizing
  accessibility, tooling ubiquity, and loose coupling — the right fit for
  public APIs and uncoordinated external consumers.
- gRPC is a schema-first RPC framework built on HTTP/2, using compact
  binary protobuf serialization and generated, compile-time-checked
  client/server code, prioritizing performance and contract strictness —
  the right fit for internal, high-volume, or streaming-heavy
  service-to-service communication.
- gRPC's four calling patterns (unary, server streaming, client
  streaming, bidirectional streaming) directly leverage HTTP/2's
  multiplexed streams, enabling communication patterns REST cannot
  express natively.
- The deepest tradeoff is not raw performance but coupling: gRPC's strict,
  generated contract is a strength internally (catching breaking changes
  at compile time) and a liability externally (tight coupling to
  generated code, poor browser support without a translation layer).
- Most large organizations use both, at different system boundaries —
  REST or GraphQL at the public edge, gRPC for internal service-to-service
  traffic — rather than choosing one to replace the other system-wide.
