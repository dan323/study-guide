# mTLS and Workload Identity

## Motivation

A perimeter firewall assumes that whatever is inside is friendly. One
compromised Pod or stolen VPN credential then reaches everything.
**Zero trust** removes the assumption: every call is authenticated and
authorized wherever it comes from. Section 04 chapter 2 explains the TLS
and mTLS handshakes; this chapter is about operating identity built on
them.

## Intuition

A building where one badge at the front door opens everything, compared
with one where every room checks a badge — and badges expire daily.

## Deep explanation

### What mTLS does and does not prove

Mutual TLS encrypts the connection and proves that each end holds the
private key for a certificate issued by a trusted authority. It says which
**workload** is calling. It does not say which user the call is for, nor
whether this caller may perform this operation. Those need authorization
(chapter 1) and, for users, a token (chapter 2).

<a id="fig-mtls-layers"></a>
**Figure 9.3.1: three separate checks on one internal call**

```mermaid
flowchart LR
    In["Request"] --> T{"mTLS:<br/>which workload?"}
    T --> P{"Policy: may it<br/>call this endpoint?"}
    P --> U{"User token: may this<br/>user touch this object?"}
    U --> OK["Allow"]
```

### Identity and certificate lifecycle

The difficulty is not the handshake but issuing, rotating, and revoking
thousands of certificates. Identity should name the workload, not a host
or IP. **SPIFFE** defines such names (`spiffe://prod/ns/payments/sa/api`),
and implementations such as SPIRE or a service mesh (section 07 chapter 7)
issue short-lived certificates after verifying what the workload is.

Short lifetimes matter because revocation lists are unreliable in
practice: a certificate valid for hours barely needs revoking. The price
is that the issuer becomes critical infrastructure — if it is down longer
than the remaining lifetime, traffic stops. Expiry is checked at the
handshake, so an open connection can outlive its certificate: cutting off a
compromised workload also needs a maximum connection age or a way to close
connections.

<a id="fig-cert-rotation"></a>
**Figure 9.3.2: automated rotation renews well before expiry**

```mermaid
sequenceDiagram
    participant W as Workload proxy
    participant CA as Mesh CA
    W->>CA: prove identity, send signing request
    CA-->>W: short-lived certificate
    Note over W: renew at about half of lifetime
    W->>CA: renew
    CA-->>W: new certificate, existing connections continue
```

Rotating the **root** is the hard case: distribute the new root to all
trust stores first, then issue from it, and remove the old one only after
every old certificate has expired.

### Rolling it out

Turning on strict mTLS everywhere at once breaks whatever was forgotten.
Start in permissive mode, which accepts both, measure which callers still
use plaintext, fix them, then enforce namespace by namespace.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Mesh-managed mTLS | No application changes | Mesh to operate |
| Library-based mTLS | No proxies | Per-language work and drift |
| Short-lived certificates | Little need for revocation | Dependency on the issuer |
| Permissive mode | Safe migration | Unprotected until enforced |

## When you would NOT reach for mTLS

Public browser clients cannot practically manage client certificates. A
monolith talking to a managed database is well served by ordinary TLS plus
database credentials or cloud IAM authentication. Where cloud IAM already
signs service calls, a second identity system may add little.

## Common Interview Questions

- What does mTLS add to TLS?
- What is zero trust?
- Why use short-lived certificates?
- Does mTLS replace authorization?

## Staff-level Follow-ups

- "A certificate expired and took down production. Make it impossible to
  repeat."
- "Plan mTLS adoption for two hundred services, some outside the mesh."
- "The mesh CA is unavailable. How long do you have?"
- "What can an attacker inside one Pod still do with mTLS on?"

## Common Mistakes

- Manual certificate renewal.
- Disabling verification to make a connection work.
- One shared certificate for many services.
- No alert on approaching expiry.

## Red Flags

- Thinks encryption implies permission.
- Trusts a network range as identity.

## Key Takeaways

- Zero trust authenticates every call.
- mTLS identifies workloads, not users or permissions.
- Automation of issuance and rotation is the actual work.
- Migrate permissive first, then enforce.
