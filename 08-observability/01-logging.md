# Logging

## Motivation

On one machine, debugging means reading one file. With fifty services and
hundreds of short-lived Pods (section 07 chapter 1), the file you need is
on a machine that may no longer exist, and one user request has left
fragments in a dozen places with clocks that disagree (section 01 chapter
9). Logging at scale is a data pipeline problem: getting events off the
machine, making them searchable, and paying for it.

It is also one third of a larger question. **Observability** is the
ability to explain a system's behavior from what it emits, including
failures nobody predicted. Logs record discrete events, metrics
(chapter 2) count and measure in aggregate, and traces (chapter 3) follow
one request across services.

## Intuition

A log is a ship's logbook: timestamped entries saying what happened, in
as much detail as the writer chose. A logbook written as free prose can
only be read; one with fixed columns can be queried. And a ship that
records every wave fills the hold with paper.

## Deep explanation

### Structured logging

A line such as `Payment failed for user 4812 after 3 retries` is readable
and nearly useless to a machine: every query is a regular expression that
breaks when someone rewords the message. **Structured logging** emits
fields.

<a id="fig-structured-log-line"></a>
**Example 8.1.1: JSON — one structured log event**

```json
{
  "timestamp": "2026-03-14T09:26:53.589Z",
  "level": "ERROR",
  "service": "payments",
  "version": "4.2.1",
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
  "event": "payment_failed",
  "order_id": "o-91823",
  "attempts": 3,
  "error_type": "GatewayTimeout"
}
```

The example deliberately logs an order ID, not a user ID: identifiers that
point to a person are personal data, and belong in logs only if an approved
policy covers access and retention.

Three habits matter more than the format: a stable `event` name separate
from human prose, consistent field names across services, and a
**correlation ID** — ideally the trace ID — on every line, so that one
request's events can be gathered from all services.

### Levels

`ERROR` should mean something needs attention, `WARN` that something
unusual was handled, `INFO` that a significant business event occurred,
and `DEBUG` detail that is normally off. If expected conditions such as a
user's wrong password are logged as errors, the error level stops
carrying information. Being able to change levels at runtime, per
service, avoids a redeploy in the middle of an incident.

### The pipeline

Applications in containers write to stdout and stderr. The runtime writes
those to files on the node, and an agent — typically a DaemonSet (section
07 chapter 3) running Fluent Bit, Vector, or the OpenTelemetry Collector —
tails, parses, enriches with Pod metadata, and ships them.

<a id="fig-log-pipeline"></a>
**Figure 8.1.1: a log pipeline — the buffer absorbs spikes so that a slow store does not push back on applications**

```mermaid
flowchart LR
    App["App<br/>stdout"] --> File["Node log files"]
    File --> Agent["Node agent<br/>parse, enrich, redact"]
    Agent --> Buf["Buffer<br/>(e.g. Kafka)"]
    Buf --> Idx["Indexer"]
    Idx --> Store["Searchable store"]
    Buf --> Arch["Object storage archive"]
```

Each stage can fall behind, so decide in advance what happens: block the
application, buffer to disk, or drop. For diagnostic logs, dropping with
a visible counter is usually right. **Audit logs** are different — they
are business records that must not be lost, and belong on a durable path,
such as the outbox pattern (section 02 chapter 5), rather than in a
best-effort logging library.

Synchronous logging on a request thread couples latency to disk speed.
Asynchronous appenders fix that at the price of losing buffered lines in
a crash.

### Indexing and cost

The central design choice is what gets indexed.

- **Full-text indexing** (Elasticsearch or OpenSearch, section 03 chapter
  8) makes any search fast; the index costs a large share of the raw data
  again in storage and compute.
- **Label-only indexing** (Grafana Loki) indexes a few labels and
  compresses the rest into object storage, scanning at query time. Far
  cheaper to write, slower for needle-in-haystack searches.
- **Columnar stores** (ClickHouse, section 03 chapter 11) compress well
  and aggregate structured fields quickly.

<a id="fig-log-indexing-tradeoff"></a>
**Figure 8.1.2: indexing more at write time makes reads faster and ingestion more expensive**

```mermaid
flowchart LR
    Full["Full-text index<br/>costly writes, fast search"] --- Col["Columnar<br/>good compression, fast on fields"] --- Label["Label-only index<br/>cheap writes, scans on read"]
```

Volume is controlled by retention tiers (days hot, months archived), by
**sampling** repetitive success events while keeping all errors, and by
per-service quotas so that one team's debug loop cannot exhaust the
budget for everyone.

### Sensitive data

Logs are copied widely and read by many people. Passwords, tokens, card
numbers, and personal data must not reach them. Prefer allow-listing the
fields that are logged over pattern-matching secrets out afterwards, and
remember that erasure requests apply to logs too.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Structured logs | Queryable, aggregatable | Discipline and a shared schema |
| Asynchronous appender | Low request latency | Lines lost on crash |
| Full-text index | Fast arbitrary search | Expensive ingestion and storage |
| Label-only index | Cheap at volume | Slow broad searches |
| Sampling | Large savings | The one event you want may be gone |

## When you would NOT reach for logs

Counting and alerting on rates is a metric's job; deriving it from logs
pays to store every event in order to keep one number. Latency breakdown
across services is a trace's job. Logs are for the detail of a specific
event.

## Common Interview Questions

- What is structured logging and why does it matter?
- How do you follow one request's logs across many services?
- How do logs get off a Kubernetes node?
- How would you control logging cost?

## Staff-level Follow-ups

- "Logging spend has tripled in a year. Where do you look, and what
  policy do you set without blinding teams during incidents?"
- "The log store is down and applications are slowing. Why could that
  happen, and how should the pipeline be designed?"
- "A token was found in the logs. What do you do today, and what do you
  change?"
- "Design audit logging that satisfies a regulator."

## Common Mistakes

- Free-text messages with values interpolated into them.
- No correlation ID.
- Logging whole request bodies.
- Treating audit events like debug output.
- Logging the same exception at every layer it passes through.

## Red Flags

- Plans to SSH into machines to read logs.
- Has no answer for what happens when the pipeline cannot keep up.
- Never considers who can read the logs.

## Key Takeaways

- Emit structured events with stable names and a correlation ID.
- Treat logging as a pipeline with an explicit overload policy.
- Index choice sets the cost and query profile.
- Keep secrets out at the source, and keep audit records on a durable
  path.
