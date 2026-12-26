# Capacity Estimation

## Motivation

Chapter 1 named capacity estimation as a distinct phase of a system design
interview, worth a few explicit minutes rather than skipping straight to
architecture. This chapter is about actually doing that estimation well —
not to arrive at a precisely correct number (nobody expects that from a
back-of-envelope calculation with no real data), but because the *process*
of estimating forces every important scale-dependent assumption into the
open, and the resulting order-of-magnitude figure directly determines
which of the mechanisms from sections 01–04 are actually relevant to the
system being designed.

## Intuition

Capacity estimation is deciding, before building anything, whether you're
designing a bicycle, a car, or a freight train — because a wildly wrong
guess here produces a system that's absurdly over-engineered for actual
demand (spending a design interview justifying a globally-sharded,
multi-region architecture for a service that would comfortably run on a
single well-tuned server) or dangerously under-engineered (assuming a
single instance suffices for a system that will actually receive
internet-scale traffic). The specific numbers rarely matter beyond their
order of magnitude — the goal is knowing which order of magnitude you're
in, because that's what determines which tools from this book are
actually relevant.

## Deep explanation

### The estimation workflow

A typical capacity estimation pass moves through a small number of
derived quantities, each building on the last, using explicitly stated
(and explicitly approximate) assumptions at every step:

<a id="fig-capacity-estimation-workflow"></a>
**Figure 5.2.1: derived-quantity workflow from user count to server/shard count**

```mermaid
flowchart TD
    Users["Total users /<br/>daily active users (DAU)"] --> Actions["Actions per user per day<br/>(reads, writes, or both)"]
    Actions --> QPS["Requests per second<br/>(average and peak)"]
    QPS --> Storage["Storage growth per day/year"]
    QPS --> Bandwidth["Bandwidth requirements"]
    Storage --> Servers["Rough server/shard count needed"]
    Bandwidth --> Servers
```

### Estimating request rate

Starting from a stated or assumed user base, the key derived quantity is
**queries per second (QPS)** — both average and peak, because the two can
differ by an order of magnitude and designing only for the average is a
common, serious mistake (a system that comfortably handles average load
but falls over during a predictable daily peak, or during a flash sale,
has failed at exactly the moment it mattered most).

```
Example: 100 million daily active users, each performing an average
of 10 read actions and 2 write actions per day.

Total daily reads  = 100,000,000 x 10 = 1,000,000,000 (1 billion)
Total daily writes = 100,000,000 x 2  = 200,000,000

Average read QPS  = 1,000,000,000 / 86,400 seconds  ≈ 11,600 QPS
Average write QPS = 200,000,000 / 86,400 seconds     ≈ 2,300 QPS

Peak QPS (assuming a common rule-of-thumb peak-to-average ratio
of roughly 2-3x for consumer-facing traffic with daily usage patterns):
Peak read QPS  ≈ 23,000-35,000 QPS
Peak write QPS ≈ 4,600-6,900 QPS
```

The peak-to-average ratio is itself an assumption worth stating out loud
rather than treating as a fixed constant — a globally distributed
consumer app with usage spread across time zones has a gentler peak-to-
average ratio than a single-region app whose users are concentrated in
one timezone's evening hours, and a live event or flash-sale-driven
system can see peak-to-average ratios far higher than the generic 2-3x
rule of thumb, which is precisely the kind of domain-specific detail worth
surfacing as a clarifying question (chapter 1 of this section) rather than
assumed silently.

This read/write split matters immediately for architecture: a system with
an 11,600:2,300 (roughly 5:1) read-to-write ratio is read-heavy, and
directly points toward the caching strategies (chapter 4 of this section)
and read-replica patterns (section 03 chapter 5) that specifically target
read-heavy workloads, whereas a workload closer to 1:1 or write-heavy
points toward the write-optimized storage engines (section 03 chapter 4's
LSM trees) and partitioning strategies this book has covered.

### Estimating storage

Storage growth is estimated by multiplying the daily/yearly write volume
by an estimated size per write, with explicit assumptions about retention
and replication:

```
Example: 200,000,000 writes/day, average 1 KB per write (text content
plus metadata).

Raw data per day  = 200,000,000 x 1 KB = 200 GB/day
Raw data per year = 200 GB x 365        ≈ 73 TB/year

With a replication factor of 3 (section 01 chapter 7, applied):
Actual storage footprint per year ≈ 219 TB/year

Over 5 years, ignoring any data deletion/archival policy:
≈ 1.1 PB total footprint
```

This single number directly informs whether a single well-provisioned
database node's storage capacity suffices (making partitioning,
section 01 chapter 8, unnecessary for storage reasons, even if still
useful for throughput reasons) or whether the dataset will genuinely
outgrow any single machine's practical storage capacity within a
reasonable planning horizon, at which point sharding becomes a real,
justified requirement rather than a precautionary default.

### Estimating bandwidth

Bandwidth estimation multiplies request rate by average payload size,
separately for ingress (writes/uploads) and egress (reads/downloads) —
and the egress side is very often the dominant cost and capacity
consideration for read-heavy, media-rich systems specifically:

```
Example: 23,000 peak read QPS, average response size 50 KB
(a moderate-size API response with embedded media thumbnails).

Peak egress bandwidth = 23,000 x 50 KB ≈ 1.15 GB/second ≈ 9.2 Gbps
```

A number of this magnitude immediately raises a concrete, previously
covered architectural question: is this bandwidth being served entirely
from origin servers, or does it make sense to push a large fraction of it
to CDN edge locations (section 04 chapter 6) specifically to avoid both
the origin bandwidth cost and the latency this book has repeatedly
connected to physical distance (section 01 chapter 2)?

### Useful reference numbers worth having memorized

Precise, current hardware specifications aren't the point (they change,
and interviewers don't expect memorized spec sheets) — but having a rough,
stable sense of relative orders of magnitude for common quantities lets
estimation proceed fluidly without getting stuck:

| Quantity | Rough order of magnitude |
|---|---|
| Seconds in a day | ~86,400 (often rounded to 100,000 for quick mental math) |
| A single well-provisioned relational database, reasonable QPS ceiling | Low thousands to tens of thousands of QPS, heavily workload-dependent |
| A single modern SSD, reasonable storage capacity | Multiple TB |
| Typical text-based API response/message size | Hundreds of bytes to a few KB |
| Typical image size | Tens of KB to a few MB |
| Typical video bitrate (moderate quality streaming) | A few Mbps |
| Network round trip within one data center | Sub-millisecond to low single-digit milliseconds |
| Network round trip cross-region/continent | Tens to a couple hundred milliseconds (section 01 chapter 2's physical floor) |

### What the estimate is actually for

The estimate's purpose is not the number itself — it's the **architectural
decision the number implies**. A useful discipline is explicitly stating,
after each estimation step, what it implies: "at roughly 12,000 average
read QPS with a 5:1 read/write ratio, caching and read replicas (section
03 chapter 5) can absorb the reads, but replicas don't help with writes or
storage, and about 73 TB of new raw data a year is far more than one
primary should hold — so we need partitioning, or aggressive archival of
old data." This
turns a bare number into a decision-relevant conclusion, and it's
precisely the difference between capacity estimation as genuine
engineering judgment versus capacity estimation as an empty ritual
performed because the interview format expects it.

### Precision is not the point; the right order of magnitude is

A very common, unnecessary source of anxiety is worrying about getting an
exact number right. The actual skill being evaluated is: can you break
down an ambiguous, large-scale question into a sequence of individually
reasonable assumptions, multiply them correctly, and land within the
right order of magnitude — being off by 20% because of an assumption
that turns out to be somewhat wrong is entirely fine and expected; being
off by several orders of magnitude (confusing thousands with millions, or
KB with MB) because of an arithmetic slip is what actually damages
credibility, because it suggests the numbers were never really grounding
any decision at all.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Doing capacity estimation explicitly, out loud | Surfaces scale assumptions; directly justifies (or rules out) later architectural choices | Takes a few real minutes away from architecture discussion if not time-boxed |
| Estimating peak, not just average, QPS | Avoids designing for a load the system will predictably exceed | Requires an explicit, stated peak-to-average assumption, itself uncertain |
| Stating assumptions explicitly rather than silently | Lets the interviewer correct a wrong assumption early, before it propagates into the whole design | Requires comfort with visibly "thinking out loud" under evaluation |

## When you would NOT need a detailed capacity estimation pass

A narrowly-scoped, already-bounded question ("design a URL shortener for
internal company use, expected load under 100 requests per second") needs
only a brief, almost trivial capacity check, not an extended estimation
exercise — spending five minutes deriving QPS for a system whose scale was
already stated explicitly is wasted time better spent on architecture.
Reserve a fuller estimation pass for genuinely open-ended, large-scale
questions ("design a system like X") where the actual scale is
deliberately left for the candidate to establish.

## Common Interview Questions

- Walk through estimating QPS for a system given a stated user base and
  usage pattern.
- Why does peak QPS matter more than average QPS for capacity planning?
- Estimate the storage footprint for a described system over a multi-year
  horizon, including replication.
- When does a storage or throughput estimate justify partitioning/
  sharding, versus when does a single well-provisioned node suffice?
- What's the actual purpose of capacity estimation in a system design
  interview, beyond producing a number?

## Staff-level Follow-ups

- "Your capacity estimate assumed a 2x peak-to-average ratio, but this
  system has a major promotional event once a quarter. How does that
  change your estimate and your architecture?"
- "You estimated storage at 1 PB over 5 years. Walk through what
  architectural decisions that number actually justifies, and which ones
  it doesn't."
- "A candidate spends 15 minutes on extremely precise capacity
  calculations without ever connecting the numbers back to an
  architectural decision. What would you tell them?"

## Common Mistakes

- Treating capacity estimation as an end in itself rather than connecting
  each number to a specific architectural implication.
- Estimating only average load and ignoring peak load, which is often
  what actually determines required capacity.
- Getting stuck trying to be precisely correct rather than landing within
  a reasonable order of magnitude quickly.
- Forgetting replication factor when estimating actual storage footprint.

## Red Flags

- Cannot break an ambiguous scale question into a sequence of stated,
  reasonable assumptions.
- Confuses orders of magnitude (thousands vs. millions, KB vs. MB) in a
  way that goes unnoticed and uncorrected.
- Produces a capacity number but never connects it to any architectural
  decision.
- Estimates only average load, never peak.

## Key Takeaways

- Capacity estimation's value is in the process — surfacing explicit,
  reasonable assumptions about scale — not in producing a precisely
  correct number.
- Peak QPS, not just average QPS, determines required capacity; the
  peak-to-average ratio is itself a domain-specific assumption worth
  stating explicitly rather than treating as a fixed constant.
- Storage estimates must account for replication factor (section 01
  chapter 7) to reflect actual footprint, not just raw data volume.
- Every estimated number should connect to a specific architectural
  conclusion ("this justifies partitioning" or "this doesn't yet justify
  partitioning") rather than standing alone as an isolated calculation.
- Landing within the right order of magnitude, via clearly stated
  assumptions, is the actual skill being evaluated — not arithmetic
  precision.
