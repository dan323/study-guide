# Technical Leadership and Architecture Reviews

## Motivation

A Staff engineer cannot write or approve all the important code. Their
effect comes through the decisions others make well. Architecture reviews
are the most visible tool, and a badly run one becomes a gate that teams
learn to avoid.

## Intuition

A good editor makes the author's piece better. A bad one rewrites it in
their own voice.

## Deep explanation

### The design document

State the problem, goals and non-goals, constraints, options considered
including doing nothing, the recommendation, risks, rollout and rollback,
and open questions. Record the outcome as an **architecture decision
record** so that later readers know why.

### Running a review

Match effort to reversibility. A choice that is cheap to undo needs a
colleague, not a committee; a data model, public API, or storage engine
deserves more.

<a id="fig-review-depth"></a>
**Figure 11.2.1: review effort follows blast radius and reversibility**

```mermaid
flowchart TD
    Q{"Easy to reverse?"}
    Q -->|"yes"| S{"Affects other teams?"}
    S -->|"no"| Own["Team decides"]
    S -->|"yes"| Light["Short written review"]
    Q -->|"no"| Full["Full review, early"]
```

Review early, while change is cheap. Ask questions before giving answers:
what happens at ten times the load, when this dependency fails, how is it
rolled back, who is paged? Separate blocking concerns from preferences, and
let the owning team keep the decision unless the risk reaches beyond them.

<a id="fig-review-loop"></a>
**Figure 11.2.2: a review is a loop that ends in a recorded decision**

```mermaid
flowchart LR
    Draft --> Comments["Written comments"] --> Meet["Discuss open disagreements"] --> Decide["Decision and owner"] --> ADR["Record"] --> Revisit["Revisit if assumptions fail"]
```

### Leading beyond reviews

Write a short technical direction that teams can use to decide without
you, make the right path the easy one with templates and libraries,
delegate visible problems with support, and keep enough contact with code
and incidents to stay credible.

## Tradeoffs

| Choice | Gains | Costs |
|---|---|---|
| Mandatory review board | Consistency | Queue and avoidance |
| Advisory reviews | Ownership and speed | Advice can be ignored |
| Paved road | Alignment by default | Platform investment |
| Deciding yourself | Fast | Others do not grow |

## When you would NOT hold a review

A reversible change within one team, an experiment with a clear end, or an
incident fix that can be reviewed afterwards.

## Common Interview Questions

- "How do you review a design you disagree with?"
- "How do you set technical direction?"

## Staff-level Follow-ups

- "A team ignored your advice and it failed. What now?"
- "Your review process is a bottleneck. Redesign it."
- "A junior engineer's design is workable but not what you would do."

## Common Mistakes

- Reviewing after the code is written.
- Nitpicking while missing the main risk.
- Imposing personal preference.
- Not recording why.

## Red Flags

- Sees leadership as having the final say.
- Cannot name anyone they helped grow.

## Key Takeaways

- Scale review to risk.
- Ask, separate blockers from taste, and leave ownership in place.
- Write down decisions and their assumptions.
