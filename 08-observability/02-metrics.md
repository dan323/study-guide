# Metrics

## Motivation

A service handling 20,000 requests a second produces 1.7 billion log
events a day. To answer "is it healthy right now?" nobody needs those
events; they need a few numbers, updated every few seconds. A **metric**
is a measurement aggregated at the source, so what it costs to store is
driven by the number of distinct series, how often each is sampled, how
long samples are kept, and how fast series come and go. Request traffic
raises that only indirectly, for example by bringing new label values or
by filling more buckets in a native histogram,
though the CPU spent updating metrics inside the service does grow with
it. That
property makes metrics cheap enough to keep for months and fast enough to
alert on, and it is also their limit: detail discarded at the source
cannot be recovered.

## Intuition

A car dashboard shows speed and temperature, not a record of every
piston stroke. It tells you quickly that something is wrong, and rarely
why.

## Deep explanation

### Types

| Type | Behavior | Example |
|---|---|---|
| Counter | Only increases, resets on restart | Requests served |
| Gauge | Goes up and down | Queue depth, memory in use |
| Histogram | Counts observations into buckets | Request duration |
| Summary | Computes quantiles inside the process | Per-instance latency |

A counter is read as a rate of change. A gauge is a sample: a spike
between two samples is invisible.

### Series and cardinality

A metric with **labels** is not one series but one per combination of
label values that actually occurs; the product of the label cardinalities is
the upper bound. `http_requests_total` labelled by 10 routes, 5 status
codes, and 20 Pods can already be 1,000 series. Adding a `user_id` label with
a million values can multiply that into a system that runs out of memory.

<a id="fig-cardinality-explosion"></a>
**Figure 8.2.1: the product of label cardinalities bounds the series count, so one unbounded label dominates everything**

```mermaid
flowchart LR
    R["10 routes"] --> S["x 5 statuses = 50"] --> P["x 20 Pods = 1,000"] --> U["x 1,000,000 users =<br/>up to 1,000,000,000 series"]
```

Labels must come from small, bounded sets. Use the route template
`/users/{id}`, never the raw path. Per-user detail belongs in logs or
traces. **Exemplars** bridge the two by attaching a sample trace ID to a
histogram bucket.

### Why averages mislead, and percentiles

If 99 requests take 10 ms and one takes 5 s, the mean is about 60 ms,
describing nobody's experience. Percentiles describe the distribution:
p99 is the value that 99% of requests are at or under. The tail matters
because one page load often fans out to many calls; with 100 calls each slower than p99 one time in a hundred, and slowness
independent between calls, about 63% of page loads hit at least one slow
call. Correlated slowness can change the figure (section 01 chapter 2).

**Percentiles cannot be averaged.** The mean of ten Pods' p99 values is
not the fleet's p99. Histograms solve this: bucket counts add across
instances, and the quantile is estimated from the total. With classic
histograms this needs the same bucket boundaries on every instance, including
during a rollout that changes them.

<a id="fig-histogram-aggregation"></a>
**Figure 8.2.2: aggregate the histogram buckets first, then compute the quantile**

```mermaid
flowchart TD
    A["Pod A buckets"] --> Sum["Add counts per bucket"]
    B["Pod B buckets"] --> Sum
    C["Pod C buckets"] --> Sum
    Sum --> Q["Estimate p99 from the combined histogram"]
```

The estimate is only as precise as the buckets, so place boundaries
around the thresholds you care about. Exponential histograms (native
histograms in Prometheus) choose buckets automatically with bounded
relative error.

### What to measure

Three checklists cover most needs:

- **RED**, for request-driven services: Rate, Errors, Duration.
- **USE**, for resources such as CPU, disks, pools: Utilization,
  Saturation, Errors.
- **Four golden signals**: latency, traffic, errors, saturation.

Saturation — how much work is waiting — usually warns before utilization
does: connection pool wait time, run-queue length, consumer lag (section
02 chapter 2). Measure latency of failures separately, since fast errors
can make latency look better during an outage. Instrument business events
too: orders per minute often detects a problem that every technical graph
misses.

### Push and pull

In a **pull** model the metrics system scrapes each target, which makes
"target is down" directly observable but requires discovery and network
reach. In a **push** model processes send measurements, which suits
short-lived jobs and restricted networks.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| More labels | Sharper breakdowns | Series multiply |
| Histogram | Aggregatable quantiles | Several series per label set |
| Summary | Accurate per-instance quantiles | Cannot be aggregated |
| Short scrape interval | Finer resolution | More samples stored |
| Downsampling old data | Cheap long retention | Spikes smoothed away |

## When you would NOT reach for metrics

"Why did this user's order fail?" needs logs or a trace. Billing needs
exact events, not sampled and occasionally lost measurements. And a
metric nobody looks at or alerts on is cost without value.

## Common Interview Questions

- What are counters, gauges, and histograms?
- What is cardinality and why does it matter?
- Why is p99 more useful than the average?
- What are the RED and USE methods?

## Staff-level Follow-ups

- "Your metrics backend is falling over after a release. How do you find
  the cause and stop it recurring?"
- "A dashboard shows healthy latency but customers complain. List the
  ways the dashboard can be lying."
- "Choose histogram buckets for a service with a 300 ms objective."
- "Define the standard metrics every service in the company must emit."

## Common Mistakes

- Unbounded label values.
- Averaging percentiles.
- Watching only means.
- Forgetting saturation.
- Reading a raw counter instead of its rate.

## Red Flags

- Proposes user ID as a metric label.
- Cannot explain why averages hide tail latency.
- Has no signal for user-visible failure.

## Key Takeaways

- Metric storage cost scales with series count, sample rate, retention and
  churn. Traffic adds to it only indirectly, through new series or larger native
  histogram samples; instrumentation CPU does grow with traffic.
- Keep labels bounded.
- Use histograms and aggregate before taking quantiles.
- Start from RED, USE, and a few business measures.
