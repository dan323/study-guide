# SLIs, SLOs, and SLAs

## Motivation

"Is the service reliable enough?" has no answer until "enough" is a
number. Without one, product wants features, operations wants stability,
and the argument is settled by whoever is loudest after the latest
outage. Aiming for 100% is not the answer either: it is unattainable,
costs rise steeply with each extra nine, and users behind unreliable
mobile networks could not perceive the difference. Service level
objectives turn reliability into an explicit, budgeted decision.

## Intuition

A household budget. Deciding in advance how much may be spent on
failures makes spending it unremarkable, and running out is a signal to
change behavior, agreed before anyone is upset.

## Deep explanation

### Three terms

- **SLI** (indicator): a measurement of user experience, usually a ratio
  of good events to valid events.
- **SLO** (objective): an internal target for the SLI over a window, such
  as 99.9% over 30 days.
- **SLA** (agreement): a contract with customers with consequences, such
  as service credits. It should be looser than the SLO, so you are warned
  before you owe money.

<a id="fig-sli-slo-sla"></a>
**Figure 8.6.1: the indicator measures, the objective sets the internal bar, the agreement sets the contractual floor**

```mermaid
flowchart LR
    SLI["SLI<br/>measured: 99.95%"] --> SLO["SLO<br/>target: 99.9%"] --> SLA["SLA<br/>contract: 99.5%"]
```

### Choosing indicators

Measure as close to the user as practical: at the load balancer or
client, not inside the process that might be down.

| Kind of system | Useful indicators |
|---|---|
| Request/response | Availability, latency |
| Data pipeline | Freshness, correctness |
| Storage | Durability, availability |

Latency as an SLI is a ratio too: "99% of requests complete in under
300 ms." Define what counts as valid — whether client errors, health
checks, or load tests are excluded — because that definition changes the
number. Start from a few critical user journeys, not every service.

### Error budgets

The budget is `1 - SLO`. For 99.9% over 30 days:

| SLO | Allowed full downtime per 30 days |
|---|---|
| 99% | 7 hours 12 minutes |
| 99.9% | 43 minutes |
| 99.95% | 22 minutes |
| 99.99% | 4 minutes 19 seconds |

With a request-based SLI the same 0.1% is 1,000 failures per million
requests, which partial outages consume gradually.

<a id="fig-error-budget-policy"></a>
**Figure 8.6.2: the error budget decides whether the next unit of effort goes to features or to reliability**

```mermaid
flowchart TD
    B{"Error budget<br/>remaining?"}
    B -->|"healthy"| F["Ship features, take normal risk"]
    B -->|"burning fast"| S["Slow rollouts, investigate"]
    B -->|"exhausted"| R["Prioritize reliability work,<br/>freeze risky changes"]
```

The policy must be agreed with product leadership beforehand. An SLO with
no consequence when missed is a dashboard.

### Dependencies

Serial dependencies multiply: three at 99.9%, failing independently, give
about 99.7% (if they always failed together it would stay 99.9%), so a
service cannot honestly promise 99.95% on top of them. Redundancy,
caching, and graceful degradation (section 05 chapter 7) are how a
service can exceed a dependency's availability. Section 01 chapter 10
works through the arithmetic.

<a id="fig-serial-availability"></a>
**Figure 8.6.3: availability of a serial chain with independent failures is the product of its parts**

```mermaid
flowchart LR
    A["API<br/>99.9%"] --> B["Auth<br/>99.9%"] --> C["Database<br/>99.9%"] --> R["End to end<br/>about 99.7%"]
```

### Setting the number

Begin from measured performance and user pain, not ambition. Ask what
breaks for users at each level and what the next nine would cost. Review
periodically: if the budget is never touched, the target may be loose or
you may be moving too cautiously. Also avoid silently overdelivering,
since users come to depend on what you actually provide.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Stricter SLO | Happier users | Cost and slower delivery |
| Rolling window | Recent experience always reflected | No clean reset date |
| Calendar window | Matches contracts and planning | Budget resets regardless of pain |
| Request-based | Weights by traffic | Quiet-hour outages count little |
| Time-based | Intuitive | A minute at peak equals a minute at night |

## When you would NOT reach for formal SLOs

A prototype or an internal tool with a handful of users gains little. A
service with very low traffic gives noisy ratios, where one failure
exhausts the budget; use synthetic probes or a longer window. And SLOs
on every internal microservice produce paperwork nobody acts on.

## Common Interview Questions

- What is the difference between an SLI, an SLO, and an SLA?
- What is an error budget?
- Why not target 100%?
- How do dependencies affect your availability?

## Staff-level Follow-ups

- "Define SLOs for a checkout flow that spans six services."
- "Sales has promised 99.99% to a customer. Your dependencies give 99.9%.
  What do you do?"
- "A team blew its budget but has a launch next week. Who decides?"
- "Every dashboard is green and customers are unhappy. What is wrong with
  the SLIs?"

## Common Mistakes

- Using CPU or other internal causes as SLIs.
- Setting the SLA equal to the SLO.
- Picking a target because it sounds good.
- Having no error budget policy.
- Averaging latency instead of counting good requests.

## Red Flags

- Says reliability should be "as high as possible."
- Ignores dependency arithmetic.
- Cannot say what happens when the objective is missed.

## Key Takeaways

- SLIs measure experience, SLOs set targets, SLAs carry consequences.
- The error budget turns reliability into a shared tradeoff.
- A chain of independently failing dependencies is less available than any
  one of them.
- An objective matters only if someone acts on it.
