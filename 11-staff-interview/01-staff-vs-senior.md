# Staff vs. Senior Interviews

## Motivation

Strong senior engineers often fail Staff loops while answering every
technical question correctly. The bar is not more facts. It is evidence of
judgment over ambiguous problems and of changing outcomes beyond one's own
work. Titles and loops differ between companies, so ask the recruiter what
each round assesses.

## Intuition

A senior engineer is asked to build a good bridge. A Staff engineer is
asked whether it should be a bridge, who needs it, what happens in twenty
years, and how to get two towns to agree.

## Deep explanation

### What changes

| Dimension | Senior signal | Staff signal |
|---|---|---|
| Problem | Solves a defined one well | Finds and frames the right one |
| Scope | A service or team | Several teams or a domain |
| Design | A workable design | Options, tradeoffs, and a path to get there |
| Time | This project | Operation, migration, and evolution |
| People | Collaborates | Creates alignment and grows others |

<a id="fig-staff-scope"></a>
**Figure 11.1.1: the Staff signal is how far the consequences of your judgment reach**

```mermaid
flowchart LR
    T["Task"] --> S["System"] --> D["Several teams"] --> O["Organization"]
```

### The rounds

Loops commonly include coding, system design, a deep dive into past work,
and behavioral or leadership questions. In **design**, you are expected to
lead: clarify goals, state assumptions, choose where to go deep, and name
what would change your mind (section 05 chapter 1). In the **deep dive**,
expect repeated "why" until the edge of your knowledge. In **leadership**
rounds, vague stories read as vague impact.

### A story bank

Prepare six to eight real stories: an ambiguous problem you framed, a
disagreement, influence without authority, a migration, an incident, a
mistake you own, and someone you helped grow. Give each a structure.

<a id="fig-story-structure"></a>
**Figure 11.1.2: a story needs a decision and its reasoning, not only events**

```mermaid
flowchart LR
    C["Context and stakes"] --> P["Your problem"] --> D["Options and why you chose"] --> A["What you did"] --> R["Result, measured"] --> L["What you would change"]
```

Say "I" for what you did and "we" for what the team did, accurately. Use
numbers you can defend. Keep the first telling near two or three minutes
and let the interviewer dig. [The Behavioral Round](08-behavioral-round.md)
covers how to choose and tell these stories.

### Archetypes

Staff work takes different shapes — leading one team technically,
architecting across many, solving the hardest problems, or acting for a
leader. Know which your stories show and which the role wants.

## Tradeoffs

| Choice | Gains | Costs |
|---|---|---|
| Lead the design discussion | Shows ownership | Risk of not listening |
| Depth in one area | Demonstrates mastery | Less breadth shown |
| Polished stories | Clear delivery | Can sound rehearsed |

## When you would NOT aim for Staff

If you prefer deep individual work with little alignment, a senior role may
be a better fit, and that is a legitimate choice. If your stories do not yet
reach beyond your team, seek that scope first.

## Common Interview Questions

- "What is the most impactful thing you have done?"
- "Tell me about a technical decision you got wrong."
- "How did you decide what to work on?"

## Staff-level Follow-ups

- "What was your contribution as opposed to the team's?"
- "What would have happened without you?"
- "Who disagreed, and what did they see that you did not?"

## Common Mistakes

- Reciting a design without discussing alternatives.
- Stories that are task lists.
- Claiming team results alone.
- No failures.

## Red Flags

- Blames others for every problem.
- Cannot explain why a choice was made.
- Never asks about the business goal.

## Key Takeaways

- The bar is judgment and reach.
- Lead with framing and tradeoffs.
- Prepare specific, honest, measured stories.
