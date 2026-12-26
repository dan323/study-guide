# TCP, UDP, and Congestion Control

## Motivation

Section 01 chapter 2 established latency and bandwidth as independent
physical constraints and introduced packet loss as disproportionately
costly on high-latency links. This chapter goes one layer down to the
actual transport protocols responsible for handling that loss — TCP and
UDP — and to the specific mechanism, congestion control, that determines
how aggressively a connection can push data onto a shared network without
collapsing it. Nearly every other topic in this networking section (TLS,
HTTP/2 and HTTP/3, connection pooling) is built directly on top of the
tradeoffs this chapter establishes, so getting the TCP vs. UDP distinction
precise — not just "TCP is reliable, UDP is fast" — is foundational.

## Intuition

TCP is a certified courier service: it numbers every package, requires a
signature confirming receipt, automatically re-ships anything that gets
lost, and refuses to move on to package 10 until package 9's signature has
been confirmed (in order, without gaps). This reliability is valuable, but
it costs time — waiting for signatures, re-shipping lost packages, holding
later packages until earlier ones are confirmed.

UDP is dropping a stack of postcards in the mail with no numbering, no
delivery confirmation, and no re-sending: whichever postcards arrive,
arrive, in whatever order, and if one gets lost in transit, nobody notices
or does anything about it at the transport layer. This is much faster and
has far less overhead, but it's now the sender and receiver's job — not
the mail system's — to decide whether missing or out-of-order postcards
even matter for what they're trying to communicate.

## Deep explanation

### TCP: reliable, ordered, connection-oriented

TCP (Transmission Control Protocol) provides four guarantees relevant to
almost every application built on it: reliable delivery (lost segments
are detected and retransmitted), ordered delivery (segments are
reassembled in the order they were sent, even if they arrived out of
order), a byte-stream abstraction (the application sees a continuous
stream of bytes, not discrete packets — TCP handles the fragmentation and
reassembly transparently), and flow/congestion control (covered below).

These guarantees are built on a **three-way handshake** to establish a
connection (SYN, SYN-ACK, ACK — precisely the 1-RTT setup cost cited in
section 01 chapter 2's latency chapter) and a system of **sequence
numbers and acknowledgments**: every byte sent has an implicit sequence
number, and the receiver acknowledges the highest contiguous sequence
number it has received, letting the sender detect gaps (missing segments)
and retransmit specifically what's missing rather than the entire stream.

The cost of these guarantees is precisely what section 01 chapter 2
already flagged: **head-of-line blocking**. Because TCP delivers bytes to
the application in strict order, a single lost segment blocks delivery of
every subsequent segment already received, until the lost one is
retransmitted and arrives — even if those later segments have nothing to
do with the lost one, from the application's point of view. This is a
structural property of TCP's ordered byte-stream guarantee, not a bug, and
it's precisely the limitation HTTP/2's stream multiplexing (chapter 3 of
this section) runs into at the TCP level, motivating HTTP/3's move away
from TCP entirely.

### UDP: unreliable, unordered, connectionless

UDP (User Datagram Protocol) provides none of TCP's guarantees: no
handshake (a UDP datagram can be sent with zero round trips of setup —
directly saving the 1-RTT cost section 01 chapter 2 identified as a major
latency contributor for small, infrequent exchanges), no acknowledgment or
retransmission (a lost datagram is simply gone, silently, from the
transport layer's perspective), no ordering guarantee (datagrams can
arrive in a different order than sent, and UDP does nothing to reorder
them), and no built-in congestion control (a UDP sender can, in principle,
send as fast as it wants, though well-behaved applications implement their
own congestion-aware pacing on top).

This isn't UDP being a worse, stripped-down TCP — it's UDP deliberately
leaving these decisions to the application, which matters enormously for
workloads where TCP's guarantees are actively counterproductive: real-time
voice/video (where a late-arriving packet for a moment three seconds ago
is worse than useless — retransmitting it and blocking subsequent packets,
as TCP would, actively harms the user experience compared to simply
skipping the lost moment and continuing with what's current), DNS queries
(a single small request/response where TCP's handshake overhead would
dominate the actual data transferred — though DNS does fall back to TCP
for larger responses, covered in chapter 5 of this section), and
latency-sensitive gaming or live-streaming protocols (a stale position
update is worse than a missing one; you want the *latest* state, not a
guaranteed, ordered replay of every state that ever existed).

<a id="fig-tcp-vs-udp-decision-tree"></a>
**Figure 4.1.1: decision tree for choosing TCP vs. UDP based on ordering and delivery needs**

```mermaid
flowchart TD
    A["Choose transport protocol"] --> B{"Does this workload need<br/>guaranteed, in-order delivery<br/>of every byte?"}
    B -->|"Yes - e.g. file transfer,<br/>API request/response, web pages"| TCP["TCP: pay handshake +<br/>retransmission + ordering cost"]
    B -->|"No - stale data should be<br/>discarded, not retransmitted<br/>and blocked on"| UDP["UDP: build only the<br/>guarantees you actually need<br/>on top, or none at all"]
```

### Congestion control: sharing the network without collapsing it

Congestion control is TCP's mechanism for determining how much data a
sender can have "in flight" (unacknowledged) at once, dynamically adjusted
based on inferred network conditions — directly, this is the practical
mechanism that governs how close a connection actually gets to the
bandwidth-delay product ceiling established in section 01 chapter 2, and
it exists because a network is a **shared** resource: if every sender
transmitted as fast as its local link allowed with no restraint, shared
routers along the path would be overwhelmed, queuing delay would explode
(precisely section 01 chapter 2's tail-latency discussion), and eventually
routers would drop packets indiscriminately — a scenario known as
**congestion collapse**, where the network's effective useful throughput
can actually *drop* under overload because so much of the traffic is
wasted retransmissions of packets dropped due to congestion the senders
themselves caused.

**Classic TCP congestion control (Reno/NewReno)** operates via a
**congestion window (cwnd)** — the amount of unacknowledged data the
sender is currently permitted to have in flight — following roughly this
cycle:

- **Slow start**: begin with a small congestion window and roughly double
  it every round trip as acknowledgments confirm data is getting through
  successfully — an exponential ramp-up, deliberately cautious at the very
  start of a connection when nothing is yet known about available
  capacity.
- **Congestion avoidance**: once a threshold is reached (or after the
  first loss event), switch to a much more conservative, roughly linear
  increase per round trip — probing for more available bandwidth
  gradually rather than aggressively.
- **Loss response**: classic TCP interprets a lost segment as a congestion
  signal — the assumption being that a congested router somewhere along
  the path dropped it, and the sender should back off. How hard it backs
  off depends on how the loss was detected. **Three duplicate
  acknowledgments** (later segments are still arriving) trigger fast
  retransmit and fast recovery: Reno roughly halves the window and stays
  in congestion avoidance. A **retransmission timeout** (nothing is
  getting through) is treated as far more serious: the window drops to
  one segment and slow start begins again.

<a id="fig-congestion-control-lifecycle"></a>
**Figure 4.1.2: TCP congestion window lifecycle across slow start, avoidance, and loss cutback**

```mermaid
flowchart LR
    Start["Connection starts:<br/>small cwnd"] --> Slow["Slow start:<br/>exponential growth per RTT"]
    Slow -->|"threshold reached"| Avoid["Congestion avoidance:<br/>linear growth per RTT"]
    Slow -->|"3 duplicate ACKs"| Cut["Fast recovery:<br/>roughly halve cwnd"]
    Avoid -->|"3 duplicate ACKs"| Cut
    Cut --> Avoid
    Slow -->|"timeout: cwnd = 1 segment"| Slow
    Avoid -->|"timeout: cwnd = 1 segment"| Slow
```

This is precisely why section 01 chapter 2's observation — that the same
percentage packet loss hurts high-latency connections disproportionately
— has a concrete mechanism behind it: after halving a window of W
segments, linear growth of about one segment per round trip means Reno
needs about W/2 round trips to get back to where it was. A higher RTT
makes each of those round trips longer, and sustaining the same
throughput over a longer RTT needs a larger W, so there are also more of
them — compounding the direct cost of the retransmission delay itself.

### Modern congestion control: BBR and moving beyond loss-based signals

Classic loss-based congestion control has a real weakness: it treats
*any* packet loss as a congestion signal, which conflates two very
different situations — loss from a genuinely congested, overflowing queue,
versus loss from an unrelated, transient issue on a link that isn't
actually congested at all (a brief wireless interference blip, for
instance). **BBR** (Bottleneck Bandwidth and Round-trip propagation time,
developed at Google and increasingly widely deployed) instead builds an
explicit model of the path's actual bottleneck bandwidth and minimum RTT
by directly measuring delivery rate over time, and paces sending based on
that model rather than reactively backing off only after loss occurs. This
allows BBR to maintain higher throughput on links with non-congestive
loss (common on some wireless and long-haul paths) where classic loss-based
algorithms would over-conservatively throttle themselves for no good
reason. Knowing that congestion control algorithms differ meaningfully
(not just "TCP has congestion control, done") — and that the choice of
algorithm has measurable real-world throughput consequences, especially
on the WAN links section 01 chapter 2 discussed — is a genuine, current
Staff-level knowledge point.

## Tradeoffs

| | TCP | UDP |
|---|---|---|
| Reliability | Guaranteed delivery via retransmission | None — lost datagrams are simply gone |
| Ordering | Strict, in-order byte stream | None — datagrams may arrive out of order |
| Setup cost | 3-way handshake (1 RTT) before data flows | None — send immediately |
| Congestion control | Built into the protocol | None built-in; application's responsibility if needed |
| Head-of-line blocking | Yes, structurally, from ordering guarantee | No — the application decides what to do with loss/reordering |
| Best fit | File transfer, API calls, web traffic, anything needing complete/ordered data | Real-time voice/video, gaming, DNS queries, anything where stale data is worse than missing data |

## When you would NOT reach for TCP by default

TCP's guarantees are not free, and defaulting to it for every workload —
including ones where stale, retransmitted data is actively harmful (live
video, real-time telemetry where only the latest value matters) —
imports head-of-line blocking and retransmission delay for a guarantee
the workload doesn't actually benefit from. Reach for UDP (typically with
a purpose-built protocol layered on top providing exactly the guarantees
needed and no more, as QUIC does — chapter 3 of this section) specifically
when the workload's correctness genuinely doesn't depend on every byte
arriving, in order, eventually.

## Common Interview Questions

- What guarantees does TCP provide that UDP does not, and what do those
  guarantees cost?
- Why is head-of-line blocking a structural consequence of TCP's ordering
  guarantee, not a bug?
- Walk through TCP's congestion control lifecycle: slow start, congestion
  avoidance, and loss response.
- Why does the same percentage packet loss hurt high-RTT connections more
  than low-RTT ones, mechanically?
- What problem does BBR solve that classic loss-based congestion control
  doesn't?
- Give three concrete examples of workloads that should use UDP instead
  of TCP, and explain why for each.

## Staff-level Follow-ups

- "Your team is building a real-time multiplayer game and a teammate
  proposes using TCP for position updates because 'it's more reliable.'
  Make the case against this specifically."
- "A cross-region TCP connection with 150ms RTT is seeing dramatically
  lower throughput than the provisioned bandwidth suggests, correlated
  with a small but nonzero packet loss rate. Explain the mechanism,
  connecting congestion window behavior to RTT."
- "Explain why classic TCP congestion control can under-perform on a link
  with non-congestive packet loss, and how BBR addresses this."

## Common Mistakes

- Describing TCP as "the reliable one" and UDP as "the fast one" without
  being able to explain the actual mechanisms (retransmission, ordering,
  congestion window) that produce those characteristics.
- Assuming UDP is simply "TCP without the extra features" rather than a
  deliberate choice to let the application decide which guarantees it
  actually needs.
- Believing packet loss affects all connections equally regardless of
  RTT, missing the compounding cost on high-latency links.
- Treating congestion control as a solved, uniform mechanism rather than
  knowing that different algorithms (Reno, CUBIC, BBR) make different,
  consequential tradeoffs.

## Red Flags

- Cannot explain what specifically causes TCP head-of-line blocking.
- Cannot describe the basic congestion control lifecycle (slow start,
  congestion avoidance, loss response).
- Recommends TCP or UDP for a given workload without justifying the
  choice in terms of the workload's actual tolerance for loss and
  reordering.
- Unfamiliar with any congestion control algorithm beyond "TCP has
  congestion control."

## Key Takeaways

- TCP provides reliable, ordered, connection-oriented delivery via
  sequence numbers, acknowledgments, and retransmission, at the cost of
  handshake setup latency and structural head-of-line blocking.
- UDP provides none of these guarantees by design, deliberately leaving
  reliability and ordering decisions to the application — the right
  choice specifically when stale or reordered data is worse than missing
  data.
- TCP's congestion control (slow start, congestion avoidance, and a sharp
  cutback on detected loss: halving on duplicate ACKs, restarting from one
  segment on a timeout) governs how much data can be in flight,
  directly explaining why the same percentage packet loss disproportionately
  hurts high-RTT connections, extending section 01 chapter 2's latency
  discussion with a concrete mechanism.
- Modern congestion control algorithms like BBR move beyond treating all
  loss as a congestion signal, building an explicit bandwidth/RTT model
  instead — a meaningful, current improvement over classic loss-based
  algorithms on some network paths.
- Choosing TCP vs. UDP (or a purpose-built protocol on top of UDP) is a
  workload-specific decision based on actual tolerance for loss, latency,
  and reordering — not a default based on which one "sounds more
  reliable."
