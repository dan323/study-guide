# Alerting

## Motivation

Telemetry that nobody is looking at detects nothing, and a person cannot
watch dashboards all night. Alerting interrupts a human when something
needs them. The failure mode is rarely too few alerts: it is so many that
on-call engineers mute them, acknowledge without reading, and miss the one
that mattered. An alert spends attention and sleep, and has to be worth
it.

## Intuition

A smoke detector that goes off for toast gets its battery removed. The
useful one rings for fire, rarely, and you get up every time.

## Deep explanation

### Symptoms, not causes

Page on what users experience — errors, latency, stale data — not on
every possible cause. High CPU may be harmless; a broken checkout is not,
whatever the CPU says. Cause signals belong on dashboards and in tickets.
The main exception is predictable exhaustion with a hard cliff, such as a
disk filling or a certificate expiring, where warning ahead of the
symptom is the point.

A page should be **urgent, actionable, and user-affecting**. If it can
wait until morning it is a ticket; if no action is possible it is noise.

### Burn-rate alerts

A fixed threshold such as "error rate above 1% for 5 minutes" is either
twitchy or blind to slow leaks. **Burn rate** expresses the error ratio
relative to the SLO's budget (chapter 6): a burn rate of 1 spends exactly
the whole budget over the window; 14.4 spends 2% of a 30-day budget in one
hour. Alerting on two windows together — a long one to prove it matters
and a short one to prove it is still happening — catches fast outages
quickly and clears soon after recovery.

The budget-spent figures below assume traffic is spread evenly over the
window. With a request-based SLO, the same burn rate during a peak hour
consumes more of the budget, and during a quiet hour less.

| Severity | Burn rate | Windows | Budget spent |
|---|---|---|---|
| Page | 14.4 | 1 h and 5 min | 2% |
| Page | 6 | 6 h and 30 min | 5% |
| Ticket | 1 | 3 days and 6 h | 10% |

<a id="fig-burn-rate-rule"></a>
**Example 8.7.1: YAML — a fast-burn alert for a 99.9% SLO**

```yaml
groups:
    - name: checkout-slo
    rules:
      - record: slo:error_ratio:rate1h
        expr: |
          sum by (service) (rate(http_requests_total{status=~"5.."}[1h]))
          / sum by (service) (rate(http_requests_total[1h]))
      - record: slo:error_ratio:rate5m
        expr: |
          sum by (service) (rate(http_requests_total{status=~"5.."}[5m]))
          / sum by (service) (rate(http_requests_total[5m]))

      - alert: CheckoutErrorBudgetFastBurn
        expr: |
          slo:error_ratio:rate1h{service="checkout"} > (14.4 * 0.001)
          and
          slo:error_ratio:rate5m{service="checkout"} > (14.4 * 0.001)
        labels:
          severity: page
        annotations:
          runbook: https://runbooks.example.com/checkout-errors
```

<a id="fig-multiwindow-burn"></a>
**Figure 8.7.1: both windows must exceed the threshold before anyone is paged**

```mermaid
flowchart TD
    L{"Long window<br/>burning fast?"} -->|"no"| Quiet["No page"]
    L -->|"yes"| S{"Short window<br/>still burning?"}
    S -->|"no"| Quiet
    S -->|"yes"| Page["Page on-call"]
```

With low traffic, a single failure can look like a large burn rate; add a
minimum request count or use synthetic traffic.

### Routing and noise control

An **Alertmanager** or equivalent groups related alerts into one
notification, deduplicates, routes to the owning team, and supports silences for planned
work. Alertmanager does not track acknowledgements: escalating an
unanswered page is the job of the paging service it sends to. **Inhibition**
suppresses downstream alerts when a known parent has fired.

<a id="fig-alert-routing"></a>
**Figure 8.7.2: many raw alerts become one routed notification**

```mermaid
flowchart LR
    R["Firing rules"] --> G["Group and deduplicate"]
    G --> I["Inhibit and silence"]
    I --> Route{"Severity and owner"}
    Route -->|"page"| Pager["On-call, then escalation"]
    Route -->|"ticket"| Queue["Team backlog"]
```

### Silence is also a failure

No data is not the same as no errors: if the service or its scraping
dies, a ratio expression can evaluate to nothing and stay quiet. Alert on
absent series and failed scrapes, and use a **dead man's switch** — an
alert that always fires, watched by an independent system that pages when
it stops. Synthetic probes catch outages during hours with no users.

### The human loop

Each page should link to a runbook: what it means, how to assess impact,
and first mitigations. Review pages regularly, and delete or fix those
that led to no action. Track pages per shift as a measure of health. After
an incident, a blameless review asks why detection took as long as it did.
Every alert needs an owner; people who write code that pages should share
the pager.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Symptom-based paging | Few, meaningful pages | Cause found during the incident |
| Short windows | Fast detection | False positives |
| Long windows | Confidence | Slow detection and reset |
| Heavy grouping | Less noise | A second problem can hide in the group |
| Automated remediation | No human woken | Can mask a worsening fault |

## When you would NOT page

Anything that self-heals, such as one Pod restarting under a Deployment.
Anything with no action to take. Non-production environments. A warning
with days of slack is a ticket.

## Common Interview Questions

- Why alert on symptoms rather than causes?
- What makes an alert actionable?
- What is a burn-rate alert?
- How do you reduce alert fatigue?

## Staff-level Follow-ups

- "An on-call rotation gets forty pages a week. Give me your first month."
- "An outage ran for an hour with no alert. How is that possible, and how
  do you close the gap?"
- "Design alerting for a pipeline where the failure is stale data."
- "How do you monitor the monitoring?"

## Common Mistakes

- Paging on every resource threshold.
- No runbook or owner.
- Ignoring missing data.
- Permanent silences.
- Email as the channel for urgent alerts.

## Red Flags

- Treats more alerts as more safety.
- Cannot connect alerts to user impact.
- Accepts routine acknowledge-and-ignore.

## Key Takeaways

- Page only when a human must act now.
- Burn rates tie alerts to the objective.
- Group, route, and escalate to protect attention.
- Watch for silence, and keep pruning.
