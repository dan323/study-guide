# Pods, Deployments, and Services

## Motivation

Section 06 chapter 6 introduced the Pod only far enough to contrast it
with an ECS task. The bigger idea Kubernetes is actually built around —
and the single most important mental shift from either ECS's model or
a hand-written deployment script — is that you never tell Kubernetes
what to *do*. You declare what should *exist*, and a continuously
running reconciliation loop is responsible for making reality match
that declaration, indefinitely, regardless of what caused reality to
drift: a crashed container, a dead node, or you yourself editing the
declaration a minute later. Staff-level Kubernetes questions
overwhelmingly probe this exact model — what happens when actual state
diverges from desired state, and which specific object is responsible
for correcting which specific kind of divergence — and misattributing
that responsibility between Pods, ReplicaSets, and Deployments is the
most common source of confusion for engineers new to the platform.

## Intuition

Kubernetes objects work like a thermostat, not a heater's on/off switch.
You don't issue the command "turn the heat on now" — you declare "72
degrees," and a controller continuously measures the actual temperature
against that declaration and corrects the gap for as long as the
declaration stands, whether the gap appeared because a window was left
open or because someone bumped the dial. Every layer of Kubernetes
covered in this chapter is the same loop applied to a different kind of
gap: a ReplicaSet's thermostat is "how many Pods currently exist,"
a Deployment's is "which version of the Pod template is currently
live," and a Service's is "which Pods currently match this label
selector."

## Deep explanation

### Pods: the smallest deployable unit, and why it isn't "a container"

A **Pod** is one or more containers that share a network namespace (the
same IP address, able to reach each other over `localhost`) and can
share storage volumes, scheduled together onto the same node, and
living and dying as a single unit. Most Pods run exactly one container;
the deliberate multi-container case is the **sidecar** pattern — a
log-shipping container, a service-mesh proxy — running alongside the
main application container specifically because it needs that same
shared network and storage, not because Kubernetes encourages bundling
unrelated processes together.

<a id="fig-pod-shared-network-storage"></a>
**Figure 7.1.1: a Pod — containers sharing one network namespace and storage volumes, scheduled and lifecycled together**

```mermaid
flowchart TD
    subgraph Pod["Pod (one IP address)"]
        App["App container"]
        Sidecar["Sidecar container<br/>(e.g. log shipper)"]
        Vol["Shared volume"]
        App <-->|"localhost"| Sidecar
        App --- Vol
        Sidecar --- Vol
    end
```

The critical distinction to make explicitly, coming from ECS's task
model (section 06 chapter 6): a crashed **container** is restarted by the
kubelet inside the same Pod, with the same IP, subject to the Pod's
restart policy (repeated crashes show up as `CrashLoopBackOff`). A
**Pod** that is deleted, evicted or lost with its node is never
resurrected. If a controller owns it, a **new** Pod — a new identity, a
new IP — is created to replace it; a bare Pod is simply gone.
Kubernetes treats Pods as strictly disposable and fungible by design,
not merely restartable, which is exactly why nothing in the system
(and nothing you build on top of it) should ever hold a durable
reference to a specific Pod's identity.

### The reconciliation loop: controllers watch and correct, they don't execute commands

Every controller in Kubernetes follows the identical pattern: watch the
actual state (via the API server, backed by `etcd`), compare it to the
declared desired state, and take corrective action to close any gap —
then repeat, forever. This single loop shape recurs at every layer
covered below: a ReplicaSet controller ensures the right number of Pod
replicas exist; a Deployment controller ensures the right ReplicaSet is
currently live; a Node controller notices a node has stopped reporting
and evicts that node's Pods, so that their owning controllers create
replacements elsewhere.

<a id="fig-reconciliation-loop"></a>
**Figure 7.1.2: the reconciliation loop — every Kubernetes controller compares desired state to actual state and corrects the gap, continuously**

```mermaid
flowchart LR
    Spec["Desired state<br/>(submitted spec, stored in etcd)"] --> Compare{"Controller compares<br/>desired vs. actual"}
    Actual["Actual cluster state"] --> Compare
    Compare -->|"gap exists"| Act["Take corrective action<br/>(create/delete/reschedule)"]
    Act --> Actual
    Compare -->|"no gap"| Compare
```

That "node has stopped reporting" detection is a direct, concrete
application of section 01 chapter 10's failure-detection material: a
node's **kubelet** reports health to the control plane via periodic
heartbeats, and once those heartbeats are missed past a threshold, the
control plane treats the node as failed and, after a grace period,
evicts its Pods so replacements can be scheduled elsewhere — the
identical undecidable "is it dead or just slow" problem section 01
chapter 3 raises in the abstract, resolved here with the same
timeout-based heuristic section 01 chapter 10 describes generically.

### ReplicaSets and Deployments: why you almost never create a Pod directly

A **ReplicaSet** is the controller responsible for exactly one gap:
"N replicas of this exact Pod template should exist." If a Pod dies and
the actual count drops below N, it creates a replacement; if someone
manually creates an extra Pod matching its selector and the count rises
above N, it deletes the excess.

A **Deployment** sits one layer above a ReplicaSet, and does not manage
Pods directly at all — it manages *which ReplicaSet is currently live*.
Updating a Deployment's Pod template doesn't edit Pods in place; it
creates a **new** ReplicaSet from the updated template, scales it up
gradually, and scales the **old** ReplicaSet down in lockstep — which is
precisely how Kubernetes implements the rolling deployment pattern
section 05 chapter 9 covers in the abstract, with two concrete
parameters governing the pace: `maxSurge` (how many Pods above the
desired count are allowed temporarily during rollout) and
`maxUnavailable` (how many can be down at once). Crucially, a new Pod
only counts toward "available" once its **readiness probe** passes — if
a newly rolled-out Pod's readiness probe never succeeds, the rollout
stalls rather than continuing to shift traffic onto broken Pods, a
correctness mechanism with no equivalent in a naive rolling-restart
script that assumes a process starting means a process working.

<a id="fig-deployment-rolling-update"></a>
**Figure 7.1.3: a Deployment update — a new ReplicaSet scales up as the old one scales down, gated by readiness probes**

```mermaid
flowchart TD
    Dep["Deployment"] --> OldRS["Old ReplicaSet<br/>(scaling down)"]
    Dep --> NewRS["New ReplicaSet<br/>(scaling up)"]
    NewRS --> RP{"New Pod's readiness<br/>probe passing?"}
    RP -->|"yes"| Continue["Continue rollout:<br/>scale old down further"]
    RP -->|"no"| Stall["Rollout stalls here —<br/>traffic not shifted further"]
```

Because the old ReplicaSet object (and its Pod template) is retained,
up to a configurable revision history limit, **rollback** means scaling
the old ReplicaSet back up and the new one back down — no rebuilding
required. This is a genuine middle ground worth placing precisely
against section 05 chapter 9's blue-green and rolling strategies: faster
than re-running a fresh rolling deploy forward with a corrected image,
but not the instant, all-at-once traffic switch blue-green provides,
because the rollback itself is still a gradual scale-up/scale-down, not
an atomic cutover.

### Services: a stable network identity in front of ephemeral Pods

Because Pods are disposable and get a new IP every time they're
replaced, nothing else in the cluster can hold a durable reference to
"the backend for this app" by tracking individual Pod IPs. A
**Service** solves this with a stable virtual IP and DNS name, plus a
**label selector** determining which Pods currently back it — `kube-
proxy` (or an eBPF-based equivalent) programs each node's networking so
traffic to the Service's virtual IP load-balances across whichever
Pods currently match the selector, updated automatically and
continuously as Pods are replaced. This is the in-cluster analog of the
load balancer concept from section 04 chapter 7, applied to a target
set that is constantly changing identity underneath a fixed front door.

<a id="fig-service-label-selector"></a>
**Figure 7.1.4: a Service routes to whichever Pods currently match its label selector — not to any specific Pod by name**

```mermaid
flowchart TD
    Svc["Service (stable virtual IP)<br/>selector: app=orders"] --> P1["Pod (app=orders)<br/>IP: 10.0.1.4"]
    Svc --> P2["Pod (app=orders)<br/>IP: 10.0.1.9"]
    Note["Pod replaced -> new IP,<br/>same label -> Service<br/>picks it up automatically"] -.-> Svc
```

This label-matching mechanism — not an explicit reference by name — is
the same one a ReplicaSet uses to find the Pods it owns, and it's
exactly why a Deployment's rolling update (new Pods, same labels,
different underlying template) can shift live traffic without any
change to the Service's own configuration at all: the Service was never
pointed at specific Pods to begin with.

Three Service types form a ladder from internal-only to externally
reachable: **ClusterIP** (the default — reachable only from inside the
cluster), **NodePort** (additionally exposes a static port on every
node's own IP), and **LoadBalancer** (provisions an actual cloud load
balancer — on AWS an L4 load balancer such as an NLB, via a
cloud-specific controller; ALBs come from Ingress or Gateway — in front of
the Service, the mechanism that actually connects a Service to traffic
arriving from outside the cluster and, typically, the surrounding
infrastructure covered elsewhere in this handbook).

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Rolling update (Deployment default) | No downtime; gradual, readiness-gated traffic shift | Both old and new versions briefly coexist; not instant |
| Recreate strategy | Simple; no version-coexistence concerns | Full downtime window between tearing down old Pods and starting new ones |
| Single-container Pod | Simplest lifecycle and resource accounting | No shared-process co-location for genuinely coupled helper processes |
| Sidecar (multi-container Pod) | Shared network/storage for a tightly coupled helper (proxy, log shipper) | Both containers share fate — the sidecar's failure affects the Pod's overall health |
| ClusterIP | Simplest, no external exposure by default | Not reachable from outside the cluster without an additional layer |
| LoadBalancer | Directly reachable from outside the cluster | Provisions real external infrastructure per Service, at that infrastructure's cost |

## When you would NOT reach for a bare Deployment

A Deployment assumes its Pods are interchangeable and stateless — fine
for a fleet of API servers, wrong for a workload where each replica
needs its own stable identity and its own persistent storage (a
database node, a queue broker), or for a workload that isn't a
long-running service at all but a one-off or scheduled unit of work.
Those two shapes are covered next in this section by StatefulSets and
by Jobs/CronJobs respectively — reaching for a bare Deployment because
it's the default object rather than because the workload is genuinely
stateless and interchangeable is a common, early mistake this chapter's
model doesn't cover, and the next chapters exist specifically to correct.

## Common Interview Questions

- Why does Kubernetes replace a lost Pod with a new one instead of
  reviving it (and how does that differ from a container restart), and
  what does that imply about how you reference Pods?
- Walk through what a ReplicaSet is responsible for versus what a
  Deployment is responsible for.
- How does a Deployment implement a rolling update concretely, and what
  role do readiness probes play in it?
- Why can a Service keep working correctly across a rolling update
  without any change to its own configuration?
- What's the difference between ClusterIP, NodePort, and LoadBalancer
  Service types?

## Staff-level Follow-ups

- "A rolling update is stuck halfway, with old and new Pods both
  running indefinitely. Diagnose what's most likely happening, tying
  it to a specific mechanism covered in this chapter."
- "Explain, precisely, why a Kubernetes Service is not the same
  mechanism as a traditional load balancer sitting in front of a fixed
  pool of static IPs (section 04 chapter 7), even though it serves a
  similar purpose."
- "A node silently stops responding. Walk through, step by step, how
  Kubernetes detects this and what happens to the Pods that were
  running on it."
- "Justify, from the reconciliation-loop model, why editing a Pod
  directly instead of editing its owning Deployment's spec is
  considered an anti-pattern."

## Common Mistakes

- Confusing a container restart (same Pod, same IP) with a Pod
  replacement (a new Pod with a new identity and IP).
- Editing or deleting individual Pods directly instead of the
  Deployment/ReplicaSet that owns them, fighting the reconciliation
  loop rather than working with it.
- Believing a Deployment manages Pods directly, rather than managing
  which ReplicaSet is currently live.
- Treating a Pod's readiness probe as optional or purely cosmetic,
  missing that it's what actually gates rollout progression.
- Defaulting to a Deployment for a genuinely stateful workload or a
  one-off task, rather than a StatefulSet or a Job.

## Red Flags

- Cannot explain the reconciliation loop pattern or apply it to a
  concrete failure scenario (a crashed Pod, a dead node).
- Cannot distinguish what a ReplicaSet versus a Deployment is
  responsible for.
- Believes a Service tracks specific Pod IPs rather than matching a
  label selector continuously.
- Cannot explain what a readiness probe gates during a rollout.
- Cannot describe the difference between ClusterIP, NodePort, and
  LoadBalancer.

## Key Takeaways

- Kubernetes is fundamentally declarative: you submit desired state,
  and a continuously running reconciliation loop — not a one-time
  command — is responsible for making reality match it, at every layer.
- Pods are disposable by design; containers may restart inside a Pod,
  but a lost Pod is replaced (by its controller) with a new identity,
  never resurrected.
- A ReplicaSet ensures the right number of Pod replicas exist; a
  Deployment ensures the right ReplicaSet is live, implementing rolling
  updates (and readiness-probe-gated progress) by scaling a new
  ReplicaSet up as the old one scales down.
- A Service provides a stable virtual IP and DNS name in front of a
  constantly-changing set of Pods, matched by label selector rather
  than by tracking specific Pod identities — which is exactly why a
  rolling update can shift live traffic without touching the Service's
  own configuration.
- Node failure detection uses the same heartbeat-timeout reasoning
  section 01 chapters 3 and 10 cover generically, applied concretely by
  the kubelet reporting to the control plane.
