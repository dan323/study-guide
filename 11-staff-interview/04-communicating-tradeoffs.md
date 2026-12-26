# Communicating Tradeoffs

## Motivation

A decision that stakeholders do not understand gets reopened, and a risk
described only in technical terms is not a risk anyone chose. The task is to
let the right people decide with a true picture.

## Intuition

A good doctor does not recite the biochemistry. They say what the options
are, what each costs, what they recommend, and what would change that.

## Deep explanation

### A structure

Lead with the recommendation and the decision needed. Then two or three
real options, their cost in terms the audience cares about — money, time,
customer impact, risk — and what you are giving up.

<a id="fig-tradeoff-message"></a>
**Figure 11.4.1: conclusion first, detail on demand**

```mermaid
flowchart TD
    R["Recommendation and decision needed"] --> W["Why: two or three reasons"]
    W --> O["Options and what each gives up"]
    O --> D["Technical detail, appendix"]
```

### Translate

| Engineering statement | Stakeholder statement |
|---|---|
| "Single point of failure" | "One server failing stops all orders" |
| "Eventual consistency" | "A change usually appears within seconds, but can take much longer when something is failing" |
| "Tech debt in billing" | "Each pricing change takes three weeks, not three days" |

State uncertainty honestly: give ranges, name the assumption that matters
most, and say when you will know more. "It depends" is complete only when
followed by what it depends on.

<a id="fig-decision-axes"></a>
**Figure 11.4.2: name the pressures being traded and which one wins here**

```mermaid
flowchart LR
    S["Speed to ship"] --- C["Cost"] --- R["Reliability"] --- F["Future flexibility"]
```

## Tradeoffs

| Choice | Gains | Costs |
|---|---|---|
| One recommendation | Fast decision | May seem to close debate |
| Many options | Transparency | Paralysis |
| Precise figures | Credibility | False confidence |
| Plain language | Reach | Loses nuance |

## When you would NOT escalate a tradeoff

If it is reversible and within your remit, decide it and note it. Asking
others to choose everything is not transparency.

## Common Interview Questions

- "Explain a complex decision to a non-engineer."
- "How do you justify reliability work against features?"

## Staff-level Follow-ups

- "The executive picks the option you think is wrong."
- "You told them three months; it will be six."
- "Product says there is no time for the safe option."

## Common Mistakes

- Starting with the history.
- Offering a strawman and one real option.
- Hiding the downside of your preference.
- Delaying bad news.

## Red Flags

- Cannot state what their design sacrifices.
- Treats disagreement as ignorance.

## Key Takeaways

- Recommend, then justify.
- Express costs in the listener's terms.
- Name what you give up and what you do not know.
