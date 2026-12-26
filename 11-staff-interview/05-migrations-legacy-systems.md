# Migrations and Legacy Systems

## Motivation

Legacy systems are usually the ones that earn the money. Replacing them
while they run, with behavior nobody fully documented, is classic Staff
work, and the usual failure is a migration that stops at 80% and leaves two
systems forever.

## Intuition

Renovating a house you are living in: one room at a time, with water and
power on, and a way back if the wall turns out to hold up the roof.

## Deep explanation

### Should you migrate at all?

Name the cost of staying: risk, speed, money, or hiring. "Old" is not a
reason. A rewrite discards years of bug fixes encoded as odd behavior.

### Strangler fig

Put a routing layer in front and move one capability at a time.

<a id="fig-strangler-fig"></a>
**Figure 11.5.1: the facade shifts traffic from the old system to the new one capability by capability**

```mermaid
flowchart LR
    C["Clients"] --> F["Facade"]
    F -->|"not yet moved"| Old["Legacy"]
    F -->|"moved"| New["New service"]
```

### Moving data

Capture changes from the old store (change data capture or an outbox,
section 02 chapter 5), backfill history, and reconcile continuously. Naive
dual writes from the application diverge on partial failure.

<a id="fig-migration-phases"></a>
**Figure 11.5.2: each phase is verified and reversible until the old system is deleted**

```mermaid
flowchart LR
    B["Backfill and sync"] --> S["Shadow reads, compare"] --> R["Move reads"] --> W["Move writes,<br/>sync back"] --> X["Delete the old"]
```

Moving writes is the step where rollback gets hard; keeping the old store
fed from the new one preserves a way back.

### Finishing

Define done as the old system deleted. Publish progress, make the new path
easy, stop new use of the old one, and do some of the work for the teams
you are asking to move. Expect the long tail and fund it.

## Tradeoffs

| Choice | Gains | Costs |
|---|---|---|
| Incremental | Low risk, early value | Two systems for longer |
| Big-bang | No transition layer | All risk at once |
| Shadow traffic | Real verification | Extra load, side effects to suppress |
| Keep and wrap | Cheap | Debt remains |

## When you would NOT migrate

A stable system that rarely changes and meets its needs; a system about to
be retired; or when there is no capacity to finish.

## Common Interview Questions

- "How would you break up a monolith?"
- "How do you migrate a database with no downtime?"

## Staff-level Follow-ups

- "The migration is 70% done after a year and priorities changed."
- "New and old disagree on 0.1% of results. Is that acceptable?"
- "Nobody knows what the legacy batch job does."

## Common Mistakes

- Rewriting everything at once.
- Adding features during the move.
- No rollback for writes.
- Declaring success before decommissioning.

## Red Flags

- Wants to rewrite because the code is ugly.
- Has no verification beyond testing.

## Key Takeaways

- Justify with the cost of staying.
- Move incrementally and verify with real data.
- Keep a way back and finish by deleting.
