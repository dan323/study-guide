# Secrets Management

## Motivation

Database passwords, API keys, and signing keys let their holder act as
you. They end up in source code, images, environment dumps, logs, and chat,
and each copy lasts as long as the secret does. A leaked key that cannot be
rotated without an outage is a key that will not be rotated.

## Intuition

A key under the doormat, copied for everyone who ever visited, against a
front desk that lends a pass which stops working at six and records who
took it.

## Deep explanation

### Prefer no secret

The safest secret is one that does not exist. **Workload identity** — IAM
roles, IRSA (section 06 chapter 1), CI federation through OIDC — lets the
platform vouch for a process and issue temporary credentials.

### A secret manager

What remains belongs in a secret manager (Vault, AWS Secrets Manager, and
equivalents): encrypted storage, access policy per identity, audit of every
read, and versioning. The application authenticates with its workload
identity, which solves the "secret needed to fetch secrets" problem.

<a id="fig-secret-fetch"></a>
**Figure 9.4.1: a workload exchanges its platform identity for a short-lived secret**

```mermaid
sequenceDiagram
    participant A as App
    participant S as Secret manager
    participant D as Database
    A->>S: authenticate with workload identity
    S->>D: create temporary user
    S-->>A: credentials with expiry
    A->>D: connect
    Note over S,D: manager removes user at expiry
```

**Dynamic secrets** like these are unique per instance and leased: the
manager revokes them when the lease ends. If it cannot reach the database,
the credential stays valid, so alert on failed revocations or also set an
expiry in the database. The manager is then on the critical path: cache
within the lease, and plan for its outage.

Delivery matters. Environment variables leak into crash dumps and child
processes; mounted files or in-memory fetches are easier to control and to
update. Kubernetes Secrets need encryption at rest and tight RBAC (section
07 chapter 5).

### Rotation without downtime

Accept two credentials during the change.

<a id="fig-secret-rotation"></a>
**Figure 9.4.2: overlapping rotation — add the new one, move readers, then retire the old**

```mermaid
flowchart LR
    A["Create new credential"] --> B["Both valid"] --> C["Roll consumers"] --> D["Confirm old unused"] --> E["Revoke old"]
```

For signing keys, publish the new public key before signing with it, and
keep the old one until every token it signed has expired.

### When one leaks

Revoke first, accepting some disruption: the overlap above is for planned
rotation, and would leave a leaked credential working. Issue a replacement,
end sessions opened with the old one, and stop trusting a leaked signing key
immediately. Removing the line from Git does not help: history, clones, and
caches keep it. Then check the audit logs for use, and only then work out
how it got there. Pre-commit and server-side scanning stop many leaks before
they happen.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Workload identity | Nothing to leak | Platform-specific setup |
| Central manager | Audit and control | Critical dependency |
| Dynamic secrets | Small blast radius | Connection churn, more moving parts |
| Encrypted secrets in Git | Simple GitOps | Decryption key becomes the secret |

## When you would NOT reach for Vault

A small system on one cloud is usually better served by the provider's
managed secret store than by operating its own cluster. Plain
configuration that is not sensitive belongs in ordinary config.

## Common Interview Questions

- Where should a database password live?
- How do you rotate it without downtime?
- What do you do when a key is committed to Git?
- What is workload identity?

## Staff-level Follow-ups

- "Eliminate long-lived cloud keys from CI across the company."
- "The secret manager is down. Which services survive, and for how long?"
- "Find every consumer of a ten-year-old shared password and retire it."
- "Who can read production secrets, and how would you know they did?"

## Common Mistakes

- Secrets in images or repositories.
- One credential shared by many services.
- Logging configuration at startup, secrets included.
- Never rehearsing rotation.

## Red Flags

- Deletes the commit and considers the leak handled.
- Cannot say how a key would be rotated.

## Key Takeaways

- Prefer identity to stored secrets.
- Centralize, scope, and audit what remains.
- Design for overlapping rotation from the start.
- On a leak, revoke first.
