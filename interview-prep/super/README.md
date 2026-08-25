# Super.xyz (Superbet) — Senior Backend Engineer Interview Prep

**Coding round: 2026-08-24 — passed.** **System design round: Monday,
2026-08-31, ~1 hour.** This folder is built for that timeline — it's dense
on purpose. Language: **Java**. Role: **Senior Software Engineer,
Backend**.

This is company-specific prep, separate from the numbered handbook chapters
(`01-distributed-systems/` … `07-kubernetes/`). It leans on those chapters for
deep theory where relevant, and stays focused here on what the evidence below
says this loop actually tests: practical coding, OOP/domain design, changing
requirements, and code review — not LeetCode grinding.

## Evidence about the interview (and how confident to be in it)

Sourced 2026-08-19. Distinguishing direct candidate reports from general
assumptions, per the prep brief:

- **Direct candidate report (interviewdb.io, via Warren)** — a candidate
  interviewing for **Senior Software Engineer, Backend** at Superbet in
  **May 2026** described a coding exercise: "the proposal was about how to
  organize the code to handle the accesses and exits of cars to a parking
  [lot]," with evaluation focused on **how the candidate creates the
  classes**. This is a real-time/live class-design exercise, not a take-home.
  [Source](https://www.interviewdb.io/warren/company/superbet)
- **Direct candidate report (Glassdoor, referenced in prior research for this
  doc, June 2026, Split)** — a first-round technical interview consisting of
  **writing pseudocode and a code review**, described by the candidate as
  more pleasant than companies that require production-ready code without an
  IDE. This implies the bar is *reasoning and structure*, not syntax-perfect
  code typed cold.
- **Engineering-culture signal (Superbet Engineering blog, dev.to, by Daniel
  Emod Kovacs)** — on how Superbet runs system design interviews specifically,
  but the stated philosophy generalizes: they explicitly say they're "okay
  with you not giving a full solution" and are evaluating *problem
  comprehension, communication, systematic top-down reasoning, and humility*
  over a polished final answer. They describe deliberately aiming for "an
  open-ended discussion between tech enthusiasts" rather than gotcha
  adversarial testing.
  [Source](https://dev.to/superbet/7-tips-to-crush-your-next-system-design-interview-4cfe)
- **General signal, not a direct quote** — other aggregated reports mention
  data structures/algorithms, complexity analysis, and system design as a
  **separate stage**. Treat this as background, not a confirmed format.

**What this means for prep:** the parking-lot report and the
pseudocode-plus-code-review report are two *different* candidates/dates, which
is why this folder trains both as first-class tracks rather than betting on
one. Do not assume you'll get parking lot specifically — it won't be reused
verbatim if it's a known leaked exercise. Do assume: a small domain, live
class/data-structure design, and a strong chance of an explicit code-review
component, evaluated on reasoning quality more than final polish.

## Evidence about the system design interview (sourced 2026-08-25)

- **Superbet Engineering's own post** (dev.to, same source as above) states
  the round is **~1 hour**, presents a **named real product** ("design an
  application like DEV.to" is their own stated example), and evaluates
  **data modeling, services architecture, scaling, frontend
  considerations, and logging/error handling** — plus, explicitly, "the
  way you approach a technical problem and how well you reason about your
  decision making" over a polished final architecture. Their 7 tips:
  understand the problem before designing, treat clarifying questions as
  signal, take visible notes, use a diagramming tool (they name Draw.io —
  confirm what the actual interview platform offers), go top-down/breadth
  before depth, narrate continuously, and it's fine to say "I don't know
  that specific technology" and reason through it anyway.
  [Source](https://dev.to/superbet/7-tips-to-crush-your-next-system-design-interview-4cfe)
- **Aggregated candidate signal (2026, via search)** — the stack is
  reported as **Go, Erlang, Kafka, microservices**. Not confirmed as
  interview content, but useful color: lean on Kafka-shaped vocabulary
  (topics, partitions, consumer groups) for async design rather than
  generic "add a queue."
- **What this means for prep**: assume a recognizable product-shaped
  prompt (not an abstract "design a distributed cache"), assume you will
  not finish a fully detailed design in an hour, and assume the
  betting/iGaming domain concerns from the coding round (idempotency
  under retry, real-money correctness, odds changing concurrently with
  in-flight bets) are fair game here too, since it's their actual
  business even if the prompt itself is domain-neutral.

## Who Super/Superbet is

Superbet is a betting/iGaming company (sportsbook, casino). That domain shapes
the flavor of good examples: **real-money balances, bet placement/settlement,
odds that change concurrently with in-flight bets, promotions, and
idempotency under retries** are the kind of correctness concerns that read as
domain-aware here, the way currency/`DECIMAL` correctness read as domain-aware
at a T&E company. [`04-code-review-practice.md`](04-code-review-practice.md)
is themed this way on purpose.

## Files in this folder

| File | Covers |
|---|---|
| [`01-oop-design-theory.md`](01-oop-design-theory.md) | Compact modules: interfaces, encapsulation, composition vs inheritance, SRP, domain objects vs services, state transitions, validation, error handling, immutability, avoiding overengineering — each with a self-test |
| [`02-data-structures-and-complexity.md`](02-data-structures-and-complexity.md) | High-priority DS&A refresher, compact, tied to practical use rather than puzzle-solving, each with complexity + pitfalls + a micro-drill |
| [`03-progressive-domain-exercises.md`](03-progressive-domain-exercises.md) | Four multi-phase exercises (Level 1→3) in the parking-lot report's *style* — core functionality, then a new requirement, then edge cases, then scale/complexity, then self-review — in domains other than parking lot |
| [`04-code-review-practice.md`](04-code-review-practice.md) | Java snippets themed on the betting domain, with planted bugs of varying severity, rehearsing the pseudocode-and-review report |
| [`05-mock-interview-playbook.md`](05-mock-interview-playbook.md) | Interviewer notes for me to run live Level-4 **coding** mock interviews with you — **don't read the problem briefs in this file before a session**, just ask me to run one |
| [`06-system-design-fundamentals.md`](06-system-design-fundamentals.md) | System design track. Compact modules (requirements, estimation, API design, data modeling, caching, queues/events, partitioning, replication/consistency, reliability, scalability, observability) plus the top-down structure to run every time and a pre-interview cheat sheet |
| [`07-system-design-practice-problems.md`](07-system-design-practice-problems.md) | Five progressive system-design problems (URL shortener → live odds board → promo fan-out → content-platform → bet settlement), phased, meant to be self-worked (not hidden) |
| [`08-system-design-mock-playbook.md`](08-system-design-mock-playbook.md) | Interviewer notes for me to run live system-design mocks — **don't read the problem briefs in this file before a session**, just ask me to run one |
| [`09-solved-example-live-odds-board.md`](09-solved-example-live-odds-board.md) | Full self-worked solution to Problem 2 (live odds board + bet placement), all 5 phases, with mermaid architecture/sequence/ER diagrams and reasoning written out as if presenting to an interviewer — use as a reference for the level of explicitness expected, not something to memorize |

## Status and the plan through the system design round

Coding round (Mon 08/24): **passed.** System design round: **Monday
2026-08-31**, ~1 hour.

- ~~**Wed 08/19 → Sun 08/23:** coding-round prep (files 01–05).~~ **Done,
  passed.**
- **Tue 08/25 (today):** `06-system-design-fundamentals.md` modules 1–6
  (requirements → caching → queues/events), untimed, self-test each one
  out loud before reading the note.
- **Wed 08/26:** `06-system-design-fundamentals.md` modules 7–11
  (partitioning → observability) → Problem 1 (URL shortener) in
  `07-system-design-practice-problems.md`, untimed, to drill the top-down
  structure cleanly.
- **Thu 08/27:** Problem 2 (live odds board) in
  `07-system-design-practice-problems.md`, **50-minute timer**, all 5
  phases → self-review against the checklist at the top of that file.
- **Fri 08/28:** Problem 3 (promo fan-out) and Problem 5 (bet settlement)
  in `07-system-design-practice-problems.md`, 50-minute timer each.
- **Sat 08/29:** Ask me to run **Mock 1 (live odds board)** from
  `08-system-design-mock-playbook.md` — full session, timed to ~1 hour,
  minimal guidance. Get feedback against the rubric, then do targeted
  follow-ups on whatever it flags.
- **Sun 08/30:** Problem 4 (content platform / DEV.to-style) in
  `07-system-design-practice-problems.md` if not already strong on the
  "frontend considerations" area → Ask me to run **Mock 2 or Mock 3**
  from `08-system-design-mock-playbook.md`, whichever flavor (generic vs.
  betting-domain) tested weaker in Mock 1.
- **Mon 08/31, before the interview:** Skim only the "Quick pre-interview
  cheat sheet" at the end of `06-system-design-fundamentals.md`. Do not
  cram new material the morning of.

## Day-of checklist (coding round — for reference, already passed)

- **Clarify before coding.** Both reports suggest ambiguity is intentional
  (a parking lot spec that's deliberately underspecified, a code review with
  no stated scope). Ask 2–3 clarifying questions before writing a line —
  entities involved, what "done" means for this phase, expected scale.
- **Narrate your class design before writing it.** The parking-lot report
  specifically says they evaluate "how you create the classes" — say out
  loud what your entities/responsibilities are and why, before typing.
- **Expect the requirements to change mid-exercise.** Don't over-invest in
  an initial design that can't flex — but don't over-engineer for
  hypothetical future requirements either. [`01-oop-design-theory.md`](01-oop-design-theory.md)
  has a module specifically on this tension.
- **For code review: read fully, narrate intent, then use a checklist**
  (correctness → concurrency/atomicity → error handling → resource
  management → domain-specific correctness → naming/style last). Full
  framework in [`04-code-review-practice.md`](04-code-review-practice.md).
- **Say your complexity out loud unprompted** for anything involving a loop
  over a collection or a lookup — don't wait to be asked.

## Day-of checklist (system design round — Mon 2026-08-31)

- **Confirm the diagramming tool beforehand if possible.** Their post
  recommends Draw.io; find out what the actual call/platform offers
  (shared doc, whiteboard, screen-share of your own tool) so you're not
  improvising that on the spot.
- **Clarify with questions that would change your architecture**, not
  generic ones — see module 1 in `06-system-design-fundamentals.md`.
- **Go top-down, breadth before depth**, and say so explicitly if you're
  choosing to defer a detail ("I'll come back to X, let me name the other
  components first").
- **State a number before asserting "needs a cache" / "needs sharding."**
  Even a rough back-of-envelope estimate is what the evidence-based
  justification looks like.
- **Separate system-of-record (strict consistency) from derived/display
  data (can be stale)** — this single distinction, from module 4/5/8,
  resolves most consistency and caching questions cleanly.
- **Name an idempotency story unprompted** for anything non-idempotent,
  retriable, and money-touching.
- **Address the client/frontend side explicitly** — they name this as an
  evaluated area, and it's easy to forget in a backend-focused design.
- **End with what you're unsure about** rather than hand-waving past a gap
  — matches their stated preference for honesty over false confidence.
- **Have 1–2 questions ready for them** — e.g. "how do you handle odds
  changing on an already-placed-but-unsettled bet?" is a good one: it
  signals you're already thinking in their domain's hard problem.

## Sources

- [Superbet Interview Experiences — InterviewDB (Warren)](https://www.interviewdb.io/warren/company/superbet)
- [Superbet Interview Experience & Questions — Glassdoor](https://www.glassdoor.com/Interview/Superbet-Interview-Questions-E1448728.htm)
- [7 Tips to Crush Your Next System Design Interview — Superbet Engineering, dev.to](https://dev.to/superbet/7-tips-to-crush-your-next-system-design-interview-4cfe)
