# PCI DSS and GDPR

## Motivation

Some requirements come from outside engineering and carry fines, lost
ability to take cards, or legal orders. Retrofitting them means finding
data that has already spread to logs, caches, warehouses, and backups. A
Staff engineer is not the lawyer, but decides the architecture that makes
compliance cheap or very expensive. This chapter is engineering
orientation, not legal advice.

## Intuition

Hazardous material: keep as little as possible, in as few rooms as
possible, know where every container is, and be able to dispose of it.

## Deep explanation

### PCI DSS: shrink the scope

The card industry standard applies to systems that store, process, or
transmit cardholder data, and to those that can affect their security.
The strongest move is not to touch card numbers: the provider's hosted
fields send them directly, and you keep a token.

<a id="fig-pci-scope"></a>
**Figure 9.7.1: hosted fields and tokens keep card numbers out of your systems**

```mermaid
sequenceDiagram
    participant B as Browser
    participant P as Payment provider
    participant S as Your server
    B->>P: card number (provider-hosted field)
    P-->>B: token
    B->>S: token
    S->>P: charge token
```

Scope shrinks but does not vanish: the page embedding the fields still
matters. Sensitive authentication data such as the CVV must not be stored
after authorization.

### GDPR: rights over personal data

It applies to organizations established in the EU, wherever their users
are, and to others that offer goods or services to people in the EU or
monitor their behaviour there. Personal data is broadly defined — an IP
address or internal user ID can qualify. Engineering consequences:

| Principle or right | What the system needs |
|---|---|
| Lawful basis, purpose limitation | Record why data is held and used |
| Data minimization | Do not collect it "just in case" |
| Access and portability | Find and export one person's data |
| Erasure | Delete across stores without undue delay; answer the request within a month (extendable by two) |
| Storage limitation | Automatic retention expiry |
| Breach notification | Detect and assess quickly (see below) |

Erasure has lawful exceptions, such as records that must be kept for tax.
The requester must be told what was done, normally within one month; if the
period is extended, they must be told that, and why, within the month.

A breach must be reported to the supervisory authority within 72 hours of
becoming aware of it, unless it is unlikely to put people at risk. If the
risk to them is high, the affected people must also be told without undue
delay. A processor must tell the controller without undue delay.

### Designing for erasure

Keep a data inventory, keep personal data in few places, and reference
people elsewhere by an opaque ID. Erasure then becomes an event that each
owning service consumes and acknowledges. Immutable logs and event stores
(section 02 chapter 6) need crypto-shredding (chapter 5) or personal data
kept outside them.

<a id="fig-gdpr-erasure"></a>
**Figure 9.7.2: erasure is a tracked workflow across every owner of the data**

```mermaid
flowchart TD
    Req["Erasure request, identity verified"] --> Bus["Erasure event"]
    Bus --> A["Accounts: delete"]
    Bus --> W["Warehouse: delete or anonymize"]
    Bus --> E["Event store: destroy user key"]
    A --> Ack["Track acknowledgements"]
    W --> Ack
    E --> Ack
```

Data residency and cross-border transfer rules can force regional
deployment, which is far easier to design early.

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Hosted payment fields | Small audit scope | Less control of checkout |
| Central PII service | One place to secure and erase | Critical dependency |
| Pseudonymization | Lower risk | Still personal data |
| Short retention | Less to protect | Less history to analyze |

## When you would NOT build it yourself

Do not build a card vault without an overwhelming reason. And do not
apply the strictest controls to data that is not personal or regulated.

## Common Interview Questions

- How do you reduce PCI scope?
- What counts as personal data?
- How do you delete a user's data across microservices?

## Staff-level Follow-ups

- "Events are immutable and a user asks to be forgotten."
- "What happens to deleted data in backups?"
- "Expand to the EU with a single US database. What changes?"
- "Card numbers appeared in logs. Now what?"

## Common Mistakes

- Personal data in logs and URLs.
- Copying production data to test environments.
- Calling pseudonymized data anonymous.
- No owner for a dataset.

## Red Flags

- Treats compliance as only a legal team's task.
- Cannot list where personal data lives.

## Key Takeaways

- Collect less and concentrate what you collect.
- Tokenize to reduce card scope; it does not remove it.
- Erasure and retention are features to design early.
