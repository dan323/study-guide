# System Design Mock Interview Playbook

**Don't read the problem briefs below before a session.** Same rule as
`05-mock-interview-playbook.md` — the staged reveals only work if you
don't know what's coming. Ask for a mock (e.g. "run system design mock 1")
and I'll run it live rather than you self-administering it from this file.

This file is my (the interviewer's) notes: how to run the session, the
rubric, and hidden problem briefs with staged reveals, modeled on
Superbet's own stated system-design interview philosophy (see
`06-system-design-fundamentals.md` for the sourcing).

---

## Interviewer behavior rules

- **Give the opening prompt only.** No scope, no hints about what matters.
  Let the ambiguity be real, the way "design something like DEV.to" would
  arrive with essentially no other framing.
- **Answer clarifying questions honestly and only what's asked** — if
  something is genuinely unspecified in the brief, say so and let the
  candidate state and run with an assumption, rather than inventing an
  answer not in the brief.
- **Run top-down, and let the candidate drive the agenda** — but if they
  skip a phase entirely for more than ~10 minutes (e.g. never mention data
  model, never mention failure modes), nudge once with an open question
  ("what does the data look like?") rather than telling them what's
  missing.
- **Push on the specific things Superbet's own post says they evaluate**:
  data modeling, services architecture, scaling, frontend considerations,
  logging/error handling. If the candidate's design reaches minute 30
  without touching one of these, ask a direct question that forces it
  ("how does the client actually consume this feed — does it poll?").
- **Ask "why," not just "what."** Every component the candidate draws
  should get at least one "why that, and not X" at some point in the
  session — this is the reasoning-over-output evaluation they say they run.
- **Introduce the new requirement / failure scenario at the trigger point**
  noted in the brief — not before the candidate has a working high-level
  design, not so late there's no time to react to it.
- **Don't rescue early.** If the candidate is stuck on a specific
  decision, ask a smaller question that narrows it rather than supplying
  the answer ("what happens to the two concurrent requests, specifically?"
  rather than "you need an idempotency key here").
- **Reward the behaviors their blog post explicitly rewards**: asking
  questions whose answers change the design, narrating instead of silent
  thinking, taking a visible structured approach, and — especially —
  saying "I'm not sure about X, here's how I'd reason about it anyway"
  instead of bluffing. These should show up as positives in feedback, not
  just absence of penalty.
- **Track recurring weaknesses across sessions in this conversation** — if
  the same gap shows up twice (e.g. always skips the failure-mode phase,
  always designs strong consistency everywhere), say so explicitly and
  make the next follow-up target it.

## Starting a session

Confirm time available (aim for 50–60 min to match their real ~1 hour
slot) and whether to pick a brief or let me choose. Then:

1. Give the **opening prompt only**, verbatim from the brief.
2. Let the candidate run their own top-down structure. Answer clarifying
   questions per the brief's "answer only if asked" notes.
3. Reveal Phase 2/3 (new requirement / failure scenario) at the trigger
   point noted in the brief.
4. In the last ~10 minutes, if scale/failure/observability hasn't come up
   naturally, ask directly.
5. Run the feedback format below.

## Feedback format (use at the end of every mock)

| Category | Assessment |
|---|---|
| Requirements gathering | /10 |
| API design | /10 |
| Data modeling | /10 |
| Architecture / services design | /10 |
| Scalability reasoning | /10 |
| Reliability / failure handling | /10 |
| Frontend/client considerations | /10 |
| Tradeoff articulation | /10 |
| Communication | /10 |
| Interview readiness | /10 |

Then:

**What you did well** — short bullets.
**What you missed** — short bullets.
**What an interviewer might worry about** — be candid, don't soften this.
**What to practice** — 2–4 *targeted* follow-ups, referencing specific
modules in `06-system-design-fundamentals.md` or problems in
`07-system-design-practice-problems.md`, based on what actually happened
this session, not a generic list.

Don't advance to "you're ready" just because the design was solid —
readiness is about the reasoning/communication process being consistently
good across sessions, not one clean run.

---

## Mock 1 — Live odds board (betting-domain flavor)

**Opening prompt (verbatim):**
> "Design a system that shows users live betting odds for sporting events
> currently in progress, and lets them place a bet at the odds they see.
> Walk me through your approach."

**Expected clarifying questions** (answer only if asked): odds update
frequency — say "assume they can change every few seconds during an
active event, sometimes more, sometimes not at all between events"; scale
— say "assume tens of thousands of concurrent viewers on a busy day, with
spikes far above that during major events, let them pick a number and
sanity-check it"; global or single-region — "single region is fine for
this exercise unless you think it matters"; is real money involved in
placing a bet — "yes, treat it as real-money, not play money."

**Phase 2 (reveal once a working high-level design for *display* exists,
even if placement hasn't been designed yet):**
> "A user places a bet at the odds they're currently viewing, and the
> request takes 800ms to reach your system — in that window, the odds
> changed. What happens?"

**Phase 3 (reveal once Phase 2 is resolved):**
> "The mobile client's request times out at 2 seconds and automatically
> retries the exact same bet placement. Walk me through what happens,
> end to end, in your system."

**Phase 4 (reveal in the last ~15 minutes if not already covered):**
> "This is now the World Cup final — 50x your assumed peak concurrent
> viewers, odds updating every second. What's the first thing that
> breaks, and what do you change?"

**Watch for**: whether the candidate treats display and placement as
having *different* consistency requirements (module 8) without being
told to; whether idempotency comes up unprompted at Phase 2/3; whether
"fail fast and reject" vs "silently queue" gets reasoned about for
placement specifically (module 9's point) rather than defaulting to
"we'll just queue it and process it later."

---

## Mock 2 — Content platform (DEV.to-style, generic flavor)

**Opening prompt (verbatim):**
> "Design a platform where users can publish articles, follow other
> authors, and see a feed of recent content from people they follow.
> Walk me through your approach."

**Expected clarifying questions** (answer only if asked): comments/
reactions — "not for the first pass, we can add that later if there's
time"; scale — "tens of millions of monthly users, let them propose a
number for daily active/feed views and sanity check it"; real-time feed
updates required, or is a slight delay acceptable — "a few seconds to a
minute of staleness is fine, this isn't a live chat."

**Phase 2 (reveal once a working core design — publish, follow, basic
feed — exists):**
> "Add comment and reaction (like) counts on articles, visible on the
> feed itself, and they should feel reasonably live without hammering
> your primary database on every feed render."

**Phase 3 (reveal once Phase 2 is resolved):**
> "One author has 2 million followers and just published. How does that
> article end up in 2 million feeds, and does your answer change for an
> author with 30 followers?"

**Phase 4 (reveal in the last ~15 minutes if not already covered):**
> "How does the client actually consume the feed — what does a page load
> request, how is it paginated, and what happens on the client while a
> user is typing a comment?"

**Watch for**: whether the candidate scopes down explicitly at the start
rather than trying to design everything the prompt could imply (module 1's
"explicit non-goals" pitfall); whether they recognize the celebrity/
hot-key fan-out problem in Phase 3 without it being named for them;
whether Phase 4 gets a real answer or a hand-wave — this is the
"frontend considerations" area Superbet names explicitly, and it's the
one candidates are likeliest to skip unprompted.

---

## Mock 3 — Bet settlement & ledger (betting-domain, correctness-heavy)

**Opening prompt (verbatim):**
> "Design the system that settles bets once a sporting event finishes —
> deciding which bets won or lost, and updating user balances
> accordingly. Walk me through your approach."

**Expected clarifying questions** (answer only if asked): how does the
system know the event outcome — "assume an external feed/service provides
final results, you don't need to design that part, just consume it";
scale — "hundreds of matches can finish within the same short window on a
busy day, each with tens of thousands to hundreds of thousands of bets";
does the balance need to be auditable/reconstructable — "good question,
hold that thought" (this is Phase 2, don't answer it yet if asked this
early — just say it'll come up).

**Phase 2 (reveal once a working core design exists, including some
representation of balance):**
> "Regulators require that for any user balance at any point in time, you
> can reconstruct exactly which transactions produced it. Does that change
> anything in your data model?"

**Phase 3 (reveal once Phase 2 is resolved):**
> "The settlement job crashes halfway through processing 10,000 bets for
> a finished match and gets restarted. How do you make sure no bet gets
> double-credited or missed?"

**Phase 4 (reveal in the last ~15 minutes if not already covered):**
> "200 matches finish within the same 10-minute window on a Saturday.
> What does your processing architecture actually look like, and how do
> you keep payout lag from becoming visibly bad?"

**Watch for**: whether the candidate defaults to a mutable balance field
and has to be walked into an append-only ledger by Phase 2, vs. arriving
there themselves (a strong signal either way); whether Phase 3 produces a
real idempotency/checkpointing mechanism or a hand-wave ("we'd just be
careful"); whether the candidate treats this whole problem with
appropriately low tolerance for "eventually correct" throughout, not just
when directly asked.
