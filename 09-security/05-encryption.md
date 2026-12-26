# Encryption in Transit and at Rest

## Motivation

Data crosses networks you do not control and rests on disks, backups, and
snapshots that outlive the servers. Encryption limits what a stolen copy is
worth. The recurring error is believing that "encrypted" answers every
threat; each layer defends against a particular attacker.

## Intuition

A safe protects documents from a burglar who takes the safe. It does nothing
against someone who persuades the clerk, who has the combination, to read
them aloud.

## Deep explanation

### In transit

Use TLS 1.2 or later, preferably 1.3 (section 04 chapter 2), on every hop,
including behind the load balancer. Verify certificates.

### At rest, by layer

| Layer | Protects against | Does not protect against |
|---|---|---|
| Disk or volume | Stolen media | Anyone using the running system |
| Database (TDE) | Copied data files and native backups | SQL through a valid account, unencrypted exports |
| Application or field | Database administrators, SQL injection dumps | A compromised application |
| Client-side (end to end) | The provider itself | A compromised client |

<a id="fig-encryption-layers"></a>
**Figure 9.5.1: the higher encryption happens, the fewer components see plaintext**

```mermaid
flowchart TD
    C["Client-side<br/>server never sees plaintext"] --> A["Field level<br/>database never sees plaintext"] --> D["Database files"] --> V["Disk only"]
```

Field-level encryption costs you search, sorting, and indexing on that
field. **Tokenization** replaces a value with a meaningless stand-in and
keeps the original in a small vault, which also shrinks audit scope
(chapter 7).

Use authenticated encryption such as AES-GCM from a vetted library, never
reuse a nonce with a key, and do not invent algorithms. Passwords are
hashed, not encrypted (chapter 1).

### Envelope encryption and key management

A **KMS** holds key-encryption keys that do not leave it. Data is encrypted
with a fresh **data key**, which is stored beside the data in wrapped form.

<a id="fig-envelope-encryption"></a>
**Figure 9.5.2: envelope encryption — the master key only ever wraps data keys**

```mermaid
sequenceDiagram
    participant A as App
    participant K as KMS
    participant S as Storage
    A->>K: generate data key
    K-->>A: plaintext key and wrapped key
    A->>A: encrypt data, discard plaintext key
    A->>S: ciphertext plus wrapped key
```

Reading reverses it: ask the KMS to unwrap, under an access policy that is
audited. Separating who can read the data from who can use the key is what
makes encryption at rest mean something. Rotating the master key need not
re-encrypt all data. Deleting a key destroys access to everything under it
(**crypto-shredding**), which is useful for erasure and dangerous by
accident. It is complete only once every cached plaintext data key and other
copy of the key has been discarded or has expired.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Disk encryption | Nearly free | Narrow protection |
| Field encryption | Strong isolation | Lost query ability, key handling |
| Per-tenant keys | Isolation and shredding | Key volume, KMS quotas |
| Cached data keys | Low latency and cost | Larger exposure per key |

## When you would NOT reach for field-level encryption

For data that is not sensitive, or that must be queried freely, strong
access control plus disk encryption is usually the right balance.

## Common Interview Questions

- What does encryption at rest protect against?
- What is envelope encryption?
- Why is a KMS used?
- Encryption, hashing, and tokenization: how do they differ?

## Staff-level Follow-ups

- "We encrypt the disk; are we safe from SQL injection?"
- "Design per-tenant encryption for a SaaS database."
- "How do you search on an encrypted email address?" (A keyed hash index,
  and what it leaks.)
- "The KMS is throttling you. What do you change?"

## Common Mistakes

- Keys stored next to the data unwrapped.
- Plaintext inside the network.
- Unencrypted backups or logs.
- Home-made cryptography.

## Red Flags

- Says "it is encrypted" without naming the threat.
- Has no key access or recovery plan.

## Key Takeaways

- Choose the layer from the attacker you mean to stop.
- Envelope encryption scales key management.
- Key access policy is the real control.
