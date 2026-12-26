# Ingress

## Motivation

Chapter 1's `LoadBalancer` Service type gets external HTTP traffic to a
single service by provisioning a real cloud load balancer per Service —
which is exactly the problem at any real scale: fifty microservices
each needing external HTTP access means fifty separate cloud load
balancers, fifty external IPs, and fifty places to configure a TLS
certificate. Worse, a `LoadBalancer` Service operates at L4 (section 04
chapter 7's distinction) — it has no visibility into an HTTP request's
host or path at all, so it can't route `api.example.com` and
`example.com/blog` differently even if you wanted it to. Ingress exists
to fix both problems at once: one shared entry point, L7-aware routing
rules, and centralized TLS termination, instead of paying for and
managing a separate front door per backend.

## Intuition

A `LoadBalancer` Service per app is building a separate driveway and
front door for every single tenant in an office park. Ingress is one
shared lobby with a directory board and a receptionist: visitors arrive
at a single address, and the receptionist routes them to the correct
office based on which company they asked for (the request's host) or
which floor they're headed to (the request's path) — one entrance to
build and staff, one coat check at the door (TLS termination) instead
of every tenant running their own.

## Deep explanation

### The problem, concretely: N services, N cloud load balancers

<a id="fig-ingress-consolidation"></a>
**Figure 7.2.1: N LoadBalancer Services provision N cloud load balancers; one Ingress consolidates them into one, routing by host/path**

```mermaid
flowchart TD
    subgraph "Without Ingress"
        SvcA["Service A<br/>type: LoadBalancer"] --> LBA["Cloud LB A"]
        SvcB["Service B<br/>type: LoadBalancer"] --> LBB["Cloud LB B"]
        SvcC["Service C<br/>type: LoadBalancer"] --> LBC["Cloud LB C"]
    end
    subgraph "With Ingress"
        Ing["Ingress<br/>(host/path rules)"] --> OneLB["One cloud LB"]
        OneLB -->|"api.example.com"| SvcA2["Service A"]
        OneLB -->|"example.com/blog"| SvcB2["Service B"]
        OneLB -->|"example.com/shop"| SvcC2["Service C"]
    end
```

Each separate cloud load balancer in the first shape is a separate cost
line, a separate external IP to manage, and a separate place TLS
certificates can drift out of sync — the second shape collapses all of
that to one.

### The Ingress resource and the Ingress Controller: a spec, not an engine

An **Ingress** object is a Kubernetes API resource specifying
host/path-to-Service routing rules, plus optional TLS configuration
referencing a Secret holding the certificate. On its own, an Ingress
object does *nothing* — exactly the same reconciliation-loop pattern
chapter 1 establishes generically applies here: an **Ingress
Controller** (F5's NGINX Ingress Controller, the AWS Load Balancer
Controller, Traefik, a cloud provider's own built-in controller) runs
inside the cluster, watches Ingress objects the same way a ReplicaSet
controller watches its desired replica count, and programs the actual
proxy or cloud load balancer to match whatever rules the Ingress objects
currently declare.

<a id="fig-ingress-controller-reconciliation"></a>
**Figure 7.2.2: the Ingress object is a declaration; the Ingress Controller reconciles it into an actual running proxy/load balancer configuration**

```mermaid
flowchart LR
    IngObj["Ingress object<br/>(host/path rules, TLS ref)"] --> Ctrl["Ingress Controller<br/>(watches Ingress objects)"]
    Ctrl -->|"programs"| Proxy["Actual proxy/LB<br/>(nginx, ALB, etc.)"]
    Request["Incoming request"] --> Proxy
    Proxy -->|"routed by host/path"| Backend["Backend Service"]
```

This is worth calling out explicitly rather than treating as a new
concept: it's the identical "declare desired state, a controller
reconciles reality toward it" pattern from chapter 1, now applied to
L7 routing configuration instead of Pod replica counts.

### Host- and path-based routing

A single Ingress commonly expresses rules like `api.example.com` routing
to one backend Service, `example.com/blog` to another, and
`example.com/shop` to a third — one shared domain and IP, with the
routing decision made on the HTTP request's own attributes. This is
directly the same L7 reverse-proxy routing concept section 04 chapter 7
covers in the abstract, now expressed as a portable, Kubernetes-native
specification instead of a hand-written, engine-specific configuration
file.

An Ingress can only reference backend Services in its own namespace, so
services spread across teams' namespaces need several Ingress objects.
Whether those share one load balancer depends on the controller (the AWS
Load Balancer Controller, for example, needs an IngressGroup to share one
ALB).

### TLS termination, centralized

An Ingress can reference a TLS Secret and terminate HTTPS once, at the
shared entry point, rather than requiring every backend Pod to handle
its own certificate — the same termination-point question section 04
chapter 2's TLS/mTLS chapter raises generally, resolved here at the
Ingress layer, with traffic from the Ingress to backend Pods commonly
continuing as plain HTTP inside the cluster (or re-encrypted, if a
service mesh enforcing mTLS between Pods is in place). `cert-manager` is
the standard companion tool paired with Ingress in practice, automating
certificate issuance and renewal (typically via ACME/Let's Encrypt)
rather than requiring certificates to be provisioned and rotated by
hand.

### Controller diversity, and why "Ingress" is a spec, not an engine

Different Ingress Controllers support materially different feature sets
beyond the base Ingress spec via **annotations** — rewrite rules, rate
limiting, canary traffic weighting — and this is a real, concrete
tradeoff worth naming precisely: the base Ingress object is portable
across any controller or cloud, but relying on a specific controller's
annotations for advanced behavior reintroduces the exact same
portability-vs-capability tension section 06 chapter 6 raises for ECS
vs. EKS, just one layer up — a manifest that leans on
ingress-nginx-specific annotations for canary routing doesn't move
cleanly to a cluster running a different Ingress Controller. This is no
longer hypothetical: the community **ingress-nginx** controller (not the
same project as F5's NGINX Ingress Controller) was retired in March 2026
and receives no more security fixes. Do not deploy it; migrate existing
installs to the Gateway API or a maintained controller. The ecosystem's
successor specification, the **Gateway API**, is designed specifically
to close this gap with a more expressive, portable, role-oriented model.
The Ingress API is frozen (still supported, but no new features) and the
Kubernetes project recommends Gateway for new work, even though Ingress
remains widely deployed.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| One `LoadBalancer` Service per app | Simplest per-service mental model | A separate cloud load balancer, external IP, and TLS config per app — expensive and unwieldy at scale |
| Ingress (base spec) | One shared entry point, L7 host/path routing, centralized TLS | Requires an Ingress Controller running in-cluster; base spec alone lacks advanced features |
| Controller-specific annotations | Unlocks advanced features (rate limiting, canary weighting, rewrites) | Ties the manifest to that specific controller, reducing portability |
| Gateway API | More expressive, more portable model for advanced routing | Newer, less universally deployed than Ingress today |

## When you would NOT reach for Ingress

A cluster exposing exactly one HTTP service externally, with no
host/path fan-out need, gets comparatively little from Ingress's
routing consolidation — a plain `LoadBalancer` Service can be simpler,
though centralized `cert-manager` integration is still a reasonable
independent justification even for a single service. And Ingress is
HTTP(S)-specific by design: a workload speaking a raw TCP or UDP
protocol that isn't HTTP has no use for host/path routing at all, and
a `LoadBalancer` Service (L4) remains the correct tool for exposing it,
not Ingress.

## Common Interview Questions

- Why does exposing many services via individual `LoadBalancer`
  Services become expensive and unwieldy at scale, and what does
  Ingress consolidate?
- Why does an Ingress object do nothing on its own, and what actually
  makes it take effect?
- How does host-based routing differ from path-based routing in an
  Ingress spec?
- Where does TLS termination happen with Ingress, and what does that
  imply about traffic between the Ingress and backend Pods?
- What's the portability cost of relying on Ingress Controller-specific
  annotations?

## Staff-level Follow-ups

- "Your organization is running 40 microservices, each currently
  exposed via its own `LoadBalancer` Service. Propose a consolidation
  plan using Ingress, and identify what has to change for each team."
- "A manifest using canary-routing annotations from the retired
  ingress-nginx controller needs to move to a different controller.
  Explain exactly what breaks and why."
- "Design certificate management for an Ingress-fronted cluster with
  frequently added and removed services, without requiring manual
  certificate provisioning per service."
- "When would raw `LoadBalancer` Services still be the right choice
  even in a cluster that already has an Ingress Controller installed?"

## Common Mistakes

- Assuming an Ingress object does something by itself without an
  Ingress Controller installed and running in the cluster.
- Provisioning a separate `LoadBalancer` Service per app at a scale
  where Ingress consolidation would meaningfully reduce cost and
  management overhead.
- Leaning on controller-specific annotations for core routing behavior
  without recognizing the portability cost.
- Trying to route a non-HTTP TCP/UDP workload through Ingress instead
  of a `LoadBalancer` Service.
- Forgetting that TLS termination at the Ingress typically means plain
  HTTP (or a separately-secured connection) from the Ingress to backend
  Pods, not end-to-end encryption by default.

## Red Flags

- Cannot explain why a `LoadBalancer` Service per app doesn't scale
  well beyond a handful of services.
- Believes Ingress works without an Ingress Controller installed.
- Cannot describe the difference between host-based and path-based
  routing.
- Unaware that Ingress is HTTP(S)-specific, not a general L4 traffic
  mechanism.
- Cannot articulate the portability tradeoff introduced by
  controller-specific annotations.

## Key Takeaways

- Ingress consolidates many services' external HTTP access behind one
  shared entry point with L7-aware host/path routing, instead of one
  cloud load balancer per service.
- An Ingress object is purely a declaration; an Ingress Controller,
  following the same reconciliation-loop pattern from chapter 1, is
  what actually programs a real proxy or load balancer to match it.
- TLS termination typically happens once, at the Ingress, commonly
  paired with `cert-manager` for automated certificate issuance and
  renewal.
- The base Ingress spec is portable across controllers; relying on a
  specific controller's annotations for advanced features reintroduces
  the same portability-vs-capability tradeoff section 06 raises for
  ECS vs. EKS, one layer up.
- Ingress is HTTP(S)-specific — a non-HTTP TCP/UDP workload still needs
  a `LoadBalancer` Service, not Ingress.
