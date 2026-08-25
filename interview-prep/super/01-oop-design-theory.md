# OOP & Practical Design Theory (Java)

This is the track that matters most for the parking-lot-style report: they
said explicitly they evaluate **how you create the classes**. Not design
patterns trivia — the judgment behind a class boundary.

Each module: concept → when it matters in an interview → tradeoffs → common
pitfalls → a 2-minute drill → a self-test question. Answer the self-test out
loud before reading the note under it.

---

## 1. Interfaces and contracts

**Concept.** An interface is a promise about *behavior*, independent of how
it's implemented. In Java, that's `interface`, but the concept also covers an
abstract class used purely as a contract, or even just "the public methods a
class exposes."

**When it matters in an interview.** The moment you have more than one
plausible implementation of something (in-memory now, a database later; one
pricing strategy now, several later), or the moment you want to test a class
without its real dependencies. If you're about to write a class that both
*does the work* and *is the only possible way to do the work*, ask whether an
interface belongs between the caller and it.

**Tradeoffs.** An interface costs a layer of indirection — one more file to
open, one more name to invent. It pays for itself when there's a real second
implementation (including a test double) or a real reason to swap. It does
**not** pay for itself as a reflex on every class "just in case" — that's the
overengineering failure mode interviewers are watching for.

**Pitfalls**
1. Adding an interface for a class that will only ever have one
   implementation — pure ceremony, and an interviewer will ask "why is this
   an interface?" and you want a real answer, not "habit."
2. Fat interfaces that mix unrelated responsibilities (interface segregation)
   — forces implementers to support methods they don't need.
3. Leaking implementation details into the interface (e.g. a `ParkingSpot[]`
   return type when the caller only needs to iterate — prefer `List<T>` /
   `Iterable<T>`).
4. Designing the interface *after* writing one implementation and just
   extracting its exact shape, instead of designing it from the caller's
   actual needs.

**Drill.** You're modeling a `PricingStrategy` for a parking garage (flat
rate vs hourly vs first-hour-free). Sketch the interface — just the method
signature(s), no body.

**Self-test.** Why would you introduce this interface now, in a small
exercise, versus just writing an `HourlyPricing` class directly and adding an
interface later if a second strategy shows up?
> Because the requirement *already told you* there will be multiple pricing
> strategies (or the interviewer says "and it should support different rate
> policies") — that's a real second implementation, known now, not
> speculative. If only one policy is mentioned, start concrete and extract
> the interface when/if a second one is actually requested (see YAGNI in
> module 11). The skill being tested is telling these two situations apart.

---

## 2. Encapsulation

**Concept.** An object controls its own state; nothing outside it can put it
into an invalid configuration. Fields are private; state changes go through
methods that can enforce invariants.

**When it matters.** Constantly, and it's the fastest way to look junior if
you get it wrong: public mutable fields, public setters with no validation,
or a collection field returned directly (`return this.spots;`) so callers can
mutate your internal state from outside.

**Tradeoffs.** Strict encapsulation sometimes means more boilerplate (a
method per state transition instead of a setter). That's almost always worth
it once an object has any invariant at all (e.g. "occupied spots ≤ total
spots"). For a pure data bag with no invariants (a DTO), a record/plain
getters is fine and adding ceremony there is the opposite mistake.

**Pitfalls**
1. Returning a mutable internal collection directly — `getLineItems()`
   returning the live `List` lets a caller `.add()` to it and silently
   corrupt state. Return an unmodifiable view or a copy.
2. Setters that don't validate, so the object can be driven into an invalid
   state one call at a time even though each individual field "looks" valid.
3. Anemic domain objects — all public getters/setters, all the actual logic
   sitting in a `Service` — which quietly defeats the point of encapsulation
   even though the fields are technically private. (Sometimes the right
   call! See module 6. But know you're making that tradeoff.)
4. Exposing an internal `enum`/state field with a public setter instead of
   exposing intent-revealing transition methods (`cancel()`, not
   `setStatus(CANCELLED)`) — the setter can't enforce which transitions are
   legal.

**Drill.** A `ParkingSpot` has `occupied: boolean` and `currentVehicle:
Vehicle`. Write the two methods that should exist instead of two public
setters, and say what each should validate/reject.

**Self-test.** What's the concrete failure mode of `public void
setOccupied(boolean occupied)` plus `public void
setCurrentVehicle(Vehicle v)` as two independent setters, versus one
`park(Vehicle v)` method?
> A caller can call `setOccupied(true)` without ever calling
> `setCurrentVehicle(...)` (or vice versa), leaving the spot marked occupied
> with a null vehicle, or vice versa — an invalid intermediate state that a
> single `park(Vehicle v)` method (which sets both fields together or
> neither) makes structurally impossible.

---

## 3. Composition vs inheritance

**Concept.** Composition: an object *holds a reference to* another object and
delegates to it. Inheritance: an object *is a* more specific version of
another, reusing its implementation.

**When it matters.** Almost every time you're tempted to reach for
`extends` for code reuse rather than genuine is-a substitutability. In a
parking-lot-style domain: `ElectricVehicle extends Vehicle` is defensible if
an `ElectricVehicle` really can be used anywhere a `Vehicle` is expected
(Liskov substitution). `PremiumParkingLot extends ParkingLot` to reuse some
methods while overriding others is usually a smell — prefer a
`ParkingLot` that's configured with a `PricingStrategy` and a
`AccessPolicy` it composes.

**Tradeoffs.** Inheritance is more concise for genuine type hierarchies but
creates tight coupling to the parent's implementation and can break under
change (fragile base class problem) — a change to the parent can silently
break every subclass. Composition is more verbose (you write delegation) but
each piece is independently testable and swappable, and you avoid deep,
brittle hierarchies.

**Pitfalls**
1. Inheriting for code reuse alone, with no real is-a relationship — the
   classic "`Stack extends Vector`" mistake (real example from the Java
   standard library, widely regarded as a design error): a `Stack` is not
   substitutable for a `Vector`, it just happened to want some of its
   methods.
2. Deep hierarchies (3+ levels) — hard to reason about which level defines
   which behavior.
3. Overriding a method in a way that violates the parent's contract (e.g. a
   subclass `withdraw()` that doesn't check balance because "this account
   type is always solvent") — breaks Liskov substitution and will surprise
   any code written against the parent type.
4. Using an abstract base class to share a field, when composing a shared
   helper object would decouple the classes entirely.

**Drill.** You have `Car`, `Motorcycle`, `Truck` needing different parking
spot size rules and different hourly rates. Would you model this with
inheritance (`Vehicle` base class, subclasses per type) or composition (a
`Vehicle` holding a `VehicleType` enum or a `SizeCategory`/`RateProfile`)?
Justify in one sentence.

**Self-test.** Give one concrete reason a flat `Vehicle` class with a
`VehicleType` field composed of behavior (rather than a `Car`/`Motorcycle`/
`Truck` class hierarchy) tends to hold up better as requirements evolve in
these exercises.
> New requirements in these exercises are usually about *behavior
> combinations* changing at runtime (e.g. "a vehicle can now be tagged
> electric independent of its size class" or "compute a rate from two
> independent axes: size and duration"), and independent axes compose far
> more easily as fields/strategy objects than as a single-dimension class
> hierarchy, which would force you into an explosion of subclasses
> (`ElectricCar`, `ElectricTruck`, …) for what's really two orthogonal
> concerns.

---

## 4. Separation of responsibilities

**Concept.** Each class/module should have one reason to change — one
cohesive job. In a small domain exercise this usually shows up as: **domain
object** (owns state + invariants) vs **service** (orchestrates a use case
across one or more domain objects, possibly with I/O) vs **repository/store**
(persistence, even if it's just an in-memory `Map` for the exercise).

**When it matters.** The moment your `ParkingLot` class is doing capacity
tracking *and* pricing *and* printing receipts *and* deciding which spot to
assign — that's four reasons to change living in one class. An interviewer
watching you build this will notice the class growing an unrelated method and
may explicitly ask "does this belong here?"

**Tradeoffs.** Splitting responsibilities early, before you know the shape of
the domain, can produce premature, wrong boundaries that you then have to
undo. The practical interview approach: **start with fewer classes than you
think you need**, and split a responsibility out the moment it's clearly
doing two unrelated things or the moment a new requirement makes the split
obviously pay for itself — not preemptively.

**Pitfalls**
1. A "god class" that owns entities, orchestration, and I/O — the most
   common failure in timed exercises because it's the path of least
   resistance under pressure.
2. Over-splitting: a `ParkingSpotValidator`, `ParkingSpotFactory`,
   `ParkingSpotRepository` for a 20-line exercise — ceremony without payoff,
   and it visibly eats your limited time.
3. Putting orchestration logic (loop over spots, pick one, charge, print) in
   the domain object itself instead of a service, making the domain object
   hard to reuse in a different flow.
4. Business rules leaking into a controller/entry-point layer instead of
   living in the domain/service layer, where they're most testable and most
   reusable.

**Drill.** In a parking-lot exercise, which class decides *which* free spot a
car gets assigned to — the `ParkingLot`, a `Vehicle`, or a separate
`SpotAssignmentStrategy`? Justify given "we might need different assignment
strategies later" as a hinted future requirement, vs. not hinted.

**Self-test.** What's the fastest, lowest-ceremony way to leave room for a
"different assignment strategies later" requirement without building a full
strategy interface up front?
> Put the assignment logic in **one small private method** on the class that
> currently owns it (e.g. `ParkingLot.findAvailableSpot()`), keep it as the
> *only* place that decision is made (not duplicated at each call site), and
> extract it into a real `SpotAssignmentStrategy` interface only when a
> second strategy is actually requested. Isolating the decision to one method
> is what makes the later extraction cheap — you're not fighting duplication
> at that point, just promoting one method to an interface.

---

## 5. Dependency inversion (when appropriate)

**Concept.** High-level orchestration code should depend on abstractions, not
on concrete low-level implementations — and it's the concrete
implementations that should depend on (implement) the abstraction, not the
other way around. In practice in a Java exercise: a `ParkingLotService`
depends on a `NotificationSender` interface, not on a concrete
`EmailSender` class.

**When it matters.** When a class needs a collaborator that (a) does I/O,
(b) you'd want to fake/stub in a test, or (c) is genuinely expected to vary
(multiple notification channels, multiple payment providers).

**Tradeoffs.** This is the same cost/benefit shape as module 1 — it's a real
technique, not a default. Applying it to every single collaborator ("inject
an interface for my `Logger`, my `Clock`, my `IdGenerator`...") is
over-application; a senior candidate applies it where it earns its keep
(I/O boundaries, things under test, things stated to vary) and writes
everything else as a plain concrete dependency.

**Pitfalls**
1. Constructor-injecting an interface that has, and will only ever have, one
   implementation — same failure as module 1, just at the dependency level.
2. Not applying it where it's actually needed — e.g. hard-coding `new
   EmailSender()` inside a service's business logic, making the service
   untestable without sending real email.
3. Service locator / static singleton access to a dependency instead of
   constructor injection — hides the dependency, makes it invisible in the
   constructor signature, harder to test.
4. Confusing "depends on an interface" with "needs a DI framework" — in a
   60-minute exercise, constructor injection with `new` at the composition
   root is enough; you do not need Spring for this.

**Drill.** A `ParkingLotService.checkOut(...)` needs to know the current
time to compute a parking duration. Should it call `Instant.now()` directly,
or take a `Clock`/`TimeProvider` dependency? What does each choice cost you?

**Self-test.** If you call `Instant.now()` directly inside business logic,
what specifically breaks later that a `Clock` dependency would have
prevented?
> You can't deterministically unit-test duration-dependent logic (e.g. "fee
> for 3 hours") without either sleeping in the test or mocking static time,
> which is awkward/impossible in plain Java without a wrapper. A `Clock`
> parameter (Java has `java.time.Clock` built in, or a tiny custom
> interface) lets a test pass a fixed instant and assert an exact fee.

---

## 6. Immutability where useful

**Concept.** An object whose state can't change after construction. In Java:
`final` fields, no setters, defensive copies of any mutable input.

**When it matters.** Value-like things with no independent identity or
lifecycle: money amounts, a time range, coordinates, an event record, a
`Receipt`. Things with a genuine mutable lifecycle (a `ParkingLot`'s current
occupancy, a `Bet`'s status as it moves through states) should generally stay
mutable — modeling them as immutable just means you're constructing a new
object on every transition, which is a legitimate style (functional-ish) but
adds ceremony most interview exercises don't need.

**Tradeoffs.** Immutable objects are trivially thread-safe and easy to reason
about (no defensive copying needed when passing them around), at the cost of
allocating a new instance per change. For interview-scale data this cost is
irrelevant; the reasoning-simplicity benefit is real, especially anywhere
concurrency could come up.

**Pitfalls**
1. Calling a class "immutable" while it holds a mutable collection field
   with no defensive copy — `private final List<X> items;` set directly from
   a constructor argument still lets the caller mutate that list afterward
   unless you copy it in the constructor (and return an unmodifiable view
   from any getter).
2. Making a genuinely stateful entity (something with an identity and a
   lifecycle, like a `ParkingSession`) immutable "for consistency" — leads to
   awkward `withStatus(...)`-style wither methods for something that's
   naturally mutable and doesn't need value semantics.
3. Forgetting `final` on fields — compiles fine, but no longer enforces the
   guarantee, and a future edit can silently violate it.
4. Not making simple value types (a money amount, an interval) immutable by
   default, then discovering aliasing bugs when the same instance is shared
   across two owners and one mutates it.

**Drill.** Should `ParkingRate` (say: `BigDecimal amount, ChronoUnit unit`)
be immutable? Should `ParkingSession` (vehicle, spot, entry time, exit time,
status)? Justify each in one sentence.

**Self-test.** Why does immutability matter *more*, not less, the moment an
interviewer says "assume this runs with concurrent requests"?
> Immutable objects can be freely shared across threads with no
> synchronization, because there's no mutable state to race on — any
> concurrency concern collapses to just the mutable objects (the shared
> `Map` of spots, a session's status field), which narrows exactly what you
> need to reason about and protect.

---

## 7. Domain objects, services, and (sparingly) repositories

**Concept.** Three common roles, not always all needed:
- **Domain object** — owns its own state and enforces its own invariants
  (`ParkingSpot`, `Bet`).
- **Service** — orchestrates a use case, often touching multiple domain
  objects and a store (`ParkingLotService.checkIn(vehicle)`).
- **Repository** — abstracts *where* entities are persisted/looked up.

**When it matters.** A repository is justified when there's a real
persistence concern to abstract away (even an in-memory `Map` wrapped behind
`findById`/`save` is reasonable if you want the service decoupled from
"it happens to be a `HashMap`"). It is **not** justified as a reflex for
every collection field — sometimes `private final Map<String, Spot> spots;`
directly inside the one class that needs it is simply the right amount of
structure for a 45-minute exercise.

**Tradeoffs.** More layers = more testability and swappability, at the cost
of more files and indirection to navigate live, under time pressure, while
talking. In an interview, err toward fewer layers until a requirement
justifies the next one — and say so ("I'm keeping storage inline for now
since it's just this one service; I'd pull out a repository if we needed to
swap storage or share access across services").

**Pitfalls**
1. Introducing a `Repository` interface plus an `InMemoryRepository`
   implementation for a problem that will only ever have one storage
   mechanism in the exercise — pure ceremony that costs you time.
2. An anemic domain object (all getters/setters, `Bet` has a `status` field
   but `BetService.settle()` does all the actual transition logic and
   validation) — fine as a deliberate choice, worth naming as one, but if it
   happens by accident you've lost the "domain object" benefits from
   module 2 without gaining anything.
3. A service that reaches into another aggregate's internals directly
   instead of calling its public methods — breaks encapsulation across
   object boundaries, not just within one class.
4. Business rules split unpredictably between service and domain object with
   no clear rule for which lives where — makes the codebase (and your own
   reasoning under interview pressure) hard to navigate.

**Drill.** State your own one-sentence rule for "this validation goes on the
domain object, this validation goes in the service" and apply it to: "a spot
can't be double-booked" vs. "a vehicle can't check in if it already has an
open session elsewhere."

**Self-test.** What's a defensible rule of thumb?
> Invariants about a *single* object's own state go on that object (a
> `ParkingSpot` should never let itself be `park()`-ed twice without a
> `leave()` between — that's local to the spot). Invariants that require
> looking across *multiple* objects or the whole collection (a vehicle can't
> have two open sessions system-wide) belong in the service, since no single
> domain object has visibility into the others.

---

## 8. Events

**Concept.** Instead of a class directly calling every downstream action it
triggers, it emits a fact ("a car entered," "a bet was settled") that other
code reacts to independently.

**When it matters.** When multiple, possibly-changing sets of downstream
actions should happen off one trigger, and hard-coding all of them into the
triggering method would keep growing (send a receipt, update an analytics
counter, notify a waitlisted customer — all off "car left spot"). The
parking-lot report explicitly lists "events" among the reported theme
(alongside classes/data structures/services), so expect this to be at least
mentioned.

**Tradeoffs.** An event/listener setup decouples the trigger from its
consequences and lets you add a new consequence without editing the trigger.
It costs indirection: reading "what actually happens when a car leaves" now
means finding all the listeners. For a small interview exercise, a
**simple observer/listener interface** (not a message broker, not Kafka) is
the right scope — this is explicitly a coding-round concept, not a
system-design one; don't over-architect it.

**Pitfalls**
1. Reaching for a message queue / external event bus vocabulary in a
   45-minute coding exercise when a synchronous in-process listener list is
   what's actually being asked for — module 13/system-design territory is a
   separate stage per the evidence in the README, don't blend them here.
2. Making the emitting class know about its specific listeners by concrete
   type (`new ReceiptPrinter().onCarLeft(...)` called directly) instead of
   depending on a small `Listener` interface it doesn't know the
   implementations of.
3. Events that carry a mutable reference to live domain state instead of an
   immutable snapshot of what happened — a listener that runs later (or
   asynchronously) can then observe a different state than what actually
   triggered it.
4. Silent listener failures — if a listener throws, decide explicitly
   whether that should fail the triggering operation or just be logged and
   skipped, and say which, out loud.

**Drill.** Sketch a minimal `interface ParkingEventListener { void
onVehicleEntered(Vehicle v, ParkingSpot s); void onVehicleExited(Vehicle v,
ParkingSpot s, BigDecimal fee); }` and where `ParkingLot` would call it.

**Self-test.** Should the event carry the live `ParkingSpot` object or an
immutable snapshot (a small `record`) of the relevant fields at the moment of
the event?
> An immutable snapshot — ties back to module 6. If the event carries the
> live mutable object and a listener processes it slightly later (or the
> object's state changes before the listener runs), the listener can observe
> a state inconsistent with what actually happened, which is exactly the
> kind of subtle bug that's hard to reproduce and easy to introduce under
> time pressure.

---

## 9. State transitions

**Concept.** Many domain objects move through a defined set of states (a
`ParkingSession`: `ACTIVE → COMPLETED`; a `Bet`: `PLACED → SETTLED` or
`PLACED → VOIDED`) where not every transition is legal from every state.

**When it matters.** Any time the object has a status field, ask "what are
the legal transitions, and where is that enforced?" This is one of the
fastest ways to demonstrate senior-level thinking, and one of the fastest
ways to lose points if skipped — an unconstrained status setter is a
correctness bug waiting to happen (see the Emburse folder's Exercise 1 for
the canonical version of this: a check-then-act race on a status field is
exactly this failure mode plus concurrency).

**Tradeoffs.** A full state-machine abstraction (a `Map<State,
Set<State>>` of legal transitions, or the State design pattern with a class
per state) is usually overkill for an interview exercise. A guard clause per
transition method (`cancel()` throws/rejects if not currently `ACTIVE`) is
almost always the right amount of structure — reach for a real state-machine
object only if the interviewer pushes the domain to 4+ states with
non-trivial branching transitions.

**Pitfalls**
1. A public `setStatus(Status s)` with no guard — any caller can set any
   status from any state, silently permitting illegal transitions like
   `SETTLED → PLACED`.
2. Checking "is this transition legal" in the *caller* instead of the object
   itself — duplicates the rule at every call site and will drift.
3. Not deciding what happens on an illegal transition attempt (throw?
   return a result type? no-op?) — pick one and be consistent; silently
   ignoring it hides bugs.
4. Forgetting that "no transition happened" is itself a case to test —
   verify illegal transitions are actually rejected, not just that legal
   ones succeed.

**Drill.** Write `cancel()` on a `ParkingSession` that's only legal while
`status == ACTIVE`. Decide and justify: throw an exception, or return a
boolean/result?

**Self-test.** When would you choose a thrown exception vs. a result
type/boolean for an illegal transition, in an interview context?
> Exception if the caller calling it in that state represents a programming
> error / contract violation the caller should have prevented (e.g.
> cancelling a session you already know is completed because you hold a
> stale reference). A result type/boolean fits better if the illegal
> transition is an expected, recoverable outcome the caller needs to branch
> on in normal operation (e.g. "try to cancel — it may have already been
> auto-completed by another process, and that's a normal race, not a bug").
> Either answer is defensible if you state the reasoning — that's the actual
> thing being evaluated.

---

## 10. Validation and error handling

**Concept.** Deciding what counts as invalid input/state, where that check
lives, and what happens when it fails (exception type, error result,
rejection).

**When it matters.** Every method that takes external input or crosses a
trust boundary. In these exercises: can a `null` vehicle check in? Can a
negative parking duration occur? Can you check out a vehicle that never
checked in?

**Tradeoffs.** Checked exceptions vs. unchecked, exceptions vs. result
types (`Optional`, a small `Result<T, E>`), fail-fast vs. defensive — none of
these is universally "correct" in Java; the interview signal is whether you
**pick one convention and apply it consistently**, and whether you handle the
*boundary* (public API surface) rigorously while trusting internal code
that's already been validated (don't re-validate the same invariant three
layers deep — that's the "validation for scenarios that can't happen"
overengineering trap).

**Pitfalls**
1. `catch (Exception e) { return null; }` or an empty catch block — silently
   converts a real failure into an apparent success. This exact pattern is
   the #1 issue in the Emburse code-review file for a reason: it comes up
   constantly and reviewers are trained to look for it.
2. Validating the same thing redundantly at every layer instead of once at
   the boundary — wastes interview time and adds noise without adding
   safety.
3. Using exceptions for ordinary control flow (e.g. throwing to indicate "no
   free spot," a completely expected outcome under normal operation) instead
   of a return value that represents "no result" cleanly (`Optional<Spot>`).
4. Not distinguishing "this input is invalid" (caller's fault, reject
   immediately) from "this operation can't currently be completed" (valid
   input, but current state doesn't allow it — e.g. lot is full) — these
   often want different exception types or return shapes.

**Drill.** `ParkingLot.checkIn(Vehicle vehicle)` — list the 3 things you'd
validate, and for each, say whether it's an exception, an `Optional`, or a
result type, and why.

**Self-test.** Why is "no free spot" a bad candidate for a thrown exception?
> It's not exceptional — it's a normal, expected outcome of calling
> `checkIn` on a full lot during ordinary operation, and the caller very
> plausibly wants to handle it inline (show a "lot full" message) rather
> than unwind a stack via exception handling. Reserve exceptions for
> genuinely unexpected/programmer-error conditions (e.g. a `null` vehicle
> when the contract says non-null) — `Optional<ParkingSpot>` or a small
> result type communicates "this is a normal, expected branch" more
> honestly.

---

## 11. Extensibility vs. avoiding overengineering

**Concept.** The tension underlying almost every module above: build enough
structure to accommodate requirements you already know are coming, without
speculatively building for requirements that might never arrive (YAGNI —
You Aren't Gonna Need It).

**When it matters.** Every single design decision in a timed exercise. This
is also explicitly called out in the prep brief as something to flag: "if I
produce overengineered code, flag that" and "if I choose an inappropriate
data structure, flag that" are two sides of the same judgment failure.

**Tradeoffs.** Under-engineering costs you a bigger rewrite when Phase 2's
new requirement lands. Over-engineering costs you time you don't have in a
45–60 minute slot, and reads to an interviewer as not knowing when to stop —
arguably a worse signal than a slightly-too-simple Phase 1, because Phase 1
is expected to evolve (that's the whole point of the progressive format) and
recoverable, while a candidate who burns 20 minutes building a generic
plugin-strategy-factory system for a problem that had one requirement is
a harder thing to recover from within the time box.

**Pitfalls**
1. Building a generic/pluggable abstraction for a requirement that was
   stated once, with no signal more variants are coming.
2. Introducing a design pattern by name because it's recognizable
   ("I'll use the Strategy pattern here") rather than because the specific
   forces that motivate it are actually present.
3. Premature interfaces/DI/repositories — modules 1, 5, 7 all have this same
   failure mode; it's the single most common overengineering tell.
4. The inverse failure — hard-coding something so rigidly (e.g. a hard-coded
   `if (type.equals("car")) rate = 2; else if (type.equals("truck")) ...`
   chain) that the *stated* Phase 2 requirement (a new vehicle type, a new
   pricing rule) requires touching code in 4 places instead of adding one
   case — under-engineering has a real cost too, don't overcorrect into it.

**Drill.** State a one-sentence heuristic you'll actually apply live: "I add
an interface/abstraction when ___, and not before."

**Self-test.** What's a defensible version of that heuristic?
> "I add an abstraction when there are two real implementations (including a
> test double), or the interviewer has told me a second variant is coming
> — not because the domain sounds like it *could* have variants
> someday." Saying this heuristic out loud, once, near the start of an
> exercise is itself a strong signal — it tells the interviewer you're
> making a deliberate tradeoff, not defaulting to either extreme by habit.

---

## Before moving on

You should be able to, without notes: define encapsulation in one sentence,
give a real reason to prefer composition over inheritance, state your rule
for when a repository/interface is justified, and explain why an immutable
event snapshot beats passing a live mutable reference. If any of those are
shaky, redo that module's drill before starting
[`03-progressive-domain-exercises.md`](03-progressive-domain-exercises.md).
