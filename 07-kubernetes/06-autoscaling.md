# Autoscaling: HPA, VPA, and Cluster Autoscaler

## Motivation

Section 05 chapter 10 covers autoscaling in general: what signal to scale
on, why reactive scaling lags, and why cost is a design concern.
Kubernetes splits the problem into layers that are easy to confuse. "How
many Pods?", "how big is each Pod?", and "how many machines?" are answered
by three separate controllers that don't consult one another directly.
Most surprising autoscaling behavior comes from the seams between them.

## Intuition

Think of a restaurant. Adding waiters during the dinner rush is
horizontal Pod scaling. Giving one chef a bigger station is vertical
scaling. Renting the room next door because there is nowhere left to put
a table is cluster scaling — slower than either, and only triggered once
someone is actually left standing.

## Deep explanation

### Requests are the foundation

Each container declares **requests** (what the scheduler reserves) and
**limits** (the ceiling). Exceeding a CPU limit throttles the container;
exceeding a memory limit gets it killed. The scheduler places Pods by
requests, not by actual usage, and every autoscaler below interacts with
them differently: the HPA measures CPU utilization against them, the Cluster
Autoscaler uses them to decide whether Pods fit, and the VPA recommends them from
observed usage, applying them only in some update modes. A wrong request makes all three layers wrong at once: too high and
you pay for idle nodes, too low and nodes are overcommitted.

### Horizontal Pod Autoscaler

The HPA adjusts a workload's replica count to hold a metric near a target:

<a id="fig-hpa-formula"></a>
**Example 7.6.1: Pseudocode — the HPA's core scaling calculation**

```
desiredReplicas = ceil(currentReplicas * currentMetricValue / targetMetricValue)
```

Four replicas averaging 90% CPU against a 60% target gives
`ceil(4 * 90 / 60) = 6`. CPU utilization is measured relative to the
**request**, so it is meaningless without one. Small deviations are
ignored (a 10% tolerance by default), and scale-down is damped by a
stabilization window (300 seconds by default) to avoid flapping.

CPU is often the wrong signal. A service waiting on a slow database
saturates its connection pool while CPU stays low. Custom and external
metrics — requests per second, queue depth, consumer lag — track demand
better. **KEDA** extends the HPA with event-source scalers and can scale
to zero.

<a id="fig-hpa-control-loop"></a>
**Figure 7.6.1: the HPA is a feedback loop, with delay at every step**

```mermaid
flowchart LR
    Pods["Pods"] -->|"metrics"| M["Metrics API"]
    M --> HPA["HPA controller"]
    HPA -->|"set replicas"| Dep["Deployment"]
    Dep -->|"create / remove"| Pods
```

The delay adds up: metric scrape, HPA evaluation, scheduling, image pull,
application startup, readiness. A spike faster than that total is not
absorbed by scaling; it needs headroom, load shedding, or a queue.

### Vertical Pod Autoscaler

The VPA observes usage and recommends or applies new requests. It is an
add-on, not part of core Kubernetes.

| Mode | Behavior |
|---|---|
| `Off` | Recommendations only |
| `Initial` | Applied when a Pod is created |
| `Recreate` | Evicts running Pods so they restart with new values |
| `InPlaceOrRecreate` | Resizes in place where possible, otherwise recreates |

In-place resize depends on a recent cluster and VPA version, so check
both before counting on it. `Off` mode is valuable by itself as a
right-sizing report. Do not let VPA and HPA act on the same CPU or memory
metric: VPA raising the request lowers utilization, which makes the HPA
remove replicas, and the two chase each other. Running HPA on a demand
metric and VPA on resources is safe.

### Cluster Autoscaler and Karpenter

Adding Pods is useless if no node has room. The **Cluster Autoscaler**
reacts to Pods that are **Pending because they cannot be scheduled**, and
grows a node group that would fit them. It removes nodes that are
under-requested and whose Pods can move elsewhere. It looks at requests,
not measured usage. **Karpenter** takes a related approach without fixed
node groups, choosing instance types to fit the pending Pods and
consolidating nodes afterward.

<a id="fig-autoscaling-layers"></a>
**Figure 7.6.2: the layers chain together — HPA creates demand for Pods, and only unschedulable Pods create demand for nodes**

```mermaid
sequenceDiagram
    participant L as Load
    participant H as HPA
    participant S as Scheduler
    participant C as Cluster autoscaler
    participant N as Cloud
    L->>H: metric above target
    H->>S: more replicas
    S-->>C: Pods Pending, no capacity
    C->>N: request node
    N-->>S: node joins and becomes Ready
    S->>S: schedule pending Pods
```

A new node can take minutes. To hide that, teams keep spare capacity with
low-priority placeholder Pods: real workloads preempt them, and the replacement placeholders, now Pending,
trigger the next node. Three details make this work. A controller such as a
Deployment must recreate the placeholders. Their priority must be below real
workloads but not below the autoscaler's expendable cutoff (`-10` by
default), or their being Pending is ignored. And they should have a zero or
very short termination grace period, since capacity is not free until they
are gone.

### Disruption budgets

Scaling down and consolidation evict Pods. A **PodDisruptionBudget**
states how many may be down from voluntary disruption, such as
`minAvailable: 2`. It is honored by the eviction API, used by node drains and consolidation. It
does not protect against crashes or node failure, does not limit a workload
controller deleting Pods during a rollout or scale-down, and scheduler
preemption respects it only on a best-effort basis.
An overly strict budget — `minAvailable` equal to the replica count —
blocks node drains, stalling both scale-down and upgrades. Scale-in also
needs graceful shutdown: handle `SIGTERM`, finish in-flight work, and
allow for the delay before traffic stops arriving.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| HPA on CPU | Simple; needs only Metrics Server or another `metrics.k8s.io` provider | Misses I/O-bound saturation |
| HPA on demand metric | Tracks real load | Needs a metrics pipeline |
| Low target utilization | Headroom for spikes | Idle capacity paid for |
| VPA applying changes | Requests stay accurate | Disruption on recreate |
| Aggressive node consolidation | Lower bill | More Pod churn |
| Overprovisioning placeholders | Fast scale-up | Permanent spare cost |

## When you would NOT reach for autoscaling

Steady, predictable load is simpler and cheaper to run at a fixed size.
Adding replicas in front of a saturated database makes things worse by
opening more connections. Stateful systems that rebalance data on
membership change (chapter 3) should be scaled deliberately, not by a
reactive loop. And a known event, such as a product launch, is better
served by scaling ahead of time.

## Common Interview Questions

- How does the HPA decide the replica count?
- What triggers the Cluster Autoscaler to add a node?
- Why shouldn't HPA and VPA both act on CPU?
- What does a PodDisruptionBudget protect against, and what doesn't it?

## Staff-level Follow-ups

- "Traffic triples in thirty seconds every morning and requests time out
  despite an HPA. Walk through the latency chain and fix it."
- "Your cluster runs at 15% actual CPU usage but the autoscaler keeps
  adding nodes. Explain."
- "Choose a scaling signal for a Kafka consumer group, and explain the
  ceiling partitions impose (section 02 chapter 2)."
- "Node upgrades have been stuck for a day. How would you investigate,
  and what policy would you set for teams?"

## Common Mistakes

- Using utilization targets without setting requests.
- Scaling consumers beyond the partition count.
- Expecting the Cluster Autoscaler to react to high CPU.
- Writing disruption budgets that allow no disruption.
- Scaling the stateless tier into a database that cannot take it.

## Red Flags

- Cannot distinguish requests from limits.
- Treats autoscaling as instantaneous.
- Has no maximum replica or node limit, so a bug or attack scales the
  bill without bound.

## Key Takeaways

- HPA sets replica count, VPA sets Pod size, and a cluster autoscaler
  sets node count.
- Requests underpin scheduling and all three autoscalers.
- Node scaling is triggered by unschedulable Pods, not by usage.
- Scaling is a delayed feedback loop; keep headroom for what it cannot
  catch.
