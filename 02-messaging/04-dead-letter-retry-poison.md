# Dead Letter Queues, Retry Queues, and Poison Messages

## Motivation

Chapter 3 established that at-least-once delivery means consumers must
handle redelivery, and that idempotency is what makes redelivery safe.
But idempotency only helps when the consumer eventually succeeds — it
says nothing about what to do when a message *cannot* be processed
successfully no matter how many times it's retried, because the message
itself is malformed, references data that no longer exists, or triggers a
bug in the consumer. Without an explicit answer to this, a single bad
message can either be dropped silently (violating at-least-once's core
promise) or retried forever, blocking every message behind it in the same
partition and potentially bringing an entire pipeline to a halt.

This chapter is about the operational safety net every production
messaging pipeline needs: what to do with a message after it has failed
processing some bounded number of times, how to retry with the right
pacing rather than hammering a struggling downstream dependency (a direct
callback to section 01 chapter 1's livelock and thundering-herd
discussion), and how to recognize and quarantine a **poison message** — one
that will never succeed no matter how many times or how carefully it's
retried.

## Intuition

A poison message is a jammed piece of mail that a sorting machine can't
process — maybe it's torn, maybe the address is nonsensical. If the
machine keeps trying to force that one piece through, everything behind it
in the same physical conveyor backs up. The sensible operational response
isn't to keep hammering the jam, nor is it to just throw the piece away —
it's to physically pull it off the main line onto a side table (a "dead
letter" tray, literally, in postal terminology this pattern is named
after) so the rest of the mail keeps moving, and a human can look at the
jammed piece later to decide what to do with it.

## Deep explanation

### Why blocking retries are dangerous

Consider a consumer processing a partition in strict order (chapter 2 of
this section — ordering is scoped to the partition). If message N fails
processing and the consumer retries it immediately, in a tight loop,
before moving on: every message after N in that partition is now blocked
behind a message that may never succeed. Depending on the failure's root
cause, this can also actively worsen the problem — if the failure was
caused by a struggling downstream dependency (e.g., a database under load
rejecting writes), an aggressive immediate-retry loop adds more load to
that already-struggling dependency, which is precisely the thundering-herd
/ synchronized-retry livelock pattern described in section 01 chapter 1.

<a id="fig-head-of-line-blocking-retry"></a>
**Figure 2.4.1: an in-place retry loop on message 2 blocks every later message behind it**

```mermaid
flowchart TD
    M1["Message 1: succeeds"] --> M2["Message 2: fails, retries<br/>immediately in a tight loop"]
    M2 -->|"blocks"| M3["Message 3: waiting behind<br/>the stuck message 2"]
    M3 -->|"blocks"| M4["Message 4, 5, 6, ...: all<br/>stuck behind message 2"]
```

### Retry with backoff

The standard fix is to retry with **exponential backoff and jitter**:
wait progressively longer between retry attempts (e.g., 1s, 2s, 4s, 8s...),
and add randomization (jitter) so that many consumers or many failed
messages don't all retry in lockstep and re-collide — this is the exact
same fix section 01 chapter 1 introduced for livelock in general, applied
specifically to message consumers. Backoff gives a transient failure
(a downstream dependency's brief blip, a temporary network partition) time
to resolve itself before the next attempt, rather than hammering the
problem while it's actively occurring.

Backoff alone doesn't solve the head-of-line blocking problem, though —
retrying message N with backoff still blocks messages N+1 onward if
processing is strictly sequential within the partition. Two common
architectural answers:

- **Separate retry topic/queue**: instead of retrying in place, a failed
  message is published to a dedicated retry topic (often with a
  configured delay mechanism — some brokers support scheduled/delayed
  delivery natively; others simulate it with a chain of retry topics, each
  with a longer delay, that a message moves through on successive
  failures). The main topic's consumer moves on immediately to the next
  message rather than blocking, and a separate consumer (or the same
  consumer, later) handles the retry topic on its own schedule.
- **Per-message retry count tracking**: each message carries (or has
  associated, via a header or a companion tracking store) a count of how
  many times it's been retried, so the system can distinguish "this is
  attempt 2 of 5" from "this has already failed 5 times and should be
  given up on."

A retry topic has a price: it gives up ordering for that key. Later messages
with the same key are processed while the failed one waits, so an "order
shipped" can be applied before a retried "order paid" (dead-lettering has the
same effect). If order matters, hold later messages for that key until the
failed one is resolved (sending them down the same retry path is not enough,
because a later one can succeed while the earlier one moves to the next
tier), or pause the partition and accept the blocking.

<a id="fig-retry-topic-chain-to-dlq"></a>
**Figure 2.4.2: escalating retry topics with increasing delay, ending in the dead letter queue**

```mermaid
flowchart LR
    Main["Main topic"] -->|"success"| Done["Processed"]
    Main -->|"failure"| Retry1["Retry topic (delay: 1 min)"]
    Retry1 -->|"success"| Done
    Retry1 -->|"failure"| Retry2["Retry topic (delay: 10 min)"]
    Retry2 -->|"success"| Done
    Retry2 -->|"failure, retry limit reached"| DLQ["Dead Letter Queue"]
```

### Dead letter queues

A **dead letter queue (DLQ)** is where a message goes once it has failed
processing a configured maximum number of times (or has been identified as
malformed/unprocessable outright, e.g., failing to even deserialize). The
purpose of a DLQ is threefold, and all three matter:

1. **Unblock the main pipeline** — the poison message is removed from the
   main processing path so healthy messages behind it keep flowing.
2. **Preserve the message** rather than dropping it — critical for
   at-least-once systems, where silently discarding a failed message would
   quietly violate the delivery guarantee the rest of the system depends
   on.
3. **Provide a place for investigation and recovery** — an operator (or an
   automated reprocessing job, once the root cause is fixed) can inspect
   DLQ contents, understand why messages are landing there, and choose to
   replay them once the underlying issue (a bug, a schema mismatch, a
   downstream outage) is resolved.

Replay is not automatically safe. The failed attempt may have completed some
of its side effects, so replay relies on idempotency (chapter 3), and newer
messages for the same key may already have been applied, so an old message
can overwrite newer state unless the consumer checks for that.

A DLQ that nobody monitors is nearly as bad as no DLQ at all — messages
silently pile up, representing real unprocessed work (or real data
integrity gaps) with nobody aware anything is wrong. Production systems
pair DLQs with **alerting on DLQ depth/rate** specifically so a spike in
poison messages (which often signals a real bug, a bad deploy, or a schema
change that broke deserialization for a whole class of messages) is
noticed promptly rather than discovered weeks later during an unrelated
investigation.

### Identifying poison messages vs. transient failures

Not every failed message is a poison message — the critical distinction
a retry/DLQ system needs to make is between a **transient failure**
(a downstream dependency was briefly unavailable; retrying later will
likely succeed) and a **permanent failure** (the message is malformed, or
references data that will never exist, or triggers a genuine bug — no
number of retries will help). Conflating these leads to two different,
equally bad outcomes: retrying a permanent failure wastes resources and
delays the message reaching a DLQ where someone could actually investigate
it, while dead-lettering a transient failure too aggressively (too low a
retry limit, or too short a total retry window) sends messages to the DLQ
that would have succeeded on the next attempt, creating unnecessary manual
cleanup work.

Practical heuristics used in production systems:

- **Classify errors, don't just count failures**: distinguish exceptions
  that indicate a clearly transient condition (network timeout, HTTP 503,
  connection refused) from ones that indicate a clearly permanent
  condition (deserialization failure, a validation error against a schema,
  an HTTP 400 indicating the request itself is malformed) — route the
  latter to the DLQ immediately, without wasting retry attempts, while
  giving the former the full retry-with-backoff treatment.
- **Bound total retry time, not just retry count**, for failures that
  might be legitimately slow to resolve (a downstream deploy taking 20
  minutes) — a fixed retry count with fixed backoff intervals might either
  give up too early (before a 20-minute outage resolves) or take
  unreasonably long if the backoff intervals are too aggressive; explicitly
  bounding total elapsed retry time makes the tradeoff a deliberate,
  visible parameter rather than an accidental side effect of the backoff
  schedule.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Retry in place, no backoff | Simplest to implement | Blocks the partition/queue behind a stuck message; can worsen a struggling downstream dependency via thundering herd |
| Retry with exponential backoff + jitter | Gives transient failures time to resolve; avoids synchronized retry storms | Adds latency before eventual success; still blocks in-place unless paired with a separate retry topic |
| Separate retry topic/queue | Unblocks the main pipeline immediately on failure | More moving pieces (multiple topics/queues to manage and monitor); later messages for the same key can overtake the failed one |
| Dead letter queue | Preserves failed messages for investigation/replay without blocking the pipeline or silently losing data | Requires active monitoring — an unmonitored DLQ hides real problems |
| Error classification (transient vs. permanent) | Avoids wasting retries on unrecoverable failures; gets them to the DLQ (and to a human) faster | Requires deliberately categorizing failure modes rather than treating all failures identically |

## When you would NOT reach for a DLQ

For low-stakes, high-volume, at-most-once-appropriate messages (chapter 3
of this section) — where losing an occasional message is an acceptable,
designed-for outcome — the operational overhead of a DLQ (monitoring,
alerting, a process for someone to actually review and act on its
contents) may not be worth it; simply logging and dropping a failed
message might be the right amount of engineering for that specific
message type. Reserve DLQ infrastructure for message flows where losing a
message silently is a real correctness or business problem — which is the
majority of meaningful business events, but not every message type a
system produces.

## Common Interview Questions

- Why is retrying a failed message immediately and in-place dangerous for
  the rest of the queue/partition?
- What is exponential backoff with jitter, and what specific problem does
  the jitter component solve?
- What is a dead letter queue, and what are its three main purposes?
- How would you distinguish a transient failure from a permanent
  (poison-message) failure, and why does that distinction matter for retry
  strategy?
- What operational practice is essential for a DLQ to actually be useful,
  rather than a place where problems silently accumulate?

## Staff-level Follow-ups

- "A consumer processing an ordered partition hits a message that always
  fails due to a bug. Walk me through exactly what happens to every
  message after it in that partition, and how you'd design the system to
  prevent this."
- "Your DLQ has grown by 10x overnight. Walk me through your investigation
  process, and what this pattern typically indicates."
- "You're designing retry behavior for calls to a payment provider that is
  occasionally slow but rarely genuinely down. How would you set your
  retry count, backoff schedule, and total retry time budget, and how does
  idempotency (chapter 3) factor into making retries safe here?"
- "Propose a policy for who owns reviewing and replaying DLQ messages, and
  how you'd prevent a DLQ from becoming a silent graveyard no one looks
  at."

## Common Mistakes

- Retrying in a tight loop without backoff, risking a thundering-herd
  effect on a struggling downstream dependency.
- Treating all failures identically rather than distinguishing transient
  from permanent failures before deciding whether to retry or dead-letter.
- Building a DLQ without any monitoring or alerting on its depth, turning
  it into a silent graveyard.
- Setting retry limits based on attempt count alone without considering
  total elapsed time, for failures that may resolve slowly.

## Red Flags

- Cannot explain why an in-place retry loop blocks subsequent messages in
  an ordered partition.
- Proposes dead-lettering after a single failed attempt without
  distinguishing transient from permanent failure types.
- Unfamiliar with jitter as a specific mechanism to prevent synchronized
  retry storms.
- Treats a DLQ as a "fire and forget" solution with no operational process
  around it.

## Key Takeaways

- Retrying a failed message in-place, without backoff, blocks every
  subsequent message in the same ordered stream and risks worsening a
  struggling downstream dependency through synchronized retries — the
  same livelock pattern covered in section 01, addressed here concretely.
- Exponential backoff with jitter gives transient failures time to resolve
  and prevents many consumers or messages from retrying in lockstep.
- A separate retry topic/queue unblocks the main processing path
  immediately on failure, rather than making healthy messages wait behind
  a struggling one — at the cost of per-key ordering, unless later messages
  for that key are held back too.
- A dead letter queue preserves permanently-failing or malformed messages
  for investigation and replay, keeping the main pipeline flowing without
  silently violating an at-least-once delivery guarantee — but only
  provides value if it's actively monitored and has an owner.
- Distinguishing transient from permanent failures — not just counting
  attempts — determines whether a message should keep retrying or be
  dead-lettered immediately, and getting this wrong wastes either retry
  budget or investigation time.
