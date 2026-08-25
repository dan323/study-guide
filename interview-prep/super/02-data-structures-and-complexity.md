# Data Structures & Complexity Refresher (Java)

High-priority list only, per the prep brief — this is a refresher for
someone who already knows this material, not a first-time course. Each
module: what it's for → Java specifics → complexity → pitfalls → a micro-drill.
Keep each answer under a minute out loud; that's the pace a live round moves
at.

Lower-priority items (tries, union-find, hard DP, competitive-programming
tricks) are intentionally excluded — no evidence they're tested here, and
time is short.

---

## 1. Arrays / `ArrayList`

**For:** ordered, indexable collections; when you need index access or
iteration order matters and you don't need fast arbitrary insert/remove.

**Java:** `ArrayList<T>` (dynamic array), raw `T[]`/`int[]` for fixed-size or
performance-sensitive cases.

**Complexity:** get/set by index O(1). Append **amortized** O(1) (occasional
O(n) resize, amortizes out). Insert/remove at arbitrary index O(n) (shifts
elements). Contains/search O(n) unless sorted (then binary search, O(log n)).

**Pitfalls**
1. Calling `.contains()` or `.indexOf()` in a loop — silently O(n²) overall;
   if you're checking membership repeatedly, that's a `HashSet` smell.
2. Removing from the *front* or middle of an `ArrayList` in a loop — O(n)
   per removal, O(n²) total; consider iterating backward-with-removal, a
   `LinkedList`/`Deque`, or building a new list instead.
3. `ConcurrentModificationException` — mutating a list while iterating it
   with a for-each; use an explicit `Iterator.remove()` or iterate a copy.
4. Not pre-sizing (`new ArrayList<>(expectedSize)`) when the size is known
   up front and large — minor, but shows awareness of the resize cost.

**Drill.** You're given a `List<ParkingSpot>` and need to repeatedly check
"is spot X currently occupied" by id, many times. What's wrong with doing
that via `spots.stream().filter(s -> s.getId().equals(x))...` each time, and
what's the fix?
> O(n) per lookup, O(n·m) for m lookups. Fix: index into a `Map<String,
> ParkingSpot>` once, look up by key thereafter — see module 2.

---

## 2. Hash maps (`HashMap`)

**For:** the single highest-leverage data structure in most interview
exercises — anything phrased as "look up X by Y" or "count/group by Y."

**Java:** `HashMap<K, V>` (no order guarantee), `LinkedHashMap<K, V>`
(insertion order preserved), `TreeMap<K, V>` (sorted by key, O(log n)
ops — reach for this specifically when you need sorted iteration or
range queries, not as a default).

**Complexity:** get/put/remove/containsKey average O(1), **worst case O(n)**
if hashing degenerates (rare in practice with decent key hashCode()).
`TreeMap` equivalents are O(log n).

**Pitfalls**
1. Using a mutable object as a key without a correct `equals()`/`hashCode()`
   pair (or relying on default identity equality when value equality is
   intended) — lookups silently fail to find an entry that's "logically"
   there. In an interview, if your key is a custom class, say out loud that
   you're relying on `equals`/`hashCode` and confirm they're implemented (or
   use a `record`, which gets them for free).
2. Mutating an object *after* it's used as a key — its hash bucket becomes
   stale, `get()` for that same object can then fail.
3. `computeIfAbsent` / `merge` are the idiomatic way to do "insert or
   update" — a manual `containsKey` + `get` + `put` is not wrong but is
   slower to write live and easy to get subtly wrong (double lookup, or a
   race if this were concurrent).
4. Choosing `HashMap` when you actually need sorted order or range queries —
   that's a `TreeMap` (or sort a `List` once), not a `HashMap` you sort
   after the fact repeatedly.

**Drill.** You need to group `List<ParkingSession>` by `vehicleId`. Sketch
the one-line `computeIfAbsent` (or `Collectors.groupingBy`) version.

**Self-test.** Why does a `HashMap<Vehicle, X>` risk silently broken lookups
if `Vehicle` doesn't override `equals`/`hashCode`?
> Default `Object.equals`/`hashCode` are identity-based — two `Vehicle`
> instances with the same license plate but different object identity would
> hash to different buckets and never be found as "the same" key, even
> though your domain considers them equal. Use a `record` (auto-generates
> both) or override both explicitly and consistently.

---

## 3. Hash sets (`HashSet`)

**For:** membership testing, deduplication, set algebra (union/intersect/
difference).

**Java:** `HashSet<T>` (no order), `LinkedHashSet<T>` (insertion order),
`TreeSet<T>` (sorted, O(log n) ops, also gives you `floor`/`ceiling`/
`headSet`/`tailSet` for range-style queries).

**Complexity:** add/remove/contains average O(1) (`TreeSet`: O(log n)).

**Pitfalls**
1. Same `equals`/`hashCode` trap as `HashMap` — a `Set` is really a `Map`
   with dummy values under the hood.
2. Using a `List` plus manual dedup logic instead of a `Set` when uniqueness
   is the actual requirement — more code, worse complexity, and it obscures
   intent (a `Set<String> occupiedSpotIds` *says* what it's for).
3. Reaching for `TreeSet` "just in case order matters" when you never
   actually iterate in order — pay the O(log n) tax only when you use the
   ordering.

**Drill.** How would you check, in O(1) average, whether a given vehicle
already has an active session, given a `Set<String> vehiclesCurrentlyParked`?
State the complexity of doing the same check by scanning a `List<Session>`
instead.

---

## 4. Stacks and queues/deques

**For:** LIFO processing (undo, matching-parens style problems,
depth-first traversal without recursion) and FIFO processing (task queues,
breadth-first traversal, rate limiting over a sliding window).

**Java:** `Deque<T>` is the modern idiomatic choice for **both** — use it as
a stack via `push`/`pop`/`peek`, or as a queue via `offer`/`poll`/`peek`.
(`java.util.Stack` is legacy/synchronized, generally avoid; `LinkedList`
implements `Deque` too but `ArrayDeque` is the usual concrete choice —
better locality, no null-element surprises.)

**Complexity:** push/pop/offer/poll/peek all O(1) on `ArrayDeque`.

**Pitfalls**
1. Using `java.util.Stack` out of habit — it extends `Vector`, is
   synchronized (unneeded overhead for single-threaded use), and predates
   the modern collections conventions. `ArrayDeque` is the better default.
2. Off-by-one / empty-check bugs — calling `pop()`/`poll()`/`peek()` on an
   empty deque; `poll()`/`peek()` return `null` on empty, `pop()` throws —
   know which one you're using and check emptiness accordingly.
3. Modeling a FIFO task/event queue as a `List` with `remove(0)` — O(n) per
   dequeue; use `Deque.poll()`/`offer()`, O(1).
4. Not recognizing a "process in the order received, but allow inserting at
   the front for priority items" requirement as a `Deque` (double-ended)
   rather than reaching for a full priority queue when insertion is only
   ever at one of the two ends.

**Drill.** A rate limiter needs to track "how many requests arrived in the
last N seconds" and evict old ones as time passes. Which structure, and why?
> A `Deque` of timestamps: push new arrivals to the back, poll from the
> front while the oldest is outside the window — both ends only ever grow/
> shrink from their respective end, O(1) amortized per operation, no need
> for a full priority queue since you're never removing from the middle.

---

## 5. Trees / Binary search trees

**For:** hierarchical data (a category tree, an org chart), or (BST
specifically) maintaining a sorted, dynamically-updatable collection with
O(log n) insert/search/delete — though in practice, Java's `TreeMap`/
`TreeSet` (red-black trees under the hood) mean you rarely hand-roll a BST in
real code; you *might* still be asked to reason about one or implement basic
traversal.

**Complexity (balanced):** search/insert/delete O(log n). **Unbalanced**
worst case (e.g. inserting sorted data into a naive BST) degrades to O(n) —
this is exactly why `TreeMap`/`TreeSet` self-balance and a hand-rolled BST
usually doesn't, unless you also implement balancing (out of scope here
unless explicitly asked).

**Pitfalls**
1. Assuming a hand-rolled BST is balanced — it isn't, unless you built
   balancing logic; say this out loud if asked to implement one so the
   interviewer knows you know the gap.
2. Confusing traversal orders: in-order gives sorted output for a BST,
   pre-order/post-order don't — know which one a question is actually
   asking for.
3. Recursive traversal without a base case, or forgetting a tree can be
   empty (`null` root) — classic off-by-one-style bug at the edges.
4. Reaching for a hand-rolled tree when `TreeMap`/`TreeSet` already solves
   the actual requirement (sorted iteration, range query, nearest-key
   lookup via `floor`/`ceiling`) — prefer the standard library unless the
   exercise is explicitly about tree mechanics.

**Drill.** Given a `TreeMap<Integer, ParkingSpot>` keyed by floor number,
how would you find the nearest available spot at or below floor 5?
`spots.floorKey(5)` or `spots.floorEntry(5)` — O(log n), no manual traversal
needed.

---

## 6. Heaps / priority queues

**For:** repeatedly extracting the min/max element from a changing
collection — task scheduling by priority/deadline, "next available X,"
merge-k-sorted-things problems.

**Java:** `PriorityQueue<T>` — min-heap by default (natural ordering or a
supplied `Comparator`). For a max-heap, pass `Comparator.reverseOrder()` or
negate your comparator.

**Complexity:** `offer`/`add` O(log n). `poll`/`remove` (of the head) O(log
n). `peek` O(1). Arbitrary-element removal (`remove(Object)`) is O(n) — a
common surprise.

**Pitfalls**
1. Assuming `PriorityQueue` iteration order is sorted — it isn't; only
   repeated `poll()` gives you sorted order. Iterating it directly gives
   heap-internal array order.
2. Needing to update/remove an arbitrary (non-head) element's priority — not
   natively supported efficiently; common workarounds are "lazy deletion"
   (mark stale, skip on poll) or a supplementary `Map` for tracking, both
   worth naming if the requirement comes up rather than claiming
   `PriorityQueue` handles it for free.
3. Forgetting to supply a `Comparator` for non-naturally-ordered types, or
   getting min/max backwards with a hand-written comparator under time
   pressure.
4. Reaching for a full heap when a simple `Collections.max`/`min` one-time
   scan (O(n), no ongoing structure needed) is all the requirement actually
   calls for — a heap earns its keep when you need *repeated* extraction as
   the collection changes over time, not a one-off max.

**Drill.** A parking garage assigns the *closest available* spot each time a
car checks in, and spots become available again in no particular order.
Would you maintain a `PriorityQueue<Spot>` ordered by distance, or something
else? What's the complexity per check-in?
> `PriorityQueue<Spot>` ordered by distance: O(log n) poll per check-in, and
> O(log n) offer whenever a spot becomes free again — better than re-scanning
> all spots (O(n)) on every single check-in.

---

## 7. Graphs and basic traversal (BFS/DFS)

**For:** anything modeled as nodes + relationships — dependency ordering, a
network of connected entities, shortest-path-in-hops, reachability. Lower
likelihood in a small domain exercise than the structures above, but listed
as "high priority" in the brief, so keep it live.

**Java:** usually just `Map<Node, List<Node>>` (adjacency list) — you rarely
need a dedicated `Graph` class for interview purposes; build the adjacency
map from whatever the input is.

**Complexity:** BFS/DFS both O(V + E) (visit every node and edge once) with
a `visited` set to avoid cycles/rework.

**Pitfalls**
1. Forgetting the `visited` set — infinite loop on any cycle, or exponential
   re-visits even without a true cycle.
2. Using recursion for DFS on inputs that could be deep — real risk of
   `StackOverflowError`; know the iterative-with-explicit-stack alternative
   even if you default to recursion for readability on small inputs.
3. BFS when you actually need shortest path by *weight* (not hop count) —
   BFS only guarantees shortest path in an **unweighted** graph; weighted
   shortest-path needs Dijkstra (out of scope unless explicitly asked, but
   know the boundary so you don't misapply BFS).
4. Confusing "connected" (undirected reachability) with "reachable from"
   (directed) — pick the right traversal direction for a directed graph.

**Drill.** Model "which parking zones are reachable from the entrance
without passing through a closed gate" — what's the traversal, and why BFS
over DFS or vice versa (or does it not matter here)?
> Either BFS or DFS answers plain reachability equally well (same O(V+E),
> same correctness) — BFS additionally gives you *shortest path in hops* if
> that's also needed; DFS is often marginally simpler to write recursively.
> Choose based on whether you also need shortest-hop-path, not by default.

---

## 8. Sorting

**For:** producing ordered output, or as a precondition for binary search /
two-pointer / interval-merging techniques.

**Java:** `Collections.sort(list, comparator)` / `list.sort(comparator)` /
`Arrays.sort(array)` — Java's `Collections.sort`/`List.sort` is a stable
**Timsort**, O(n log n) worst case; `Arrays.sort` on primitives is a dual-
pivot quicksort variant, O(n log n) average but **not stable** and not
guaranteed O(n log n) worst case (primitives don't need stability since
there's no attached data to preserve order for).

**Complexity:** O(n log n) comparison-based sort is the practical default to
state. Know when a stable sort matters: sorting by a secondary key after
already having sorted by a primary key relies on stability to not undo the
first sort.

**Pitfalls**
1. Writing a custom comparator with a subtraction shortcut
   (`(a, b) -> a.getAmount() - b.getAmount()`) on types where that can
   overflow or truncate (e.g. comparing `long`/`double` via subtraction on
   an `int`-returning comparator) — use `Integer.compare`/`Long.compare`/
   `Double.compare` or `Comparator.comparing(...)` instead.
2. Assuming a sort is stable when it isn't (primitives), and relying on
   original order being preserved for equal keys.
3. Re-sorting on every insert into a mostly-sorted collection instead of
   maintaining sorted order incrementally (a `TreeMap`/`TreeSet`, or
   inserting at the right position) when insertions are frequent —
   O(n log n) per insert vs. O(log n).
4. Not stating the complexity unprompted — this is one of the easiest
   "unprompted complexity callout" wins available; say it the moment you
   write a `.sort(...)` call.

**Drill.** Sort `List<ParkingSession>` by fee descending, then by entry time
ascending as a tiebreaker. One-liner using `Comparator.comparing(...)
.thenComparing(...)`.

---

## 9. Binary search

**For:** finding a value (or an insertion point) in a **sorted** collection
in O(log n), or "search over the answer" problems (find the smallest N such
that some monotonic condition holds).

**Java:** `Collections.binarySearch(list, key)` / `Arrays.binarySearch(...)`
— returns the index if found, or `-(insertionPoint) - 1` if not (a common
detail to get right if asked to explain the return value).

**Complexity:** O(log n), but **only valid on already-sorted input** —
O(n log n) if you have to sort first, which usually still beats a linear
scan if you'll search many times against the same collection.

**Pitfalls**
1. Running binary search on unsorted (or not-actually-sorted-by-the-right-
   key) input — silently wrong answer, not a crash, which makes it a
   dangerous bug to miss in review.
2. Classic off-by-one in a hand-rolled binary search: `mid = (low + high) /
   2` can overflow for very large indices (use `low + (high - low) / 2`);
   forgetting to update `low`/`high` to `mid ± 1` (not `mid`) causes
   infinite loops.
3. Reaching for binary search when the collection is small and/or searched
   once — a linear scan is simpler to write correctly under pressure and
   the complexity difference doesn't matter at small n; mention this
   tradeoff rather than reflexively optimizing.
4. Not recognizing a "search over the answer" shape (e.g. "what's the
   minimum number of spots needed so no car waits more than X minutes") as
   binary search over a monotonic predicate — a less obvious but real
   interview pattern.

**Drill.** You have a sorted `List<Integer> floorNumbers` with available
spots and want the smallest floor ≥ a requested floor. `Collections.
binarySearch` returns a negative number when not found — how do you recover
the correct insertion index from that, and what does it mean?
> `insertionPoint = -(result) - 1`; that's the index of the first element
> greater than the key (or `list.size()` if the key is greater than
> everything) — exactly "smallest floor ≥ requested," so `floorNumbers.
> get(insertionPoint)` is your answer (with a bounds check for "not found at
> all").

---

## 10. Two pointers / sliding window

**For:** problems over a sequence (array/string/list) where you're looking
for a subrange satisfying some condition — avoids an O(n²) nested-loop scan
by moving two indices forward together with a shared invariant.

**Complexity:** O(n) — each pointer moves forward at most n times total,
even though it looks like nested iteration.

**Pitfalls**
1. Not clearly stating the *invariant* the window maintains before coding it
   — this is the part interviewers actually probe ("what's true about the
   window at every step?"); code-first without stating it tends to produce
   off-by-one bugs.
2. Shrinking the window with the wrong condition (`<` vs `<=`) — the single
   most common source of off-by-one bugs in this pattern.
3. Using two pointers on an unsorted collection when the technique requires
   sorted input (e.g. the classic "two sum in a sorted array" shape) without
   noticing the input isn't sorted.
4. Reaching for two pointers/sliding window when the actual requirement
   doesn't have the right shape (no contiguous-subrange or two-ends
   structure) — forcing the pattern produces contorted, wrong code; if it's
   not naturally fitting in the first minute, it's probably not this
   pattern.

**Drill.** "Find the longest stretch of consecutive minutes in a log of
timestamped events where fewer than K cars were parked simultaneously" —
sketch the invariant a sliding window would maintain.

---

## 11. Prefix sums

**For:** answering "sum/count over range [i, j]" queries repeatedly on a
fixed array, in O(1) per query after an O(n) precompute — instead of O(n)
per query.

**Complexity:** O(n) precompute, O(1) per range query thereafter. Only pays
off if you have **multiple** queries against the same fixed data; for a
single query, a direct scan is simpler and equally O(n).

**Pitfalls**
1. Building a prefix-sum array for a single one-off range query — no payoff
   over a direct scan, just extra code.
2. Off-by-one on the prefix array's indexing convention (`prefix[i]` = sum of
   first i elements vs. sum through index i) — pick one convention, be
   consistent, and get `sum(i, j) = prefix[j+1] - prefix[i]` (or equivalent)
   right for it.
3. Using this on data that mutates between queries without a rebuild
   (or without a fenwick tree / segment tree, which is out of scope here) —
   prefix sums assume static data between precompute and query.

**Drill.** "Given hourly occupancy counts for a day, answer many queries of
'total car-hours between hour i and hour j'." Why prefix sums here and not a
per-query loop?
> Many queries against the same fixed array — O(n) precompute amortizes
> across all of them, each query then O(1) instead of O(range length); a
> per-query loop is O(n) *per query*, worse overall once query count grows.

---

## 12. Intervals

**For:** anything phrased as time ranges/booking ranges that might overlap —
merging overlapping bookings, detecting a conflict, finding free gaps.

**Complexity:** sort by start time first (O(n log n)), then a single linear
pass (O(n)) to merge/detect overlaps — O(n log n) overall, dominated by the
sort.

**Pitfalls**
1. Trying to detect overlaps with a nested loop (compare every pair) —
   correct but O(n²); sort-then-sweep is the O(n log n) standard approach
   and is the complexity improvement an interviewer is listening for.
2. Getting the overlap condition backwards — two intervals `[s1,e1)` and
   `[s2,e2)` overlap iff `s1 < e2 && s2 < e1`; a common bug is using `<=`
   inconsistently with whether the interval is meant to be inclusive or
   half-open, which matters a lot for a booking/reservation domain (does a
   spot freed at 2:00 conflict with a new booking starting at 2:00? — decide
   and state it).
3. Forgetting to sort before sweeping — the sweep logic assumes sorted
   input; running it on unsorted intervals silently misses overlaps.
4. Not clarifying whether intervals are inclusive/exclusive at the
   boundary — exactly the kind of ambiguity these exercises reward you for
   asking about rather than assuming.

**Drill.** Given a list of `(startHour, endHour)` reservations for one spot,
write the check for "does adding a new reservation `(s, e)` conflict with any
existing one?" State the complexity, and how it'd improve if you maintained
the existing reservations pre-sorted incrementally rather than re-sorting
each time.

---

## 13. Recursion / backtracking

**For:** problems with a naturally recursive structure (tree traversal,
nested/hierarchical data) or where you need to explore multiple possible
choices and undo them (assigning resources with constraints, generating
combinations).

**Complexity:** depends entirely on the branching factor and depth — state
it explicitly rather than assuming it's obviously O(n) (it usually isn't,
for true backtracking — often exponential, and that's fine to say plainly if
true, along with why the practical input size makes it acceptable).

**Pitfalls**
1. Missing or wrong base case — infinite recursion / stack overflow.
2. Not undoing a mutation on backtrack (mutating shared state to try a
   branch, then failing to revert it before trying the next branch) — the
   single most common backtracking bug.
3. Recomputing overlapping subproblems with no memoization when the
   structure calls for it — turns a problem that should be polynomial into
   one that's exponential in practice (see module 14).
4. Choosing recursion for something that's naturally an iteration over a
   flat structure — adds call-stack overhead and readability cost with no
   benefit; recursion should track a genuinely recursive/hierarchical shape
   in the *problem*, not just be a stylistic default.

**Drill.** In one sentence, state the invariant that must hold immediately
before and after each recursive call in a backtracking solution ("shared
state is exactly as it was before this branch was tried").

---

## 14. Basic dynamic programming

**For:** problems with **overlapping subproblems** and **optimal
substructure** — recognizable when a brute-force recursive solution
recomputes the same subproblem many times.

**Complexity:** typically reduces an exponential brute-force recursion to
O(states × transition cost) with memoization, trading time for O(states)
extra space.

**Pitfalls**
1. Reaching for DP when the problem doesn't actually have overlapping
   subproblems — adds complexity with no payoff over straightforward
   recursion or a greedy approach.
2. Getting the recurrence relation wrong before coding — write the
   recurrence in words/math first, verify it on a tiny example by hand, then
   code; coding first and debugging the recurrence live burns much more
   time.
3. Off-by-one in the base cases or array sizing (classic: `dp` array sized
   `n` when it needs `n + 1` to hold the "0 items" base case).
4. Given low priority in the brief for this interview — don't over-invest
   here relative to modules 1–12; if a DP-shaped problem shows up, a
   correct brute-force recursive solution with clearly stated complexity
   is a reasonable fallback if you're not confident memoizing it live
   correctly and quickly.

**Drill.** Skip unless you have spare time on Day 2/3 — prioritize modules
1–12 first, per the brief's own priority ordering.

---

## Complexity reasoning — the meta-skill

Beyond naming complexities, be ready to answer, unprompted:

1. **"Why is a solution that's technically correct still inappropriate?"**
   — e.g. an O(n²) nested-loop overlap check is correct but won't scale if
   the interviewer says "assume thousands of reservations"; a `HashMap`
   lookup used where the collection is tiny and used once is
   correct-but-needless complexity in the other direction.
2. **Amortized complexity, practically** — `ArrayList.add()` is O(1)
   amortized despite occasional O(n) resizes; be able to say *why*
   (doubling capacity means resizes become exponentially rarer, so the
   total cost across n appends is O(n), i.e. O(1) each on average) without
   reciting a formal proof.
3. **Space complexity, not just time** — a memoized recursion or a prefix-
   sum array trades O(n) extra space for better time; say this tradeoff out
   loud, don't just report the time complexity and stop.
4. **Data-structure tradeoffs on demand** — if asked "why a `HashMap` here
   and not a sorted array," have a real answer (O(1) vs O(log n) lookup, but
   no ordering; or the reverse if range queries matter) rather than a
   reflexive default.

## Before moving on

Time-box yourself: pick 4 structures above at random and, without looking,
state complexity for its core operations and one realistic misuse. If any
are shaky, that's your Day 2 evening review list — but don't let this file
eat time from
[`03-progressive-domain-exercises.md`](03-progressive-domain-exercises.md);
per the brief, practical implementation matters more than DS&A trivia here.
