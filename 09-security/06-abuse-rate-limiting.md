# Rate Limiting for Abuse Prevention

## Motivation

Section 05 chapter 6 covers rate limiting algorithms for fairness and
capacity. Abuse is a different problem: the caller is an adversary who
reads your error messages, rotates addresses, and stays just below any
threshold you reveal. Credential stuffing, card testing, scraping, and SMS
pumping are all requests your API accepts, sent for the wrong reasons.

## Intuition

A queue rope manages a crowd of honest customers. A bouncer watches for the
person who keeps coming back in a different hat.

## Deep explanation

### What to limit on

No single key works. Per IP punishes offices and mobile carriers behind
shared addresses and barely slows a botnet. Per account does nothing when
each account is tried once. Combine them.

<a id="fig-abuse-limit-keys"></a>
**Figure 9.6.1: a login request is checked against several independent counters**

```mermaid
flowchart TD
    L["Login attempt"] --> A["per account"]
    L --> I["per IP and network"]
    L --> D["per device"]
    L --> G["global failure ratio"]
    A --> R{"Risk score"}
    I --> R
    D --> R
    G --> R
```

Credential stuffing tries leaked pairs, one or two per account; the signal
is a rise in the global failure ratio. A stolen password that works causes no
failure, so also score successful logins (new device, location or network).
Count **failures**, such risky successes and expensive or costly actions
(messages sent, cards authorized), not only requests.

### Graduated response

<a id="fig-abuse-response"></a>
**Figure 9.6.2: respond in proportion to confidence**

```mermaid
flowchart LR
    Low["Low risk: allow"] --> Med["Medium: slow down or challenge"] --> High["High: require stronger proof"] --> Sure["Certain: block"]
```

Hard account lockout lets an attacker lock out your users; prefer delays
and step-up verification. Avoid responses that reveal whether an account
exists. Breached-password checks reduce the value of stuffing by rejecting
known leaked passwords, and passkeys remove it for accounts with no password
fallback.

### Layers

Volumetric denial of service is absorbed at the edge (CDN, scrubbing);
a WAF and bot detection filter known patterns; the application applies
business limits, because only it knows that twenty password reset emails
to one person is abuse. Decide per endpoint whether a failed limiter fails
open (search) or closed (sending money).

## Tradeoffs

| Decision | Gains | Costs |
|---|---|---|
| Strict limits | Less abuse | Legitimate users blocked |
| Challenges (CAPTCHA) | Filters simple bots | Friction, accessibility, solver farms |
| Fail open | Availability | Unprotected during failure |
| Silent throttling | Attacker learns less | Harder to support real users |

## When you would NOT reach for elaborate defenses

An internal API behind authentication needs quotas for capacity, not bot
scoring. Buy edge protection rather than build it.

## Common Interview Questions

- Why is per-IP limiting insufficient?
- What is credential stuffing?
- How does abuse limiting differ from capacity limiting?

## Staff-level Follow-ups

- "Attackers use a million addresses, one attempt each. Now what?"
- "Your SMS bill rose tenfold overnight."
- "Design protections for a signup flow without hurting conversion."
- "How do you measure false positives?"

## Common Mistakes

- One global threshold.
- Permanent lockout.
- Trusting a client-supplied forwarding header for the IP.
- No limit on actions that cost money.

## Red Flags

- Believes a single gateway limit stops abuse.
- Has no monitoring of failure ratios.

## Key Takeaways

- Limit on several dimensions and on outcomes.
- Escalate the response with confidence.
- Put business limits where business meaning is known.
