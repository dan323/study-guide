# Kubernetes Networking: CNI and Service Mesh

## Motivation

Chapters 1 and 2 used Services and Ingress as though connectivity simply
existed. Underneath, a cluster must give thousands of short-lived Pods,
spread over many machines, addresses that reach each other, keep virtual
IPs pointing at whatever is currently healthy, and decide who is allowed
to talk to whom. When that layer misbehaves, the symptoms look like
application bugs: intermittent timeouts, uneven load, slow DNS. Knowing
which component owns which step is what makes them diagnosable.

## Intuition

The CNI plugin is the road network: it makes sure every house has an
address and a road to every other. A Service is a company's switchboard
number that forwards to whoever is on shift. NetworkPolicy is the locked
doors. A service mesh is a courier company that carries every letter for
you, sealing it, logging it, and redelivering it if it bounces — useful,
and one more organization that can lose your mail.

## Deep explanation

### The model Kubernetes requires

Every Pod gets its own IP address, and any Pod can reach any other Pod
without NAT, unless policy says otherwise. Containers within a Pod share
that address (chapter 1). Kubernetes states this contract but does not
implement it; a **CNI (Container Network Interface)** plugin does.

Plugins mostly differ in how traffic crosses nodes:

- **Overlay** (VXLAN, Geneve): Pod packets are wrapped inside node-to-node
  packets. Works on almost any network, with some overhead and a smaller
  MTU.
- **Native routing**: the underlying network knows how to reach Pod IPs,
  through cloud network interfaces (AWS VPC CNI) or route advertisement
  (BGP, as Calico can). Less overhead, but Pod IPs consume real address
  space, and subnet exhaustion becomes a genuine failure mode.

<a id="fig-overlay-vs-native"></a>
**Figure 7.7.1: overlay networking wraps Pod packets in node packets; native routing carries Pod IPs directly**

```mermaid
flowchart LR
    subgraph Overlay
        A1["Pod A"] --> E1["Node 1<br/>encapsulate"] --> E2["Node 2<br/>decapsulate"] --> B1["Pod B"]
    end
    subgraph Native["Native routing"]
        A2["Pod A"] --> R["Network routes<br/>the Pod IP"] --> B2["Pod B"]
    end
```

### How a Service IP actually works

A ClusterIP belongs to no network interface. `kube-proxy` watches
Services and **EndpointSlices** (the list of ready Pod IPs) and programs
each node to rewrite the destination of a connection from the virtual IP
to one backend. It can do this with iptables or nftables rules; eBPF-based
plugins such as Cilium can replace it. The older IPVS mode is deprecated.
The reconciliation loop applies here too, so updates are not
instantaneous: a terminating Pod can still receive new connections for a
moment, which is why graceful shutdown matters.

### The long-lived connection problem

The choice of backend is made **per connection**, not per request. HTTP/2
and gRPC (section 04 chapters 3 and 4) multiplex many requests over one
long-lived connection, so all of a client's requests go to one Pod, and
newly scaled-up Pods sit idle. Fixes are client-side load balancing
against a headless Service, an L7 proxy or service mesh that balances
requests, or periodically closing connections.

<a id="fig-l4-connection-imbalance"></a>
**Figure 7.7.2: L4 balancing pins a multiplexed connection to one Pod; an L7 proxy spreads individual requests**

```mermaid
flowchart TD
    subgraph L4["Service (L4)"]
        C1["gRPC client"] -->|"one connection, all requests"| P1["Pod 1 (busy)"]
        C1 -.-> P2["Pod 2 (idle)"]
    end
    subgraph L7["L7 proxy"]
        C2["gRPC client"] --> X["Proxy"]
        X -->|"request 1"| P3["Pod 1"]
        X -->|"request 2"| P4["Pod 2"]
    end
```

### DNS

CoreDNS resolves names such as `orders.prod.svc.cluster.local`. Pods are
configured with search domains and `ndots:5`, so looking up an external
name with fewer than five dots first tries each cluster suffix,
multiplying queries and latency. A trailing dot on the name, or a lower
`ndots`, avoids it. A node-local DNS cache reduces load on CoreDNS.
General DNS failure modes are in section 04 chapter 5.

### NetworkPolicy

By default every Pod can reach every other, across namespaces. A
**NetworkPolicy** selects Pods and lists the allowed ingress or egress.
Once any policy selects a Pod for a direction, TCP, UDP and (where the
plugin supports it) SCTP traffic not listed in that direction is denied;
what happens to other protocols such as ICMP depends on the plugin.
Policies are additive. Two traps: the CNI
plugin must enforce policies, or they are accepted and silently ignored;
and a default-deny egress policy blocks DNS unless you allow it. Also,
policies do not block traffic to a Pod from the node it runs on.

<a id="fig-network-policy-default-deny"></a>
**Figure 7.7.3: with default-deny in place, only explicitly allowed paths succeed**

```mermaid
flowchart LR
    Web["web"] -->|"allowed"| Orders["orders"]
    Orders -->|"allowed"| DB["database"]
    Web -.->|"denied"| DB
```

### Service mesh

A mesh (Istio, Linkerd, Cilium) moves cross-cutting network behavior out
of application code: mutual TLS between workloads (section 04 chapter 2),
request-level load balancing, retries and timeouts (section 05 chapter 7),
traffic shifting for canaries, and uniform telemetry. A **control plane**
configures a **data plane** of proxies, either a sidecar per Pod or a
shared per-node proxy (Istio's ambient mode, with optional L7 proxies),
which trades per-Pod isolation for lower overhead.

The mesh covers only what it captures and what its policy requires. Istio
sidecars do not capture UDP or ICMP, and in the default permissive mode they
also accept plaintext from clients outside the mesh; require strict mutual
TLS where that matters.

<a id="fig-service-mesh-sidecar"></a>
**Figure 7.7.4: in a sidecar mesh, proxies carry and secure the traffic the mesh captures, configured by a central control plane**

```mermaid
flowchart TD
    CP["Mesh control plane"] -.->|"config, certificates"| SA
    CP -.-> SB
    subgraph PodA["Pod A"]
        AppA["App"] --> SA["Proxy"]
    end
    subgraph PodB["Pod B"]
        SB["Proxy"] --> AppB["App"]
    end
    SA -->|"mTLS"| SB
```

A mesh costs latency per hop, memory and CPU, another component to
upgrade, and a new layer in every debugging session. Retries configured
in both the mesh and the application multiply: three attempts in each of
two layers is nine per hop, the retry storm section 05 chapter 7 warns
about.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Overlay CNI | Portable, conserves network IPs | Encapsulation overhead, MTU issues |
| Native routing | Lower latency, Pod IPs visible to the network | IP exhaustion, infrastructure coupling |
| Default-deny policy | Limits blast radius of a compromise | Ongoing rule maintenance |
| Sidecar mesh | Per-workload mTLS and L7 control | Overhead per Pod |
| Sidecarless mesh | Lower overhead | Shared proxy failure domain |
| No mesh, library-based | Fewer moving parts | Reimplemented per language |

## When you would NOT reach for a service mesh

A handful of services in one language, with sound client libraries, gets
little a mesh can't provide more simply. If the only requirement is
encryption in transit, CNI-level encryption may be enough. A mesh earns
its cost when many teams and languages need consistent identity, policy,
and telemetry — and when someone owns operating it.

## Common Interview Questions

- What does Kubernetes require of the network, and who implements it?
- What is a ClusterIP, physically?
- Why does gRPC traffic sometimes hit only one Pod?
- What is the default traffic policy between Pods?

## Staff-level Follow-ups

- "After scaling a gRPC service from 3 to 10 Pods, latency doesn't
  improve. Diagnose it and compare the fixes."
- "Services see intermittent five-second delays calling an external API.
  Where do you look?"
- "Propose a zero-trust rollout for a cluster that currently allows
  everything, without an outage."
- "A team wants a service mesh for retries alone. What is your advice?"

## Common Mistakes

- Writing NetworkPolicies on a plugin that doesn't enforce them.
- Forgetting DNS egress under default-deny.
- Assuming a Service balances per request.
- Stacking retries in mesh and application.
- Undersizing Pod address ranges.

## Red Flags

- Thinks a ClusterIP is a process or a device that traffic passes through.
- Cannot say where to start on a Pod-to-Pod connectivity failure.
- Adopts a mesh with no stated requirement or owner.

## Key Takeaways

- The CNI plugin implements a flat, NAT-free Pod network; `kube-proxy` or
  eBPF implements Service IPs.
- Service balancing is per connection, which matters for HTTP/2 and gRPC.
- Pod traffic is open by default; NetworkPolicy restricts it only if the
  plugin enforces it.
- A service mesh buys uniform security and traffic control at a real
  operational cost.
