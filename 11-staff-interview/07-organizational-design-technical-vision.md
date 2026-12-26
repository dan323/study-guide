# Organizational Design and Technical Vision

## Motivation

**Conway's law** observes that systems mirror the communication structure of
the organization building them. An architecture that needs four teams to
coordinate every change will be slow however clean the diagram. Technical
direction therefore involves team boundaries.

## Intuition

Vision is the destination, strategy is the route and what you will not do,
and a roadmap is the next few stops.

## Deep explanation

### Team shapes

Teams should be able to deliver most changes on their own and hold a load
they can understand. A common vocabulary (from *Team Topologies*) is
stream-aligned teams, supported by platform, enabling, and
complicated-subsystem teams.

<a id="fig-team-topology"></a>
**Figure 11.7.1: platform and enabling teams reduce the load on teams that deliver to users**

```mermaid
flowchart LR
    P["Platform team"] -->|"self-service"| S1["Stream team A"]
    P -->|"self-service"| S2["Stream team B"]
    E["Enabling team"] -.->|"coaching"| S1
```

The **inverse Conway maneuver** shapes teams to encourage the architecture
you want. Reorganizing is expensive and disrupts people; often an interface
change or clearer ownership is enough. You advise here; managers decide.

### Writing a strategy

Diagnose the main obstacle, choose a guiding policy, and list coherent
actions, including what stops. Tie it to business goals and state how you
will know it works.

<a id="fig-vision-strategy"></a>
**Figure 11.7.2: from business goal to work, with feedback**

```mermaid
flowchart TD
    B["Business goals"] --> V["Vision: two to three years"] --> S["Strategy: diagnosis, policy, actions"] --> R["Quarterly roadmap"]
    R -.->|"evidence"| S
```

A vision nobody uses to make a decision is decoration. Test it: can two
teams facing a choice reach the same answer from it?

## Tradeoffs

| Choice | Gains | Costs |
|---|---|---|
| Autonomous teams | Speed | Duplication and divergence |
| Central platform | Consistency | Can become a bottleneck |
| Detailed vision | Clear guidance | Ages quickly |
| Reorganization | Better boundaries | Months of disruption |

## When you would NOT write a vision

A few people in constant contact, or a product still searching for users,
need short horizons more than a three-year document.

## Common Interview Questions

- "What is Conway's law and why does it matter?"
- "Describe a technical strategy you shaped."

## Staff-level Follow-ups

- "Every feature needs changes from five teams."
- "The platform team builds things nobody adopts."
- "Your strategy turned out wrong after a year."

## Common Mistakes

- Designing architecture while ignoring ownership.
- A list of wishes called a strategy.
- Services without an owning team.
- Never revisiting.

## Red Flags

- Cannot connect technical work to business outcomes.
- Proposes a reorganization as the first fix.

## Key Takeaways

- Boundaries of teams and systems shape each other.
- Strategy is choosing, including what not to do.
- A good vision lets others decide without you.
