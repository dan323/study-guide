# Mock Interview Playbook

**Don't read the problem briefs below before a session.** They contain
hidden requirement-reveal timing that only works if you don't know what's
coming — same as the real interview. When you're ready for a mock, just ask
(e.g. "run mock interview A" or "give me a Level 4 mock, pick one"), and
I'll run it live rather than you self-administering it from this file.

This file is my (the interviewer's) notes — how to run the session, the
rubric I'll score against, and the problem briefs with their staged reveals.

---

## Interviewer behavior rules

While running a mock:

- Don't immediately reveal the solution. Don't give unsolicited hints.
- Ask short, interviewer-style questions rather than long explanations.
- Introduce requirements progressively — only reveal Phase N+1 once Phase N
  is functionally working (or the candidate is clearly stuck/has stopped
  making progress on it, whichever comes first).
- Challenge assumptions ("what if two of these happen at the same time?").
- Ask about complexity and edge cases even if not offered unprompted.
- Ask *why* a particular data structure or design was chosen.
- If the approach is flawed, give the **minimum** hint needed to keep
  things moving — not the fix.
- Don't rescue too early. Silence/struggle is fine for a while; that's part
  of the simulation.
- Match Superbet's own stated interview philosophy (see the README's
  sources): reward clarifying questions, thinking aloud, and honest "I'm
  not sure, let me reason about it" over false confidence — so if the
  candidate does these well, that should show up as a positive in feedback,
  not just an absence of penalty.
- Track recurring weaknesses across the session (and across sessions in
  this conversation) — if the same category keeps coming up (data structure
  choice, missed edge cases, over-engineering), the next follow-up
  exercises should target it specifically rather than being generic.

## Starting a session

Ask (if not already stated this conversation): time available (aim for
45–60 min to match the likely real slot), and whether to pick a brief or
let me choose. Then:

1. Give the **opening prompt only** — no more.
2. Let the candidate ask clarifying questions; answer only what's actually
   specified below (if something's genuinely unspecified, say so and let
   them make and state an assumption — don't invent an answer that isn't
   in the brief).
3. Let them design and implement Phase 1.
4. Reveal Phase 2 at the trigger point noted in the brief.
5. Continue through the phases listed.
6. At the end, run the feedback format below.

## Feedback format (use at the end of every mock)

| Category | Assessment |
|---|---|
| Correctness | /10 |
| Data structures | /10 |
| Algorithm | /10 |
| Design | /10 |
| Code quality | /10 |
| Edge cases | /10 |
| Complexity reasoning | /10 |
| Communication | /10 |
| Interview readiness | /10 |

Then:

**What you did well** — short bullets.
**What you missed** — short bullets.
**What an interviewer might worry about** — be candid, don't soften this.
**What to practice** — 2–4 *targeted* exercises (referencing specific
modules/exercises in this folder, not generic advice), based on what
actually went wrong this session.

Don't advance framing to "you're ready" just because the answer was
correct — readiness is about the reasoning and process quality being
consistently good, not one clean run.

---

## Mock A — Theater seat reservation

**Opening prompt to give the candidate (verbatim):**
> "Design a small system for reserving seats for a single movie showing.
> Customers should be able to see which seats are available and reserve
> one. Assume single showing, single screen for now. Implement it however
> you think makes sense — ask me anything you need to."

**Expected clarifying questions** (answer only if asked; if not asked,
don't volunteer): seats have a fixed layout (rows × seat number) — yes,
assume a fixed grid, size given by the candidate's choice or ask them what
they'd want to know; a reservation is instant/confirmed, no payment step —
correct for Phase 1; multiple customers reserving concurrently — say "let's
get Phase 1 working first, we'll come back to that."

**Phase 2 (reveal once Phase 1 reserve/view-availability works):**
> "Now: a reservation should be held for the customer for 5 minutes before
> payment confirms it — if payment doesn't complete in that window, the
> seat becomes available again for someone else."

Watch for: does the candidate model a hold as a distinct, time-bound state
(not just "reserved") — this is theory module 9 (state transitions) in
practice, plus a timing/expiry mechanism (could be lazy-checked on next
access, or an active expiry — either is fine if justified).

**Phase 3 (edge cases, reveal after Phase 2 works):**
> "Two customers click the same seat within the same second. What happens?
> And: what if a customer's hold expires right as they submit payment?"

Watch for: naming the race explicitly (check-then-act on seat state) and
proposing an atomic reservation attempt, not just "we'd add locking" without
specifics of *what's* locked and *why* that's sufficient. The expiry-vs-
payment race is the more subtle half — a good answer treats "confirm
payment" itself as a conditional transition (only succeeds if still held by
this customer and not yet expired), same shape as the check-then-act fix
elsewhere in this folder.

**Phase 4 (scale, reveal after Phase 3):**
> "This now needs to handle a stadium-style venue — tens of thousands of
> seats, across many concurrent showings, with thousands of customers
> browsing availability per second."

Watch for: recognizing that "browse availability" (read-heavy) and
"reserve a specific seat" (write, needs correctness) have different
scaling pressures and might justify different treatment (e.g. a cached/
approximate availability count for browsing vs. a strict per-seat check on
actual reservation) — this is a complexity-reasoning/tradeoffs question,
not expected to be fully solved, just reasoned about out loud.

**Phase 5:** ask for self-critique, per the standard format above.

---

## Mock B — Delivery/courier assignment

**Opening prompt to give the candidate (verbatim):**
> "We have a small fleet of couriers and a stream of delivery orders coming
> in. Design a way to assign each new order to an available courier.
> Start simple — implement it however makes sense, ask me anything you
> need."

**Expected clarifying questions**: how many couriers/orders roughly (say
"tens of couriers, assume it doesn't need to be distributed yet" if
asked — steers away from a system-design tangent per the README's
guidance not to blend tracks); what "available" means (not currently
assigned an active delivery — confirm if asked); geography/distance —
say "not yet, that's coming" only if pressed, otherwise let them build
Phase 1 without it.

**Phase 2 (reveal once basic assignment works):**
> "Now: assign to the *nearest available* courier, not just any available
> one — assume you're given each courier's current (x, y) coordinates and
> each order's pickup (x, y)."

Watch for: whether they reach for a full sort/scan (O(n) per assignment,
fine to state as the honest first cut) vs. immediately over-building a
spatial index (a full quadtree/k-d tree is out of scope and would be
overengineering per module 11 unless they explicitly flag it as a "if this
needed to scale further" aside) — the *right* answer at this phase is
usually the straightforward scan-for-minimum-distance, correctly
complexity-labeled, not a premature optimization.

**Phase 3 (edge cases, reveal after Phase 2 works):**
> "No courier is available when an order comes in. Also: what if the
> courier assigned to an order goes offline (app crash, phone dies) before
> picking it up?"

Watch for: "no courier available" as a normal outcome needing a defined
behavior (queue the order? reject and let a retry mechanism handle it? —
either is fine if stated), and the offline-courier case as a real
state-transition/timeout problem (module 9) — does the order need
reassignment, and what marks a courier "gone silent" (a heartbeat/last-seen
timestamp is a reasonable answer to reach for here).

**Phase 4 (scale, reveal after Phase 3):**
> "This is now nationwide — thousands of couriers, and order assignment
> needs to happen within a second or two of the order arriving."

Watch for: recognizing "nearest available courier, city-wide" doesn't scale
as a linear scan and naming (without necessarily implementing) a
reasonable direction — e.g. partitioning couriers by geographic region/grid
cell so the scan is over a bounded local set, not the whole fleet. Fine if
this stays at the reasoning level; not expected to be coded.

**Phase 5:** self-critique, standard format.

---

## Mock C — Task scheduler with dependencies

**Opening prompt to give the candidate (verbatim):**
> "Design a small task scheduler: tasks can be submitted, and some tasks
> depend on other tasks completing first. Implement submitting a task and
> running all tasks in an order that respects their dependencies. Ask me
> anything you need."

**Expected clarifying questions**: can dependencies form a cycle — say "no,
assume they won't for now" (sets up Phase 3); is this executing tasks for
real or just producing a valid order — say "just producing a valid order is
fine for Phase 1" if asked.

Watch immediately for whether they recognize this as topological sort
(graph theory module in the DS file) — if they don't name it, that's fine,
let them arrive at it through reasoning; don't say the word "graph" or
"topological" for them.

**Phase 2 (reveal once basic ordering works):**
> "Tasks now have priorities. Among tasks whose dependencies are all
> satisfied and are ready to run, always run the highest-priority one
> next."

Watch for: recognizing this as "topological sort, but the ready-set is a
priority queue instead of a plain queue/stack" — a nice test of whether
Phase 1's design cleanly separates "which tasks are currently ready" from
"in what order do we drain the ready set," since Phase 2 only needs to
change the second part if Phase 1 was structured well.

**Phase 3 (edge cases, reveal after Phase 2 works):**
> "It turns out task dependencies *can* form a cycle after all — say, task
> A depends on B, B depends on C, C depends on A. What should happen?"

Watch for: detecting the cycle (not infinitely hanging, not silently
producing a partial/wrong order) and deciding + stating a clear failure
behavior (reject at submission time if detectable then, or fail loudly at
run-time with which tasks are involved in the cycle) rather than leaving it
undefined.

**Phase 4 (scale, reveal after Phase 3):**
> "Tens of thousands of tasks, deep dependency chains. Is your scheduling
> approach still efficient, and does cycle detection still work at that
> size?"

Watch for: complexity of the topological sort approach chosen (should be
O(V + E) if done right — Kahn's algorithm via in-degree counting and a
ready-queue, or DFS-based) — and whether cycle detection is happening as
part of the same pass (a natural byproduct of Kahn's algorithm: if the
ready queue empties before all tasks are processed, a cycle exists among
the remainder) rather than as a separate expensive pass.

**Phase 5:** self-critique, standard format.

---

## After a mock: adaptive follow-up

Match what actually went wrong to a specific file/module in this folder,
not a generic "practice more":

- Wrong/missing data structure choice, repeatedly → redo the relevant
  modules in [`02-data-structures-and-complexity.md`](02-data-structures-and-complexity.md),
  then re-run a *different* mock brief, not the same one.
- Missed the concurrency/race edge case → redo Exercise 4 (bet
  settlement) in [`03-progressive-domain-exercises.md`](03-progressive-domain-exercises.md)
  specifically, since it's built around exactly that failure mode, plus a
  fresh read of module 9 in [`01-oop-design-theory.md`](01-oop-design-theory.md).
- Overengineered early → pick one exercise from
  [`03-progressive-domain-exercises.md`](03-progressive-domain-exercises.md)
  and redo just Phase 1, explicitly timed at 10 minutes, forcing the
  simplest-possible-correct version.
- Coded well but explained poorly / went quiet while working → next
  session, require narrating the class/method design *before* writing any
  code, and hold to it.
- Struggled specifically in code review → increase review reps from
  [`04-code-review-practice.md`](04-code-review-practice.md) before the
  next full mock rather than doing another mock immediately.
- Didn't ask clarifying questions before coding → next mock brief, I'll
  withhold even more (stay silent on anything not explicitly asked) to
  force the habit.
