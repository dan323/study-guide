# OpenTelemetry and Jaeger

## Motivation

Instrumentation is written into thousands of places in the code. If it
uses one vendor's library, changing vendor means touching all of them,
and services using different libraries cannot continue each other's
traces. **OpenTelemetry** (OTel) standardizes how telemetry is produced
and transported, separately from where it is stored. **Jaeger** is one
open-source place to store and explore traces.

## Intuition

OpenTelemetry is a standard wall socket: appliances are built once and
the power company can be changed behind the wall. Jaeger is one of the
appliances' destinations, not the wiring.

## Deep explanation

### What OpenTelemetry contains

- **API**: what code and libraries call. Without an SDK it does nothing,
  so libraries can instrument safely.
- **SDK**: the implementation, with sampling, batching, and export.
- **Semantic conventions**: agreed attribute names such as
  `http.request.method`, so that data from different languages lines up.
- **OTLP**: the wire protocol.
- **Collector**: a separate process that receives, processes, and exports.

It covers traces, metrics, and logs. It is **not** a backend: it stores
and displays nothing.

### Instrumentation

Auto-instrumentation (for example a Java agent) covers common frameworks
and clients without code changes. Manual spans add what only the
application knows.

<a id="fig-otel-manual-span"></a>
**Example 8.5.1: Java — a manual OpenTelemetry span with a business attribute**

```java
Span span = tracer.spanBuilder("charge-card").startSpan();
try (Scope scope = span.makeCurrent()) {
    span.setAttribute("payment.provider", provider);
    gateway.charge(order);
} catch (Exception e) {
    span.recordException(e);
    span.setStatus(StatusCode.ERROR);
    throw e;
} finally {
    span.end();
}
```

`makeCurrent` is what lets outgoing calls pick up this span as their
parent; `end` is what gets it exported.

### The Collector

A Collector pipeline is receivers, then processors, then exporters.

<a id="fig-otel-collector-config"></a>
**Example 8.5.2: YAML — a Collector traces pipeline**

```yaml
receivers:
  otlp:
    protocols:
            grpc:
        endpoint: ${env:MY_POD_IP}:4317
      http:
        endpoint: ${env:MY_POD_IP}:4318

processors:
  memory_limiter:
    check_interval: 1s
    limit_mib: 1500
  batch:
exporters:
  otlp:
    endpoint: jaeger:4317
    tls:
      insecure: true # demo only
service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [memory_limiter, batch]
      exporters: [otlp]
```

Recent Collector versions listen only on `localhost` by default, so the
receivers name the Pod's IP, supplied here as `MY_POD_IP` through the
Kubernetes downward API. Restrict who can reach those ports with a
NetworkPolicy, and use TLS across trust boundaries.

It is deployed as a per-node **agent** (DaemonSet), a shared **gateway**,
or both.

<a id="fig-otel-collector-topology"></a>
**Figure 8.5.1: node agents collect locally; a gateway tier applies central policy and tail sampling**

```mermaid
flowchart LR
    A1["App"] --> C1["Agent Collector<br/>node 1"]
    A2["App"] --> C2["Agent Collector<br/>node 2"]
    C1 --> GW["Gateway Collectors<br/>redact, sample, route"]
    C2 --> GW
    GW --> J["Jaeger"]
    GW --> M["Metrics store"]
    GW --> L["Log store"]
```

Tail sampling (chapter 3) requires all spans of a trace to reach the same
gateway instance, so a first layer routes by trace ID. The Collector must
have memory limits and its own monitoring: it is infrastructure that can
drop data silently.

### Jaeger

Jaeger receives spans, writes them to a storage backend (Cassandra,
Elasticsearch or OpenSearch among others), and provides search, a trace
waterfall, and a service dependency graph. Version 2 is built on the
OpenTelemetry Collector and accepts OTLP natively; the old Jaeger client
libraries are retired in favor of OpenTelemetry SDKs.

<a id="fig-jaeger-flow"></a>
**Figure 8.5.2: Jaeger's role — ingest, store, and query traces**

```mermaid
flowchart LR
    In["OTLP spans"] --> Col["Jaeger collector"]
    Col --> DB["Trace storage"]
    UI["Jaeger UI"] --> Qry["Query service"]
    Qry --> DB
```

Grafana Tempo is an alternative that keeps traces in object storage with
minimal indexing: cheaper at volume, with a different search profile,
much like the logging tradeoff in chapter 1.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| OpenTelemetry instead of vendor agent | Portability, one standard | Maturity varies by language and signal |
| Collector in the path | Central control, decoupling | Another tier to run |
| Export direct from SDK | Simpler | Configuration change means redeploys |
| Self-hosted Jaeger | Control, no per-span fee | Operating the storage |

## When you would NOT reach for it

A single service gains little from a Collector tier. If a team is fully
committed to one vendor whose agent offers features OTel lacks, the
portability may not be worth it yet. And installing OpenTelemetry does
not create observability; someone still decides what to record.

## Common Interview Questions

- What problem does OpenTelemetry solve?
- Is OpenTelemetry a monitoring backend?
- What does the Collector do?
- Where does Jaeger fit?

## Staff-level Follow-ups

- "Plan a migration from a proprietary agent to OpenTelemetry across a
  hundred services without losing alerting."
- "Where would you redact sensitive attributes, and why there?"
- "The gateway Collectors are dropping spans. How would you know, and
  what do you change?"
- "Self-host tracing or buy it? Make the case."

## Common Mistakes

- Confusing instrumentation with storage.
- Forgetting to end spans.
- No memory limit on Collectors.
- Tail sampling behind a random load balancer.
- Inventing attribute names where conventions exist.

## Red Flags

- Thinks OpenTelemetry replaces Prometheus and Grafana entirely.
- Has no migration story that runs old and new in parallel.

## Key Takeaways

- OpenTelemetry separates producing telemetry from storing it.
- The Collector is the control point for processing and routing.
- Jaeger is a trace backend that speaks OTLP.
- Standard names are what make data from many teams usable together.
