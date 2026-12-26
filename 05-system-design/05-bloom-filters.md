# Bloom Filters

## Motivation

Section 03 chapter 4 introduced bloom filters briefly, as the mechanism
LSM trees use to cheaply skip SSTables that provably don't contain a
sought key. This chapter treats bloom filters as a subject in their own
right, because they're a recurring, general-purpose tool that shows up far
beyond LSM trees — in the caching strategies from chapter 4 of this
section, in rate limiting and deduplication systems, in network routers,
and in any situation where checking "have I seen this before" or "does
this exist" against a massive dataset needs to be nearly free, and an
occasional false positive is an acceptable price for that speed.

## Intuition

Imagine a bouncer checking a guest list with millions of names by, instead
of scanning the whole list, quickly checking a small set of colored lights
that get switched on based on complex rules whenever a name is added to
the list. If someone arrives and even one of the lights their name should
have triggered is off, the bouncer can say with absolute certainty "you
are definitely not on the list" instantly, without ever consulting the
actual list. But if every light their name should trigger happens to be
on — possibly because *other* people's names happened to switch on that
exact same combination of lights — the bouncer can only say "you might be
on the list; I can't be sure without checking the real list," because
lights don't record *whose* name turned them on, only whether they're on
or off.

That's a bloom filter, precisely: a compact structure that can prove
absence with certainty, but can only suggest possible presence.

## Deep explanation

### The structure and the two operations

A bloom filter is a fixed-size bit array (initially all zeroes) plus a
fixed set of $k$ independent hash functions. Adding an element sets $k$
bits in the array — one per hash function's output, applied to the
element. Checking whether an element might be present computes the same
$k$ hash values and checks whether *all* of those $k$ bits are currently
set.

<a id="fig-bloom-filter-bit-operations"></a>
**Figure 5.5.1: adding and checking elements against a bloom filter's bit array**

```mermaid
flowchart TD
    subgraph "Adding 'apple' (hash1=2, hash2=5, hash3=9)"
        A1["Bit array: 0000000000"] --> A2["Set bits 2, 5, 9<br/>-> 0010010001"]
    end
    subgraph "Checking 'banana' (hash1=2, hash2=7, hash3=9)"
        B1["Bit 2: set. Bit 7: NOT set. Bit 9: set."] --> B2["At least one bit not set -><br/>DEFINITELY NOT in the set"]
    end
    subgraph "Checking 'cherry' (hash1=2, hash2=5, hash3=9)"
        C1["Bit 2: set. Bit 5: set. Bit 9: set."] --> C2["All bits set -><br/>POSSIBLY in the set<br/>(false positive if 'cherry'<br/>was never actually added)"]
    end
```

Because multiple different elements can, by coincidence, hash to
overlapping sets of bits, a bloom filter can produce **false positives**
(reporting an element might be present when it was actually never added)
but can **never produce a false negative** (if even one of the $k$ bits
for a queried element is unset, that element was, with absolute
certainty, never added — because adding it would have set every one of
those bits). This asymmetry — zero false negatives, a tunable rate of
false positives — is the entire reason bloom filters are useful: they let
you definitively rule things out cheaply, while requiring a fallback,
authoritative check only for the cases that come back "possibly present."

### The size/accuracy tradeoff, and why it's tunable

The false-positive rate is governed by three parameters: the size of the
bit array ($m$), the number of hash functions ($k$), and the number of
elements actually inserted ($n$). More bits per element and an optimally-
chosen number of hash functions both reduce the false-positive rate — this
is a direct, quantifiable, tunable tradeoff between memory footprint and
accuracy, distinct from (and much cheaper than) simply storing every
element explicitly in a hash set, which would have zero false positives
but require space proportional to the actual data stored, not a small,
fixed multiple of the count of elements.

```
Approximate relationship (the standard formula, not derived here in
full, but worth having the intuition for): for a target false-positive
rate p, the required bits per element scales roughly with log(1/p) —
achieving a lower false-positive rate costs more bits per element, but
the growth is logarithmic, not linear, in how low you want that rate,
which is precisely why bloom filters remain compact even for very low
false-positive rate targets.
```

Removing an element from a standard bloom filter is **not possible**:
unsetting a bit could inadvertently cause a false negative for a different
element that happens to share that bit, since bits don't track which
elements set them. Where deletion support is genuinely needed, a
**counting bloom filter** (each position is a small counter rather than a
single bit, incremented on insert and decremented on delete) provides it,
at the cost of a larger structure (multiple bits per counter instead of
one bit per position).

### Why bloom filters matter across the rest of this book

- **LSM trees (section 03, chapter 4)** — a per-SSTable bloom filter lets
  a read skip an SSTable entirely if the filter reports the sought key is
  definitely absent, avoiding an unnecessary disk read — directly, this
  is why LSM-tree read amplification is manageable in practice rather
  than requiring checking every single SSTable on disk for every read.
- **Caching (chapter 4 of this section)** — a bloom filter can guard a
  cache/database lookup path against requests for keys that definitely
  don't exist at all (a common pattern for defending against **cache
  penetration**: repeated requests for a nonexistent key that would
  otherwise always miss the cache and hit the database every single
  time, unless "not found" results are cached too (negative caching with a
  short TTL), which handles repeats of the same key but not a flood of
  distinct random ones — a bloom filter of all valid keys lets these requests be rejected
  before ever reaching the database, cheaply and with certainty).
- **Rate limiting and deduplication (chapter 6 of this section, and
  section 02 chapter 3's idempotency discussion)** — checking "have I
  processed this request/event ID before" against a bloom filter is a
  cheap first-pass filter before consulting a more expensive, fully
  authoritative deduplication store, letting the common case (a
  genuinely new ID) be confirmed quickly while only falling back to the
  expensive check for the rarer case of a possible repeat.
- **Distributed systems generally** — bloom filters are commonly
  exchanged between replicas or nodes to cheaply summarize "what data do
  I have" without transmitting the actual full dataset — directly the
  same purpose Merkle trees (section 03 chapter 10) serve for detecting
  *where* two datasets differ, though bloom filters answer a narrower
  question (does this specific element exist) rather than efficiently
  locating the specific range of a difference.

### A concrete example: cache penetration defense

<a id="fig-bloom-filter-cache-penetration"></a>
**Figure 5.5.2: bloom filter intercepting requests for nonexistent product IDs**

```mermaid
sequenceDiagram
    participant Client
    participant BF as Bloom filter<br/>(all valid product IDs)
    participant Cache
    participant DB as Database

    Client->>BF: does product ID "XYZ999" exist?
    alt Bloom filter says definitely not present
        BF-->>Client: reject immediately - no DB hit at all
    else Bloom filter says possibly present
        BF-->>Cache: check cache
        alt cache hit
            Cache-->>Client: cached value
        else cache miss
            Cache->>DB: query database (authoritative check)
            DB-->>Client: result (or genuine "not found")
        end
    end
```

This defends specifically against a pattern that plain caching (chapter 4
of this section) handles poorly on its own: an attacker (or a bug)
requesting many different IDs that don't exist at all misses the cache
every time (there is no cached value to serve, and caching "not found"
only helps when the same ID repeats), hitting the database on every
request — a bloom filter of all
genuinely valid IDs intercepts this traffic before it ever reaches the
cache or database layer, at negligible memory cost relative to storing
the full dataset.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Bloom filter over a full hash set | Dramatically smaller memory footprint for existence checks | Nonzero false-positive rate (tunable); no false negatives ever |
| Larger bit array / more hash functions | Lower false-positive rate | More memory per element |
| Counting bloom filter | Supports deletion | Larger footprint per element than a standard bit-array bloom filter |
| Bloom filter as a cache-penetration guard | Cheaply blocks requests for keys that definitely don't exist | Must be kept in sync with the actual valid key set as it changes |

## When you would NOT reach for a bloom filter

If false positives are unacceptable for the specific use case (a
security check gating access based solely on "is this credential in the
allowed set," for instance, where a false positive would incorrectly
grant access) a bloom filter alone is the wrong tool — it must be paired
with, not substituted for, an authoritative check for anything where a
false positive has a real, unacceptable consequence. Similarly, for
small datasets where a full hash set already fits comfortably in memory,
a bloom filter's approximate, false-positive-prone answer buys no
meaningful benefit over simply using the exact structure.

## Common Interview Questions

- Explain how a bloom filter works, mechanically, including why it can
  produce false positives but never false negatives.
- What determines a bloom filter's false-positive rate, and how would you
  tune it?
- Why can't you delete an element from a standard bloom filter, and what
  data structure fixes this?
- How do bloom filters defend against cache penetration, specifically?
- How are bloom filters used inside LSM-tree storage engines (section 03,
  chapter 4)?

## Staff-level Follow-ups

- "Your team's cache is being hammered by requests for product IDs that
  don't exist, bypassing the cache entirely every time. Design a fix using
  a bloom filter, and explain its limitations."
- "Explain why a bloom filter would be a dangerous choice for an
  authentication allowlist, specifically."
- "Your bloom filter's false-positive rate has crept up over time as more
  elements were added than originally sized for. Diagnose why, and how
  you'd fix it."
- "Compare bloom filters and Merkle trees (section 03, chapter 10) as two
  different ways of cheaply summarizing a large dataset for a different
  purpose each."

## Common Mistakes

- Believing bloom filters can produce false negatives, rather than only
  false positives.
- Using a bloom filter as the sole gate for a security-sensitive decision
  where a false positive is unacceptable.
- Forgetting that standard bloom filters don't support deletion.
- Sizing a bloom filter without accounting for the actual number of
  elements it will eventually hold, causing false-positive rate to
  degrade as it fills beyond its intended capacity.

## Red Flags

- Cannot explain why a bloom filter never produces false negatives but can
  produce false positives.
- Cannot describe at least one real use case for a bloom filter beyond
  "it's a space-efficient set."
- Recommends a bloom filter for a use case where a false positive would
  be unacceptable, without any caveat.
- Unfamiliar with counting bloom filters as the fix for deletion support.

## Key Takeaways

- A bloom filter is a compact, probabilistic structure that can prove an
  element's absence with certainty but can only suggest possible
  presence — zero false negatives, a tunable rate of false positives.
- The false-positive rate is tunable via bit-array size and number of
  hash functions, trading memory footprint against accuracy, with the
  cost growing only logarithmically as the target false-positive rate is
  lowered.
- Standard bloom filters don't support deletion, because bits aren't
  attributable to specific elements; counting bloom filters trade a
  larger footprint for deletion support.
- Bloom filters recur throughout this book: skipping SSTables in LSM
  trees (section 03 chapter 4), defending against cache penetration
  (this section, chapter 4), and cheap first-pass deduplication checks
  (section 02 chapter 3) — always as a fast, cheap filter in front of a
  more expensive, authoritative check, never as a replacement for one
  where false positives are unacceptable.
