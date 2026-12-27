# EC2, S3, RDS, and Aurora: Compute and Storage Primitives

## Motivation

Nearly every AWS architecture you'll be asked to design in an interview,
and nearly every one you'll actually operate at a real company, is built
from a small set of load-bearing primitives underneath all the managed
services layered on top of them: a place to run compute (EC2), a place
to store arbitrary blobs of data durably and cheaply (S3), and a managed
relational database that removes the operational burden of running one
yourself (RDS, and its AWS-native reimplementation, Aurora). Knowing
these services' feature lists is table stakes; what actually
distinguishes a Staff-level answer is knowing *what guarantee each one
gives you, and precisely where that guarantee ends* — where EBS
replication protects you and where it doesn't, why S3's consistency
model used to be a real production hazard and no longer is, why an RDS
read replica cannot fail over instantly the way a Multi-AZ standby can,
and why Aurora's storage layer is a fundamentally different design from
"RDS but faster," not just a marketing tier above it.

## Intuition

**EC2** is renting a computer — you choose its size and shape (CPU,
memory, storage, network), and everything above the hypervisor is yours
to manage. **S3** is a filing cabinet with an effectively unlimited
number of drawers, each item addressed directly by a full name (its
*key*) rather than filed into real nested folders — the folder-like
paths you see in the console are a display convenience, not a genuine
hierarchy the storage system enforces. **RDS** is hiring a maintenance
company to handle a database server's undifferentiated heavy lifting —
patching the OS, taking backups, handling failover — while the database
engine underneath (PostgreSQL, MySQL, and others) is still fundamentally
the same single-node engine you'd run yourself, just operated for you.
**Aurora** is a more radical move: rather than operating a stock
database engine's usual local disk for you, AWS rebuilt the storage
layer itself as a distributed, replicated log store shared across every
replica — the database engine on top still speaks MySQL or PostgreSQL
wire protocol, but what it's writing to underneath is not a disk in the
traditional sense at all.

## Deep explanation

### EC2: instances, EBS vs. instance store, and security groups

An EC2 instance is a virtual machine sized from a **family** signaling
its intended workload shape — `m` (general purpose, balanced CPU/memory),
`c` (compute-optimized), `r` (memory-optimized), `i`/`d` (storage-
optimized, with fast local disk) — and a size within that family (e.g.
`m5.xlarge`) determining how much of that family's resource ratio you
get. An instance boots from an **AMI** (Amazon Machine Image): a
snapshot of a preconfigured root volume plus launch metadata, letting a
fleet of instances start from an identical, versioned baseline instead
of being hand-configured after boot.

Storage attached to an instance comes in two fundamentally different
forms, and confusing them is a classic, expensive mistake:

<a id="fig-ebs-vs-instance-store"></a>
**Figure 6.2.1: EBS — network-attached and replicated, able to outlive its instance — vs. instance store, ephemeral local disk**

```mermaid
flowchart TD
    subgraph "EBS (network-attached block storage)"
        I1["EC2 instance"] -->|"network"| EBS["EBS volume<br/>replicated within its AZ"]
        EBS -->|"instance stopped, or terminated with<br/>DeleteOnTermination off"| Persist["Volume persists"]
        EBS -->|"terminated with<br/>DeleteOnTermination on"| Deleted["Volume is deleted"]
    end
    subgraph "Instance store (local disk)"
        I2["EC2 instance"] --> Local["Physically attached disk<br/>on the same host"]
        Local -->|"instance stopped/terminated"| Gone["Data is gone —<br/>tied to this exact host"]
    end
```

**EBS** volumes are network-attached block storage, replicated within a
single Availability Zone by AWS for durability. A volume survives an
instance stop, and you can detach it and attach it to another instance in
the same zone. Termination depends on the volume's `DeleteOnTermination`
attribute: by default it is on for the root volume and off for data volumes
you attach yourself to an existing instance, so check it for volumes
created at launch. **Instance store**
volumes are physically local to the host, offering higher and more
predictable IOPS with no network hop, but the data is gone the moment
the instance stops or is terminated (not merely rebooted) — it is
appropriate only for data that's fully reconstructable or genuinely
disposable, such as a local cache, scratch space, or a replicated
database's own local copy where loss just means resyncing from a peer.

In front of the instance sits a **security group**: a stateful virtual
firewall evaluated per network interface, allowing traffic by explicit
rule (default deny, same shape as section 06 chapter 1's IAM default-
deny model, but for network reachability rather than API authorization)
and — because it's stateful — automatically permitting an established
connection's return traffic without a matching outbound rule. This
differs from a **network ACL**, which applies at the subnet boundary and
is stateless, requiring explicit rules in both directions; the two
layers exist together so a subnet-wide guardrail (the NACL) can enforce
a policy no single instance's security group can be misconfigured to
bypass — directly the same defense-in-depth shape as section 06 chapter
1's Service Control Policies capping what any individual account's IAM
policies can grant.

### S3: object storage, durability vs. availability, and consistency

S3 stores **objects** — arbitrary blobs of data, from a few bytes to
several terabytes — each identified by a **key** within a **bucket**.
There is no real directory tree underneath: `orders/2026/07/invoice.pdf`
is one flat key containing literal slash characters, and the console's
folder view is purely a display convention built by splitting keys on
`/`. This flatness is precisely what lets S3 scale essentially without
limit and serve every object over a uniform HTTP API, but it also means
operations that feel like "list files in this folder" are really prefix
scans over a flat keyspace, not directory traversals with the cost
profile a filesystem would give you.

S3 is commonly described as offering "eleven nines" of **durability**
(designed for 99.999999999% annual object survival) — a claim about
whether your data is ever *lost*, achieved by redundantly storing copies
across multiple Availability Zones within a region. This is a different
axis entirely from **availability** (whether a request for that data
succeeds *right now*), which is lower (S3 Standard is designed for
99.99%, and its SLA commits to 99.9%) because a transient issue can make
an object briefly unreachable without any data having been lost — the
same durability- vs-availability distinction that matters when reasoning
about any replicated store, not just S3's.

S3's **consistency** model is worth knowing the history of, because it's
a genuine, concrete instance of section 01 chapter 5's consistency
spectrum playing out in a widely-used production system. For its first
decade-plus, a `GET` of a newly created object was generally
read-after-write consistent (unless the key had been requested before it
existed, and before 2015 not guaranteed in the US East default region),
but overwrites and deletes were only **eventually consistent**: a
`GET` right after one could return the old version. `LIST` was eventually
consistent too and could omit a just-created object or still show a deleted
one. No upper bound was guaranteed for either. This
was a genuine, well-known production hazard: pipelines that wrote a
file and immediately tried to read it back had to build their own
workarounds (a message queue signaling "this key is now ready," rather
than trusting an immediate read). In December 2020, AWS re-engineered
S3 to provide **strong read-after-write consistency** for all
operations, at no cost and no configuration change — every read after a
successful write, including a `LIST`, now reflects that write
immediately. It's a concrete example of a widely-used distributed
system moving from the weaker to the stronger end of the same
consistency spectrum discussed in the abstract in section 01, without
the tradeoff-free move being possible for every system in every
setting.

Objects are placed into **storage classes** trading retrieval latency
and per-request retrieval cost against per-GB storage cost, and
**lifecycle policies** automate moving objects between classes as they
age:

| Storage class | Retrieval | Cost profile | Fit |
|---|---|---|---|
| S3 Standard | Milliseconds | Higher storage cost | Frequently accessed, latency-sensitive data |
| S3 Standard-IA | Milliseconds | Lower storage cost, per-GB retrieval fee | Infrequently accessed but needs fast access when it is |
| S3 Glacier Instant Retrieval | Milliseconds | Lower still | Rarely accessed archives still needing millisecond reads |
| S3 Glacier Flexible/Deep Archive | Minutes to hours | Lowest storage cost | Long-term archival, compliance retention, rarely-if-ever read |

### RDS: managed relational databases, Multi-AZ, and read replicas

RDS takes a stock relational database engine (PostgreSQL, MySQL,
MariaDB, SQL Server, Oracle) and removes the operational work around it:
automated backups and point-in-time recovery, OS and engine patching,
and — the piece most relevant here — managed high availability and read
scaling, built on exactly the single-leader replication model from
section 01 chapter 7 and section 03 chapter 5, applied concretely.

**Multi-AZ** deployment provisions a synchronous standby replica in a
second Availability Zone. Every write is replicated synchronously to
the standby before being acknowledged — the same synchronous-replication
latency-for-durability tradeoff from section 01 chapter 7 — and if the
primary fails, RDS automatically fails over to the standby, typically
within about 60-120 seconds, by flipping the database's DNS endpoint to
point at the (former) standby. In this **Multi-AZ instance deployment**
the standby is not readable during normal operation; it exists purely
for failover, not for scaling reads. (RDS also offers **Multi-AZ DB
clusters** for MySQL and PostgreSQL, with two readable standbys and
typically faster failover.)

A **read replica**, by contrast, is replicated *asynchronously* and
*is* directly readable — its purpose is horizontally scaling read
traffic away from the primary, not high availability. Because
replication is asynchronous, a read replica can lag behind the primary
by a variable amount under load (the same replication-lag hazard from
section 01 chapter 7), and promoting a read replica to a standalone
writable primary is a manual, minutes-long operation, not the automatic
failover Multi-AZ provides.

<a id="fig-rds-multi-az-vs-read-replica"></a>
**Figure 6.2.2: Multi-AZ's synchronous, non-readable standby (for failover) vs. a read replica's asynchronous, readable copy (for read scaling)**

```mermaid
flowchart TD
    subgraph "Multi-AZ instance deployment (high availability)"
        P1["Primary (AZ-a)"] -->|"synchronous replication"| S1["Standby (AZ-b)<br/>not readable"]
        P1 -->|"primary fails"| Fail["DNS endpoint flips to standby<br/>~60-120s failover"]
    end
    subgraph "Read Replica (read scaling)"
        P2["Primary"] -->|"asynchronous replication,<br/>variable lag"| R1["Read replica<br/>readable now"]
        R2app["Read-heavy app traffic"] --> R1
    end
```

Conflating the two is a common, expensive mistake: a Multi-AZ instance
deployment alone does
nothing to scale read throughput, and a fleet of read replicas alone
provides no automatic failover if the primary itself dies — a
production system typically needs both, for the two genuinely different
problems they each solve.

### Aurora: decoupling storage from compute

Aurora is MySQL- and PostgreSQL-compatible at the wire protocol and SQL
layer — application code and drivers written for either engine work
against Aurora unmodified — but the storage layer underneath is a
ground-up redesign, not the same local-disk-per-replica model RDS uses.
Aurora's storage is a distributed, log-structured volume automatically
replicated **six ways across three Availability Zones** (two copies per
AZ), and — the part that matters most for reasoning about it precisely
— durability is governed by an explicit **quorum**, the same overlap
mechanism from section 01 chapter 6's consensus quorums (Figure 1.6.4):
a write is acknowledged once **4 of 6** storage copies confirm it, and
the read quorum is **3 of 6** — because 4 + 3 = 7 exceeds the 6 total
copies, any read quorum overlaps any write quorum in at least one copy.
Normal reads do not pay for that quorum: the engine tracks which storage
nodes are up to date and reads from one of them. The read quorum is used
for recovery and repair. The volume keeps accepting writes after losing
two copies (an entire AZ); after losing three (an AZ plus one more) it
loses no data and can repair itself, but cannot accept writes until it
has.

<a id="fig-aurora-storage-quorum"></a>
**Figure 6.2.3: Aurora's storage layer — 6 copies across 3 AZs, a 4-of-6 write quorum and 3-of-6 read quorum guaranteed to overlap**

```mermaid
flowchart TD
    Engine["Aurora database engine<br/>(MySQL/PostgreSQL-compatible)"] -->|"ships only redo log records"| Storage["Distributed storage volume"]
    subgraph Storage["6 copies across 3 AZs"]
        AZa1["AZ-a copy 1"]
        AZa2["AZ-a copy 2"]
        AZb1["AZ-b copy 1"]
        AZb2["AZ-b copy 2"]
        AZc1["AZ-c copy 1"]
        AZc2["AZ-c copy 2"]
    end
    Write["Write: ack once 4 of 6 confirm"] -.-> Storage
    Read["Recovery/repair: 3-of-6 read quorum"] -.-> Storage
```

Two further consequences follow directly from this redesign, and are
worth being able to state precisely rather than as marketing bullet
points:

- The engine ships only **redo log records** over the network to the
  storage layer, rather than full data pages — the storage layer itself
  applies those log records to materialize pages, asynchronously and in
  the background. This cuts network I/O per write dramatically compared
  to traditional replication, which typically ships whole modified
  pages or a full binlog stream.
- **Aurora Replicas** (up to 15) attach to the *same* underlying shared
  storage volume rather than maintaining their own independent copy of
  the data, so replica lag is typically single-digit milliseconds
  rather than the seconds of lag a traditional async read replica can
  accumulate under load, and promoting a replica to primary on failover
  takes seconds rather than the minutes a traditional replica promotion
  requires, because there is no data to catch up on — only a role
  change.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| EBS over instance store | Survives instance stop (and termination if set to), reattachable | Network-hop latency, higher cost per IOPS than local disk |
| Instance store over EBS | Highest, most predictable local IOPS | Data lost on stop/terminate; only fits reconstructable/disposable data |
| S3 Standard over IA/Glacier | Immediate, cheap-per-request access | Highest per-GB storage cost |
| Glacier tiers over Standard | Lowest storage cost for cold data | Minutes-to-hours retrieval latency, unsuitable for active workloads |
| RDS Multi-AZ (instance deployment) | Automatic failover (~60-120s), synchronous durability | No read scaling; standby is otherwise idle capacity |
| RDS read replica | Horizontal read scaling | Asynchronous lag; manual, slow promotion — not a failover mechanism |
| Aurora over RDS | Faster failover and replica promotion, minimal replica lag, less replication network I/O, storage scales independent of compute | MySQL/PostgreSQL-compatible only; a different underlying engine with its own operational quirks to learn |

## When you would NOT reach for Aurora by default

Aurora's storage redesign is a genuine improvement over RDS's
traditional replication for the specific failure modes it targets —
faster failover, tighter replica lag, less replication I/O — but it is
not a strictly-better default for every workload. It is more expensive
per hour of compute than the equivalent RDS instance size, it commits
you to MySQL or PostgreSQL compatibility specifically (RDS supports
several engines Aurora doesn't), and a workload that doesn't need
failover in tens of seconds or tight replica lag — a low-traffic
internal tool, a staging environment, a workload already tolerant of
RDS's slower failover window — gains little from Aurora's storage
architecture while still paying its premium. As with most of this
section, the right default is the cheapest option that actually
satisfies the availability and read-scaling requirements the system
genuinely has, not unconditionally the most sophisticated one available.

## Common Interview Questions

- What's the difference between EBS and instance store, and when would
  you actually choose instance store given the data-loss risk?
- Explain the difference between an RDS Multi-AZ standby and a read
  replica — what problem does each solve, and why doesn't one substitute
  for the other?
- Why did S3's move to strong read-after-write consistency in 2020
  matter? What problems did eventual consistency cause before that?
- What is Aurora actually doing differently from RDS underneath, beyond
  "it's faster"?
- Explain Aurora's 4-of-6 write / 3-of-6 read quorum: what does the
  overlap guarantee, and why don't normal reads need to query three
  copies?

## Staff-level Follow-ups

- "Design the HA and read-scaling strategy for a relational workload
  with heavy read traffic and a strict RPO/RTO requirement. Would you
  choose RDS with Multi-AZ plus read replicas, or Aurora, and why?"
- "A team is storing session-critical files in S3 and occasionally
  reading a file immediately after writing it, and used to see stale
  reads. Explain why that stopped happening, and whether you'd still
  design around the possibility for a multi-region setup."
- "Your team is running a fleet of stateless workers using local
  instance-store disks as a hot cache in front of S3. An AZ has a
  transient outage. Walk through exactly what state is lost and what
  isn't."
- "Explain why Aurora Replica promotion is faster than promoting a
  traditional RDS read replica, in terms of what data does or doesn't
  need to move."

## Common Mistakes

- Using instance store for data that isn't fully reconstructable or
  disposable, and losing it on an unplanned instance replacement.
- Assuming the standby in an RDS Multi-AZ instance deployment can serve
  read traffic, or that a
  fleet of read replicas provides automatic failover.
- Treating S3 as if it still had eventual consistency semantics
  (building unnecessary workarounds) or, conversely, assuming
  consistency guarantees S3 never actually offered (e.g. for
  multi-region replication, which remains asynchronous).
- Describing Aurora as "just faster RDS" without being able to explain
  the storage-layer redesign (quorum-based writes, log-only shipping,
  shared storage across replicas) that actually produces that speed.
- Defaulting to the most expensive/sophisticated option (Aurora, S3
  Standard for cold data, Multi-AZ for a workload with no HA
  requirement) without checking whether the workload's actual
  requirements justify the cost.

## Red Flags

- Cannot explain the durability-vs-availability distinction for S3.
- Cannot articulate what specifically differs between Multi-AZ and a
  read replica.
- Describes Aurora only in marketing terms ("faster," "cloud-native")
  without any structural explanation of its storage layer.
- Cannot explain why instance store data is lost on stop/terminate, or when
  EBS data persists.
- Proposes Aurora or Multi-AZ unconditionally, without connecting the
  choice to an actual availability or read-scaling requirement.

## Key Takeaways

- EBS is durable, network-attached, and can outlive its instance (subject
  to `DeleteOnTermination`); instance store is fast, local, and ephemeral — the choice
  is a durability-vs-latency tradeoff, not a default.
- S3 separates durability (data is never lost, ~11 nines) from
  availability (a request succeeds right now; designed for 99.99% on
  S3 Standard, SLA 99.9%), and has provided
  strong read-after-write consistency for all operations since December
  2020, closing a real historical production hazard.
- RDS Multi-AZ instance deployments (synchronous standby, automatic
  failover) and read
  replicas (asynchronous, readable, for read scaling) solve two
  different problems and are not substitutes for each other.
- Aurora decouples the database engine from a distributed,
  quorum-replicated storage layer (4-of-6 write, 3-of-6 read for
  recovery, guaranteed overlap) shipping only redo log records, which is
  what makes its faster failover and tighter replica lag structurally
  true rather than just a faster instance type.
- The cheapest option that satisfies the actual availability, read-
  scaling, and access-latency requirements is the correct default —
  Aurora, Multi-AZ, and S3 Standard are each the right answer only when
  the workload's requirements actually call for what they specifically
  buy you.
