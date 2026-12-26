# Authentication vs. Authorization

## Motivation

Every protected request raises two questions: who is calling, and may
they do this? They fail differently, change at different rates, and belong
to different parts of a system. Treating "logged in" as "allowed" is how
one customer reads another's invoices by changing a number in a URL —
broken object-level authorization, which tops the OWASP API risk list.

## Intuition

A hotel checks your passport once, at reception. The key card then decides
which doors open. Showing a valid passport at room 512 gets you nowhere.

## Deep explanation

### Authentication

**Authentication** establishes identity from something you know, have, or
are. Passwords must be stored as salted hashes from a deliberately slow,
memory-hard function such as Argon2id, never as fast hashes or
reversible encryption. A second factor defeats stolen passwords, but SMS
codes and one-time codes can still be phished. **Passkeys** (WebAuthn) sign
a challenge with a key bound to the site's origin, so a look-alike site
gets nothing usable.

After login, identity is carried either by a **server-side session**
(an opaque ID in a cookie, easy to revoke) or a **signed token** (chapter
2, verifiable without a lookup, hard to revoke). Session cookies should be
`HttpOnly`, `Secure`, and `SameSite`, and the session ID must be replaced
at login. Account recovery is part of authentication; a weak reset flow
bypasses a strong login.

### Authorization models

| Model | Decision based on | Fits |
|---|---|---|
| RBAC | Roles assigned to a user | Coarse, stable job functions |
| ABAC | Attributes of user, resource, context | Fine conditions such as region or amount |
| ReBAC | Relationships in a graph | Sharing and hierarchies, as in documents and folders |

RBAC is easy to audit until every exception becomes a new role. ReBAC,
popularized by Google's Zanzibar paper, answers "is this user connected to
this object in a way that permits the action?"

### Where the check happens

<a id="fig-authz-layers"></a>
**Figure 9.1.1: coarse checks at the edge, object-level checks next to the data**

```mermaid
flowchart LR
    C["Client"] --> G["Gateway<br/>authenticate, coarse scope check"]
    G --> S["Service<br/>may this user act on this object?"]
    S --> D["Data<br/>tenant filter"]
    S -.->|"ask"| P["Policy engine"]
```

The gateway can verify a token, but it rarely knows who owns order 981.
Object-level checks belong in the service, ideally enforced by default in
the data access layer so that a forgotten check denies rather than allows.

A central policy engine (OPA, Cedar-based services, a Zanzibar-style
store) separates the **decision point** from the **enforcement point**:
rules become consistent and auditable, at the cost of a dependency on the
request path. Decide in advance whether it fails closed (usually) and how
long decisions may be cached, since caching delays revocation.

<a id="fig-policy-decision"></a>
**Figure 9.1.2: the service enforces, the policy engine decides, and the default is deny**

```mermaid
sequenceDiagram
    participant U as User
    participant S as Service
    participant P as Policy decision point
    U->>S: DELETE /invoices/981
    S->>P: can(user, delete, invoice 981)?
    P-->>S: deny
    S-->>U: 403 or 404
```

### Services are principals too

Internal calls need identity as well; being inside the network proves
nothing (chapter 3). Beware the **confused deputy**: a service with broad
rights acting on a user's request must check the user's permission, not
only its own.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Server sessions | Immediate revocation | Lookup on each request |
| Signed tokens | Local verification | Valid until expiry |
| RBAC | Simple to explain and audit | Role explosion |
| ReBAC/ABAC | Fine-grained | Harder to reason about and debug |
| Central policy engine | Consistency | Latency and availability dependency |

## When you would NOT reach for a policy engine

One application with three roles is served well by a few well-tested
functions. Introduce an engine when many services must agree, or when
auditors need to see the rules apart from the code.

## Common Interview Questions

- What is the difference between authentication and authorization?
- How should passwords be stored?
- Compare RBAC, ABAC, and ReBAC.
- Why is checking permissions only at the gateway insufficient?

## Staff-level Follow-ups

- "Design permissions for a document product with folders, teams, and
  link sharing."
- "A user's access was removed but still works. List every cache that
  could explain it."
- "How do you guarantee one tenant can never read another's data?"
- "Migrate hard-coded role checks in thirty services to one model."

## Common Mistakes

- Trusting a user ID sent by the client.
- Relying on hidden buttons for access control.
- Using unguessable IDs as the only protection.
- Failing open when the policy service is down.

## Red Flags

- Uses the two terms interchangeably.
- Stores reversible passwords.
- Treats internal traffic as trusted.

## Key Takeaways

- Identity is established once; permission is decided on every action.
- Object-level checks live near the data and default to deny.
- Choose the model from the shape of the sharing rules.
- Revocation speed is a design decision.
