# Incident Response and Postmortems

## Motivation

Complex systems fail. What distinguishes organizations is how fast they
limit harm and whether they learn. Interviewers use incident stories to see
judgment under pressure and honesty afterwards.

## Intuition

At a fire, one person commands, others hold hoses, someone talks to the
public, and the investigation waits until the fire is out.

## Deep explanation

### During

Declare early. Give clear roles: an **incident commander** who coordinates,
people who operate, and someone who communicates. **Mitigate before
diagnosing**: roll back, disable a flag (section 05 chapter 8), shed load,
or fail over. If none of these applies, diagnose only as far as needed to find
a mitigation, and leave the root cause for afterwards.

<a id="fig-incident-lifecycle"></a>
**Figure 11.6.1: restore service first; find causes after**

```mermaid
flowchart LR
    Detect --> Declare --> Mitigate --> Recover --> Review["Postmortem"] --> Act["Actions done"]
```

<a id="fig-incident-roles"></a>
**Figure 11.6.2: separating coordination from hands-on work keeps both possible**

```mermaid
flowchart TD
    IC["Incident commander"] --> Ops["Operators"]
    IC --> Comms["Communications lead"]
    IC --> Scribe["Scribe, timeline"]
```

Communicate on a regular rhythm, even when there is nothing new: impact,
what is being done, and the next update time.

### After

A **blameless** postmortem asks why the action made sense to the person at
the time. Cover impact, timeline, contributing factors, what helped, where
luck was involved, and a few owned, dated actions. Complex failures rarely
have a single root cause, and "human error" is where the analysis starts.
Track actions to completion, and look across incidents for repeated
patterns — that is the Staff-level view.

## Tradeoffs

| Choice | Gains | Costs |
|---|---|---|
| Declare early | Faster help | Some false alarms |
| Roll back first | Quick recovery | Evidence may be lost |
| Many actions | Looks thorough | Few get done |

## When you would NOT run a full process

A brief self-healing fault with no user impact needs a note, not a command
structure.

## Common Interview Questions

- "Tell me about an incident you handled."
- "What makes a good postmortem?"

## Staff-level Follow-ups

- "What did you change so that this class of failure cannot recur?"
- "An executive wants to know who is responsible."
- "The same incident happened twice. Why?"

## Common Mistakes

- Hunting for the root cause while a mitigation is available and users are still affected.
- Everyone investigating, nobody coordinating.
- Blaming a person.
- Actions with no owner.

## Red Flags

- Casts themselves as the lone hero.
- Has never contributed to an incident, or will not say so.

## Key Takeaways

- Mitigate first.
- Separate roles and communicate steadily.
- Learn about the system, not the culprit, and complete the actions.
