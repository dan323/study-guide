# StatefulSets and DaemonSets

## Motivation

Chapter 1's Deployment rests on one assumption: every replica is
interchangeable. Any Pod can serve any request, a replacement needs
nothing from its predecessor, and the order in which Pods start or stop
doesn't matter. Two very common workloads break that assumption in
different directions. A database or broker replica is *not*
interchangeable — replica 0 holds different data from replica 1, peers
address each other individually, and a replacement must come back with
the same identity and the same disk. A node-level agent (a log
collector, a metrics exporter, a network plugin) is not a "replica count"
problem at all — the requirement is "one on every node," however many
nodes there happen to be today. StatefulSets and DaemonSets are the two
controllers for those two shapes.

## Intuition

A Deployment is a taxi rank: you want *a* taxi, you don't care which one,
and a broken one is swapped for any other. A StatefulSet is assigned
seating in an orchestra: the second violin has a numbered chair and their
own annotated score, and a substitute sits in that exact chair with that
exact score. A DaemonSet is fire extinguishers: nobody asks for "seven
extinguishers," the rule is one per floor, and adding a floor adds an
extinguisher automatically.

## Deep explanation

### Why a Deployment can't run a replicated database

Put a three-node database in a Deployment and three things go wrong. Pods
get random name suffixes and new IPs on every replacement, so peers have
no durable address for "the current leader" or "follower 2." A volume
claim written into the Pod template is *shared* by every replica, so
three database processes end up pointed at one disk. And a rolling update
is free to create and delete Pods in whatever order satisfies `maxSurge`
and `maxUnavailable`, with no notion that one replica must be healthy and
rejoined before the next is touched.

### StatefulSet: stable name, stable address, stable storage

A StatefulSet fixes each of those explicitly:

- **Stable ordinal names.** Pods are `db-0`, `db-1`, `db-2`. When `db-1`
  is replaced, the new Pod is also `db-1`.
- **Stable network identity.** A **headless Service** (`clusterIP: None`)
  gives each Pod its own DNS record, such as
  `db-1.db.prod.svc.cluster.local`. There is no virtual IP load-balancing
  across them, because choosing *which* replica to talk to is the point.
  The IP behind the name still changes; the name doesn't. By default the
  record is published only once the Pod is Ready. Peers that must find
  each other *before* they can become Ready need
  `publishNotReadyAddresses: true` on this headless Service; route client
  traffic through a separate, ordinary Service that lists only ready Pods.
- **Stable storage.** `volumeClaimTemplates` creates a separate
  PersistentVolumeClaim per ordinal (chapter 5 covers claims in detail).
  The replacement `db-1` reattaches `db-1`'s claim, not a fresh disk.

<a id="fig-statefulset-identity"></a>
**Figure 7.3.1: a StatefulSet gives each ordinal its own DNS name and its own volume claim, both of which survive Pod replacement**

```mermaid
flowchart TD
    HS["Headless Service: db<br/>(no virtual IP)"] --> P0["db-0"]
    HS --> P1["db-1"]
    HS --> P2["db-2"]
    P0 --> C0["PVC data-db-0"]
    P1 --> C1["PVC data-db-1"]
    P2 --> C2["PVC data-db-2"]
```

Claims are deliberately **retained** by default when the StatefulSet is
scaled down or deleted — losing data should take a second, explicit
action. A `persistentVolumeClaimRetentionPolicy` can opt into automatic
deletion. The cost of the default is orphaned disks that keep billing.

### Ordering

By default Pods are created one at a time in ordinal order, each waiting
for the previous one to be Running and Ready, and removed in reverse
order. Rolling updates also proceed from the highest ordinal downward,
and a `partition` value limits the update to ordinals at or above it,
which gives you a canary on `db-2` before `db-0` is touched.
`podManagementPolicy: Parallel` drops the ordering for scaling when the
application doesn't need it.

<a id="fig-statefulset-ordered-rollout"></a>
**Figure 7.3.2: ordered rolling update — highest ordinal first, each step gated on readiness**

```mermaid
sequenceDiagram
    participant C as StatefulSet controller
    participant P2 as db-2
    participant P1 as db-1
    participant P0 as db-0
    C->>P2: delete and recreate with new template
    P2-->>C: Ready
    C->>P1: delete and recreate
    P1-->>C: Ready
    C->>P0: delete and recreate
    P0-->>C: Ready
```

### What a StatefulSet does *not* do

This is the distinction interviews probe. A StatefulSet provides
identity, storage binding, and ordering. It does **not** replicate data,
elect a leader, fail over, take backups, or know that restarting a
follower while another is still catching up will lose quorum (section 01
chapter 6). That knowledge belongs to the database itself or to an
**Operator** — a custom controller that encodes it, running the same
reconciliation loop from chapter 1 against a custom resource such as
`PostgresCluster` or `Kafka`. A readiness probe that only checks "the
port is open" makes ordered rollout nearly worthless; it has to reflect
"rejoined and caught up."

Bootstrap is the exception to watch. On an empty cluster, such a probe may
need a quorum that includes `db-1` and `db-2`, but the default
`OrderedReady` policy will not create `db-1` until `db-0` is Ready, so the
rollout never starts. Such systems need `podManagementPolicy: Parallel`
(which can only be chosen when the StatefulSet is created) together with
peer discovery that works before readiness, or a probe that tells
bootstrapping apart from rejoining.

### The unreachable-node trap

If the node hosting `db-1` stops responding, a Deployment's Pods are
simply replaced elsewhere. A StatefulSet will **not** create a new `db-1`
until it knows the old one is gone, because a partitioned node may still
be running it, and two processes claiming one identity is how you get
split brain. This is section 01 chapter 3's "dead or just slow" problem,
resolved in favor of safety over availability. Recovery needs someone or
something to assert the node is really down: delete the Node object,
apply the `node.kubernetes.io/out-of-service` taint, or force-delete the
Pod — and force-deleting while the node is in fact alive is exactly the
failure the guarantee exists to prevent.

### DaemonSet: one Pod per node

A DaemonSet's desired state is one copy of a Pod on every node matching its
selector. That is the steady state, not an absolute guarantee: a rolling
update with a non-zero `maxSurge` briefly runs the old and new Pods side by
side, so an agent that assumes it owns the node exclusively should keep
`maxSurge` at 0. A node joining the cluster gets one; a node removed
takes its Pod with it. Typical members are log shippers, node metrics
exporters, CNI agents (chapter 7), and storage drivers.

<a id="fig-daemonset-per-node"></a>
**Figure 7.3.3: a DaemonSet tracks the node set, not a replica count**

```mermaid
flowchart TD
    DS["DaemonSet: log-agent"] --> N1["Node 1<br/>log-agent Pod"]
    DS --> N2["Node 2<br/>log-agent Pod"]
    DS --> N3["Node 3 (newly added)<br/>log-agent Pod created automatically"]
```

Two practical details matter. **Taints and tolerations**: a node taint
repels Pods that don't tolerate it, so an agent that must also run on
control-plane or GPU nodes needs the matching tolerations, or those nodes
are silently unobserved. **Resource cost**: every DaemonSet's requests
are subtracted from *every* node, so ten agents at 200 MiB each cost
2 GiB per node before any application is scheduled.

Compared with a sidecar (chapter 1), a DaemonSet shares one agent among
all Pods on a node — cheaper, but with no per-application configuration
or isolation.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| StatefulSet | Stable identity, per-replica storage, ordered changes | Slower rollouts; manual intervention on node loss; data logic still not handled |
| Deployment with external state | Trivially scalable, fast rollouts | The state has to live somewhere else |
| Operator-managed StatefulSet | Failover, backup, and upgrade logic encoded | A further controller to trust, upgrade, and debug |
| DaemonSet agent | One agent per node, low overhead | Shared configuration and failure domain for all Pods on the node |
| Sidecar agent | Per-application configuration and isolation | Overhead multiplied by Pod count |

## When you would NOT reach for a StatefulSet

If a managed database (section 06 chapter 2's RDS or Aurora) meets the
requirement, it is usually the better answer: the team avoids owning
failover, backups, and version upgrades. A StatefulSet is also
unnecessary for an application that merely *uses* state held elsewhere,
and for a cache that can be rebuilt from its source, where a Deployment
is often enough. And a DaemonSet is the wrong tool for anything whose
capacity should follow traffic rather than node count.

## Common Interview Questions

- What three guarantees does a StatefulSet provide that a Deployment
  doesn't?
- What is a headless Service, and why does a StatefulSet need one?
- What happens to PersistentVolumeClaims when you scale a StatefulSet
  down?
- When would you use a DaemonSet rather than a Deployment or a sidecar?

## Staff-level Follow-ups

- "A node running `db-1` has been unreachable for ten minutes and no
  replacement has appeared. Explain why, and describe how you recover
  without risking two writers."
- "A team wants to move their PostgreSQL cluster from a managed service
  onto Kubernetes. What would you need to see before agreeing?"
- "Design a safe version upgrade for a three-node consensus-based system
  in a StatefulSet. What must the readiness probe check?"
- "Your nodes have less allocatable memory than expected. How do
  DaemonSets contribute, and how would you govern which ones are
  allowed?"

## Common Mistakes

- Believing a StatefulSet replicates data or performs failover.
- Using a readiness probe that passes before the replica has caught up.
- Force-deleting a stuck Pod without confirming the node is down.
- Forgetting that retained claims keep costing money after scale-down.
- Omitting tolerations, leaving tainted nodes without the agent.

## Red Flags

- Proposes a Deployment with one shared volume for a replicated database.
- Cannot explain why a StatefulSet refuses to replace an unreachable Pod.
- Treats "StatefulSet" as synonymous with "highly available database."
- Sizes nodes without accounting for DaemonSet requests.

## Key Takeaways

- A StatefulSet supplies stable names, stable DNS, per-ordinal storage,
  and ordered rollout — identity, not data management.
- Replication, failover, and quorum safety belong to the application or
  an Operator.
- Replacement of a StatefulSet Pod on an unreachable node is blocked on
  purpose, trading availability for protection against split brain.
- A DaemonSet expresses "one per node," and its resource requests are a
  tax on every node.
