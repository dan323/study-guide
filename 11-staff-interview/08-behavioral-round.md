# The Behavioral Round

## Motivation

A design round shows how you reason about a system that does not exist. It
cannot show what you do when a real team disagrees, a project is failing, or
the mistake is yours. The behavioral round asks for that evidence, on the
assumption that past conduct in comparable situations is the best available
guide to future conduct.

Candidates often treat it as the round that needs no preparation, because
they lived the events. Then they tell the story in the order it happened,
spend most of the time on context, and never reach the decision that was
theirs. The interviewer cannot credit judgment they did not hear.

## Intuition

The interviewer is taking a sample, not reading your biography. In the time
available they hear a handful of stories and must infer from them how you
will act in situations nobody has described yet. A good story is one that
supports that inference: it shows a choice, why you made it, and what it
changed.

## Deep explanation

### What a question is asking for

The wording of a question matters less than the trait behind it.

| Question | Evidence sought |
|---|---|
| "Tell me about a conflict." | Whether you can disagree and keep working together |
| "A project that failed." | Whether you see your own part and change behavior |
| "An ambiguous problem." | Whether you can frame work nobody has defined |
| "You influenced another team." | Whether you move people who do not report to you |
| "You helped someone grow." | Whether others get better because of you |

Answer the trait. If the wording is unfamiliar, work out which row it
belongs to, and ask if you cannot tell.

### Choosing stories

The story bank in [Staff vs. Senior Interviews](01-staff-vs-senior.md) lists
the situations to cover. Choosing which real events fill it takes more care,
because the project you are proudest of is often not the one that shows the
most. Judge each candidate story on four questions.

- **Was there a real choice?** If any competent engineer would have done the
  same, it shows execution rather than judgment.
- **Was the choice yours?** You need not have had the final say, but you must
  be able to say what would have gone differently without you.
- **How far did it reach?** Prefer consequences that crossed a team boundary
  or outlasted the project.
- **Can you go three questions deep?** A story you only watched collapses at
  the second "why".

<a id="fig-story-selection"></a>
**Figure 11.8.1: a story earns its place by surviving each test**

```mermaid
flowchart TD
    E["Candidate event"] --> C{"Was there a real choice?"}
    C -->|"no"| X["Leave it out"]
    C -->|"yes"| Y{"Can you name your own part?"}
    Y -->|"no"| X
    Y -->|"yes"| D{"Can you defend it in detail?"}
    D -->|"no"| R["Reconstruct the facts first"]
    D -->|"yes"| B["Add to the bank"]
    R --> D
```

Then check the bank as a whole. Lay the stories against the traits above:
each trait needs a first choice and a backup, and one story may serve two
traits but should be told only once in a loop. Several interviewers may
compare notes, and five accounts of one project read as one project.

Prefer recent work. An old story is fine if it is clearly your best evidence,
but a bank made entirely of old ones raises the question of what happened
since.

### Telling one

Lead with a one-sentence summary, so the interviewer knows what to listen
for and can redirect you early: "I stopped a rewrite we had already funded
and moved the team to an incremental migration."

Then spend the time where the evidence is. Context gets only what is needed
to understand why the problem was hard. Most of the answer belongs to the
decision: the options, what you knew at the time, who saw it differently, and
why you chose as you did. End with the result and what you would change.

### Showing scope and influence

Stating that a project was large shows nothing about your part in it. Scope
becomes visible through specifics:

- Who had to change what they were doing, and why they agreed.
- What you did before the meeting: who you asked, what you prototyped, what
  you conceded (chapter 3).
- What stayed in place after you moved on: an interface, a standard, a person
  who now leads the area.

Compare two answers to "How did you influence another team?"

> **Weak:** "I led the logging standardization. There was some pushback, but
> I explained the benefits and everyone adopted it."

> **Stronger:** "The payments team refused, since the change meant work for
> them and no gain. I read their last incidents and found that two had taken
> hours because requests could not be traced across services. I proposed
> starting with that one path, wrote the library change myself, and let them
> judge the result. They adopted the rest on their own schedule."

The second is illustrative, not a script. It names the objection, the other
team's interest, the concession and the mechanism, and each invites a
follow-up that a real participant can answer.

### Answering about failure

This question tests whether your behavior changes. Pick a failure with real
cost in which your own decision was part of the cause. A disguised success
("I cared too much about quality") avoids the question, and so does a failure
that was entirely someone else's.

Explain why the decision looked reasonable at the time, which is the same
discipline as a blameless postmortem (chapter 6). Then name the specific
thing you now do differently, and give an instance where you did it. A lesson
with no later use is only an intention.

<a id="fig-failure-story"></a>
**Figure 11.8.2: a failure story is complete only when the lesson has been used**

```mermaid
flowchart LR
    D["Your decision"] --> W["Why it looked right"] --> I["Impact"] --> R["What you did to repair it"] --> P["What you do now"] --> E["A later case"]
```

Choose a failure you have finished thinking about. If telling it turns into
a defense of yourself or an attack on a colleague, pick another.

### Follow-ups and gaps

Follow-ups are where the assessment happens. They separate what you did from
what you witnessed, so answer the question asked rather than returning to the
prepared telling. If you do not remember a number, say so and give the order
of magnitude you can defend. If you have no story for a question, say so,
offer the nearest one and name the difference. Inventing one is a poor bet:
detailed follow-ups tend to expose it, and it then puts your other stories in
doubt.

Leave out what you should not share. Describing a former employer's
confidential details in order to impress tells the interviewer how you will
treat theirs. Change names and round figures; the reasoning survives.

Finally, use your own questions. Asking how technical disagreements are
settled, or what the last Staff engineer to join spent their first months
on, tells you whether the role exists as described.

## Tradeoffs

| Choice | Gains | Costs |
|---|---|---|
| Few stories, well prepared | Depth under follow-up | Repetition across rounds |
| Many stories | A fit for most questions | Thin recall of each |
| A large, shared project | Visible reach | Your part is harder to isolate |
| A small project you drove | Clear ownership | May not show Staff scope |
| A serious failure | Candid and memorable | Needs evidence of recovery |

## When you would NOT tell a prepared story

A question about how you would handle a hypothetical asks for your reasoning
now. Answer it directly, state your assumptions, and offer a real example
afterwards if one fits. Forcing a rehearsed story onto a different question
suggests you did not listen.

## Common Interview Questions

- "Tell me about a time you disagreed with a decision."
- "Describe a project that failed. What was your part?"
- "Tell me about a time you changed something beyond your team."
- "What is the hardest feedback you have received?"
- "Who have you helped grow, and how?"

## Staff-level Follow-ups

- "What did the people who disagreed with you have right?"
- "Which option did you reject, and when would it have been better?"
- "How do you know the result was due to your change?"
- "Give me another time you applied that lesson."
- "What did you stop doing in order to take this on?"

## Common Mistakes

- Most of the answer spent on background.
- "We" throughout, so your part cannot be found.
- The same project for every question.
- A result with no way to tell whether it was good.
- Continuing past the point the interviewer wanted to probe.

## Red Flags

- Every conflict ends with the other person being wrong.
- No failure with any real cost.
- Details that change between tellings.
- Influence that consists of escalating until someone ordered it.

## Key Takeaways

- Prepare evidence of judgment, not a history.
- Choose stories for the decision in them, then check coverage of the traits.
- Show scope through who changed what, and why they did.
- A failure story needs a changed behavior and an instance of it.
