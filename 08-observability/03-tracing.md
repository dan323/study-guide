# Distributed Tracing

## Motivation

A request is slow. The gateway's metrics confirm it, and it passes
through fourteen services, each of whose dashboards looks normal. Metrics
aggregate away the individual request, and logs give unordered fragments
from machines whose clocks disagree. **Distributed tracing** records one
request's journey as a tree of timed operations, so the question "where did the time
go?" has a direct answer.

## Intuition

A parcel tracking number. Every depot scans the same number and records
when it arrived and left; afterwards you can see the route and the warehouse
where it sat for two days. If one depot fails to scan, you see a gap.

## Deep explanation

### Traces and spans

A **span** is one timed operation: a name, start and end time, status,
attributes, and the ID of its parent. A **trace** is all spans sharing a
trace ID. Parent-child relationships form a tree; **span links** add causal
relationships a tree cannot express, such as one batch span caused by many
requests (a link can also point into another trace).

<a id="fig-trace-waterfall"></a>
**Figure 8.3.1: a trace — nested spans showing that one downstream call dominates the request**

```mermaid
gantt
    title POST /checkout (820 ms)
    dateFormat x
    axisFormat %L
    section gateway
    POST /checkout     :0, 820
    section orders
    create order       :20, 800
    insert row         :40, 70
    section payments
    charge card        :90, 760
    external gateway   :120, 730
```

The parent-child edges give causality without relying on synchronized
clocks, though the displayed offsets between machines can still be skewed
(section 01 chapter 9).

### Context propagation

The hard part is carrying the trace ID and current span ID across every
boundary. Over HTTP the W3C Trace Context standard uses a header:

<a id="fig-traceparent-header"></a>
**Example 8.3.1: HTTP — the W3C `traceparent` header: version, trace ID, parent span ID, flags**

```http
traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
```

<a id="fig-context-propagation"></a>
**Figure 8.3.2: each hop keeps the trace ID and becomes the parent of the next span**

```mermaid
sequenceDiagram
    participant G as Gateway
    participant O as Orders
    participant Q as Queue
    participant W as Worker
    G->>O: traceparent (trace T, parent A)
    O->>Q: message with headers (trace T, parent B)
    Q->>W: deliver
    W-->>W: new span linked to trace T
```

Context breaks in predictable places: thread pool hand-offs, message
queues where nobody copies headers, proxies that drop them, and
third-party systems. For batch consumers, one processing span can **link**
to many producer traces, since it has no single parent. A service mesh
(section 07 chapter 7) can create spans for network hops, but the
application must still forward the headers from incoming to outgoing
requests.

### Sampling

Recording every span of every request is rarely affordable.

- **Head sampling** decides at the start, often a fixed percentage, and
  propagates the decision. Cheap and simple, but it discards most errors
  and slow requests, which are the interesting ones.
- **Tail sampling** buffers spans and decides after a wait window that starts
  with the first span seen (`decision_wait` in the Collector), aiming to
  keep errors, slow traces, and a sample of the rest. It cannot know a
  trace has finished, so an error arriving after the decision can be lost.
  It needs memory, a well-chosen window, and every span of a trace routed to the
  same collector.

<a id="fig-head-vs-tail-sampling"></a>
**Figure 8.3.3: head sampling decides before the outcome is known; tail sampling decides after a wait window**

```mermaid
flowchart TD
    subgraph Head
        S1["Request starts"] --> D1{"Keep 1%?"} --> R1["Decision propagated downstream"]
    end
    subgraph Tail
        S2["Spans arriving within the window"] --> B["Buffer by trace ID"] --> D2{"Error or slow?"}
        D2 -->|"yes"| Keep["Keep"]
        D2 -->|"no"| Sample["Keep a small sample"]
    end
```

Compute request rates and latency percentiles from metrics recorded
before sampling, or the numbers will be biased.

### Using traces

Look for the longest span on the critical path, sequential calls that
could run in parallel, repeated identical queries (the N+1 pattern), and
unexplained gaps, which usually mean uninstrumented code or waiting for a
pool.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Auto-instrumentation | Broad coverage quickly | No business context |
| Manual spans | Meaningful names and attributes | Developer effort |
| Head sampling | Low overhead | Misses rare failures |
| Tail sampling | Keeps what matters | Stateful collectors |
| Rich attributes | Powerful filtering | Cost and risk of leaking data |

## When you would NOT reach for tracing

A single process is better served by a profiler. Aggregate trends and
alerting belong to metrics. And if teams cannot yet propagate headers
consistently, a correlation ID in logs delivers much of the value first.

## Common Interview Questions

- What are a trace and a span?
- How does context propagate between services?
- What is the difference between head and tail sampling?
- How do traces complement logs and metrics?

## Staff-level Follow-ups

- "Half your traces are broken into fragments. How do you find where
  propagation fails?"
- "Design sampling for 50,000 requests a second on a fixed budget while
  keeping every failed payment."
- "How do you trace a flow that goes through a queue and a nightly batch?"
- "How would you get forty teams to adopt tracing?"

## Common Mistakes

- Losing context at queues and thread pools.
- Putting personal data in span attributes.
- Deriving error rates from sampled traces.
- Creating a span for every function.

## Red Flags

- Believes a mesh gives end-to-end traces with no application changes.
- Has no sampling strategy.
- Cannot say how tracing differs from logging.

## Key Takeaways

- A trace is timed spans in a parent-child tree, with links for causal
  relationships the tree cannot express.
- Propagation across every boundary is the real work.
- Sampling determines both cost and usefulness.
- Traces locate the problem; logs and profiles explain it.
