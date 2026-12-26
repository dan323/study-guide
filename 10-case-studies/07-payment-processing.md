# Design a Payment Processing System

## Prompt

"We need to take card payments. Design the system."

## Try it first

Take 45 minutes before reading on, and produce:

- The questions you would ask, and what each answer would change.
- What happens when the call to the card provider times out. Say exactly
  what is stored before the call, during it and after it.
- How a double click, a client retry and a redelivered notification each
  avoid moving money twice.
- How you would prove, a week later, that your records match the money.
- Which parts of your system ever see a card number.

## Requirements

| Question | If the answer is... | ...the design changes like this |
|---|---|---|
| Do we process cards ourselves or use a payment provider? | A provider | It becomes an unreliable remote dependency we cannot share a transaction with |
| Charge at once, or authorize now and capture later? | Later | More states, and authorizations expire |
| Who calls this API? | Internal services (checkout, billing) | Idempotency is a contract we define and can enforce |
| Refunds, partial refunds? | Yes | A refundable balance must be reserved atomically |
| Do we pay out to third-party sellers? | Yes | Balances per seller, payout runs, a much larger ledger |
| Can we lose an acknowledged payment record? | No | Synchronous replication |
| May we show "processing"? | Yes | We can answer before the outcome is known |

**Assumptions chosen:** one business, one external provider, immediate
capture, partial refunds, no seller payouts, fraud scoring out of scope,
card data entered into fields hosted by the provider, 5 million payment
attempts per day with a peak of 10 times the average, and a provider call
that typically takes 500 ms with a 10 s client timeout.

The invariants to state out loud:

1. One intent to pay never produces two charges that we fail to detect and
   correct.
2. We never report success or failure without evidence from the provider.
3. Money records are appended and corrected, never edited.

## Estimation

```
Average rate  = 5,000,000 / 86,400 s             ≈ 58 payments/s
Peak rate     = 58 x 10                          ≈ 580 payments/s

Row writes    ≈ 10 per payment (payment, ledger, events, updates)
Peak writes   = 580 x 10                         = 5,800 rows/s

In flight at the provider (rate x duration, using 500 ms as the mean)
  normal      = 580 x 0.5 s                      = 290 calls
  all timing out = 580 x 10 s                    = 5,800 calls

Core rows     ≈ 2 KB per payment x 5,000,000     = 10 GB/day
              x 365                              ≈ 3.7 TB/year
Raw provider payloads ≈ 3 KB x 5,000,000         = 15 GB/day

If 0.1% of calls end with no clear answer:
  5,000,000 x 0.001                              = 5,000 unknown/day
```

What these decide:

- A few thousand small row writes per second is within reach of one
  well-provisioned relational primary. Do not shard for throughput. Verify
  with a load test, because the figure depends on hardware and indexes.
- 3.7 TB per year, kept for years, calls for time-based partitioning of
  history. Raw payloads go to object storage.
- 290 versus 5,800 in-flight calls is a 20x swing caused by someone else.
  The design must survive it.
- 5,000 unknown outcomes a day cannot be handled by a person. Resolution
  must be automated.

## API and data model

```http
POST /v1/payments
Idempotency-Key: 6f1c2a9e-3b7d-4e55-9a10-2f6c8d4b7e21
Content-Type: application/json

{"order_id": "ord_8812", "amount_minor": 10000, "currency": "EUR",
 "payment_token": "tok_abc123"}

GET  /v1/payments/{payment_id}
POST /v1/payments/{payment_id}/refunds     (Idempotency-Key required)
POST /v1/provider/webhooks                 (called by the provider)
```

A `POST` answers `201` with `"status": "succeeded"` or `"declined"`, or
`202` with `"status": "processing"`. A repeat with the same key returns the
payment's **current** state, so a `202` can later become a final answer.
`request_hash` covers the method, the path (including any `payment_id`) and
the body, and the same key with a different request is rejected with `422`.
Hashing the body alone would let one key reused for an equal refund on
another payment return the first refund. Amounts are
integers in the currency's minor unit, never floating point, and the number
of decimals differs between currencies.

`client_id` comes from the caller's authenticated identity, never from the
request body. A client may read and refund only its own payments: `GET` and
the refund reservation both filter on it, and another client's `payment_id`
is refused. Letting one service, such as billing, refund another's payments
would need an explicit permission, which this design does not include.

```sql
CREATE TABLE payments (
    payment_id    uuid PRIMARY KEY,
    client_id     text NOT NULL,
    order_id      text NOT NULL,
    amount_minor  bigint NOT NULL CHECK (amount_minor > 0),
    currency      char(3) NOT NULL,
    payment_token text NOT NULL,
    status        text NOT NULL CHECK (status IN
        ('pending','unknown','review','succeeded','declined','failed')),
    provider_ref  text UNIQUE,
    refund_reserved_minor bigint NOT NULL DEFAULT 0
        CHECK (refund_reserved_minor BETWEEN 0 AND amount_minor),
    next_check_at timestamptz,
    created_at    timestamptz NOT NULL DEFAULT now()
);

-- At most one payment per order that is succeeded or might still succeed
CREATE UNIQUE INDEX one_live_payment_per_order
    ON payments (client_id, order_id)
    WHERE status NOT IN ('declined', 'failed');

CREATE INDEX payments_to_check ON payments (next_check_at)
    WHERE status IN ('pending', 'unknown');

CREATE TABLE idempotency_keys (
    client_id    text NOT NULL,
    idem_key     text NOT NULL,
    request_hash bytea NOT NULL,
    resource_id  uuid NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (client_id, idem_key)
);
```

The ledger is **double-entry**: every movement is one journal entry with two
or more postings that sum to zero per currency. Here positive is a debit and
negative is a credit.

```sql
CREATE TABLE accounts (
    account_id bigint PRIMARY KEY,
    name       text NOT NULL,
    currency   char(3) NOT NULL,
    UNIQUE (name, currency)
);

CREATE TABLE journal_entries (
    entry_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_type text NOT NULL,      -- 'payment', 'refund', 'settlement'
    source_id   text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_type, source_id)
);

CREATE TABLE postings (
    entry_id     bigint NOT NULL REFERENCES journal_entries,
    line_no      int NOT NULL,
    account_id   bigint NOT NULL REFERENCES accounts,
    amount_minor bigint NOT NULL CHECK (amount_minor <> 0),
    PRIMARY KEY (entry_id, line_no)
);
```

| Event (EUR, minor units) | Debit (+) | Credit (-) |
|---|---|---|
| Payment of 10000 succeeds | provider_receivable 10000 | sales 10000 |
| Provider settles it, keeping a fee of 300 | bank 9700, fees 300 | provider_receivable 10000 |
| Refund of 2000 succeeds | sales_refunds 2000 | provider_receivable 2000 |

A row-level `CHECK` cannot enforce "the postings of an entry sum to zero".
Allow writes only through one code path (or add a deferred constraint
trigger), revoke `UPDATE` and `DELETE`, and verify continuously:

```sql
SELECT p.entry_id, a.currency
FROM postings p
JOIN accounts a USING (account_id)
JOIN journal_entries e USING (entry_id)
WHERE e.created_at >= now() - interval '1 day'
GROUP BY p.entry_id, a.currency
HAVING sum(p.amount_minor) <> 0;
```

## Baseline design

One stateless service, one relational database, one provider. The rule that
matters even in the simplest version: **commit the intent before the call,
and never hold a transaction open across it.**

<a id="fig-cs-payment-baseline"></a>
**Figure 10.7.1: the baseline records a pending payment, calls the provider outside any transaction, then records the outcome**

```mermaid
sequenceDiagram
    participant C as Client service
    participant S as Payment service
    participant D as Database
    participant P as Provider
    C->>S: POST payment with idempotency key
    S->>D: tx1 claims key and inserts pending payment
    S->>P: charge, provider key = payment_id
    P-->>S: succeeded
    S->>D: tx2 sets succeeded and writes ledger entry
    S-->>C: 201 succeeded
```

The claim is atomic. A read of the key may come first as a shortcut for
repeats, but it never decides that a request is new. Only the insert does:

```sql
BEGIN;
INSERT INTO idempotency_keys (client_id, idem_key, request_hash, resource_id)
VALUES ($1, $2, $3, $4)
ON CONFLICT (client_id, idem_key) DO NOTHING;
-- 0 rows: ROLLBACK, read the existing key, compare request_hash,
-- and return the current state of that payment
INSERT INTO payments (payment_id, client_id, order_id, amount_minor,
                      currency, payment_token, status, next_check_at)
VALUES ($4, $1, $5, $6, $7, $8, 'pending', now() + interval '30 seconds');
COMMIT;
```

A concurrent insert of the same key waits for the first transaction to
commit or roll back, so only one request proceeds. A client that sends a
*new* key for the same order (two browser tabs) hits
`one_live_payment_per_order`, the whole transaction rolls back and it gets
`409`.

The key is claimed before the side effect, which is safe only because the
record it points to is `pending` with a `next_check_at`: something will come
back to it if this process dies (section 02 chapter 3).

## Stress it

### Round 1: the call ends without an answer

The provider call times out, the connection resets, the provider returns a
server error, or our process dies between the call and `tx2`. At the assumed
0.1% that is 5,000 payments a day. The money may or may not have moved
(section 01 chapter 3's partial failure).

Both obvious reactions are wrong. Marking it `failed` invites the customer
to pay again while the first charge stands. Retrying with a fresh provider
key can charge twice.

**Fix:** treat "unknown" as a real state, and resolve it from three sources
that all go through one transition function: the provider's webhook, an
active resolver that asks the provider, and daily reconciliation.

<a id="fig-cs-payment-states"></a>
**Figure 10.7.2: a payment leaves pending or unknown only on evidence, and a timeout is not evidence**

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> succeeded: provider confirms
    pending --> declined: provider declines
    pending --> failed: certainly never sent
    pending --> unknown: timeout or server error
    pending --> review: stale past deadline
    unknown --> succeeded: webhook, query or report
    unknown --> declined: webhook, query or report
    unknown --> review: still unresolved at deadline
    review --> succeeded: evidence arrives
    review --> declined: evidence arrives
    review --> failed: operator confirms no charge
```

```sql
BEGIN;
UPDATE payments SET status = 'succeeded', provider_ref = $2
WHERE payment_id = $1 AND status IN ('pending', 'unknown', 'review')
RETURNING amount_minor, currency;
-- only if a row came back: insert the journal entry, postings and outbox row
COMMIT;
```

The `WHERE` clause makes racing sources harmless: one wins, the others
update zero rows. They then compare. Same outcome means nothing to do. A
**contradiction** (a success reported for a payment marked `failed` or
`declined`) is never dropped: it opens an exception for investigation,
because a real charge may exist.

The resolver claims work atomically, so several instances can run:

```sql
UPDATE payments SET next_check_at = now() + interval '60 seconds'
WHERE payment_id IN (
    SELECT payment_id FROM payments
    WHERE status IN ('pending', 'unknown') AND next_check_at <= now()
    ORDER BY next_check_at
    LIMIT 100
    FOR UPDATE SKIP LOCKED)
RETURNING payment_id;
```

It also picks up `pending` rows left by crashed processes. A slow original
caller and the resolver can overlap, which is why the provider key and the
conditional update both exist.

**Cost:** a background worker, a state that the product must show honestly
("we are confirming your payment"), and an order that stays blocked while
its payment is unresolved. Back off the check interval so that a provider
outage does not turn the backlog into a query storm (section 05 chapter 7).

### Round 2: the provider gets slow

Provider latency rises to the 10 s timeout. In-flight calls go from 290 to
5,800. Request threads, sockets and memory fill, and `GET` requests that
never touch the provider start failing too.

Had a database transaction been held across the call, it would have broken
far earlier: with a pool of 100 connections and 0.5 s calls, the ceiling is
`100 / 0.5 = 200` payments/s, below the 580 peak. With two short
transactions of about 5 ms each, 580 payments/s keeps only about
`580 x 2 x 0.005 ≈ 6` connections busy.

**Fix:**

- A **bulkhead** (section 05 chapter 7): at most 1,000 concurrent provider
  calls. At 0.5 s that allows 2,000 calls/s. At 10 s it allows only 100.
- A **circuit breaker** around the provider.
- Look up the idempotency key first, read only. A known key with a matching
  `request_hash` returns the current state (a mismatch is `422`), whatever
  the bulkhead or breaker says. Otherwise a client that lost the response
  would get `503` for a payment that already exists.
- Apply both limits only to new claims (payments and refunds): take a
  bulkhead slot and check the breaker **before** claiming the key, and free
  the slot if the claim conflicts. When either rejects, answer `503` with
  `Retry-After` and record nothing. The client retries with the same key: a
  `503` says that this request recorded nothing, not that no earlier or
  concurrent request with that key did.
- A shorter user-facing wait: after 2 s answer `202`, keep the call running,
  and let the client poll.

**Cost:** you turn away payments you might have completed, and the breaker
needs a threshold that does not trip on ordinary declines, which are
successful calls. Accepting everything into a queue is the alternative, but
the customer is waiting and a token can expire before its turn.

### Round 3: notifications and downstream consumers

Webhooks arrive more than once, out of order, and in bursts. After a
one-hour outage of our endpoint, about `5,000,000 / 24 ≈ 208,000` payments'
worth of notifications are waiting at average load, and the provider
redelivers them on its own schedule. Meanwhile fulfilment and email need to
learn about successes, and "update the database, then publish" loses events
on a crash.

**Fix:** an inbox on the way in, an outbox on the way out (section 02
chapter 5).

```sql
CREATE TABLE provider_events (
    event_id      text PRIMARY KEY,
    payload       jsonb NOT NULL,
    received_at   timestamptz NOT NULL DEFAULT now(),
    next_attempt_at timestamptz NOT NULL DEFAULT now(),
    attempts      int NOT NULL DEFAULT 0,
    processed_at  timestamptz,
    parked_at     timestamptz
);

CREATE INDEX provider_events_due ON provider_events (next_attempt_at)
    WHERE processed_at IS NULL AND parked_at IS NULL;

CREATE TABLE outbox (
    outbox_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    payment_id   uuid NOT NULL REFERENCES payments,
    event_type   text NOT NULL,
    payload      jsonb NOT NULL,
    published_at timestamptz
);
```

The endpoint verifies the signature, inserts with
`ON CONFLICT (event_id) DO NOTHING`, commits, and only then returns `200`.
A worker first claims due events, counting the attempt in its own commit so
that a failure or crash cannot erase it:

```sql
UPDATE provider_events
SET attempts = attempts + 1,
    next_attempt_at = now()
        + interval '60 seconds' * power(2, least(attempts, 6))
WHERE event_id = (
    SELECT event_id FROM provider_events
    WHERE processed_at IS NULL AND parked_at IS NULL
      AND next_attempt_at <= now()
    ORDER BY next_attempt_at
    LIMIT 1
    FOR UPDATE SKIP LOCKED)
RETURNING event_id, payload, attempts;
```

A claim takes one event, so an attempt is counted only for an event that is
about to run. It costs a commit per event, so run several workers. The delay
before the next attempt doubles from 60 s up to 64 minutes, so the tenth
attempt comes a little over four hours after the first. A provider outage
longer than that still parks the events that need a fetch.

The worker then applies the event and sets `processed_at` **in the same
transaction** as the payment or refund transition, so a crash leaves the
event unprocessed, not lost. An event that still fails on its tenth attempt
gets `parked_at` and raises an alert (section 02 chapter 4). So does one
claimed with `attempts` above ten, without being run, which covers an event
that crashes the worker. Parked is not processed: after a fix, clear
`parked_at`, reset `attempts`, set `next_attempt_at` to `now()` and let it
run again.

Order is not trusted. The state machine refuses to move backwards, and when
an event is ambiguous or looks stale the worker fetches the current object
from the provider instead.

<a id="fig-cs-payment-pipeline"></a>
**Figure 10.7.3: all evidence converges on one conditional transition, and downstream effects leave through the outbox**

```mermaid
flowchart LR
    API["Payment API"] --> Apply["Apply outcome<br/>(conditional update + ledger + outbox)"]
    Hook["Webhook endpoint"] --> Inbox["provider_events"]
    Inbox --> Worker["Event worker"]
    Worker --> Apply
    Resolver["Resolver"] --> Apply
    Recon["Reconciliation"] --> Apply
    Apply --> DB[("Database")]
    DB --> Relay["Outbox relay"]
    Relay --> Bus["Message broker"]
    Bus --> Consumers["Fulfilment, email, analytics"]
```

**Cost:** two more tables to prune, and consumers receive events at least
once, so each must deduplicate, for example with its own inbox. Publish
keyed by `payment_id` and have a single relay worker send one payment's
rows in `outbox_id` order if consumers depend on per-payment ordering. No
order holds across payments.

### Round 4: a hot account

To show balances quickly, someone adds an `account_balances` row and updates
it in the same transaction as the postings. Every successful payment now
locks the same two rows (receivable and sales). If the lock is held for
about 5 ms until commit, one row admits at most `1 / 0.005 = 200` updates
per second. Peak is 580.

**Fix:** do not maintain internal account balances in the payment
transaction. Postings are inserts and do not contend on a balance row. A
reporting job sums them, from a replica if staleness is acceptable. If a
balance must be current, split it into 16 slot rows and update a random one:
16 x 200 = 3,200 updates/s with evenly spread choices. Lock accounts in a
fixed order to avoid deadlocks (section 03 chapter 3).

**Cost:** reads must add up slots or postings, and a sharded counter cannot
cheaply enforce "never below zero". If payouts need that rule, keep a
per-seller balance row: traffic per seller is usually far lower, though a
very large seller brings the problem back.

## Deep dive

### Resolving an unknown outcome safely

The resolver asks the provider for the payment by our `payment_id`, sent
with the original request as a merchant reference.

| Provider says | Action |
|---|---|
| Succeeded or declined | Apply the transition |
| Still processing | Wait and check again |
| No record, recent payment | Resend with the **same** provider key and the same body |
| No record, past our resend window | Do not resend. Move to `review` |
| Nothing (query fails) | Stay `unknown`, back off |

"No record" does not prove the request will never arrive: it can still be in
flight. That is why a resend must reuse the key, and why "not found" alone
never becomes `failed`.

Provider idempotency has limits you must read in its documentation:

- Keys are kept for a bounded time, sometimes about 24 hours. After that the
  same key can create a second charge. The resend window must be well inside
  the retention period.
- Some providers replay the first stored response, including a server
  error, so a resend learns nothing new and the query or webhook must.
- A concurrent request with the same key may be rejected. That is still
  unknown, not failed.
- If the provider offers neither idempotency keys nor lookup by your
  reference, never resend automatically. Wait for webhooks and reports.

Resending also charges a customer who may have given up. A short window of
minutes is a product decision, and `review` covers the rest.

Refunds follow the same pattern, with `refund_id` as the provider key and
merchant reference, and one addition: reserve the amount atomically before
calling, so two concurrent refunds cannot exceed the payment.

```sql
CREATE TABLE refunds (
    refund_id     uuid PRIMARY KEY,
    payment_id    uuid NOT NULL REFERENCES payments,
    amount_minor  bigint NOT NULL CHECK (amount_minor > 0),
    status        text NOT NULL CHECK (status IN
        ('pending','unknown','review','succeeded','declined','failed')),
    provider_ref  text UNIQUE,
    next_check_at timestamptz,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX refunds_to_check ON refunds (next_check_at)
    WHERE status IN ('pending', 'unknown');

UPDATE payments SET refund_reserved_minor = refund_reserved_minor + $2
WHERE payment_id = $1 AND client_id = $3 AND status = 'succeeded'
  AND refund_reserved_minor + $2 <= amount_minor;
```

The refund's idempotency key, the reservation and the `pending` refund row
commit together, with `next_check_at` set as for a payment. Zero rows
updated means the refund is not allowed, so roll back.

The resolver claims `pending` and `unknown` refunds with the same
`SKIP LOCKED` query, run against `refunds`. It uses `created_at`, which is
never overwritten, to decide whether a resend is still inside the window.

Release the reservation only on a definitive failure, never on a timeout,
and only as part of the transition that records that failure:

```sql
-- $2 is 'declined' or 'failed'
WITH closed AS (
    UPDATE refunds SET status = $2
    WHERE refund_id = $1 AND status IN ('pending', 'unknown', 'review')
    RETURNING payment_id, amount_minor)
UPDATE payments p
SET refund_reserved_minor = p.refund_reserved_minor - closed.amount_minor
FROM closed
WHERE p.payment_id = closed.payment_id;
```

If the webhook and the resolver both report the failure, the second one
matches no refund row and releases nothing. Releasing separately could free
another refund's reservation, which the `CHECK` would not notice. A success
reported later for a `declined` or `failed` refund is a contradiction and
opens an exception.

### Reconciliation

Everything above is our belief. Reconciliation compares it with the
provider's settlement report and then with the bank statement. It is the
control that catches bugs, lost webhooks and manual changes made in the
provider's dashboard.

<a id="fig-cs-payment-reconciliation"></a>
**Figure 10.7.4: each report line is matched to our records, and every mismatch becomes a tracked exception**

```mermaid
flowchart TD
    Report["Provider settlement report"] --> Match["Match by provider_ref or payment_id"]
    Ours["Our payments, refunds and ledger"] --> Match
    Match -->|"agree"| Settle["Post settlement entry"]
    Match -->|"theirs only"| Missing["Unrecorded charge or refund"]
    Match -->|"ours only, past expected date"| Absent["Success not settled"]
    Match -->|"amount or currency differs"| Diff["Mismatch"]
    Missing --> Queue["Exception queue with owner and age"]
    Absent --> Queue
    Diff --> Queue
    Settle --> Bank["Compare payout total with bank statement"]
    Bank -->|"differs"| Queue
```

```sql
CREATE TABLE recon_exceptions (
    kind        text NOT NULL,
    reference   text NOT NULL,
    detail      jsonb NOT NULL,
    opened_at   timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz,
    PRIMARY KEY (kind, reference)
);
```

Importing a report twice must be harmless: the settlement entry uses the
report line's identifier as `source_id`, so the unique constraint on
`journal_entries` rejects the repeat. Allow for timing: cut-off times and
time zones put a payment in the next day's report, so "ours only" is an
exception only after the expected settlement delay. Fixes are new reversing
or adjusting entries, never edits.

### Card-data scope

The card number and security code go from the browser straight to the
provider's hosted fields. We receive a token (section 09 chapter 7). This
shrinks PCI DSS scope but does not remove it:

- The page that embeds the fields can be attacked. A malicious script can
  overlay a fake form, so control and monitor scripts on checkout pages.
  Which self-assessment applies, and what it asks about scripts, depends on
  whether you embed or redirect. Confirm with your assessor.
- Never log request bodies from checkout, and scan logs for card-like
  numbers. The security code must not be stored after authorization.
- Treat the token and provider API keys as sensitive: keys live in a secret
  manager (section 09 chapter 4).
- Verify each webhook's signature over the **raw** body, reject stale
  timestamps, and support two secrets during rotation. A forged "succeeded"
  event otherwise ships goods for free.

## Failure modes

| What fails | Effect | Handling |
|---|---|---|
| Service crashes before `tx1` commits | Nothing recorded, nothing sent | Client retries with the same key |
| Service crashes after the call | Row stays `pending` | Resolver picks it up |
| Database primary | No new payments | Fail over to a synchronous replica. Calls in flight become unknown |
| Both synchronous replicas | Commits stall | Require any 1 of 2, so losing one does not stop writes (section 01 chapter 7) |
| Provider down | New payments rejected | Breaker, `503` for new keys only, resolver backs off |
| Response to client lost | Client unsure | Same key returns current state |
| Webhooks delayed or lost | Slower resolution | Resolver and reconciliation |
| Outbox relay or broker | Fulfilment lags | Rows accumulate, then drain. Alert on oldest age |
| Bad deploy writes wrong entries | Ledger wrong but balanced | Reconciliation, then adjusting entries |

With asynchronous replication, a failover could lose a committed `pending`
row for a charge that went through. Only reconciliation would find it.

Alert on: age of the oldest `unknown` payment or refund, count in `review`,
success and decline rates, unbalanced entries (should be zero), unprocessed
and parked events, and open reconciliation exceptions.

## Rejected options

| Option | Why not here | What would make it right |
|---|---|---|
| Two-phase commit with the provider | It does not offer it | A participant you control that supports it, and tolerance for blocking |
| Transaction open across the provider call | Caps throughput, and rollback cannot undo a charge | Nothing for an external charge |
| Idempotency keys only in a cache | Eviction or failover can forget a claim | As a read accelerator in front of the durable constraint |
| Queue every payment, always async | Worse checkout, token expiry | Batch billing where nobody is waiting |
| Full event sourcing (section 02 chapter 6) | The ledger already gives the money history | Audit needs every state change replayable |
| Sharding from day one | 5,800 row writes/s does not demand it | Sustained load beyond one primary, sharded by a key that keeps a payment's rows together |
| Storing card numbers ourselves | Large compliance scope | Payment processing is itself the business |

## Staff-level Follow-ups

- **A second provider for availability.** Route *new* payments only. An
  unknown payment must be resolved at the provider it was sent to: retrying
  it elsewhere shares no idempotency and can charge twice. Tokens are often
  provider-specific.
- **Authorize now, capture later.** Add `authorized`, `captured`, `voided`
  and `expired`. Capture is another external call needing its own key and
  unknown state. Post to the ledger at capture.
- **Marketplace payouts.** Per-seller accounts, holds for refunds and
  disputes, and an atomic balance check before each payout.
- **Disputes and chargebacks.** New provider events that create new journal
  entries, weeks after success.
- **Active-active in two regions.** Uniqueness of keys and orders needs one
  authority. Give each client or order a home region. Failing over with
  asynchronous cross-region replication can lose claims, so reconcile before
  resending anything.
- **100 times the volume.** Shard by order, keep the ledger append-only per
  shard with balanced entries inside one shard, and aggregate for accounting.

## Common Interview Questions

- The call to the provider times out. What is stored, what does the client
  see and who finishes the payment?
- How do a double click, a client retry and a redelivered webhook each avoid
  moving money twice?
- Why not hold a database transaction open across the provider call?
- Two partial refunds arrive at once. What stops them exceeding the payment,
  and what releases a reservation when one fails?
- What does reconciliation find that idempotency keys and webhooks cannot?
- Which components see a card number, and what stays in PCI DSS scope?

## Common Mistakes

- Treating a timeout as a failure.
- Deciding that a request is new by reading the key, then inserting it.
- Saying the design gives "exactly once" instead of naming the retries,
  the deduplication and the reconciliation that bound duplicates.
- Marking an event or key "done" before its effect is committed.
- Generating a new provider key on each retry.
- Answering `503` to a repeat of a key that already has a payment.
- Releasing a refund reservation outside the refund's status transition.
- Floating-point amounts, or amounts without a currency.
- A mutable balance as the only record of money.
- Assuming webhooks are ordered, unique or authentic.
- No reconciliation.

## Red Flags

- "If the call times out, mark it failed and let the customer try again."
- "The queue or the provider gives us exactly once", with no key, state
  machine or reconciliation behind it.
- "A nightly job or support fixes a wrong entry by updating the row."
- "If the provider has no record of it, it is safe to send it again", with no
  regard to the request's age or the key's retention.
- "We use hosted fields, so PCI DSS no longer applies to us."

## Key Takeaways

- Commit a recoverable `pending` record before calling anyone who moves
  money, and call outside the transaction.
- "Unknown" is a first-class state, resolved only by evidence.
- Atomic claims (unique constraints and conditional updates) absorb
  duplicates from clients, webhooks and workers.
- The ledger is balanced, append-only and corrected by new entries.
- Idempotency reduces duplicates within its limits. Reconciliation finds
  what slipped through.
- Hosted fields shrink card-data scope. The checkout page and webhook
  endpoint still need protection.
