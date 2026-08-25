# Live Code Review Practice (Java)

## Motivation

Direct rehearsal for the reported first-round format: **pseudocode and a
code review**, described by the candidate as more pleasant than
write-production-code-with-no-IDE interviews — meaning the bar is
*reasoning and structure*, not syntax perfection. The snippets below are
themed on Superbet's actual domain (bet placement, odds, wallets,
promotions) on purpose: recognizing a bug *and* immediately framing why it
matters in a real-money betting system (double-settlement, odds
correctness, balance integrity) is a stronger answer than spotting the same
bug generically.

**Use these for practice**: read each snippet fully once, say out loud what
it's trying to do and what concerns you, categorize each issue you find,
*then* check yourself against the list.

## How to approach a live code review — the framework

1. **Read it silently, completely, before saying anything.** Don't call out
   the first thing you notice mid-read.
2. **Narrate what it's trying to do**, one or two sentences, before
   critiquing.
3. **Work a systematic checklist**, not free association: correctness
   (does it do what it claims under normal input?) → concurrency/atomicity
   (concurrent or retried calls?) → error handling (swallowed? propagated?
   logged?) → resource management → security (injection, authorization) →
   domain-specific correctness (money as `double`, unbounded growth, missing
   validation) → API design/abstraction level → naming/readability last.
4. **Categorize, don't just list.** This is explicitly a skill being
   evaluated: for every issue, decide
   > **Must fix** — a correctness/money/security bug that would block a PR.
   > **Could improve** — a real weakness, not urgent, worth a comment.
   > **Personal preference** — a style choice, mention briefly if at all.
5. **Prioritize and say so explicitly.** "The double-settlement race is the
   one I'd block on; the field-injection style I'd leave as a comment."
6. **Propose a concrete fix for the top 1–2 issues**, and how you'd verify
   it (a test reproducing the race, an `EXPLAIN`, a log check).

---

## Exercise 1 — Bet placement and settlement endpoint

```java
@RestController
@RequestMapping("/bets")
public class BetController {

    @Autowired
    private BetService betService;

    @GetMapping("/{id}")
    public Bet getBet(@PathVariable Long id) {
        return betService.findById(id);
    }

    @PostMapping("/{id}/settle")
    public ResponseEntity<String> settle(@PathVariable Long id, @RequestParam String outcome) {
        try {
            betService.settle(id, outcome);
            return ResponseEntity.ok("settled");
        } catch (Exception e) {
            return null;
        }
    }
}

@Service
public class BetService {

    @Autowired
    private BetRepository betRepository;
    @Autowired
    private WalletRepository walletRepository;

    public Bet findById(Long id) {
        return betRepository.findById(id).orElse(null);
    }

    public void settle(Long id, String outcome) {
        Bet bet = betRepository.findById(id).orElseThrow();
        if (bet.getStatus().equals("PLACED")) {
            bet.setStatus(outcome);
            if (outcome.equals("WON")) {
                double payout = bet.getStake() * bet.getOdds();
                Wallet wallet = walletRepository.findByCustomerId(bet.getCustomerId());
                wallet.setBalance(wallet.getBalance() + payout);
                walletRepository.save(wallet);
            }
            betRepository.save(bet);
        }
    }
}
```

### Issues, categorized and ranked

1. **[Must fix] Check-then-act race → double settlement.** `settle()` reads
   `bet.getStatus()`, checks it in Java, then writes — two concurrent calls
   (a retried webhook from a results feed, a double-submit) can both read
   `PLACED` before either commits, and both pay out. In a betting system
   this is direct financial loss, worse than the Emburse double-approval
   analog since it's an unrecoverable payout, not just an internal ledger
   entry. Fix: an atomic conditional update (`UPDATE bet SET status = ?
   WHERE id = ? AND status = 'PLACED'`, check rows-affected) or `SELECT ...
   FOR UPDATE`, not read-then-check-then-write in application code.
2. **[Must fix] No transaction boundary across the status update and the
   wallet credit.** `bet.save()` and `wallet.save()` are two independent
   writes — if the wallet write fails, the bet is already `WON` with no
   payout ever credited, and a retry of `settle()` won't re-attempt it
   (blocked by the status check, having already flipped). Fix:
   `@Transactional` around `settle()`.
3. **[Must fix] `catch (Exception e) { return null; }`.** Swallows every
   failure — including the wallet-write failure from issue 2 — and returns
   `null` from `ResponseEntity<String>`, which Spring serializes as an
   empty `200 OK`. A failed settlement (and a customer who should have been
   paid but wasn't) reports as success to the caller and to any monitoring
   watching status codes.
4. **[Must fix] Money as `double`.** `stake * odds` on `double` fields —
   binary floating-point drift on a payout calculation. Fix: `BigDecimal`
   for `stake`, `odds`, and `balance`, computed via `.multiply(...)`/
   `.add(...)`, never primitive arithmetic.
5. **[Could improve] No validation that `outcome` is a legal value.**
   `bet.setStatus(outcome)` accepts whatever string the caller sends as a
   `@RequestParam` — a typo or malicious caller can set an arbitrary status
   string, not just `WON`/`LOST`/`VOID`. Fix: an enum for outcome, validated
   at the controller boundary, and `setStatus` shouldn't be a public raw
   setter at all (see module 9 in the theory file) — a `settle(Outcome
   outcome)` method on `Bet` itself that only accepts legal enum values and
   guards the transition is a stronger shape than a status string threaded
   through from the HTTP layer.
6. **[Could improve] Entity returned directly from `GET /{id}`.** Leaks JPA
   internals and any fields (audit metadata, internal risk flags) the
   client shouldn't see; also risks a lazy-init exception on serialization
   outside the transactional context if `Bet` has lazy associations. Fix:
   map to a response DTO.
7. **[Personal preference] Field injection (`@Autowired` on fields) instead
   of constructor injection.** Works, but constructor injection makes
   dependencies explicit, immutable (`final`), and trivially mockable in a
   test without reflection tricks — worth mentioning, not worth blocking a
   PR over on its own.

### What a strong verbal answer sounds like

"This settles a bet and pays out on a win. The one I'd block on is the
settle logic — it reads status, checks it, then writes, so two concurrent
or retried settlement calls can both read `PLACED` and both pay out; in a
betting system that's a direct financial loss, not just a data
inconsistency. I'd make the status transition an atomic conditional update
and wrap the whole thing in a transaction, because right now the bet save
and the wallet credit are two independent writes with nothing tying them
together — a failure between them leaves a `WON` bet with no payout ever
applied. The controller also swallows every exception into a `null`
response, which would silently report success on exactly that failure. And
separately, payout math is on `double`, which I'd flag immediately given
this is money. Smaller: the outcome parameter isn't validated against a
fixed set of legal values, and the GET endpoint returns the entity directly
rather than a DTO — both real, but I'd leave those as comments rather than
block on them."

---

## Exercise 2 — Parlay odds calculation, event cancellation, and bet search

```java
@Service
public class BetOpsService {

    @Autowired
    private BetRepository betRepository;
    @Autowired
    private JdbcTemplate jdbcTemplate;

    public BigDecimal computeParlayOdds(Long betId) {
        Bet bet = betRepository.findById(betId).orElseThrow();
        BigDecimal combined = BigDecimal.ONE;
        for (Selection selection : bet.getSelections()) { // lazy @OneToMany
            combined = combined.multiply(selection.getOdds());
        }
        return combined;
    }

    public void cancelEvent(Long eventId) {
        validateEventCancellable(eventId);
        voidAllBetsForEvent(eventId); // called via `this` on the same bean
    }

    @Transactional
    public void voidAllBetsForEvent(Long eventId) {
        List<Bet> bets = betRepository.findByEventId(eventId);
        for (Bet bet : bets) {
            bet.setStatus("VOID");
            betRepository.save(bet);
        }
        auditRepository.save(new AuditEntry(eventId, "EVENT_CANCELLED"));
    }

    public List<Bet> searchBetsByUsername(String username) {
        String sql = "SELECT b.* FROM bet b JOIN customer c ON b.customer_id = c.id " +
                      "WHERE c.username = '" + username + "'";
        return jdbcTemplate.query(sql, betRowMapper);
    }
}
```

### Issues, categorized and ranked

1. **[Must fix] SQL injection.** `searchBetsByUsername` string-concatenates
   user input directly into the query — a username like `x' OR '1'='1`
   returns every customer's bets; a `;`-chained payload (driver/permission
   dependent) is a direct injection point on what's presumably a support
   or search feature with real customer betting data behind it. Fix:
   parameterized query — `jdbcTemplate.query("... WHERE c.username = ?",
   betRowMapper, username)`.
2. **[Must fix] `@Transactional` self-invocation.** `cancelEvent` is *not*
   `@Transactional` and calls `voidAllBetsForEvent` (which is) via a plain
   `this`-implicit call on the same bean — that call never crosses Spring's
   proxy, so `voidAllBetsForEvent` runs **without a transaction** despite
   the annotation. If the audit save fails after some bets are already
   voided, there's no transaction to roll back — a partially-voided event
   with a missing audit trail entry, and worse, some bets voided while
   others in the same cancelled event remain `PLACED` indefinitely. Fix:
   annotate `cancelEvent` itself (and drop the annotation from
   `voidAllBetsForEvent`), or move the transactional method to a different
   bean so the call crosses a real proxy boundary.
3. **[Must fix] N+1 query on parlay odds.** `computeParlayOdds` loads a bet,
   then touches the lazy `selections` collection in a loop — one extra
   query per selection, invisible from reading the code. If this runs per
   bet across a settlement batch of thousands of parlays, this compounds
   badly. Fix: a repository method with `JOIN FETCH` (`SELECT b FROM Bet b
   JOIN FETCH b.selections WHERE b.id = :id`) or an `@EntityGraph`.
4. **[Could improve] Voiding bets one row at a time in a loop.**
   `voidAllBetsForEvent` calls `betRepository.save(bet)` per bet inside the
   loop — correct, but for an event with many thousands of bets this is
   much slower than a single bulk update statement
   (`@Modifying @Query("UPDATE Bet b SET b.status = 'VOID' WHERE
   b.eventId = :eventId AND b.status = 'PLACED'")`), which is also more
   naturally atomic and race-resistant against a bet being settled by
   another path at the same moment.
5. **[Could improve] No status guard before voiding.** `bet.setStatus
   ("VOID")` is applied unconditionally to every bet returned by
   `findByEventId`, including any that might already be `WON`/`LOST` (if
   event cancellation logic ever runs after some bets already settled
   through a different path) — silently overwrites a real outcome with
   `VOID`. Should filter to (or guard on) bets still `PLACED`.

### What a strong verbal answer sounds like

"Three separate things. `searchBetsByUsername` is a straightforward SQL
injection — string-concatenated user input into a query over real
customer betting data — that's the one to fix first regardless of anything
else, it's exploitable. Then `cancelEvent` calls `voidAllBetsForEvent` on
`this`, and only the second method is `@Transactional` — that call bypasses
the proxy entirely, so it silently runs without a transaction, meaning a
partial failure can leave some bets voided and others not, with no audit
entry either. Separately, `computeParlayOdds` is N+1 — it touches a lazy
collection inside a loop, one query per selection; I'd fix that with a
`JOIN FETCH` especially since this presumably runs at settlement-batch
scale. Smaller: voiding is done one row at a time instead of a bulk
statement, and there's no guard against overwriting a bet that's already
been settled through another path — I'd flag both but wouldn't block on
them alone."

---

## Exercise 3 — Live odds cache and settlement notification executor

```java
@Component
public class LiveOddsCache {

    private Map<String, BigDecimal> odds = new HashMap<>();
    private volatile boolean initialized = false;

    @Autowired
    private OddsFeedClient oddsFeedClient;

    public BigDecimal getOdds(String marketId) {
        if (!initialized) {
            synchronized (this) {
                if (odds == null) {
                    odds = oddsFeedClient.fetchAllCurrentOdds();
                }
                initialized = true;
            }
        }
        return odds.computeIfAbsent(marketId, oddsFeedClient::fetchOdds);
    }
}

@Service
public class SettlementNotificationService {

    private final ExecutorService executor = Executors.newCachedThreadPool();

    public void notifyCustomersInBackground(Long eventId) {
        executor.submit(() -> sendAllNotifications(eventId));
    }
}
```

### Issues, categorized and ranked

1. **[Must fix] Broken double-checked locking.** The inner check is `if
   (odds == null)`, but `odds` is initialized to `new HashMap<>()` at field
   declaration — it is **never** `null`, so `fetchAllCurrentOdds()` never
   runs, and the cache silently stays empty from startup, falling through
   to fetching one market's odds at a time on every call instead of ever
   using the bulk-loaded snapshot the code appears to intend. Separately,
   even with a correct null-check, `odds` isn't `volatile`, so a
   reassignment inside `synchronized` has no guaranteed happens-before edge
   to a thread that only reads `initialized` — a classic broken-DCL shape.
2. **[Must fix] Unsynchronized `HashMap` mutated concurrently.** `odds.
   computeIfAbsent(...)` is called from potentially many concurrent
   request threads with no synchronization — plain `HashMap` under
   concurrent structural modification can corrupt its internal bucket
   structure (not just produce wrong values; in the worst case a lookup
   thread can spin in an infinite loop). In a live-odds path this is
   high-traffic by definition. Fix: `ConcurrentHashMap`, whose
   `computeIfAbsent` is atomic per key — which also makes the broken DCL
   block above entirely unnecessary.
3. **[Must fix] Unbounded thread pool for a per-settlement fan-out.**
   `Executors.newCachedThreadPool()` spins up a new thread per submitted
   task with no upper bound — a large event settling thousands of bets at
   once, each triggering a notification submission, can spawn unbounded
   threads with no backpressure anywhere. Fix: a bounded
   `ThreadPoolExecutor` with an explicit queue size and a defined
   `RejectedExecutionHandler`.
4. **[Could improve] Stale odds never refreshed.** Even once correctly
   bulk-loaded, nothing in this cache ever re-fetches — odds that move
   live (the whole point of "live odds") would be served stale
   indefinitely after the first load. Worth naming as a gap even if a full
   invalidation/refresh strategy is out of scope for this snippet.
5. **[Personal preference] `notifyCustomersInBackground` has no error
   handling around `sendAllNotifications` — an exception inside the
   submitted task is silently swallowed by the executor (visible only via
   `Future.get()`, which nothing here calls). Worth a comment, arguably a
   must-fix depending on how much you weight silent notification failures,
   but reasonable people could rank it either way — say which way you lean
   and why, that's the actual skill being tested here.

### What a strong verbal answer sounds like

"This is trying to lazily bulk-load a live-odds cache once, then serve
individual lookups fast afterward — but the double-checked locking is
broken: `odds` starts as an empty map, not `null`, so the null-check never
triggers and the bulk fetch never runs; it silently stays empty and falls
back to one-odds-at-a-time fetches forever. Even fixing that, `odds` should
be a `ConcurrentHashMap`, not a plain `HashMap` mutated by
`computeIfAbsent` from concurrent request threads with no synchronization —
that's corruption risk, not just wrong-value risk. And the notification
service uses an unbounded cached thread pool with no queue cap — a large
event settling many bets at once could spawn an unbounded number of
threads with nothing capping it. I'd also flag, more softly, that this
cache has no refresh path at all once loaded, which seems to defeat the
point of calling it 'live' odds — but that's more a design gap than a bug
in what's written."

---

## Exercise 4 — Overengineering and API design (bonus/promotions service)

This one has fewer correctness bugs and more design-judgment issues — good
practice for the "could improve" / "personal preference" end of the
spectrum, and for spotting *overengineering*, which the prep brief flags
explicitly as something to catch yourself doing, not just something to spot
in others' code.

```java
public interface BonusEligibilityStrategy {
    boolean isEligible(Customer customer, Bet bet);
}

@Component
public class FirstBetBonusEligibilityStrategy implements BonusEligibilityStrategy {
    @Override
    public boolean isEligible(Customer customer, Bet bet) {
        return customer.getTotalBetsPlaced() == 1;
    }
}

@Component
public class BonusEligibilityStrategyFactory {
    private final Map<String, BonusEligibilityStrategy> strategies;

    @Autowired
    public BonusEligibilityStrategyFactory(List<BonusEligibilityStrategy> allStrategies) {
        this.strategies = allStrategies.stream()
            .collect(Collectors.toMap(s -> s.getClass().getSimpleName(), s -> s));
    }

    public BonusEligibilityStrategy getStrategy(String name) {
        return strategies.get(name);
    }
}

@RestController
@RequestMapping("/bonus")
public class BonusController {

    @Autowired
    private BonusEligibilityStrategyFactory strategyFactory;
    @Autowired
    private BonusService bonusService;

    @GetMapping("/grant")
    public String grantBonus(@RequestParam Long customerId, @RequestParam Long betId) {
        try {
            bonusService.evaluateAndGrant(customerId, betId);
            return "ok";
        } catch (RuntimeException e) {
            return "error: " + e.getMessage() + " | " + Arrays.toString(e.getStackTrace());
        }
    }
}

@Service
public class BonusService {
    @Autowired
    private BonusEligibilityStrategyFactory strategyFactory;
    @Autowired
    private CustomerRepository customerRepository;
    @Autowired
    private BetRepository betRepository;

    public void evaluateAndGrant(Long customerId, Long betId) {
        Customer customer = customerRepository.findById(customerId).orElseThrow();
        Bet bet = betRepository.findById(betId).orElseThrow();
        BonusEligibilityStrategy strategy = strategyFactory.getStrategy("FirstBetBonusEligibilityStrategy");
        if (strategy.isEligible(customer, bet)) {
            customer.setBonusBalance(customer.getBonusBalance() + 10.0);
            customerRepository.save(customer);
        }
    }
}
```

### Issues, categorized and ranked

1. **[Must fix] Mutating state via an HTTP `GET`.** `GET /bonus/grant`
   grants money as a side effect of a `GET` request — `GET` must be safe/
   idempotent-without-side-effects by HTTP semantics; this is cachable,
   pre-fetchable by proxies/crawlers/browser link-prefetching, and
   trivially CSRF-able (an `<img src="...">` on an unrelated page could
   trigger it against a logged-in customer). Fix: `POST` (or
   `PATCH`/`PUT` depending on shape), and add an idempotency key given
   it's granting money.
2. **[Must fix] Stack trace and internal exception message returned in the
   HTTP response body.** `"error: " + e.getMessage() + " | " +
   Arrays.toString(e.getStackTrace())` leaks internal implementation
   details (class names, package structure, potentially query/entity
   details embedded in the message) directly to an API caller — an
   information-disclosure issue, not just an ugly error format. Fix: log
   the full exception server-side, return a generic error with a
   correlation id to the client.
3. **[Could improve] `BonusEligibilityStrategyFactory` keyed by hardcoded
   class-name string.** `strategyFactory.getStrategy
   ("FirstBetBonusEligibilityStrategy")` — a string literal that has to
   exactly match a class's `getSimpleName()`, with no compile-time safety;
   a rename of the strategy class silently breaks this at runtime (`get`
   returns `null`, then `strategy.isEligible(...)` NPEs) with no warning
   until it fires.
4. **[Could improve / arguably Must fix depending on team norms] The whole
   strategy/factory abstraction, for exactly one strategy implementation.**
   This is the overengineering case theory module 11 warns about: an
   interface, a factory keyed by string lookup, and dependency injection of
   a `List<BonusEligibilityStrategy>` — all built for a single concrete
   strategy that's always looked up by the same hardcoded name. There's no
   second strategy, no evidence one's coming, and no actual variability
   being served by any of this machinery right now. A direct `if
   (customer.getTotalBetsPlaced() == 1)` check in `BonusService` would be
   less code, easier to read, and just as correct — the abstraction can be
   introduced later, cheaply, the moment a second real eligibility rule
   shows up (this is exactly the module 1/11 heuristic: interface when
   there's a real second implementation, not before).
5. **[Could improve] Bonus amount as a hardcoded `double` literal (`10.0`)
   inside business logic**, both the "money as `double`" issue from
   Exercises 1 and 3, and a hardcoded magic number with no named constant
   or configuration.
6. **[Personal preference] `grantBonus`/`"ok"` as a raw `String` return
   type instead of a typed response DTO with a proper status code — minor
   on its own, but compounds with issue 2's error-handling problem; fixing
   the error handling naturally invites fixing this too.

### What a strong verbal answer sounds like

"Two things I'd actually block on: granting a bonus happens on a `GET`
request, which breaks HTTP semantics around safety and idempotency and is
CSRF-able as written — that needs to be a `POST` with an idempotency key
given it's granting money. And the error handler leaks the exception
message and full stack trace straight into the HTTP response body, which
is an information-disclosure issue, not just messy error formatting —
that should be logged server-side and replaced with a generic response.
Past that, this is mostly a design-judgment conversation rather than bugs:
there's a full strategy-plus-factory abstraction here for exactly one
eligibility rule that's always looked up by the same hardcoded string —
I'd simplify this to a direct check in the service unless there's a
concrete second rule coming, since right now the abstraction isn't buying
anything and the string-keyed lookup is actually a little more fragile
than the direct check would be (a rename silently breaks it at runtime).
And the bonus amount is a hardcoded `double` literal — small, but it's the
same money-as-primitive issue as the other exercises, plus it should
probably be configuration rather than a literal in business logic."

---

## Practicing the categorization skill specifically

After each exercise, before reading the analysis, try writing your own
three-column list — **Must fix / Could improve / Personal preference** —
from memory. Compare it to the file's categorization, and pay particular
attention to any issue you found but categorized *differently*: that
disagreement, argued out loud, is closer to what the actual interview
conversation looks like than getting the list of bugs "right" in isolation.
