# Prometheus and Grafana

## Motivation

Chapter 2 describes metrics in the abstract. Collecting them from targets
that appear and disappear by the minute needs a system that discovers
targets itself, stores millions of samples cheaply, and offers a query
language for rates and quantiles. **Prometheus** is the common open-source
answer, and **Grafana** is the usual way to look at it.

## Intuition

Prometheus is a clerk who walks a list of offices every fifteen seconds,
reads each meter, and writes the values in a ledger. The list updates
itself when offices open or close. Grafana draws charts from the ledger
and keeps none of its own.

## Deep explanation

### Scraping and discovery

Applications expose current values over HTTP, usually at `/metrics`.
Prometheus pulls them, finding targets through service discovery such as
the Kubernetes API. **Exporters** translate systems that don't speak the
format (node, database, queue). The synthetic `up` series records whether
each scrape succeeded. Short-lived jobs may finish between scrapes; the
Pushgateway exists for service-level batch jobs, but it keeps the last
value until deleted and should not be used as a general push endpoint.

<a id="fig-prometheus-architecture"></a>
**Figure 8.4.1: Prometheus discovers and scrapes targets, evaluates rules, and hands firing alerts to Alertmanager**

```mermaid
flowchart LR
    SD["Service discovery"] --> P["Prometheus<br/>scrape, store, evaluate"]
    A["App /metrics"] --> P
    E["Exporters"] --> P
    P --> AM["Alertmanager"]
    AM --> N["Pager, chat"]
    G["Grafana"] -->|"PromQL"| P
    P -->|"remote write"| L["Long-term store"]
```

### Storage

Recent samples are held in memory and protected by a write-ahead log,
then compacted into immutable time blocks on local disk. Timestamps and
values compress to a byte or two per sample. Memory is driven by the
number of active series, so cardinality (chapter 2) is the capacity
limit.

### PromQL

<a id="fig-promql-error-ratio"></a>
**Example 8.4.1: PromQL — the fraction of requests failing over the last five minutes**

```promql
sum by (service) (rate(http_requests_total{status=~"5.."}[5m]))
/
sum by (service) (rate(http_requests_total[5m]))
```

<a id="fig-promql-p99"></a>
**Example 8.4.2: PromQL — fleet-wide p99 latency from a histogram**

```promql
histogram_quantile(
  0.99,
  sum by (le, service) (rate(http_request_duration_seconds_bucket[5m]))
)
```

`rate` turns a counter into a per-second rate and handles resets. Apply
`rate` before `sum`: summing raw counters first hides individual resets
and produces false spikes. The `le` label must survive the aggregation,
or the buckets are lost.

In the error ratio, a service that has never exported a 5xx series returns
no result rather than zero, and a brand-new series needs two samples before
`rate` yields anything. Initialize the expected status series to zero at
startup, and alert on missing scrapes separately so that absent data is not
read as success.

**Recording rules** precompute expensive expressions so dashboards and
alerts stay fast.

<a id="fig-recording-rule"></a>
**Example 8.4.3: YAML — a recording rule**

```yaml
groups:
  - name: http
    rules:
      - record: service:http_requests:rate5m
        expr: sum by (service) (rate(http_requests_total[5m]))
```

### Scaling and availability

One Prometheus server is a single node by design. It does not cluster or
replicate. The usual progression is:

1. Run two identical servers scraping the same targets, for availability.
2. Split by team or cluster (functional sharding).
3. Ship samples to a horizontally scalable store (Thanos, Cortex, Mimir,
   or a managed service) for a global view and long retention.

When both replicas of a pair write to such a store, it must be told they are
duplicates, or sums double-count. Give them a shared cluster label and a
distinct replica label and configure the store's deduplication (in Mimir,
the HA tracker; in Thanos, the querier's replica label). That does not
deduplicate alerts: if both replicas alert, drop the replica label with
`alert_relabel_configs` so that Alertmanager sees identical alerts.

<a id="fig-prometheus-scaling"></a>
**Figure 8.4.2: independent Prometheus servers per cluster feed one global, long-term store**

```mermaid
flowchart TD
    P1["Prometheus<br/>cluster A"] --> G["Global store<br/>(Mimir or Thanos)"]
    P2["Prometheus<br/>cluster B"] --> G
    P3["Prometheus<br/>cluster C"] --> G
    G --> Obj["Object storage"]
    Q["Grafana"] --> G
```

Keep critical alerting close to the data, on the local server, so that it
still works when the link to the global store does not.

### Grafana

Grafana queries data sources — Prometheus, log stores, trace stores — and
renders dashboards. Good dashboards have a hierarchy: a service overview
showing user-facing health (RED), then drill-downs into dependencies and
resources. Keep them in version control and generate them from templates.
A wall of sixty panels built during past incidents helps nobody at three
in the morning.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Pull model | Health of targets is visible | Needs network reach and discovery |
| Local storage | Simple, works during outages | Limited retention, one node |
| Remote write to a global store | Scale and long history | Another system to run |
| Recording rules | Fast queries | More series, rules to maintain |

## When you would NOT reach for Prometheus

It samples, so it is not for billing or exact event counts. It is not a
log or event store and copes badly with unbounded cardinality. A small
team on one cloud may be better served by the provider's monitoring or a
hosted product.

## Common Interview Questions

- Why does Prometheus pull rather than receive pushes?
- Why use `rate` on counters?
- How do you make Prometheus highly available?
- Is Grafana a metrics database?

## Staff-level Follow-ups

- "Prometheus is being OOM-killed. Diagnose and fix it."
- "Design monitoring for thirty clusters across three regions with a
  global view."
- "A p99 panel shows exactly the same value for hours. What could be
  wrong?"
- "Who owns dashboards and alert rules, and how do they stay current?"

## Common Mistakes

- Summing before taking the rate.
- Dropping `le` in a quantile query.
- A rate window shorter than a few scrape intervals.
- Depending only on a remote store for paging.
- Editing dashboards by hand with no version control.

## Red Flags

- Thinks Prometheus clusters itself.
- Cannot write a basic error-ratio query.
- Has no monitoring of the monitoring system.

## Key Takeaways

- Prometheus discovers, scrapes, stores, and evaluates rules.
- Active series count limits capacity.
- Scale by sharding and remote write.
- Grafana visualizes; dashboards should lead from symptoms to causes.
