# System Design Practice Problems

Five progressive problems, Level 1→3, in the two flavors the evidence in
`06-system-design-fundamentals.md` supports: a generic consumer-product
prompt (their own stated example was "design something like DEV.to") and
betting/iGaming-domain prompts (their actual business). Unlike
`05-mock-interview-playbook.md`, this file is meant to be read and
self-worked — the phased reveals aren't hidden.

For each: work the phases **in order**, out loud, timing yourself once
you've done problem 1 untimed. Use the top-down structure from
`06-system-design-fundamentals.md` (clarify → estimate → API → high-level
architecture → data model → deep dive → failure/scale/observability →
wrap-up) as your default agenda for every one of these, even though each
problem below only calls out the phase-specific twist, not the full
agenda every time.

After each problem, self-review against: did I state non-goals? Did I use
a real number before proposing a cache/shard? Did I separate
system-of-record from derived data? Did I name an idempotency story
anywhere money/state-mutation was involved? Did I name what I'm unsure
about instead of bluffing?

---

## Problem 1 (Level 1) — URL shortener

Warm-up. Low domain complexity, so you can focus purely on running the
top-down structure cleanly before adding domain judgment on top.

**Phase 1 — Core.** "Design a service that takes a long URL and returns a
short one; visiting the short one redirects to the long one." Do the full
top-down pass: requirements, estimate (assume 100M new URLs/month, 100:1
read:write), API, architecture, data model.

**Phase 2 — New requirement.** Custom aliases ("make my short link
`/promo`") are now supported, and must not collide with an
auto-generated one. What changes in your data model / write path?

**Phase 3 — Edge case.** Someone submits the same long URL twice — same
short link both times, or two different ones? Pick one and justify; what
does it cost you either way?

**Phase 4 — Scale.** You're now at 10B stored URLs, 50K redirects/sec at
peak. What's the bottleneck and what do you do about it? (Expect this to
be a caching + read-replica conversation, not a sharding-first
conversation — justify why.)

**Phase 5 — Review.** Where's the weakest part of your design, and what
would you change with another hour?

---

## Problem 2 (Level 2) — Live odds board

Company-relevant. This is the highest-value problem in this file — closest
to their actual domain and their explicitly named evaluated areas (data
modeling, scaling, frontend considerations).

**Phase 1 — Core.** "Design a system that shows users live, continuously
updating betting odds for in-progress sporting events." Full top-down
pass. Pay particular attention to: push vs. poll for the client (the
"frontend considerations" area they explicitly named), and the
event-driven odds-update path (module 6 in the fundamentals file).

**Phase 2 — New requirement.** A user must be able to actually **place a
bet at the odds currently shown**. This is a second, related but distinct
subsystem from "display odds" — design the placement path, including what
happens if the odds moved between the user seeing them and the bet
request arriving (accept at old odds? reject? offer new odds?). State and
justify your choice.

**Phase 3 — Edge case.** The same user submits the same bet placement
request twice in under a second (double-tap, or client retry after a
timeout). Walk through exactly what your system does, end to end.

**Phase 4 — Scale.** A major match (World Cup final) drives 50x normal
concurrent viewers and odds updating every 1–2 seconds instead of every
30. What's the first thing that breaks, and what do you change? (Expect a
fan-out/pub-sub conversation, informed by the back-of-envelope module.)

**Phase 5 — Review.** Which of your two subsystems (display vs.
placement) has the stricter consistency requirement, and does your
architecture actually reflect that difference, or did you accidentally
apply one consistency model to both?

---

## Problem 3 (Level 2) — Promotions notification fan-out

Async/queue-heavy, good for exercising Kafka-shaped vocabulary
specifically.

**Phase 1 — Core.** "Design a system that sends a promotional notification
(push notification + in-app banner) to a targeted segment of users — e.g.
'users who bet on football in the last 30 days' — when marketing triggers
a campaign." Full top-down pass, including how the target segment is
computed/stored and how delivery is triggered.

**Phase 2 — New requirement.** Campaigns must support **rate limiting per
user** (no more than 1 promo notification per user per day, across all
campaigns that might target them simultaneously). What component owns
this check, and where does it sit relative to the fan-out?

**Phase 3 — Edge case.** A campaign targets 20M users. The push
notification provider (APNs/FCM-equivalent) starts returning errors for
5% of requests. What does your system do with the failed 5%? (Dead-letter,
retry-with-backoff, or drop — justify against the cost of over-retrying a
notification vs. the cost above for a bet.)

**Phase 4 — Scale.** Marketing wants to trigger 10 campaigns simultaneously
during a major event, each targeting 5–20M users, all within a 5-minute
send window. What's the bottleneck?

**Phase 5 — Review.** Contrast this system's failure-handling philosophy
with Problem 2's bet-placement failure handling (module 9's "queue is fine
for notifications, wrong for bets" point) — say it back in your own words
grounded in what you actually designed here.

---

## Problem 4 (Level 3) — Content platform ("design something like DEV.to")

This mirrors Superbet's own stated example prompt as closely as evidence
allows without assuming it'll be reused verbatim. Treat it as the
highest-fidelity rehearsal for "a recognizable consumer product," even
though it's not betting-domain.

**Phase 1 — Core.** "Design a platform where users can publish articles,
other users can read them, follow authors, and see a personalized feed of
recent articles from people they follow." Full top-down pass. This prompt
is intentionally broader than problems 1–3 — practice **scoping down**
explicitly (state non-goals: e.g. "I'll treat rich-text rendering,
comment moderation, and search as out of scope unless you want to go
there") rather than trying to design everything named.

**Phase 2 — New requirement.** Add **comments and reactions** (like/
reaction counts) on articles, and require that reaction counts shown on
the feed be reasonably fresh (a few seconds of staleness is fine) without
hitting the primary datastore on every feed render.

**Phase 3 — Edge case.** An author with 500K followers publishes a new
article. How does it show up in 500K people's feeds — fan-out-on-write
(push the article into every follower's feed store at publish time) or
fan-out-on-read (compute the feed at request time from who they follow)?
Justify against this specific number, and note what changes for a normal
author with 50 followers (this is the classic celebrity/hot-key problem —
name it as such if you recognize it).

**Phase 4 — Scale.** 50M monthly active users, 5M daily feed views. What's
your caching strategy for the feed specifically, and how does it interact
with your Phase 3 answer?

**Phase 5 — Review.** The prompt explicitly said "frontend considerations"
matter to this interviewer's evaluation elsewhere — what did you actually
say about how the client consumes this (pagination of the feed,
optimistic UI on posting a comment, etc.)? If nothing, that's your gap to
close before the real interview.

---

## Problem 5 (Level 3) — Bet settlement & ledger

The correctness-heaviest problem here — real-money system-of-record
design, closest to what a senior backend engineer at a betting company
actually owns day to day.

**Phase 1 — Core.** "Design the system that settles bets once a sporting
event ends — determining which bets won/lost and crediting/debiting user
balances accordingly." Full top-down pass. Push hard on the data model
phase specifically: how do you represent a bet's lifecycle (placed →
in-play → settled), and what does the ledger/balance model look like (a
mutable `balance` field, or an append-only ledger of transactions you sum?
justify).

**Phase 2 — New requirement.** Settlement must be **auditable** — for any
user balance at any point in time, an operator must be able to reconstruct
exactly which transactions produced it, for regulatory/dispute reasons.
Does this change your Phase 1 data model choice? (If you picked a mutable
balance field in Phase 1, this phase should make you reconsider it — if
you already picked an append-only ledger, explain why it already satisfies
this.)

**Phase 3 — Edge case.** The settlement process crashes/restarts halfway
through settling a batch of 10,000 bets for a finished match. How do you
know which ones were already settled, and how do you avoid double-crediting
or missing any? (This is idempotency + at-least-once processing, applied
to a batch job instead of a live API call — same underlying principle as
module 3/6/9 in the fundamentals file, different setting.)

**Phase 4 — Scale.** 200 matches finish within the same 10-minute window
on a Saturday, each triggering settlement for 50K–500K bets. What's your
processing architecture (batch job, streaming, per-bet event-driven), and
how do you avoid settlement lag becoming visibly bad to users waiting on
their payout?

**Phase 5 — Review.** Of everything in this file, this problem has the
least tolerance for "eventually correct" — did your design actually treat
money with that seriousness throughout, or did convenience (e.g. "we'll
just recompute the balance periodically") creep in anywhere? Find it if
so.
