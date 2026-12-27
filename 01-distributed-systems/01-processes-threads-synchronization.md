# Processes, Threads, and Synchronization

## Motivation

Every distributed system is, at its lowest level, a collection of processes
communicating over an unreliable network. Before you can reason about what
happens when a network partition splits a cluster, you need to be precise
about what happens when two threads inside a single process touch the same
memory at the same time — because the failure modes of distributed systems
are, in a very real sense, the failure modes of concurrent systems with the
constant of shared memory removed and the constant of "the network can lose,
delay, or duplicate anything" added.

Staff-level interviewers care about this chapter not because they expect you
to hand-write a spinlock, but because your mental model of concurrency
determines whether you reach for the right primitive later, under pressure,
when a production incident is actively losing money. An engineer who
understands *why* a mutex exists, not just how to call `lock()`, is the
engineer who can look at a Kafka consumer group rebalance and immediately
see that it's the same starvation problem they saw in a thread pool five
years earlier, wearing a different hat.

This chapter builds the vocabulary — process, thread, race condition,
critical section, mutex, semaphore, deadlock, livelock, starvation — that
every later chapter assumes you already have.

## Intuition

Think of a commercial kitchen. A **process** is a kitchen: it has its own
counter space, its own set of knives, its own fridge — nothing in one
kitchen is directly visible or reachable from another kitchen. If the
lasagna kitchen wants the tomato sauce recipe from the pasta kitchen, someone
has to physically carry a written copy across — there's no way to "just look
at" the other kitchen's counter.

A **thread** is a cook working inside that kitchen. Multiple cooks can work
in the same kitchen at the same time, and because they share the same
counter, the same fridge, the same knives, they can hand things to each
other instantly — no carrying required. But that speed comes at a cost:
if two cooks reach into the fridge for the last egg at the same time, without
coordinating, you get a collision. That collision — two independent threads
of control touching the same shared resource without an agreed protocol — is
the entire reason synchronization primitives exist.

This analogy also explains the fundamental *distributed systems* problem
that this chapter sets up: multiple kitchens (processes across machines)
cannot share a fridge. Every "shared" resource across a network is not
actually shared — it's a copy, a message, or a lock request that has to
travel, and travel takes time and can fail. Everything from two-phase commit
to Raft is downstream of that one fact.

## Deep explanation

### Processes

A process is the operating system's unit of resource ownership: it owns a
virtual address space, file descriptors, and at least one thread of
execution. The OS kernel maintains a process control block (PCB) per
process — memory map, open file table, signal handlers, scheduling state
(running, ready, blocked), and CPU register snapshot when not running.

By default, a process cannot read or write another's memory. If process A
wants to give data to process B, it needs an explicit inter-process
communication (IPC) mechanism. Some, such as pipes and sockets, pass every
message through the kernel. Shared memory involves the kernel to set up the
mapping, after which both processes read and write the pages directly:

- **Pipes** — a unidirectional byte stream, typically parent-to-child.
- **Unix domain sockets** — bidirectional, can pass file descriptors between
  processes on the same host.
- **Shared memory segments** — the OS maps the same physical page into both
  processes' virtual address spaces. It is opt-in (`shmget`, or `mmap` with
  `MAP_SHARED`, for example), unlike sharing between threads, and the
  processes must still synchronize their access.
- **Message queues / sockets over loopback or the network** — the general
  case, and the one that generalizes to distributed systems.

This isolation is a deliberate safety boundary: a bug in one process cannot
corrupt another process's memory. That's why a browser puts each tab in its
own process — a renderer crash in one tab shouldn't corrupt another tab's
state.

### Threads

A thread is a schedulable sequence of instructions that shares its parent
process's address space, open file descriptors, and most other process-level
resources, but has its own program counter, register set, and stack. Because
threads within a process share memory, communication between them is just...
touching the same variable. No serialization, no kernel round-trip, no
copying. This is why threads are so much faster to communicate across than
processes — and exactly as much more dangerous, because now every write to
shared state is a place a bug can hide.

The OS scheduler doesn't generally know or care whether a given thread
belongs to the same process as another — it schedules threads (or in Linux's
case, "tasks," since Linux doesn't distinguish processes and threads at the
kernel scheduling level — a thread is just a task that shares a memory
descriptor with other tasks) onto CPU cores according to a scheduling policy
(for ordinary tasks on Linux, the fair scheduler: CFS in older kernels,
EEVDF since 6.6). At any instant on
a machine with fewer cores than runnable threads, the scheduler is
time-slicing: giving each thread a small quantum of CPU time before
preempting it and running another. A thread can be preempted between any two
instructions when the OS regains control of the CPU, for example on a timer
interrupt, and on several cores threads also run truly in parallel. This is
the root of race conditions: you cannot assume that a sequence of operations you wrote
consecutively in source code will execute back-to-back without another
thread interleaving in between.

### Race conditions

A race condition occurs when the correctness of a computation depends on the
relative timing of concurrent operations on shared state, and that timing
is not otherwise constrained.

Consider a naive counter increment shared by two threads:

<a id="fig-pseudocode-counter-increment"></a>
**Example 1.1.1: Pseudocode — a single-line increment that looks atomic but isn't**

```
counter = counter + 1
```

This single line of source code is not atomic. It compiles to (roughly):

<a id="fig-pseudocode-load-add-store"></a>
**Example 1.1.2: Pseudocode — the LOAD/ADD/STORE steps `counter = counter + 1` actually compiles to**

```
LOAD  counter -> register
ADD   register, 1
STORE register -> counter
```

Here it is as real, runnable code rather than pseudocode, so the bug is
concrete rather than theoretical:

<a id="fig-java-race-condition-demo"></a>
**Example 1.1.3: Java — two threads incrementing a shared counter, demonstrating a real lost-update bug**

```java
public class RaceConditionDemo {
    static int counter = 0;

    public static void main(String[] args) throws InterruptedException {
        Runnable incrementALot = () -> {
            for (int i = 0; i < 100_000; i++) {
                counter = counter + 1; // NOT atomic - see below
            }
        };

        Thread t1 = new Thread(incrementALot);
        Thread t2 = new Thread(incrementALot);
        t1.start();
        t2.start();
        t1.join();
        t2.join();

        // Intended 200_000. The actual value is nondeterministic and may be
        // lower, because concurrent increments can overwrite one another.
        System.out.println(counter);
    }
}
```

If two threads execute the increment concurrently, the scheduler can
interleave them as:

<a id="fig-race-condition-interleaving"></a>
**Figure 1.1.1: interleaved reads produce a lost update**

```mermaid
sequenceDiagram
    participant T1 as Thread 1
    participant Mem as counter (memory)
    participant T2 as Thread 2

    T1->>Mem: LOAD counter (0)
    T2->>Mem: LOAD counter (0)
    T1->>T1: ADD 1 -> 1
    T2->>T2: ADD 1 -> 1
    T1->>Mem: STORE 1
    T2->>Mem: STORE 1
    Note over Mem: Final value is 1, not 2.<br/>One increment was lost.
```

Both threads believed they were incrementing from a fresh read, and one
increment is silently lost. This is called a **lost update**, a very common
concurrency bug in production systems — usually hiding
behind an innocuous-looking `count += 1`, `balance -= amount`, or
"read-modify-write" pattern against a cache or database row without an
atomic operation or lock.

The region of code where this hazard exists — where a thread reads and
later writes shared state, such that another thread's interleaved access
would produce a wrong result — is called the **critical section**. The
entire discipline of synchronization primitives exists to make critical
sections behave as if they executed atomically, i.e., as if no other thread
could observe or interfere with the intermediate states.

### Why "just don't share state" doesn't fully work

The obvious fix — give each thread its own copy of the counter and sum at
the end — works for this toy example, but production systems have
irreducibly shared state: a connection pool with a fixed number of
connections, a cache with a fixed capacity, an in-memory index that all
request-handling threads need to query and occasionally update, a database
row representing an account balance. You cannot partition away shared
mutable state in general; you can only control access to it.

### Mutexes

A **mutex** (mutual exclusion lock) is a primitive that guarantees at most
one thread can hold it at a time. A thread calls `lock()` before entering a
critical section and `unlock()` after leaving it. If another thread calls
`lock()` while the mutex is held, it blocks (is descheduled and placed in a
wait queue) until the holder calls `unlock()`.

<a id="fig-java-mutex-increment"></a>
**Example 1.1.4: Java — fixing the lost update with a `synchronized` block around the increment**

```java
private final Object lock = new Object();
private int counter = 0;

void increment() {
    synchronized (lock) {
        counter = counter + 1;
    }
}
```

Fixing the interleaving from before:

<a id="fig-mutex-fixes-interleaving"></a>
**Figure 1.1.2: a mutex serializes the two threads, so no update is lost**

```mermaid
sequenceDiagram
    participant T1 as Thread 1
    participant M as Mutex
    participant T2 as Thread 2

    T1->>M: lock() - acquired
    T2->>M: lock() - blocks (already held)
    T1->>T1: counter = counter + 1
    T1->>M: unlock()
    M->>T2: lock() - acquired
    T2->>T2: counter = counter + 1
    T2->>M: unlock()
    Note over T1,T2: Final value is 2. No lost update.
```

Under the hood, a mutex is not "a boolean that you check." A naive
`while (locked) {}` spin-check-and-set is itself a race condition (the check
and the set are two separate operations, and two threads can both see
`locked == false` before either sets it). Real mutex implementations use a
hardware-provided atomic instruction, typically **compare-and-swap (CAS)**,
which reads a memory location, compares it to an expected value, and
conditionally writes a new value. Atomic means that no other core can
observe or interleave with a half-done operation. CAS and other atomic
instructions are common building blocks of mutexes, semaphores and condition
variables, but not the whole of them: putting a thread to sleep and waking
it again needs the operating system (on Linux, usually through futexes).

Here CAS is not just described but used directly — this is roughly what a
mutex's uncontended fast path is actually doing:

<a id="fig-go-cas-spinlock"></a>
**Example 1.1.5: Go — a hand-rolled spinlock built directly on `CompareAndSwapInt32`**

```go
var locked int32 // 0 = free, 1 = held

func acquire() {
    // CompareAndSwapInt32 atomically checks "is locked == 0?" and, only if
    // so, sets it to 1 - as one indivisible hardware operation. If another
    // goroutine already flipped it to 1 first, the CAS fails and we spin.
    for !atomic.CompareAndSwapInt32(&locked, 0, 1) {
        // busy-wait; a real mutex would park the goroutine instead of
        // spinning indefinitely, but the acquire step itself is this CAS.
    }
}

func release() {
    atomic.StoreInt32(&locked, 0)
}
```

Go's standard library builds the same guarantee into a reusable type, so
application code never has to hand-roll the CAS loop above:

<a id="fig-go-mutex-counter"></a>
**Example 1.1.6: Go — `sync.Mutex` wrapping the same counter, without hand-rolling CAS**

```go
type Counter struct {
    mu    sync.Mutex
    value int
}

func (c *Counter) Increment() {
    c.mu.Lock()
    defer c.mu.Unlock()
    c.value++
}
```

### Semaphores

A mutex allows exactly one holder. A **semaphore** generalizes this to *N*
concurrent holders — useful when a resource can tolerate limited but not
unlimited concurrent access, such as a connection pool with 10 connections
or a rate limiter allowing 5 concurrent in-flight requests to a downstream
dependency.

A semaphore maintains an internal counter initialized to *N*. `acquire()`
atomically decrements the counter and blocks the caller if the result would
be negative; `release()` atomically increments it and wakes a waiting
thread if any are blocked.

<a id="fig-python-semaphore"></a>
**Example 1.1.7: Python — `threading.Semaphore(3)` capping concurrent calls to a downstream dependency**

```python
import threading

# Allow at most 3 concurrent calls to a downstream dependency.
db_semaphore = threading.Semaphore(3)

def query_downstream():
    with db_semaphore:
        return call_external_database()
```

A mutex resembles a semaphore with *N=1* in that both admit one holder at a
time, but they are not interchangeable. A mutex has an owner: the thread
that locked it is the one that must unlock it. A semaphore has none, so any
thread may release it, which makes it usable for signalling between threads.
Ownership is also what lets some mutexes offer priority inheritance. POSIX
treats the two as distinct primitives (`pthread_mutex_t` and `sem_t`).

### Condition variables

A mutex alone can express "only one thread here at a time," but not "wait
until some condition becomes true, then proceed." Consider a bounded queue:
a consumer thread wants to block when the queue is empty, and wake up when a
producer adds an item.

A naive spin loop —

<a id="fig-python-spin-loop"></a>
**Example 1.1.8: Python — a naive busy-wait spin loop that burns CPU checking an empty queue**

```python
while queue.is_empty():
    pass  # burn CPU checking repeatedly
```

— wastes CPU and, worse, can hold the lock protecting the queue while
spinning, starving the very producer it's waiting on. A **condition
variable** solves this: it lets a thread atomically release a mutex and
block, to be woken only when another thread signals the condition variable
after changing the state the waiter cares about.

<a id="fig-python-bounded-queue"></a>
**Example 1.1.9: Python — a bounded queue using `threading.Condition` to block without spinning**

```python
import threading

class BoundedQueue:
    def __init__(self, capacity):
        self.capacity = capacity
        self.items = []
        self.lock = threading.Lock()
        self.not_empty = threading.Condition(self.lock)
        self.not_full = threading.Condition(self.lock)

    def put(self, item):
        with self.not_full:
            while len(self.items) >= self.capacity:
                self.not_full.wait()
            self.items.append(item)
            self.not_empty.notify()

    def get(self):
        with self.not_empty:
            while len(self.items) == 0:
                self.not_empty.wait()
            item = self.items.pop(0)
            self.not_full.notify()
            return item
```

Two details here matter for an interview-level understanding, and both are
subtle enough that it's worth walking through exactly what goes wrong if you
get them wrong.

#### Why `wait()` must atomically release the lock and block

`wait()` has to do two things: (a) give up the lock, so some other thread
can get in and change the state being waited on, and (b) start listening
for a notification. If those two things were separate, non-atomic steps,
there would be a window between them during which the lock is free but the
waiter isn't registered to receive a signal yet. Here is exactly how that
window causes a permanently lost notification, known as the **lost wakeup**
problem:

<a id="fig-lost-wakeup-timeline"></a>
**Figure 1.1.3: a lost wakeup, caused by a non-atomic release-then-listen**

```mermaid
sequenceDiagram
    participant C as Consumer
    participant L as Lock
    participant P as Producer

    C->>L: checks queue - empty
    C->>L: releases lock (step a)
    Note over C,L: GAP - lock is free, but consumer<br/>has not started listening yet (step b)
    P->>L: acquires lock
    P->>P: adds item to queue
    P->>C: notify() - nobody listening, signal is lost
    P->>L: releases lock
    C->>C: now starts listening (step b, too late)
    Note over C: Blocks forever - the item is<br/>sitting in the queue, but the<br/>notification that would have woken<br/>the consumer already fired and vanished.
```

`wait()`'s actual contract closes this gap: releasing the lock and
registering to receive the next notification happen as a single, indivisible
step — there is no instant at which the lock is free but the waiter isn't
yet listening. That's the specific guarantee that makes condition variables
safe to use at all, and it's also why `wait()` re-acquires the lock
atomically before returning — the thread should never observe a moment where
it's "awake" but not holding the lock it needs to safely re-check state.

#### Why `wait()` must be called inside a `while` loop, not `if`

This is a separate issue from the lost wakeup, and it's about what happens
*after* a thread correctly wakes up. Waking up does not mean "the condition
I was waiting for is now true for me" — it only means "go re-acquire the
lock and check again." Using `if` instead of `while` breaks that, because
`if` only checks the condition once, before sleeping, and then trusts that
check forever after waking:

<a id="fig-python-wait-if-broken"></a>
**Example 1.1.10: Python — the broken `if`-based `get()` that pops from an empty queue after a stale wakeup**

```python
def get(self):
    with self.not_empty:
        if len(self.items) == 0:
            self.not_empty.wait()
        item = self.items.pop(0)   # runs unconditionally after the if-block
        self.not_full.notify()
        return item
```

Concretely, with two consumers `C1` and `C2` and one producer `P`, starting
from an empty queue, where only `C2` is waiting when the item arrives:

<a id="fig-while-vs-if-timeline"></a>
**Figure 1.1.4: `if` lets a second, stale waiter pop from an empty queue**

```mermaid
sequenceDiagram
    participant C1 as Consumer 1
    participant C2 as Consumer 2
    participant P as Producer

    C2->>C2: checks queue - empty, calls wait()
    P->>P: adds one item, calls notify()
    Note over C2: woken, but must still<br/>re-acquire the lock
    C1->>C1: calls get(), takes the lock first
    Note over C1: queue not empty, pops<br/>the one item. Queue now empty.
    C2->>C2: wait() returns, re-acquires lock
    Note over C2: with `if`: falls straight through -<br/>pops from an EMPTY queue and raises<br/>IndexError - C2 never re-checked.
```

`C2` was legitimately woken, but waking it did not reserve the item for it:
`notify()` wakes one waiter, and that waiter still has to compete for the
lock with any thread that is just arriving. `C1` gets the lock first and
takes the item; by the time `C2` gets the lock, the item is already gone —
yet `C2`'s `if` already committed to proceeding, because it only checked the
condition once, before it ever went to sleep. This is a more common
real-world cause of this bug than a true OS-level spurious wakeup: threads
legitimately competing for a single unit of availability (`notify_all()`,
which wakes every waiter, produces the same failure).

The fix, `while len(self.items) == 0: self.not_empty.wait()` (as used in
`BoundedQueue` above), re-evaluates the condition every time the thread
regains the lock, including after waking up — so `C2` sees the queue is
empty again and correctly goes back to waiting, instead of popping from
nothing. Note this doesn't create a new race: the entire sequence from
`wait()` returning through the `pop()` runs while continuously holding the
same lock, with no release in between, so nothing else can act on `items`
between the re-check and the pop — `wait()` is the *only* point in this
method where the lock is ever given up.

### Deadlock, livelock, and starvation

These three failure modes recur, in different clothing, at every layer up
to distributed consensus, so it's worth being precise about the difference.

**Deadlock**: a cycle of threads each holding a resource the next one in the
cycle is waiting for, with no thread able to proceed.

<a id="fig-deadlock-cycle"></a>
**Figure 1.1.5: a two-thread, two-lock cyclic wait**

```mermaid
flowchart LR
    T1[Thread 1] -- holds --> A[Lock A]
    T1 -- waits for --> B[Lock B]
    T2[Thread 2] -- holds --> B
    T2 -- waits for --> A
```

The classic cause: two threads acquire two locks in opposite order. This is
real, runnable code that deadlocks every time, because a barrier holds both
threads until each has its first lock. Remove the barrier and it almost
never hangs, since one thread usually finishes before the other starts —
which is exactly what makes this bug class so dangerous in production: it's
timing-dependent, and can pass every test before it appears:

<a id="fig-python-deadlock-demo"></a>
**Example 1.1.11: Python — a real, runnable two-lock deadlock caused by opposite acquisition order**

```python
import threading

lock_a = threading.Lock()
lock_b = threading.Lock()
# Only here to force the unlucky timing: both hold their first lock.
both_hold_first_lock = threading.Barrier(2)

def thread_1():
    with lock_a:
        both_hold_first_lock.wait()
        with lock_b:  # acquires A, then B
            pass

def thread_2():
    with lock_b:
        both_hold_first_lock.wait()
        with lock_a:  # acquires B, then A - opposite order
            pass

t1 = threading.Thread(target=thread_1)
t2 = threading.Thread(target=thread_2)
t1.start()
t2.start()
t1.join()  # hangs forever: each thread holds the lock
t2.join()  # the other one needs next
```

The standard prevention technique is **lock ordering**: establish a global
total order over all locks (e.g., by memory address, or by a fixed
application-level ranking) and require every thread to acquire locks in that
order. If both threads always acquire `lock_a` before `lock_b`, the cyclic
wait can never form. The guarantee covers only the ordered locks, and only if
every code path follows the order; a deadlock through message queues, thread
pool exhaustion or an unranked lock is still possible. This exact idea reappears in distributed systems as
deadlock avoidance in distributed transaction managers, and as the reason
two-phase locking protocols in databases need a fixed lock acquisition
order or a wait-die/wound-wait scheme to avoid cross-transaction deadlocks.

**Livelock**: threads are not blocked — they are actively executing — but no
thread makes forward progress, because they keep reacting to each other in a
way that undoes progress. The canonical example is two threads that each
detect a potential deadlock and both back off and retry, but do so in a
synchronized way that causes them to collide again on the retry, forever.
This is a big reason naive retry-on-conflict schemes need **randomized
backoff**: without jitter, synchronized retries can keep re-colliding
indefinitely (a phenomenon most engineers first meet as Ethernet's original
CSMA/CD backoff design, and meet again as the "thundering herd" problem when
a cache expires and every request handler retries the origin at the same
instant).

**Starvation**: the system as a whole is making progress, but one specific
thread waits indefinitely because it never gets scheduled or never wins a
lock. A lock that lets newly arriving threads overtake waiting ones (an
unfair lock) can do this, and a fair lock, such as one with a FIFO wait
queue, prevents that case at some cost in throughput. CPU starvation is a
scheduling problem, addressed by the scheduler's fairness or by raising the
priority of long-waiting threads (aging).

**Priority inversion** is a related problem with its own fix: a high-priority
thread waits for a lock held by a low-priority one, which medium-priority
threads keep preempting. This caused the Mars Pathfinder's watchdog resets in
1997. **Priority inheritance** temporarily gives the lock holder the waiter's
priority so it can finish and release. It does not prevent starvation in
general.

### Staff Engineer perspective: why this matters beyond a single process

Every one of these three failure modes has a direct distributed analogue,
and interviewers will probe whether you see the connection:

- **Distributed deadlock**: two services each hold a resource (a database
  row lock, a distributed lock in Redis/ZooKeeper) that the other needs,
  and each is waiting on a network call to the other before releasing it.
  Distributed deadlock detection is strictly harder than single-process
  deadlock detection because there's no shared memory to inspect a global
  wait-for graph from — you need either a centralized coordinator building
  that graph from reported edges, or a timeout-based heuristic (which trades
  precision for the ability to detect deadlock without global state).
- **Distributed livelock**: two nodes each detect a conflicting write
  (e.g., optimistic concurrency control version mismatch) and both retry
  immediately, colliding again. This is why distributed retry logic almost
  universally requires exponential backoff with jitter — the same fix as
  the single-process case, just applied across a network instead of across
  threads.
- **Distributed starvation**: a rebalancing Kafka consumer group can starve
  a specific consumer of partitions if rebalances happen faster than that
  consumer can catch up; a poorly tuned rate limiter can systematically
  starve one tenant in a multi-tenant system if it doesn't provide fairness
  guarantees per tenant.

The single most important structural fact to internalize before the next
chapter: **within a process, shared memory + atomic CPU instructions gives
you tools (CAS, mutexes) that let you build "the operation either fully
happened or fully didn't" guarantees cheaply.** Across a network, you cannot
get an atomic compare-and-swap between two machines for free — a message can
be delayed, lost, duplicated, or reordered, and the receiving machine can
crash between receiving a message and acting on it. Every distributed
systems technique in the chapters that follow (consensus, quorums, vector
clocks, idempotency keys) exists because the network destroys the
assumptions that made single-process synchronization tractable.

<a id="fig-single-process-vs-distributed"></a>
**Figure 1.1.6: the guarantee CAS gives for free locally has to be rebuilt, at a cost, once the network is involved**

```mermaid
flowchart TD
    subgraph Single Process
        A1[Shared memory] --> A2[Atomic CAS instruction]
        A2 --> A3[Mutex / semaphore]
        A3 --> A4["Critical section behaves as if atomic"]
    end
    subgraph Distributed System
        B1["No shared memory -<br/>only message passing"] --> B2["Network can delay,<br/>drop, duplicate, reorder"]
        B2 --> B3["No free atomic CAS<br/>across machines"]
        B3 --> B4["Need consensus, quorums,<br/>idempotency, vector clocks"]
    end
    A4 -.->|"the guarantee that must be<br/>rebuilt without shared memory"| B4
```

### Tradeoffs

| Primitive | Guarantees | Cost | When to prefer |
|---|---|---|---|
| Mutex | Exclusive access, one holder | Blocking; contention serializes all callers | Short, simple critical sections protecting a single invariant |
| Semaphore | Up to N concurrent holders | Slightly more bookkeeping than a mutex | Bounding concurrency against a resource with capacity N (connection pool, downstream rate limit) |
| Condition variable | Wait-for-state-change without busy polling | Requires careful use of `while`, not `if`, around the wait | Producer/consumer patterns, bounded queues |
| Lock-free / CAS-based structures | No blocking; progress guaranteed for at least one thread | Much harder to reason about and get correct (ABA problem, memory reclamation) | Extremely hot paths where lock contention is a measured bottleneck — not the default choice |
| Immutable / copy-on-write data | No locking needed for readers | Memory and copy overhead on writes | Read-heavy shared state with infrequent updates (e.g., configuration snapshots) |

Reach for the least powerful primitive that solves the problem. Staff
engineers are expected to push back on premature use of lock-free data
structures — they are a targeted optimization for a measured hot path, not
a default engineering posture, because their correctness bugs (the **ABA
problem**, where a value changes from A to B and back to A between a CAS's
read and write, fooling the CAS into thinking nothing changed) are far
harder to detect in code review or in production than a slow but correct
mutex.

## When you would NOT reach for these primitives directly

In most modern backend engineering, you will not hand-roll mutexes and
condition variables around business logic — you'll use higher-level
constructs (a database transaction, a language-level actor model like
Erlang/Akka, an `async`/`await` single-threaded event loop like Node.js or
Python's `asyncio`, or a managed concurrent data structure like Java's
`ConcurrentHashMap`). Knowing when *not* to write raw locking code is itself
a Staff-level signal: hand-rolled synchronization is a common source of
subtle production bugs, and an experienced engineer defaults to
well-tested, higher-level abstractions and only drops to raw primitives
when a profiler has shown a specific bottleneck that justifies the
complexity.

What would fail at scale if you get this wrong: lock contention that is
invisible at low request volume becomes a hard ceiling on throughput at high
volume — a global mutex protecting an in-memory cache that was fine at 100
requests/second becomes the dominant latency contributor at 100,000
requests/second, because every request now serializes behind that one lock
regardless of how many CPU cores are available. This is precisely the kind
of problem a Staff Engineer is expected to diagnose from a latency
percentile graph (a flat p50 with an exploding p99 as concurrency increases
is a textbook lock-contention signature) before it becomes an incident.

## Common Interview Questions

- Explain the difference between a process and a thread, including what is
  and isn't shared between them.
- Walk through how a race condition on a shared counter can lose updates,
  and show two different ways to fix it.
- What is the difference between a mutex and a semaphore? When would you
  use a semaphore with N > 1?
- Why must a condition variable's `wait()` be called inside a `while` loop
  rather than an `if` statement?
- Explain deadlock, livelock, and starvation, and give a real-world example
  of each that you've encountered.
- How would you detect a deadlock in a running system? How does this get
  harder in a distributed system versus a single process?
- What is priority inversion, and how do priority inheritance protocols fix
  it?

## Staff-level Follow-ups

- "You've described how a mutex works inside one process. Now this counter
  needs to be shared across 5 machines behind a load balancer. What
  changes, and why can't you just put a mutex in shared memory?"
- "Your on-call engineer pages you: p50 latency is normal but p99 latency
  has climbed from 50ms to 4 seconds over the last hour under steady
  traffic. Walk me through how you'd figure out if this is lock contention,
  and what you'd do about it without a deploy."
- "A teammate proposes replacing a mutex-protected hot path with a
  lock-free CAS-based structure to cut tail latency. What questions do you
  ask before agreeing to this change?"
- "Two services each acquire a distributed lock in Redis, and each is
  waiting on an RPC to the other. How is this the same problem as a
  two-thread deadlock, and how is it different in what you can do about
  it?"

## Common Mistakes

- Treating `x += 1` (or any read-modify-write) as atomic without checking
  whether the language/runtime actually guarantees that (it usually
  doesn't, even for primitive types, unless you're using an explicit atomic
  type).
- Using `if` instead of `while` around a condition variable's `wait()`,
  producing bugs that only appear under specific interleavings and are
  notoriously hard to reproduce.
- Acquiring multiple locks in inconsistent order across different code
  paths, creating a latent deadlock that won't surface until a specific
  timing coincidence in production.
- Reaching for lock-free data structures or hand-rolled spinlocks as a
  default rather than a targeted, profiler-justified optimization.
- Assuming a fix that works for a single-process race condition (e.g.,
  "just add a mutex") translates directly to the distributed version of the
  same problem without accounting for network failure modes.

## Red Flags

- Cannot explain why `counter++` is unsafe across threads without being
  prompted.
- Reaches immediately for "lock-free" or "just use atomics everywhere"
  without discussing correctness risk or measured need.
- Cannot distinguish deadlock from livelock from starvation, or can't give
  an example of each.
- Does not connect single-process concurrency bugs to their distributed
  systems analogues when explicitly asked to draw the parallel.
- Proposes hand-rolled synchronization primitives over well-tested language
  or library-provided ones without justification.

## Key Takeaways

- A process is an isolated unit of memory ownership; a thread is a
  schedulable unit of execution that shares memory with its sibling
  threads. Shared memory is what makes intra-process concurrency both fast
  and dangerous.
- Race conditions arise because seemingly atomic source-level statements
  are not atomic at the instruction level, and the scheduler can interleave
  threads at any instruction boundary.
- Mutexes, semaphores, and condition variables rely on atomic instructions
  (compare-and-swap is a common one) and, when a thread has to sleep or be
  woken, on the operating system. They differ in the concurrency policy and
  ownership rules they enforce.
- Deadlock, livelock, and starvation are distinct failure modes with
  distinct causes and distinct fixes (for example lock ordering, jittered
  backoff, and fairness policies, respectively) — and all three
  reappear, in a harder form, once you cross a network boundary.
- The core reason distributed systems need an entirely new toolkit
  (consensus, quorums, vector clocks, idempotency) is that the network
  removes the one thing that made single-process synchronization tractable:
  shared memory with hardware-guaranteed atomic operations.
