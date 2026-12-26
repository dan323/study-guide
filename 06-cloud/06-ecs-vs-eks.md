# ECS vs. EKS

## Motivation

Every service so far in this section has one AWS-native way of doing
things. Container orchestration is the exception: AWS offers two
distinct, actively maintained services for running containers at
scale — ECS, AWS's own proprietary orchestrator, and EKS, a managed
control plane for the open-source, vendor-neutral Kubernetes. Neither is
strictly better than the other, which is exactly why "ECS or EKS, and
why" is a recurring Staff-level system design question: the right
answer depends on a genuine, nameable tradeoff between operational
simplicity and portability, not on which is more fashionable. (Full
Kubernetes mechanics — Deployments, Services, the scheduler, networking
— are covered in depth in section 07; this chapter introduces only
enough Kubernetes vocabulary to make the EKS side of the comparison
concrete.)

## Intuition

ECS is like ordering through a single restaurant chain's own delivery
app: the menu (task definitions) is simple, checkout is tightly and
natively integrated with everything else in the same ecosystem (AWS's
load balancers, IAM, CloudWatch), but the app only ever speaks that one
chain's own format — it's meaningless anywhere else. EKS is like
ordering through a universal food-delivery aggregator that works with
any restaurant chain, on any cloud, on your own laptop even: vastly more
restaurants (tooling, ecosystem, portability) support its ordering
protocol, but you have to learn the aggregator's own considerably
thicker rulebook — the Kubernetes API — to place an order at all,
regardless of which specific restaurant you end up ordering from.

## Deep explanation

### ECS: tasks, task definitions, services, and clusters

A **task definition** is a versioned JSON blueprint: which container
images to run, how much CPU/memory each gets, the network mode, and an
**IAM task role** — the same workload-identity mechanism section 06
chapter 1 describes for EC2 instance profiles, applied per task rather
than per host, so different tasks on the same infrastructure can hold
genuinely different, narrowly-scoped permissions. A **task** is one
running instance of that blueprint — one or more tightly-coupled
containers scheduled and placed together, conceptually similar in role
to a Kubernetes Pod (below) but with a considerably simpler spec. A
**service** maintains a desired count of running tasks, integrates
natively with an Application Load Balancer's target groups, and scales
that count based on CloudWatch metrics — the same autoscaling model
section 05 chapter 10 covers in the abstract, applied concretely here. A
**cluster** is the logical grouping tasks are scheduled into.

<a id="fig-ecs-architecture"></a>
**Figure 6.6.1: ECS — a cluster of services, each maintaining a desired task count behind a load balancer**

```mermaid
flowchart TD
    ALB["Application Load Balancer"] --> Svc["ECS Service<br/>(desired count: 4)"]
    Cluster["ECS Cluster"] --> Svc
    Svc --> T1["Task 1"]
    Svc --> T2["Task 2"]
    Svc --> T3["Task 3"]
    Svc --> T4["Task 4"]
    TD["Task Definition<br/>(images, CPU/mem, IAM task role)"] -.->|"blueprint for"| T1
```

### Launch types: EC2 vs. Fargate

Tasks mostly run on one of two **launch types** (ECS also offers Managed
Instances, where AWS operates the EC2 instances for you, and ECS
Anywhere, an external launch type for your own on-prem servers). The
**EC2 launch type** schedules tasks onto a fleet of EC2 instances you
provision and manage yourself (running the ECS agent) — you pay for and
operate that capacity whether or not tasks fully pack it, the same
always-on economics section 06 chapter 3 contrasts with Lambda. The
**Fargate** launch type removes the instance layer entirely: you specify
CPU and memory per task, and AWS runs it on infrastructure you never see
or manage, billed for the vCPU and memory you request, for as long as
the task runs, whether or not it uses them. You stop paying for unused
instance space, not for an idle or oversized task, which is not the
pay-only-while-invoked model Lambda applies to functions.

### EKS: a managed control plane for standard Kubernetes

A Kubernetes cluster has a **control plane** (the API server, scheduler,
and cluster state store) and **worker nodes** that actually run
**Pods** — the smallest deployable unit, one or more containers sharing
network and storage, filling the same role as an ECS task but as part
of a much larger, standardized object model (Deployments, Services,
ConfigMaps, and the rest, covered fully in section 07). EKS specifically
manages the control plane for you — fully managed, multi-AZ, patched by
AWS — the identical "the provider manages the undifferentiated heavy
lifting" model section 06 chapter 2 describes for RDS managing a
database engine, applied here to the Kubernetes control plane instead.
Worker nodes are supplied via **managed node groups** (AWS-provisioned
and patched EC2 instances), **self-managed node groups** (EC2 instances
you fully control), or **EKS Fargate profiles** (Pods run on Fargate,
mirroring ECS's own Fargate option, with no visible node at all).

<a id="fig-eks-architecture"></a>
**Figure 6.6.2: EKS — a fully managed control plane, with worker capacity from managed nodes, self-managed nodes, or Fargate**

```mermaid
flowchart TD
    CP["EKS control plane<br/>(fully managed by AWS,<br/>multi-AZ)"] --> MN["Managed node group<br/>(AWS-provisioned EC2)"]
    CP --> SN["Self-managed node group<br/>(your own EC2)"]
    CP --> FG["EKS Fargate profile<br/>(no visible node)"]
    MN --> P1["Pod"]
    SN --> P2["Pod"]
    FG --> P3["Pod"]
```

### The real tradeoff: portability and ecosystem vs. operational simplicity

Kubernetes is a portable, vendor-neutral API: the same manifests run on
EKS, GKE, AKS, on-prem, or a laptop's local cluster, which genuinely
matters for an organization with multi-cloud or hybrid requirements, or
one that wants to draw on Kubernetes's much larger talent pool and
ecosystem (Helm charts, operators, service meshes, a huge body of
existing tooling). ECS's task definitions and API are AWS-proprietary:
ECS Anywhere can run tasks on your own servers (without ECS service load
balancing), but nothing carries over to another cloud — and in exchange,
the mental model is dramatically simpler: no control plane to reason
about or upgrade, no CNI or in-cluster networking choices to make, no
third-party controllers to keep patched, and tighter native integration
with ALB, IAM, and CloudWatch without needing add-on controllers to
bridge the gap.

This is the same "how much of this sophistication does the workload
actually need" question this section has returned to repeatedly — least
privilege in IAM, Aurora vs. RDS, Lambda vs. always-on compute, Kinesis
vs. SQS+SNS — applied one level higher, to the orchestration layer
itself.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| ECS | Simpler mental model, tighter native AWS integration, no control plane to manage | AWS-proprietary; no portability to another cloud (on-prem only via ECS Anywhere); smaller ecosystem |
| EKS | Portable, vendor-neutral API; access to Kubernetes's ecosystem and talent pool | Considerably larger operational surface (cluster upgrades, networking, add-ons) even with a managed control plane |
| EC2 launch type (ECS) / self-managed or managed nodes (EKS) | Full control over instance type/placement; can be more cost-efficient at steady, well-packed utilization | Pay for provisioned capacity regardless of utilization; capacity management is your responsibility |
| Fargate (ECS or EKS) | No servers to manage or patch; pay for requested task resources, not for spare instance capacity | Higher per-unit compute cost than well-utilized self-managed capacity; less low-level control |

## When you would NOT reach for EKS

An organization running entirely on AWS, with no genuine multi-cloud or
hybrid requirement and no specific need for Kubernetes's particular
ecosystem tooling (a specific operator, an existing fleet of Helm
charts, a service mesh already standardized on Kubernetes), gets
equivalent container orchestration from ECS with meaningfully less
operational surface — no cluster version upgrades, no CNI plugin
choice, no third-party controllers to patch and secure. Reaching for
EKS by default because "Kubernetes is the industry standard," without a
genuine portability or ecosystem need driving that requirement, is the
same over-engineering pattern section 02 chapter 1 flags for defaulting
to Kafka over a simple queue: paying for capability the workload isn't
actually using.

## Common Interview Questions

- What's the structural difference between an ECS task and a
  Kubernetes Pod?
- Compare the EC2 and Fargate launch types — what's the actual cost and
  operational tradeoff?
- What does EKS manage for you, and what do you still have to manage
  yourself?
- When would you choose ECS over EKS, and vice versa, for a team
  building entirely on AWS?
- Why does Kubernetes's portability matter even to a team that has no
  current plans to leave AWS?

## Staff-level Follow-ups

- "A team is standardizing container orchestration across an
  AWS-primary company that also has a smaller on-prem footprint and may
  add a second cloud within two years. Justify ECS or EKS."
- "Your team is running ECS with the EC2 launch type and instances are
  chronically under-packed. Walk through whether Fargate or better bin-
  packing on EC2 is the right fix, and why."
- "Explain why choosing EKS doesn't eliminate the operational burden of
  running Kubernetes, even though AWS manages the control plane."
- "A team wants to adopt a specific Kubernetes operator from the open-
  source ecosystem that has no ECS equivalent. Does that alone justify
  migrating from ECS to EKS?"

## Common Mistakes

- Treating EKS as operationally equivalent to ECS just because AWS
  manages the control plane, ignoring the remaining node, networking,
  and add-on management burden.
- Choosing EKS by default for portability that the organization has no
  actual plan to use.
- Choosing the EC2 launch type or self-managed nodes without a real
  cost or control justification over Fargate, then under-utilizing the
  provisioned capacity.
- Assuming an ECS task and a Kubernetes Pod are interchangeable
  concepts with identical capabilities.

## Red Flags

- Cannot articulate any concrete reason to choose EKS over ECS beyond
  "Kubernetes is standard."
- Believes EKS's managed control plane eliminates most of Kubernetes's
  operational burden.
- Cannot explain the cost/control tradeoff between Fargate and
  EC2-backed capacity.
- Cannot describe what a task definition or a Pod actually specifies.

## Key Takeaways

- ECS is AWS-proprietary, simpler to operate, and tightly integrated
  natively with the rest of AWS; EKS runs standard, portable Kubernetes
  with access to its much larger ecosystem, at the cost of a
  meaningfully larger operational surface even with a managed control
  plane.
- Fargate (available under both ECS and EKS) removes the instance layer
  and bills the vCPU and memory of each task or Pod while it runs (on EKS,
  the Pod's requests plus some overhead, rounded up to a supported size);
  EC2-backed capacity (self-managed or managed node groups) is provisioned
  and billed regardless of utilization.
- An ECS task and a Kubernetes Pod fill the same structural role — one
  or more co-scheduled containers — but Kubernetes wraps that concept in
  a much larger standardized object model, covered fully in section 07.
- The right choice between ECS and EKS is driven by whether the
  organization has a genuine portability, multi-cloud, or ecosystem need
  — not by defaulting to the more sophisticated, more portable option
  regardless of whether that portability will ever be used.
