# Java Concurrency in Practice

## Motivation

Chapter 1 built the general vocabulary of concurrency — race conditions,
critical sections, mutexes, semaphores, condition variables, deadlock,
livelock, starvation — using Java's `synchronized` keyword as one of
several illustrative snippets alongside Go and Python. That was
deliberately surface-level: the goal there was to establish concepts that
generalize to distributed systems. This chapter goes back down into one
specific, extremely common environment — the JVM — and treats Java
concurrency as a subject in its own right, because "how do you make this
thread-safe in Java" is one of the most frequently asked Staff-level
coding and design questions, and the strong answers depend on JVM-specific
mechanics (the Java Memory Model, `volatile`'s actual guarantee, what
`java.util.concurrent` gives you for free) that chapter 1's
language-agnostic treatment deliberately didn't cover.

This chapter assumes chapter 1's vocabulary throughout — if a term like
"race condition" or "critical section" is unfamiliar, start there.

## Intuition

Chapter 1 established that synchronization primitives rely on atomic
operations, with operating-system support for those that block and wake
threads, and that the CPU scheduler can
interleave threads at any instruction boundary. Java's `synchronized` is
specified by what it guarantees, mutual exclusion and memory visibility,
not by how a JVM implements it. What chapter 1 didn't cover is a
second, independent hazard that's specific to how modern CPUs and
compilers actually execute code: **visibility**. Two threads running on
different CPU cores don't necessarily see each other's writes to shared
memory immediately, or even in the order those writes actually happened —
each core can have its own cache, and the compiler and CPU are both
permitted to reorder instructions that don't have an observable effect
*within a single thread*, even if that reordering is very much observable
to a *second* thread watching the same memory. A lock (chapter 1) prevents
two threads from being in a critical section at the same time; it happens
to also fix visibility, but for a specific, second reason worth
understanding on its own — which is exactly what this chapter's first
section is about.

## Deep explanation

### The Java Memory Model and "happens-before"

The **Java Memory Model (JMM)**, formally specified in JLS Chapter 17, is
Java's contract about exactly what visibility and ordering guarantees are
provided (and, just as importantly, *not* provided) for shared memory
accessed by multiple threads without synchronization. Without any
synchronization at all, the JMM makes almost no guarantees: a write made
by thread A to a plain (non-`volatile`) field may never become visible to
thread B, may become visible arbitrarily late, or may become visible
out of order relative to A's other writes — none of this is a bug in the
JVM; it's explicitly permitted by the specification, because forbidding
it would prevent compiler and CPU optimizations (instruction reordering,
per-core caching) that matter for single-threaded performance and that are
invisible to correctly-synchronized code.

The JMM defines a **happens-before** relation (deliberately the same name,
and a closely related concept, to the happened-before relation from
chapter 9 of this section) that specifies exactly which actions are
guaranteed to be visible, in order, to which other actions. Two of its
most important rules for everyday Java code:

- **Monitor lock rule**: unlocking a monitor (leaving a `synchronized`
  block) happens-before any subsequent lock of that *same* monitor by
  another thread. This means everything a thread did *before* releasing a
  lock is guaranteed visible to any thread that subsequently *acquires*
  that same lock — this is the real, complete guarantee a `synchronized`
  block provides, and it's two guarantees bundled together (mutual
  exclusion, from chapter 1, and visibility, introduced here), not one.
- **Volatile variable rule**: a write to a `volatile` field happens-before
  any subsequent read of that same field by another thread.

This is precisely why a plain (non-`volatile`, non-`synchronized`)
boolean flag used to signal one thread to stop from another is a genuine,
real bug, not a theoretical nitpick:

<a id="fig-java-nonvolatile-flag"></a>
**Example 1.11.1: Java — a non-volatile boolean stop flag that may never become visible to the worker thread**

```java
class Worker extends Thread {
    private boolean running = true; // BUG: no visibility guarantee

    public void run() {
        while (running) {
            // do work
        }
    }

    public void stopRunning() {
        running = false; // may never become visible to the worker thread
    }
}
```

Without `volatile` (or a lock), the JVM is permitted to cache `running` in
a CPU register or core-local cache for the worker thread and never
re-read main memory at all — the loop can spin forever even though
`stopRunning()` was called and, from the calling thread's own
perspective, definitely executed. Declaring the field `volatile` fixes
this specific problem by invoking the volatile variable happens-before
rule: every read of a `volatile` field is guaranteed to see the most
recent write to it from any thread.

### What `volatile` does and does not guarantee

`volatile` guarantees visibility and ordering (via happens-before) for
reads and writes of that specific field — it does **not** provide
atomicity for compound operations. This is one of the most common,
concrete Java concurrency bugs:

<a id="fig-java-volatile-not-atomic"></a>
**Example 1.11.2: Java — `volatile int` with `counter++`, still not atomic despite the visibility guarantee**

```java
private volatile int counter = 0;

public void increment() {
    counter++; // NOT atomic, even though counter is volatile
}
```

`counter++` is still a read, an increment, and a write — three separate
operations — and `volatile` only guarantees that each individual read and
each individual write is visible and ordered correctly; it does nothing to
prevent two threads from both reading the same value before either writes
back, producing exactly the lost-update race condition from chapter 1,
volatile notwithstanding. This is a genuinely common interview trap
specifically because `volatile` *sounds* like it should fix this, and it
fixes a real, adjacent problem (visibility) while leaving the actual
compound-operation atomicity problem completely untouched.

The correct fixes are precisely the atomic-instruction-backed primitives
chapter 1 introduced in the abstract, now named concretely for Java:
`java.util.concurrent.atomic.AtomicInteger` (and its siblings
`AtomicLong`, `AtomicReference`, etc.), which wrap a compare-and-swap loop
internally to provide genuinely atomic compound operations like
`incrementAndGet()`, or a `synchronized` block/method around the
read-modify-write, or a `java.util.concurrent.locks.Lock` implementation.

<a id="fig-java-atomicinteger-fix"></a>
**Example 1.11.3: Java — `AtomicInteger.incrementAndGet()` providing genuine CAS-based atomicity**

```java
private final AtomicInteger counter = new AtomicInteger(0);

public void increment() {
    counter.incrementAndGet(); // genuinely atomic, CAS-based, no lock needed
}
```

### `synchronized` vs. `ReentrantLock`

Java's built-in `synchronized` keyword (chapter 1's mutex, made concrete)
is the simplest way to establish a critical section, using any object as
a monitor. `java.util.concurrent.locks.ReentrantLock` provides equivalent
mutual exclusion with additional capabilities `synchronized` doesn't
offer: `tryLock()` (attempt to acquire without blocking indefinitely, with
an optional timeout — directly useful for avoiding chapter 1's deadlock
scenario by backing off rather than waiting forever), interruptible lock
acquisition (a thread blocked waiting for the lock can be interrupted
rather than stuck unconditionally), and the ability to construct **fair**
locks (chapter 1's starvation discussion, made concrete: a fair lock
grants access in roughly the order threads requested it, at a real
throughput cost, versus the default unfair lock, which is faster on
average but can, in principle, let a newly-arriving thread barge ahead of
one that's been waiting far longer).

<a id="fig-java-reentrantlock-trylock"></a>
**Example 1.11.4: Java — `ReentrantLock` with `tryLock()` and a mandatory `finally` unlock**

```java
private final ReentrantLock lock = new ReentrantLock();

public void criticalSection() {
    if (lock.tryLock()) {
        try {
            // do work
        } finally {
            lock.unlock(); // must be in finally - a critical, common bug otherwise
        }
    } else {
        // couldn't acquire immediately - back off, retry, or fail fast,
        // rather than blocking indefinitely and risking deadlock
    }
}
```

The `finally` block releasing the lock is not a style preference — it's
the single most common `ReentrantLock` bug in production Java code:
`synchronized` blocks release their monitor automatically, even if an
exception is thrown inside; `ReentrantLock.unlock()` is a manual call, and
if an exception propagates out of the critical section before `unlock()`
executes, the lock is held forever, permanently blocking every other
thread that ever needs it — a self-inflicted, permanent deadlock with a
single thread as the sole cause, worth naming precisely as a known,
common failure mode rather than a theoretical footnote.

### `java.util.concurrent`: production-grade tools instead of hand-rolled primitives

Chapter 1 argued that hand-rolled synchronization is a common source of
subtle bugs, and that reaching for well-tested, higher-level abstractions
is the right default. In Java, that default is the `java.util.concurrent`
package (introduced in Java 5, largely designed by Doug Lea), and it's
worth knowing its major pieces concretely rather than only knowing they
exist:

- **`ExecutorService` and thread pools** — rather than manually creating
  and managing `Thread` objects (platform threads are expensive to create,
  and unbounded
  thread creation under load is itself a resource-exhaustion failure
  mode), an `ExecutorService` manages a pool of reusable worker threads
  and a work queue, directly analogous to section 02's competing-consumers
  pattern applied to in-process work instead of a message queue. Sizing a
  thread pool involves the exact same considerations as section 04
  chapter 8's connection pool sizing: too few threads under-utilizes
  available concurrency and becomes a throughput bottleneck; too many
  threads increases context-switching overhead and can exhaust memory (each
  thread reserves its own stack) or overwhelm a downstream dependency the
  pool's tasks call into — the correct sizing depends on whether the work
  is CPU-bound (roughly, number of cores) or I/O-bound (potentially far
  more threads than cores, since most of each thread's time is spent
  blocked waiting on I/O rather than consuming CPU). That sizing advice is
  for platform threads. Since Java 21, **virtual threads** are cheap enough
  to create one per blocking task
  (`Executors.newVirtualThreadPerTaskExecutor()`) and should not be pooled;
  protect a downstream dependency with a `Semaphore` or its connection pool
  rather than with a thread-pool size.
- **`ConcurrentHashMap`** — a hash map supporting safe concurrent
  access without external locking, achieving much higher throughput
  under contention than a `synchronized`-wrapped `HashMap` would, by
  partitioning its internal locking to a fine granularity (historically,
  separate locks per bucket segment; modern implementations use even
  finer-grained, largely CAS-based synchronization per bin) rather than
  one single lock guarding the entire map — a concrete, in-process
  instance of exactly the pattern section 01 chapter 8 described for
  distributed partitioning: spreading contention across many independent
  units instead of funneling everything through one shared point.
- **`CompletableFuture`** — represents a value that will become available
  asynchronously, with a rich API for composing dependent asynchronous
  operations (`thenApply`, `thenCompose`, `allOf`) without manually
  managing callback threading or blocking — the standard modern
  replacement for hand-rolled callback-passing or raw `Future.get()`
  blocking, and Java's version of the same async-composition problem
  every language with asynchronous I/O has to solve.
- **`CountDownLatch`, `Semaphore`, `CyclicBarrier`** — concrete, ready-made
  implementations of coordination patterns chapter 1 introduced
  abstractly: `Semaphore` is precisely chapter 1's semaphore (bounding
  concurrent access to N); `CountDownLatch` lets one or more threads wait
  until a set of operations completed elsewhere finish (a one-time
  gate); `CyclicBarrier` lets a fixed set of threads each wait for all the
  others to reach a common point before any of them proceeds, reusably
  across multiple rounds.

### `ThreadLocal`: giving each thread its own copy instead of sharing

Chapter 1 mentioned that one way to avoid shared-mutable-state hazards
entirely is to not share the state — `ThreadLocal<T>` is Java's concrete
mechanism for exactly this: each thread accessing a `ThreadLocal` variable
gets its own independent copy, invisible to and unaffected by other
threads' copies of the same variable, sidestepping every synchronization
concern in this chapter for state that's genuinely per-thread by nature
(a per-request context object in a thread-per-request server model, for
instance, or a `SimpleDateFormat` instance, which is famously not
thread-safe to share, but is safe and efficient to keep one-per-thread).

The concrete, common operational hazard: in a **pooled-thread** execution
model (the norm with platform threads — thread pools, per above, reuse threads across
many tasks rather than creating a new thread per task), a `ThreadLocal`
value set during one task's execution **persists on that thread** after
the task completes, because the thread itself isn't destroyed — it's
returned to the pool and reused for a subsequent, unrelated task, which
will see whatever was left in that `ThreadLocal` by the previous task
unless it was explicitly cleared. This is a genuine, recurring source of
subtle bugs (and, in security-sensitive contexts — a `ThreadLocal` holding
authentication or tenant context — a genuine data-leakage risk across
unrelated requests) and the standard, necessary discipline is to always
call `remove()` on a `ThreadLocal` in a `finally` block once a task
finishes using it, exactly mirroring the `ReentrantLock.unlock()`
discipline above.

### A concrete Java deadlock, and how it maps to chapter 1

Chapter 1's abstract deadlock example (two threads acquiring two locks in
opposite order) is directly reproducible in Java:

<a id="fig-java-concrete-deadlock"></a>
**Example 1.11.5: Java — a live, reproducible deadlock from two threads locking in opposite order**

```java
Object lockA = new Object();
Object lockB = new Object();

// Thread 1
synchronized (lockA) {
    synchronized (lockB) { /* ... */ }
}

// Thread 2
synchronized (lockB) {
    synchronized (lockA) { /* ... */ }
}
```

If both threads execute concurrently and each acquires its first lock
before either attempts its second, neither can proceed — a live,
reproducible instance of chapter 1's cyclic wait-for graph. Java provides
a concrete diagnostic tool for exactly this situation: a **thread dump**
(triggerable via `jstack`, or a `SIGQUIT` signal, or numerous JVM
monitoring tools) shows every thread's current stack trace and, critically,
explicitly reports detected deadlocks by name, listing which threads are
waiting on which monitors held by which other threads — the practical,
production incident-response tool a Staff engineer is expected to know
about and reach for, rather than only being able to discuss deadlock in
the abstract.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| `synchronized` | Simple, automatic release even on exception, sufficient for most critical sections | No timeout/tryLock, no fairness control, cannot be interrupted while waiting |
| `ReentrantLock` | `tryLock`/timeouts, interruptible waiting, optional fairness | Manual `unlock()` in `finally` required — a real, common bug source if omitted |
| `volatile` | Cheap visibility guarantee for simple flags/references | No atomicity for compound operations (`x++`, check-then-act) |
| `AtomicInteger`/CAS-based types | Genuine atomicity for simple compound operations, no blocking | Limited to the specific operations they support; not a general substitute for locking complex multi-field invariants |
| `ConcurrentHashMap` over synchronized `HashMap` | Much higher throughput under contention via fine-grained internal locking | More complex internal behavior (e.g., some compound operations still need `compute`/`merge` for atomicity) |
| Larger thread pool | More concurrency for I/O-bound work | More context-switching overhead and memory for CPU-bound work; can overwhelm a downstream dependency |
| `ThreadLocal` | Sidesteps synchronization entirely for genuinely per-thread state | Must be explicitly cleared in pooled-thread environments, or stale/leaked data crosses into unrelated tasks |

## When you would NOT reach for hand-rolled synchronization in Java

Consistent with chapter 1's general guidance, most production Java code
should reach for `java.util.concurrent`'s tested abstractions
(`ExecutorService`, `ConcurrentHashMap`, `AtomicInteger`,
`CompletableFuture`) rather than hand-rolled `synchronized` blocks around
custom data structures — the concurrent collection and executor
implementations have had their correctness and performance characteristics
extensively validated, while a hand-rolled equivalent is a fresh
opportunity to reproduce the exact bug classes (lost updates, visibility
bugs, deadlock) this chapter and chapter 1 describe. Reach for raw
`synchronized`/`ReentrantLock` specifically for protecting an
application-specific invariant spanning multiple fields or operations that
no existing concurrent collection or utility already expresses.

## Common Interview Questions

- What does the Java Memory Model's happens-before relation actually
  guarantee, and how does a `synchronized` block provide it?
- Why is `counter++` unsafe on a `volatile int`, even though `volatile`
  is specifically about thread safety?
- What's the difference between `synchronized` and `ReentrantLock`, and
  why must `ReentrantLock.unlock()` always be called in a `finally`
  block?
- How does `ConcurrentHashMap` achieve higher throughput than a
  synchronized `HashMap` under contention?
- What's the operational hazard of using `ThreadLocal` with a pooled
  thread executor, and how do you avoid it?
- How would you diagnose a suspected deadlock in a running Java
  application?

## Staff-level Follow-ups

- "A production Java service intermittently hangs under load, and a
  thread dump shows two threads each waiting on a lock the other holds.
  Walk me through your fix, both immediate and structural."
- "Your team is debugging a bug where a `volatile` flag doesn't seem to
  stop a worker thread reliably. On closer inspection, it's actually a
  compound `volatile int` counter, not a simple flag. Explain the actual
  bug."
- "A service using a thread-per-request model with `ThreadLocal` request
  context, now migrated to a pooled executor, is occasionally leaking one
  user's context into another user's request. Diagnose and fix."
- "How would you size a thread pool differently for a service making
  blocking database calls versus one performing CPU-bound image
  processing?"

## Common Mistakes

- Assuming `volatile` makes compound operations like `counter++` atomic.
- Forgetting to call `unlock()` in a `finally` block with
  `ReentrantLock`, causing a permanent lock leak on an exception path.
- Hand-rolling synchronization logic instead of reaching for
  `java.util.concurrent`'s tested abstractions.
- Using `ThreadLocal` in a pooled-thread executor without clearing it,
  leaking state across unrelated tasks.
- Sizing a thread pool the same way for CPU-bound and I/O-bound work,
  ignoring that the right size differs substantially between the two.

## Red Flags

- Cannot explain what the happens-before relation guarantees or how a
  lock provides it.
- Believes `volatile` alone makes a read-modify-write operation safe.
- Unaware that `ReentrantLock.unlock()` must be called manually and in a
  `finally` block.
- Cannot explain why `ConcurrentHashMap` outperforms a synchronized
  `HashMap` under contention.
- Unfamiliar with `ThreadLocal`'s pooled-executor leakage hazard.

## Key Takeaways

- The Java Memory Model's happens-before relation is the real, complete
  guarantee behind `synchronized` and `volatile` — it covers visibility
  and ordering across threads, a distinct concern from chapter 1's mutual
  exclusion, that both mechanisms happen to also provide.
- `volatile` guarantees visibility and ordering for individual reads/
  writes of a field but never atomicity for compound operations —
  `AtomicInteger` and friends (CAS-based) or explicit locking are needed
  for that.
- `ReentrantLock` offers `tryLock`, timeouts, interruptibility, and
  fairness beyond what `synchronized` provides, at the cost of requiring
  manual, `finally`-guaranteed unlocking.
- `java.util.concurrent`'s executors, concurrent collections, and
  `CompletableFuture` are the correct default over hand-rolled
  synchronization, directly following chapter 1's general guidance to
  prefer tested, higher-level abstractions.
- `ThreadLocal` sidesteps synchronization for genuinely per-thread state
  but requires explicit clearing in pooled-thread environments to avoid
  leaking state across unrelated tasks.
- Every deadlock, livelock, and starvation scenario from chapter 1 is
  directly and concretely reproducible in Java, and `jstack`/thread dumps
  are the practical, production diagnostic tool for detecting and
  confirming a live deadlock.
