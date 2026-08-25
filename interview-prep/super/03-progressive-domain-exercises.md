# Progressive Domain Exercises (Java)

Four exercises, each in the phase structure the parking-lot report implies:
core functionality → a new requirement that forces a redesign → edge cases →
scale/complexity → self-review. None of these is the reported parking-lot
problem itself — it's deliberately avoided so you're not just rehearsing a
memorized answer, but each is built to exercise the same muscles (class
design, evolving requirements, invariants).

**How to use these for real practice:** read only *one phase at a time*.
Implement it fully in Java before reading the next phase — that's the whole
point, since in the real interview you won't know what's coming either. Say
your class/method design out loud (or write it down) before coding. After
each phase, there's a **"what a strong solution addresses"** checklist —
check yourself against it before moving to the next phase, don't peek early.

Suggested pacing: Exercise 1 untimed (Day 1), Exercises 2–3 at 45 minutes
each including all 5 phases (Day 3), Exercise 4 held in reserve for a timed
mock or extra practice.

---

## Exercise 1 — Library lending system

### Phase 1 — Core functionality

> A small library needs to track books and let members borrow and return
> them. Implement: adding a book to the catalog, a member borrowing an
> available book, and a member returning a book. Design the classes you
> think are needed. Books are identified by an ISBN; the library may hold
> multiple physical copies of the same ISBN.

**What a strong solution addresses**
- Distinguishes the *title/ISBN* (a catalog entry) from a *physical copy*
  (the thing that's actually borrowed/returned) — collapsing these two is
  the single most common miss, and it's the one that Phase 2 below is
  designed to expose if you collapsed it.
- A copy has a state (available/borrowed at minimum) enforced through
  methods, not a public setter (module 2 & 9 in the theory file).
  `borrow()`/`return_()` guard against illegal transitions (can't borrow an
  already-borrowed copy).
- Some service/`Library` class orchestrates "find an available copy of this
  ISBN, borrow it" — this lookup is naturally a `Map<String ISBN, List<Copy>>`
  or similar, not a linear scan of every copy in the system.
- Decided (and can justify) what happens on borrowing an ISBN with zero
  available copies — exception vs. `Optional`/result type (module 10).

### Phase 2 — New requirement

> The library wants to support **holds**: a member can place a hold on an
> ISBN that's fully checked out, and when a copy is returned, it should
> automatically go to the member who's been waiting longest, not just sit
> available for anyone.

**What a strong solution addresses**
- Recognizes this needs an ordered, per-ISBN wait structure — a `Queue`/
  `Deque` per ISBN (FIFO — module 4 in the DS file) is the natural fit, not
  a `List` scanned for "oldest hold" each time.
- Doesn't rebuild the whole borrowing model from scratch — extends it. If
  Phase 1's design already separated "find an available copy" as one
  method, this phase mostly adds "when a copy becomes available, check the
  hold queue first" as a hook at the return path — a natural place to
  notice this is basically an event (module 8: "on copy returned, check
  holds") even if you don't build a full event system for it.
- Handles the case where a member places a hold on an ISBN that actually
  *does* have an available copy right now — is that allowed, a no-op, or
  should it just complete the borrow immediately? (Ambiguous on purpose —
  this is exactly the kind of thing to ask a clarifying question about in
  a real interview rather than silently assume.)

### Phase 3 — Edge cases

> What happens when: a member tries to borrow a book they already have an
> unreturned copy of? A member with 3+ overdue books tries to borrow
> another? A copy is reported damaged/lost while on loan? A hold is placed
> by a member who already holds that exact copy?

**What a strong solution addresses**
- Each of these is a *business rule*, not a data-structure problem — the
  test here is whether you can add a validation/guard cleanly without
  tangling it into existing methods (module 10 & 11: validate at the right
  boundary, don't let this metastasize across the codebase).
- "Same member already has an unreturned copy of the same ISBN" requires
  looking across the member's other loans, not just this one copy — a
  service-level check, not something a single `Copy` object can enforce
  alone (module 7's rule: cross-object invariants live in the service).
- Lost/damaged copy: is that a third state beyond available/borrowed, or a
  separate flag? Decide and justify — this is a real state-transition
  design decision (module 9), not just an edge case to patch over.

### Phase 4 — Scale/complexity

> The catalog grows to 500,000 ISBNs and 2 million physical copies. State
> the complexity of: adding a book, borrowing by ISBN, returning a copy,
> and "list all books currently borrowed by member X." Does anything need to
> change?

**What a strong solution addresses**
- Add/borrow/return should already be O(1) average (hash map lookups) if
  Phase 1–3 used the right structures — if any of these turned out O(n) (a
  linear scan for "find an available copy"), name the fix (index by ISBN)
  rather than defending the O(n) version.
- "List all books borrowed by member X" is the one likely to be O(n) if
  there's no index from member → their active loans — decide whether that
  tradeoff (extra space for a `Map<MemberId, Set<Copy>>`, kept in sync at
  borrow/return time) is worth it given how often that query is expected to
  run. This is a real "does the data structure still make sense at scale"
  question, not a trick.

### Phase 5 — Self-review

> Critique your own implementation. What would you refactor if you had
> another 20 minutes? Where did you cut a corner because of time?

Be honest and specific — "I'd extract hold-notification into a proper
listener" is a better answer than "it's fine."

---

## Exercise 2 — Warehouse inventory allocation

### Phase 1 — Core functionality

> A warehouse system tracks SKUs and their quantity on hand across multiple
> bins (storage locations). Implement: receiving stock into a bin,
> reserving stock for an order (without yet removing it — a reservation
> holds it aside), and confirming a reservation (which actually deducts it).

**What a strong solution addresses**
- Separates *on-hand* quantity from *reserved* quantity from
  *available-to-promise* (on-hand − reserved) — this three-way distinction
  is the crux of the domain, and collapsing it into a single "quantity"
  field is the design mistake this phase is checking for.
- A reservation is itself a first-class thing with an identity and a
  lifecycle (pending → confirmed / released), not just a number decremented
  and forgotten (module 9: state transitions deserve a real model here).
- Handles "reserve more than available" as a normal, expected outcome
  (module 10) — not an exception, a rejected/failed reservation result.

### Phase 2 — New requirement

> A SKU can now be stored across **multiple bins simultaneously**, and a
> single reservation might need to be satisfied by stock split across more
> than one bin (e.g. 3 units in bin A, 2 more needed from bin B).

**What a strong solution addresses**
- This is the one most likely to expose an over-narrow Phase 1 design (if
  Phase 1 assumed one bin per SKU) — a strong answer names what has to
  change and why, rather than just patching around it.
- A reasonable allocation strategy needs stating (e.g. "fill from bins in
  some deterministic order — arrival time, bin id — until the reservation
  quantity is met") — this is a legitimate place to introduce a small
  strategy interface *if* you anticipate more than one allocation policy
  (module 1's rule), or just a straightforward loop if not.
- A reservation may now reference multiple `(bin, quantity)` allocations —
  the reservation's own release/confirm logic has to fan out across all of
  them atomically in intent (all confirm together, or none do).

### Phase 3 — Edge cases

> A reservation is released (order cancelled) after partial confirmation.
> Two reservations race for the last unit of available stock. A bin's
> physical count is corrected downward by a manual audit while reservations
> against it are still pending (now reserved > on-hand for that bin).

**What a strong solution addresses**
- The race condition question is a genuine invariant-under-concurrency
  question, even without literally writing thread-safe code: what
  check-then-act sequence would break under concurrent reservation
  attempts, and what atomic operation (a single conditional
  decrement-if-available, analogous to the Emburse review file's
  check-then-act ledger bug) would fix it? Naming this correctly is worth
  more than a full concurrent implementation in the time available.
- The audit-correction case is a genuine "can available-to-promise go
  negative, and if so what does the system do about it" question — no
  single right answer, but a strong candidate picks one (e.g. clamp
  available-to-promise at zero and flag the SKU) and states the tradeoff.

### Phase 4 — Scale/complexity

> Reservation-confirmation is now the highest-traffic operation in the
> system, at high volume. What's the complexity of finding available bins
> for a SKU, and would you change anything about how bins are indexed for a
> given SKU as the number of SKU/bin combinations grows into the millions?

**What a strong solution addresses**
- Should be O(k) where k = number of bins holding that SKU (via a
  `Map<Sku, List<BinStock>>` index), not O(total bins in the warehouse) —
  if your Phase 2 design scans every bin, name the fix.
- A real "is a heap the right structure here" moment if allocation always
  wants "the bin with the most available stock first" — worth naming even
  if you don't rebuild it under time pressure (module 6 in the DS file).

### Phase 5 — Self-review

> What's the one design decision from Phase 1 you'd make differently
> knowing Phase 2 and 3 in advance? Is that a fair thing to expect yourself
> to have predicted at Phase 1, or genuinely unknowable up front?

---

## Exercise 3 — API rate limiter

### Phase 1 — Core functionality

> Implement a rate limiter: `boolean allowRequest(String clientId)` that
> returns whether a request from `clientId` should be allowed, given a
> limit of N requests per rolling T-second window, per client.

**What a strong solution addresses**
- States which algorithm and why, out loud, before coding — fixed window
  counter (simple, but allows up to 2N in a burst straddling a window
  boundary) vs. sliding window log (exact, more memory: a timestamp deque
  per client — module 4 in the DS file) vs. token bucket (smooths bursts,
  slightly more state per client). Any of the three is fine *if justified*
  — this is a genuine, named tradeoff, not a single correct answer.
- Per-client state, keyed by a `Map<String clientId, ...>` — O(1) average
  lookup per request, and each client's own structure only grows with that
  client's own request rate, not the whole system's.
- Decides what happens to a rejected request (exception? boolean? a result
  with retry-after info?) — and that a *rejection* is a completely normal
  outcome (module 10), not a failure to log and swallow.

### Phase 2 — New requirement

> Different clients now have different limits (some paying customers get a
> higher N), and there should be a **global** limit across all clients
> combined, on top of the per-client ones.

**What a strong solution addresses**
- Per-client limit becomes a lookup (a `Map<clientId, RateLimitPolicy>` or
  similar) rather than a single hardcoded N — straightforward if Phase 1
  didn't hardcode N inside the per-client logic itself; a real cost if it
  did (this is the "under-engineering has a cost too" case from theory
  module 11 — a good Phase 1 leaves this cheap to add).
- Global limit is a second, shared piece of state that every request must
  also check — ask (or decide and state): does a request need to pass
  *both* checks? What if it passes global but fails per-client, or vice
  versa — does the global counter still get consumed? (Ambiguous on
  purpose — good clarifying-question territory.)
- This is the point where "two independent, composable limiters" (module 3:
  composition) is probably cleaner than special-casing "global" as a
  different kind of client inside the same structure.

### Phase 3 — Edge cases

> A client makes requests exactly at the window boundary. A client that's
> never been seen before makes a request. Clock/timestamp handling — what
> if requests arrive out of timestamp order (e.g. due to clock skew across
> servers, if this ran distributed)?

**What a strong solution addresses**
- Boundary behavior is exactly what separates the three algorithms named in
  Phase 1 — a strong answer can state precisely how their chosen algorithm
  behaves at a boundary, because they know which one they picked and why.
- First-seen client: should be handled by the same `computeIfAbsent`-style
  lazy initialization (module 2 in the DS file), not a separate "is this a
  new client" branch.
- Out-of-order timestamps is a legitimately hard edge case worth surfacing
  as a limitation rather than silently hand-waving — say what breaks (a
  sliding-window-log approach assumes monotonic insertion at the back of the
  deque; out-of-order arrival breaks that assumption) and that a real system
  would need a different approach (this is a case where naming the gap is
  the strong answer, not solving it fully live).

### Phase 4 — Scale/complexity

> Millions of distinct clients, most inactive most of the time. Does your
> per-client state grow unboundedly? What would you do about memory for
> clients that stopped sending requests a week ago?

**What a strong solution addresses**
- Names the real problem: a `Map` entry per client-ever-seen, never
  cleaned up, is an unbounded memory leak in a long-running system — a
  strong answer proposes eviction (e.g. an LRU-style cache, or a TTL
  cleanup pass) even if not implemented in full under time pressure.
- Correctly identifies this as a genuinely different concern from the
  per-request-window complexity (which is fine, O(1)-ish per request) —
  the scale problem here is about the *number of distinct keys*, not
  per-key operation cost. Being able to separate these two kinds of "scale"
  is itself the signal.

### Phase 5 — Self-review

> If asked "would this design work distributed, across multiple servers
> behind a load balancer?" — what breaks, in one or two sentences? (This is
> deliberately system-design-adjacent; a one-sentence acknowledgment that
> in-memory per-process state doesn't hold up distributed, and that a
> shared store like Redis would be needed, is enough — don't build it.)

---

## Exercise 4 — Bet slip placement & settlement (domain-relevant)

This one leans into Superbet's actual domain on purpose — a plausible flavor
for either the coding round or as content for the code-review round.

### Phase 1 — Core functionality

> Model placing a bet: a customer selects an event and an outcome at a
> given odds value, stakes an amount, and the bet is placed. Implement bet
> placement and a way to settle a bet as WON or LOST once the event result
> is known.

**What a strong solution addresses**
- Money as `BigDecimal`, not `double`/`float` — the single fastest
  domain-awareness signal available, exactly as `DECIMAL`/`BigDecimal` was
  for the Emburse T&E domain (see that folder's `02-mysql-for-this-interview.md`
  if you want the general pattern; here it's a bet stake and payout, same
  principle).
- A `Bet` has a real state machine — `PLACED → WON`/`LOST`/`VOID`
  (module 9), and `settle()` guards against settling an already-settled
  bet (this is precisely the shape of the Emburse double-approval bug — a
  real, high-severity class of bug in this domain: double-settling a bet
  either pays a customer twice or never pays them, both bad).
- Payout calculation (stake × odds for a win) lives somewhere clearly
  defined — probably on the `Bet` itself or a small calculator, not
  duplicated at every call site.

### Phase 2 — New requirement

> Support **odds changing** between when a customer views an event and when
> they actually place the bet — the placement should use the odds *at
> placement time*, frozen, even if the event's current odds move afterward.
> Also: a customer can now place a **multi-bet/parlay** — a single bet slip
> covering multiple selections, which only wins if every leg wins.

**What a strong solution addresses**
- "Freeze odds at placement time" is an immutability question (module 6) —
  the `Bet` should capture its own odds value at construction, independent
  of whatever the live `Event`'s current odds are afterward; if `Bet`
  stores a reference to a mutable `Event` and reads its odds live at
  settlement time instead, that's the bug this phase is checking for.
- A parlay changes the shape from "one selection" to "one or more
  selections, all-or-nothing" — worth noticing whether your Phase 1
  `Bet` can be extended to hold a `List<Selection>` naturally, or whether
  Phase 1 hardcoded a single-selection assumption throughout (another
  "did Phase 1 over-commit to a narrower shape than needed" check, same
  spirit as Exercise 2 Phase 2).
- Settlement logic for a parlay is a genuine small algorithm: won iff every
  leg won, void handling if any leg is voided (e.g. event cancelled) —
  decide a rule (common real convention: a void leg is treated as not
  affecting the parlay, effectively removed) and state it as your
  assumption.

### Phase 3 — Edge cases

> An event is cancelled after bets are placed but before it starts. A
> customer's bet is placed but the balance-deduction step fails partway
> through. Two settlement calls for the same bet arrive concurrently
> (a retried webhook from an upstream results feed, say). A stake of zero
> or negative is submitted.

**What a strong solution addresses**
- Cancelled event → void, and voided bets return stake, not treated as a
  loss — another explicit state-transition rule to name.
- Balance deduction failing partway is exactly the multi-step-write
  atomicity issue from the Emburse review file (Exercise 1, issue 2) —
  placing a bet and deducting balance need a shared transaction boundary
  (or, if this were truly distributed, a saga/compensating-action pattern —
  worth naming as the concept even without implementing it).
- **Concurrent double-settlement is the highest-value edge case in this
  whole exercise** — it's the direct analog of the Emburse
  check-then-act double-approval bug, in a domain where it means paying a
  customer twice or corrupting the ledger. A strong answer explicitly
  proposes an atomic conditional transition (`UPDATE bet SET status =
  'WON' WHERE id = ? AND status = 'PLACED'`, check rows-affected) rather
  than a read-check-write in application code.
- Zero/negative stake is boundary input validation (module 10) — reject at
  the placement boundary, don't let it silently produce a zero-value bet
  or (worse) a negative payout on settlement.

### Phase 4 — Scale/complexity

> Millions of open (unsettled) bets at once, and a results feed that
> settles thousands of bets per second across many different events. How do
> you efficiently find "all open bets for event X" when that event's result
> comes in — a linear scan of all open bets, or something better?

**What a strong solution addresses**
- Needs an index from event → its open bets (`Map<EventId, Set<BetId>>` or
  a query-backed equivalent in a real system) — O(k) where k = bets on that
  event, not O(total open bets in the system).
- Recognizes settlement-at-scale as an inherently concurrent, high-throughput
  operation and connects back to Phase 3's atomicity answer — the same
  atomic-conditional-update approach that fixes the double-settlement race
  is also what makes concurrent settlement across many bets safe without a
  system-wide lock.

### Phase 5 — Self-review

> Which single decision in your Phase 1 design, if you'd known about odds-
> freezing and parlays from the start, would you have made differently?
> Was under-committing to the simplest Phase 1 the right call anyway, given
> you couldn't have known Phase 2 in advance? (There's a real point buried
> here: starting simple and adapting is usually *correct* interview
> behavior, not a mistake to regret — say so if you believe it.)

---

## After finishing an exercise

Score yourself, honestly, against the feedback rubric in
[`05-mock-interview-playbook.md`](05-mock-interview-playbook.md) (the same
rubric I'll use for a live mock). If you notice a repeated pattern across
exercises — always missing the concurrency edge case, always under-indexing
a lookup — that's your targeted follow-up, not a random new topic.
