# Consensus, Raft, and Paxos

## Motivation

Every guarantee discussed so far — linearizability, CP behavior during a
partition, a single agreed leader — rests on one unsolved problem: how do
multiple nodes, none of which fully trusts its own view of the world (per
chapter 3, nobody can even reliably tell who's alive), agree on a single
value or a single sequence of operations? This is the **consensus
problem**, and it is the mechanism underneath leader election, distributed
locks, configuration stores, and replicated state machines.

Staff-level interviews probe consensus not to see if you can implement
Raft from memory (you won't, and shouldn't try to, in an interview), but to
see if you understand *why* it's hard (chapter 3's FLP result is not
trivia — it's the reason every real consensus protocol looks the way it
does), what a leader actually buys you, and what happens when the leader
fails mid-operation. This is one of the few areas where being able to trace
through a concrete failure scenario, step by step, matters more than
naming the algorithm.

## Intuition

Recall the branch managers from chapter 4, except now there are five
branches instead of two, the phone line is unreliable rather than fully
down, and the branches need to agree not just on account balances but on
an ordered log of every transaction that's ever happened, so that if any
branch's records are destroyed, the others can reconstruct exactly what
happened and in what order.

The practical solution real banks (and real distributed systems) converge
on is: elect one branch as "the record of truth" for a period of time. Every
transaction goes through that branch first; it appends the transaction to
its log, then tells the other branches to append the same thing to theirs,
and only once a majority of branches have confirmed they've recorded it
does the transaction count as final. If the elected branch goes silent
(crashes, loses its phone line), the others notice, hold an election, and
promote a new one — carefully, so that no transaction the old leader had
already confirmed as final gets lost or contradicted by the new leader.

That is Raft, described without a single algorithm-specific term. Paxos
solves the identical problem with a different (and historically much
harder to explain) set of mechanics reaching the same guarantees.

## Deep explanation

### What "consensus" formally requires

A consensus protocol among a set of nodes, each proposing a value, must
guarantee:

- **Agreement** — no two correct nodes decide on different values.
- **Validity** — the decided value was actually proposed by some node (you
  can't have consensus land on a value nobody suggested).
- **Termination** — every correct node eventually decides (liveness).

Chapter 3 already told you the punchline: FLP proves a deterministic
protocol cannot guarantee
all of agreement, validity, and termination in a purely asynchronous
system if even one node can crash. Every real consensus algorithm —
Paxos, Raft, Zab (ZooKeeper's protocol), Viewstamped Replication — resolves
this the same way: they never sacrifice agreement (safety holds always,
under any timing), but they only guarantee termination under a
partially synchronous assumption ("eventually, message delays and
processing times settle within some bound, even if we don't know the bound
in advance"). This is why every one of these protocols has some mechanism
that can, in a sufficiently pathological network, stall without technically
violating correctness — and why understanding this upfront makes the rest
of this chapter's mechanics feel motivated rather than arbitrary.

### Raft: designed to be understandable

Raft (Ongaro and Ousterhout, 2014) was explicitly designed as a more
teachable alternative to Paxos, decomposing consensus into three largely
separate sub-problems: leader election, log replication, and safety.

**Roles.** Every node is in one of three states at any time:

<a id="fig-raft-node-states"></a>
**Figure 1.6.1: Raft's three node states and the transitions between them**

```mermaid
stateDiagram-v2
    [*] --> Follower
    Follower --> Candidate: election timeout elapses<br/>with no heartbeat from leader
    Candidate --> Leader: receives votes from<br/>majority of cluster
    Candidate --> Follower: discovers current leader<br/>or higher term
    Candidate --> Candidate: election timeout elapses<br/>with no majority (split vote)
    Leader --> Follower: discovers a node with<br/>higher term (it's stale)
```

**Terms.** Time is divided into terms, each with at most one leader. A term
is a monotonically increasing integer that every message carries; if a node
ever sees a message with a higher term than its own, it immediately
recognizes its own information is stale and steps down to follower,
adopting the higher term. This single mechanism is what lets a
partitioned-away former leader safely rejoin later without corrupting the
cluster: it will always see it's behind and defer, rather than continuing
to believe it's still in charge.

**Leader election.** A follower that hears no heartbeat from a leader
within a randomized election timeout becomes a candidate, increments its
term, votes for itself, and requests votes from every other node. A node
grants its vote to at most one candidate per term, and only if that
candidate's log is at least as up-to-date as its own (this "up-to-date"
check is what prevents a node with stale/missing log entries from becoming
leader and overwriting already-committed history — a critical safety
mechanism, not an optimization). A candidate that wins votes from a
majority becomes leader for that term.

The **randomized timeout** is not a minor implementation detail — it is the
mechanism that makes the FLP-adjacent "dueling candidates never converge"
scenario vanishingly unlikely in practice: if every node used the exact
same fixed timeout, they could all become candidates simultaneously,
forever, splitting the vote every single term. Randomization means one
node's timeout almost always fires first, so it usually collects a
majority before anyone else even becomes a candidate.

<a id="fig-raft-election-after-crash"></a>
**Figure 1.6.2: a 5-node Raft cluster electing a new leader after the term-4 leader crashes**

```mermaid
sequenceDiagram
    participant N1 as Node 1 (follower)
    participant N2 as Node 2 (follower)
    participant N3 as Node 3 (leader, term 4)
    participant N4 as Node 4 (follower)
    participant N5 as Node 5 (follower)

    Note over N3: Node 3 crashes
    Note over N1,N5: Election timeout elapses on Node 2<br/>(randomized timer fired first)
    N2->>N2: becomes candidate, term 5, votes for self
    N2->>N1: RequestVote(term=5)
    N2->>N4: RequestVote(term=5)
    N2->>N5: RequestVote(term=5)
    N1-->>N2: vote granted
    N4-->>N2: vote granted
    Note over N2: 3 of 5 votes (incl. self) = majority
    N2->>N2: becomes leader, term 5
    N2->>N1: heartbeat (AppendEntries, term=5)
    N2->>N4: heartbeat (AppendEntries, term=5)
    N2->>N5: heartbeat (AppendEntries, term=5)
```

**Log replication.** Once elected, the leader is the only node that accepts
client writes. For each write, it appends an entry to its own log, then
sends `AppendEntries` RPCs to followers in parallel. Once a **majority**
(including itself) has durably stored an entry from the leader's **current
term**, the leader considers it
**committed**, applies it to its own state machine, and responds to the
client. Followers apply committed entries to their own state machines as
they learn the commit point (via the leader's next heartbeat, which
piggybacks the current commit index).

<a id="fig-raft-log-replication-commit"></a>
**Figure 1.6.3: a client write replicated to followers and committed once a majority acks**

```mermaid
sequenceDiagram
    participant C as Client
    participant L as Leader
    participant F1 as Follower 1
    participant F2 as Follower 2

    C->>L: write(x = 5)
    L->>L: append to own log (uncommitted)
    par
        L->>F1: AppendEntries(x = 5)
        L->>F2: AppendEntries(x = 5)
    end
    F1-->>L: ack
    F2-->>L: ack
    Note over L: Majority (leader + F1) has the entry.<br/>Entry is now committed.
    L->>L: apply to state machine
    L-->>C: success
    Note over L,F2: F2's ack is not required for commit<br/>(2 of 3 is already a majority) —<br/>but F2 will catch up on the next heartbeat.
```

The "current term" qualifier is a safety rule, not a detail. An entry left
over from an earlier term can sit on a majority and still be overwritten by
a later leader (Figure 8 of the Raft paper), so a leader never commits such
entries by counting replicas. They become committed indirectly, when an
entry from the current term that follows them commits — which is why a new
leader appends a no-op entry as soon as it is elected.

Why a majority, specifically? Because any two majorities of the same set
of nodes must overlap by at least one node. That overlap guarantees that
any future leader (who must also win a majority of votes, including from
at least one node that has the previously committed entry) will discover
that committed entry during the election's log-comparison check, and
therefore cannot become leader while somehow "forgetting" already-committed
data. This overlap property — not any single node's memory — is what makes
committed entries durable even across leader changes.

**Log matching and safety.** Raft's log-matching guarantee — enforced by
requiring `AppendEntries` to include the term and index of the immediately
preceding entry, and rejecting the append if the follower's log doesn't
have a matching entry there — ensures that if two logs contain an entry
with the same index and term, every entry before that point is identical
across both logs. This lets a new leader safely force followers'
inconsistent tail entries (left over from an incomplete replication before
a crash) to be overwritten to match its own log, without ever touching
already-committed entries — because the "up-to-date" check during voting
already guarantees the new leader's log is at least as complete as any
committed entry could be.

### Paxos: the older, harder-to-teach formulation

**Paxos** (Lamport, 1989/1998) solves the same problem via a two-phase
protocol run per proposed value: a **prepare/promise** phase where a
proposer asks acceptors to promise not to accept any proposal numbered
lower than its own, and an **accept/accepted** phase where the proposer,
having heard back from a majority, asks those acceptors to actually accept
a specific value. The proposer is not free to pick that value. Each promise
reports the highest-numbered proposal the acceptor has already accepted, if
any, and the proposer must use the value of the highest-numbered one among
those reports. Only if none is reported may it propose its own. This rule
is what stops a later proposer from overwriting a value already chosen. Reaching consensus on a *single* value this way is
"single-decree Paxos"; running many instances of this to agree on a
sequence of values (a log, like Raft's) is "Multi-Paxos" — and this is
precisely where Paxos's reputation for being hard to implement correctly
comes from: the base algorithm doesn't specify how to efficiently chain
these instances together, elect a stable leader to avoid the full two-phase
overhead on every value, handle log compaction, or manage cluster
membership changes — every production Paxos-based system (Google's Chubby,
for instance, as described in its own published papers) had to solve these
extensions independently, often subtly differently, which is exactly the
gap Raft was designed to close by specifying a complete, opinionated
protocol including leader election and membership changes as first-class
parts of the algorithm rather than left as an exercise.

The core mechanical difference worth being able to state precisely: Raft
has a strong, stable leader for extended periods and only that leader ever
proposes values, replicating a log in strict order; classic (single-decree)
Paxos allows any proposer to issue competing concurrent
proposals with no inherent notion of a stable leader, which is more
flexible in theory but is exactly the source of its practical complexity
and the reason virtually every real-world Paxos deployment adds a
leader-election layer on top anyway — converging, in practice, toward
something structurally similar to Raft.

### Quorums, generalized

Both protocols rely on the same underlying mathematical guarantee: **any
two majority subsets of a set of N nodes intersect in at least one node.**
This generalizes beyond "exactly a majority" — a system can require any
read quorum R and write quorum W such that R + W > N, and get the same
overlap guarantee (any read quorum is guaranteed to intersect any write
quorum in at least one node). With a fixed set of replicas, a read therefore
reaches at least one replica that acknowledged the latest successful write,
that is, the latest to collect W acknowledgements. Overlap is all it gives you.
The system still needs versions to tell which reply is newest, the
guarantee is lost with sloppy quorums, and concurrent or partially failed
writes mean it is not linearizability on its own. This is the mechanism leaderless
replication systems (chapter 7) use instead of a single elected leader —
and it's worth being explicit in an interview that "majority quorum" is a
specific, common instance of this more general R+W>N pattern, not a
separate idea.

<a id="fig-quorum-read-write-overlap"></a>
**Figure 1.6.4: read and write quorums of 3 out of 5 nodes guaranteed to overlap**

```mermaid
flowchart TD
    subgraph "5 nodes total (N=5)"
        subgraph "Write quorum (W=3)"
            direction LR
            n1[Node 1] 
            n2[Node 2]
            n3[Node 3]
        end
        subgraph "Read quorum (R=3)"
            direction LR
            n3b[Node 3]
            n4[Node 4]
            n5[Node 5]
        end
    end
    n3 -.->|"guaranteed overlap<br/>R + W = 6 > N = 5"| n3b
```

### What consensus costs, and why you don't reach for it everywhere

Every write that must be replicated via consensus pays at least one
network round trip to a majority of nodes before it can be acknowledged —
directly incurring PACELC's EL cost. This is why consensus protocols are
used for a relatively small, critical slice of a system's data — leader
election itself, cluster membership, configuration, distributed locks — and
not for high-volume application data, which is instead handled by
replication strategies (chapter 7) that make different tradeoffs. Using
Raft/Paxos-style consensus to agree on every row of a high-throughput
application table would be a severe, usually unnecessary, performance
mistake — this is a very common "sounds impressive but is the wrong tool"
answer to watch for in interviews, and pushing back on it (rather than
reaching for consensus reflexively whenever "distributed" and "agree" are
in the same sentence) is itself a Staff-level signal.

## Tradeoffs

| Aspect | Raft | (Multi-)Paxos |
|---|---|---|
| Leader model | Explicit, stable leader; only leader proposes | No inherent stable leader in the base protocol; production systems bolt one on |
| Understandability | Designed explicitly for this; leader election, replication, membership change specified together | Notoriously difficult to implement correctly from the paper alone |
| Membership changes | Specified as part of the core protocol (joint consensus) | Left to each implementation to design |
| Performance (steady state) | Comparable — both need a majority round trip per committed entry | Comparable |
| Adoption | etcd, Consul, and most newer systems | Historically Chubby, many older Google infrastructure systems; ZooKeeper uses Zab, a related but distinct protocol |

## When you would NOT reach for consensus

Don't reach for a consensus protocol to replicate high-volume application
data — the per-write majority round trip is too costly at scale, and
weaker replication models (chapter 7) with well-defined conflict resolution
are usually the right tool. Do reach for consensus for small, critical,
low-volume data where correctness under concurrent modification matters
more than raw throughput: who is the current leader, what is the current
cluster membership, what is the current value of a piece of shared
configuration, who currently holds a distributed lock. This is precisely
why systems like etcd/ZooKeeper are used as *coordination* services
sitting alongside a much higher-throughput data plane, rather than as the
data plane itself.

## Common Interview Questions

- Walk through Raft's leader election process, including why the election
  timeout is randomized.
- How does Raft guarantee that a committed log entry is never lost, even
  across leader changes?
- Why does a write need acknowledgment from a majority, specifically, and
  not just from the leader itself?
- What is the structural difference between Raft and Paxos?
- Why can't consensus guarantee both safety and termination in a purely
  asynchronous network (tie back to FLP)?
- When would you use a consensus protocol, and when would you deliberately
  avoid one?

## Staff-level Follow-ups

- "Trace through what happens if a Raft leader commits an entry, crashes
  before informing all followers, and a follower that never received the
  entry wins the next election. Does this violate the safety guarantee? Why
  or why not?" (Expected: no — the up-to-date check during voting prevents
  a follower missing a committed entry from winning, because a committed
  entry is on a majority, and any election-winning majority must overlap
  with it.)
- "Your team wants to use a Raft-backed store to replicate every write in a
  high-throughput order-processing pipeline. What's your pushback, and what
  would you propose instead?"
- "A 5-node Raft cluster experiences a network partition splitting it 3-2.
  What happens on each side, and why?" (Expected: majority side elects a
  leader and keeps operating; minority side cannot elect a leader or commit
  writes — this is CP behavior in practice.)
- "Explain why Paxos's lack of a built-in stable leader made real-world
  deployments harder, concretely."

## Common Mistakes

- Describing Raft/Paxos as "just leader election" without covering log
  replication and the majority-commit rule that provides durability.
- Believing a leader alone, without majority acknowledgment, is sufficient
  to consider a write durable.
- Reaching for full consensus to replicate high-volume application data
  instead of a cheaper replication scheme.
- Treating Paxos and Raft as solving different problems rather than the
  same problem with different structural choices.
- Forgetting that consensus protocols only guarantee termination under
  partial synchrony, not under fully adversarial asynchronous conditions
  (a direct callback to FLP).

## Red Flags

- Cannot explain why a majority, rather than all nodes or just the leader,
  is required to commit an entry.
- Cannot walk through a concrete failure scenario (leader crash mid-write,
  partition) and its outcome.
- Proposes using consensus protocols for every piece of replicated data
  regardless of volume or criticality.
- Unable to connect Raft/Paxos back to the FLP impossibility result from
  chapter 3 when asked why consensus is fundamentally hard.

## Key Takeaways

- Consensus requires agreement, validity, and termination; FLP proves a
  deterministic protocol can't guarantee all three under pure asynchrony with even one crash
  failure, so real protocols guarantee safety always and termination only
  under partial synchrony.
- Raft decomposes consensus into leader election, log replication, and
  safety, using a stable elected leader, randomized election timeouts to
  avoid split votes, and a majority-commit rule for durability.
- The majority-overlap property (any two majority quorums of the same
  cluster intersect in at least one node) is the mathematical foundation
  underneath both Raft/Paxos-style leader-based consensus and quorum-based
  leaderless replication.
- Paxos solves the identical problem with a two-phase prepare/accept
  protocol and no inherent stable leader in its base form, which is more
  flexible in theory but has historically made correct, complete
  implementations harder to build than Raft's more opinionated design.
- Consensus is expensive (a majority round trip per committed write) and
  is the right tool for small, critical, low-volume coordination data
  (leadership, membership, configuration, locks) — not for high-throughput
  application data replication.
