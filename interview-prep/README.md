# Preparing for a Specific Company's Interview Process

The rest of this handbook builds the underlying knowledge — distributed
systems, databases, system design, cloud, Kubernetes. This page is about the
other half of interview prep: finding out how a *specific* company actually
runs its process, and closing the gap between what you know and what that
company will ask.

Company-specific prep folders (interviewer names, real questions you were
asked, notes from your own debriefs) are intentionally **not** committed to
this repository — that material is often under NDA, tied to a specific
recruiting cycle, and stale within a year. Keep it locally, next to this
file, and let it stay untracked (see `.gitignore`).

## 1. Find out what the process actually looks like

Before you study, find out what you're studying *for*. Company processes
vary widely: number of rounds, whether there's a take-home, whether system
design is judged by a bar-raiser, whether there's a "values" or culture
round with veto power over an otherwise-strong technical performance.

- **Glassdoor** ([glassdoor.com](https://www.glassdoor.com)) — search
  "[Company] interview questions" or "[Company] interview experience"
  filtered by the role/level you're applying for. Useful for:
  - The shape of the loop (how many rounds, phone screen vs. onsite,
    typical duration).
  - Recently-reported questions — treat these as *examples of the style*
    the company favors, not a guaranteed question bank; questions rotate.
  - Candidate sentiment on specific rounds (e.g. "the system design round
    is unusually deep on data modeling").
  - Read the most recent reviews first — old ones drift out of date as
    companies rework their loops.

- **PracHub** ([prachub.com/questions](https://prachub.com/questions)) —
  a crowdsourced bank of real interview questions tagged by company and
  role. Useful for:
  - Pulling a filtered list of questions specific to the company and level
    you're targeting, rather than generic practice problems.
  - Cross-checking a question you were asked against how other candidates
    approached it, without relying on a single Glassdoor anecdote.
  - Building a shortlist of 10-20 likely questions to actually rehearse
    out loud, rather than passively reading through everything on offer.

- **The recruiter** — ask directly. Recruiters will usually tell you the
  round structure, who you're meeting, and what each round evaluates, if
  you ask before the loop starts. This is the most reliable source and
  costs nothing.

- **People who've interviewed there** — a five-minute conversation with
  someone who went through the loop in the last 6-12 months is worth more
  than an hour of scattered reviews, because they can tell you what
  *actually* mattered versus what was on paper.

## 2. Turn research into a study plan

Once you know the shape of the loop:

1. **List the round types** (e.g. coding, system design, behavioral,
   architecture review, take-home) and map each one to the relevant
   section of this handbook.
2. **Pull 10-20 real or reported questions** from Glassdoor/PracHub for
   the specific role and level, not the company in general — a Staff
   loop and a Senior loop at the same company can differ substantially.
3. **Identify the company's known technical stack and scale** (their
   engineering blog, published papers, conference talks) and skim the
   handbook chapters that map to it before the interview — e.g. if the
   company is known for a Kafka-heavy architecture, review
   [`02-messaging/02-kafka-internals.md`](../02-messaging/02-kafka-internals.md)
   the week before.
4. **Rehearse out loud**, not just in your head — for system design and
   behavioral rounds especially, the failure mode is usually
   communication, not knowledge.
5. **Debrief immediately after each round** while it's fresh: what was
   asked, what threw you off, what you'd do differently. Keep these notes
   locally (not in this repo) and revisit them before the next round.

## 3. A note on using question banks responsibly

Recently-reported questions are a signal about a company's *style and
depth*, not a script to memorize verbatim. Interviewers vary the specifics
round to round, and a candidate who can only reproduce a memorized answer
is easy to catch with a small twist on the question. Use Glassdoor and
PracHub to calibrate difficulty and identify blind spots, then make sure
you actually understand the underlying material — which is what the rest
of this handbook is for.
