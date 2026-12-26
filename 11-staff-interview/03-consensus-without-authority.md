# Driving Consensus Without Authority

## Motivation

The work that needs a Staff engineer usually crosses teams that do not
report to them and have their own goals. Being right is not enough; people
must choose to act.

## Intuition

You are not steering a ship with a wheel. You are persuading several
captains that the same port is worth sailing to.

## Deep explanation

### Start with their problem

Talk to each affected team before proposing. Learn what they are measured
on and what the change costs them. A proposal that removes a pain they
already have travels further than one that serves only your architecture.

<a id="fig-stakeholder-process"></a>
**Figure 11.3.1: alignment is built before the meeting, not during it**

```mermaid
flowchart LR
    L["Listen one to one"] --> D["Draft with data"] --> P["Preview with sceptics"] --> R["Revise"] --> M["Group decision"] --> F["Follow through"]
```

### Make disagreement useful

Separate disagreement about **facts** (measure or prototype), **priorities**
(escalate to whoever owns them), and **taste** (pick one and move on).

<a id="fig-disagreement-type"></a>
**Figure 11.3.2: the kind of disagreement determines how to resolve it**

```mermaid
flowchart TD
    D{"What do we disagree on?"}
    D -->|"facts"| M["Measure or prototype"]
    D -->|"priorities"| E["Escalate jointly"]
    D -->|"taste"| C["Time-box, choose"]
```

Consensus does not mean unanimity. Aim for a decision that everyone had a
real chance to influence and can support, with an explicit decider when
they cannot agree. **Disagree and commit** is healthy only when the dissent
was heard and recorded.

### Escalation and follow-through

Escalating is not failure when done openly: both sides state the options
and costs in one document and ask for a priority call. Never escalate by
surprise. Afterwards, reduce adoption cost — do the first migration, write
the tooling — and give credit to the people who made it work.

## Tradeoffs

| Choice | Gains | Costs |
|---|---|---|
| Broad consultation | Buy-in, better design | Slow |
| Small core group | Speed | Resistance later |
| Prototype first | Evidence | Effort, anchoring |
| Early escalation | Unblocks | Trust, if overused |

## When you would NOT seek consensus

In an active incident someone must decide. Security or legal obligations
are not put to a vote. Choices inside one team belong to that team.

## Common Interview Questions

- "Tell me about influencing a team that did not want to change."
- "How do you handle a disagreement with another senior engineer?"

## Staff-level Follow-ups

- "What did you concede?"
- "They still refused. What did you do?"
- "How did you know the decision was actually followed?"

## Common Mistakes

- Presenting a finished answer.
- Arguing harder with the same evidence.
- Mistaking silence for agreement.
- Winning the argument and losing the relationship.

## Red Flags

- Every story ends with others realizing they were wrong.
- Goes over people's heads in secret.

## Key Takeaways

- Understand incentives before proposing.
- Match the resolution method to the disagreement.
- Lower the cost of saying yes.
