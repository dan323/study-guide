# Design an Expense Management Platform

## Prompt

"Design a system where employees submit their expenses and get paid back."

## Try it first

Take 45 minutes before reading on. Work out the life of one expense from
photo to payment, what happens if it is edited while being approved, how you
explain an approval two years later, what breaks at month end, and how you
avoid paying twice.

## Requirements

Ask questions whose answers change the design (section 05 chapter 1).

| Question | If the answer is... | The design changes to... |
|---|---|---|
| One company or many? | Many | Tenant isolation in every key, query, object path and queue |
| Do we move money? | No, we export to payroll or a bank | An export file and status tracking, no payment rails |
| Who writes policy rules? | Each tenant's finance team | Rules are versioned data, not code |
| Is receipt extraction required to submit? | No, the user can type | Extraction is asynchronous and can fall behind safely |
| How long are records kept? | Years, for tax and audit | Cheap archival and an erasure story that coexists with retention |
| Several currencies? | Yes | Store the original amount and the exact rate used |
| Data residency? | Some tenants need it | A tenant-to-region mapping decided at sign-up |

Assumptions chosen for this chapter:

- 5,000 tenants and 1,000,000 employees who submit expenses. The largest
  tenant has 100,000.
- Approval chains are sequential, one approver per step.
- The platform produces reimbursement files. Payroll or a bank pays.
- Extraction comes from a third-party OCR (optical character recognition)
  service with a request quota.
- Records are kept for 7 years. This is an assumption; the legal period
  varies by jurisdiction.
- Out of scope: corporate card issuing, travel booking, accounting itself.

## Estimation

Only the numbers that decide something (section 05 chapter 2). Assume 10
expense lines per submitter per month, each with one 1 MB receipt, and 30%
of the month arriving in the last 2 working days, over 8 working hours each
(time zones flatten this somewhat).

```
1,000,000 x 10                      = 10,000,000 receipts per month
10,000,000 / 2,592,000 s            ≈ 3.9 per second, 30-day average
3,000,000 / (2 x 8 x 3,600 = 57,600) ≈ 52 per second at month end
52 x 3 (assumed peak factor)        ≈ 150 per second in the peak hour
10,000,000 x 1 MB x 12 x 7 years    = 840 TB of receipts
120,000,000 lines x (2 KB row + 10 x 1 KB audit) = 1.44 TB per year
```

- A peak about 40 times the average calls for direct uploads and a queue.
- Receipts belong in object storage with lifecycle tiering.
- About 10 TB of database growth over 7 years, before indexes, argues for
  partitioning and archiving.

## API and data model

The tenant comes from the authenticated token, never from the request.

| Endpoint | Note |
|---|---|
| `POST /v1/receipts` | Returns a receipt ID and a time-limited upload grant |
| `POST /v1/receipts/{id}/complete` | Client says the upload finished |
| `POST /v1/expense-reports` | `Idempotency-Key` header |
| `PUT /v1/expense-reports/{id}` | `If-Match` with the report version, drafts only |
| `POST /v1/expense-reports/{id}/submit` | `If-Match` with the report version |
| `POST /v1/expense-reports/{id}/withdraw` | `If-Match`, submitted or rejected reports: back to draft, new version |
| `POST /v1/approval-steps/{id}/decision` | Carries the version the approver saw |
| `POST /v1/reimbursement-batches` | `Idempotency-Key` header |
| `GET /v1/reimbursement-batches/{id}/file` | Short-lived download link |

A decision request carries the version, for example `{"decision": "APPROVE", "reportVersion": 3}`.

Policy is a versioned document per tenant. Amounts are integers in minor
units of the policy currency.

```json
{
  "version": 7,
  "currency": "EUR",
  "rules": [
    {"id": "meal-cap", "category": "MEAL", "maxAmountMinor": 5000, "onFail": "WARN"},
    {"id": "receipt-needed", "receiptRequiredFromMinor": 2500, "onFail": "BLOCK"}
  ],
  "approvalSteps": [
    {"fromTotalMinor": 0, "approver": "MANAGER"},
    {"fromTotalMinor": 100000, "approver": "FINANCE"}
  ]
}
```

The tables the design depends on, in PostgreSQL. Every key starts with `tenant_id`, so a
foreign key cannot point into another tenant.

```sql
CREATE TABLE receipt (
  tenant_id uuid, receipt_id uuid, owner_id uuid NOT NULL,
  upload_key text NOT NULL,          -- the only key the client can write
  upload_expires_at timestamptz NOT NULL,
  object_key text,                   -- server-only copy, set on complete
  sha256 bytea, extracted jsonb,
  scan_status text NOT NULL DEFAULT 'PENDING'
    CHECK (scan_status IN ('PENDING','CLEAN','INFECTED')),
  status text NOT NULL CHECK (status IN
    ('PENDING_UPLOAD','UPLOADED','EXTRACTING','EXTRACTED','FAILED')),
  attempt int NOT NULL DEFAULT 0, lease_until timestamptz,
  CHECK (status = 'PENDING_UPLOAD' OR object_key IS NOT NULL),
  PRIMARY KEY (tenant_id, receipt_id));

CREATE TABLE expense_report (
  tenant_id uuid, report_id uuid, submitter_id uuid NOT NULL,
  report_month date NOT NULL, home_currency char(3) NOT NULL,
  status text NOT NULL CHECK (status IN
    ('DRAFT','SUBMITTED','APPROVED','REJECTED','BATCHED','PAID')),
  version int NOT NULL DEFAULT 1, current_step int, policy_version int,
  PRIMARY KEY (tenant_id, report_id));

CREATE TABLE approval_step (
  tenant_id uuid, step_id uuid, report_id uuid NOT NULL,
  report_version int NOT NULL, seq int NOT NULL,
  approver_id uuid NOT NULL, due_at timestamptz,
  decision text CHECK (decision IN ('APPROVED','REJECTED')),
  decided_at timestamptz,
  PRIMARY KEY (tenant_id, step_id),
  UNIQUE (tenant_id, report_id, report_version, seq),
  FOREIGN KEY (tenant_id, report_id) REFERENCES expense_report);

CREATE TABLE reimbursement_item (
  tenant_id uuid, item_id uuid, batch_id uuid NOT NULL,
  report_id uuid NOT NULL, amount_minor bigint NOT NULL,
  currency char(3) NOT NULL,
  status text NOT NULL CHECK (status IN
    ('INCLUDED','PAID','RETURNED','CANCELLED')),
  PRIMARY KEY (tenant_id, item_id),
  FOREIGN KEY (tenant_id, report_id) REFERENCES expense_report);

CREATE UNIQUE INDEX one_live_item_per_report
  ON reimbursement_item (tenant_id, report_id)
  WHERE status NOT IN ('RETURNED','CANCELLED');
```

The remaining tables, keyed the same way:

| Table | Holds |
|---|---|
| `policy_version` | Policy document by version |
| `expense_line` | Report, receipt, category, date, money (see deep dive 1) |
| `audit_event` | Report month, report, sequence, actor, action, details, hashes |
| `admin_audit_event` | Tenant-level actions with no single report: sequence, actor, action, details, hashes |
| `outbox` | Events to publish |
| `idempotency_key` | Per user and key: request hash and response |
| `reimbursement_batch` | Status (`BUILDING`, `READY`, `SENDING`, `ACCEPTED`, `REJECTED`, `NEEDS_REVIEW`), file key and hash |

An idempotency key is claimed by inserting it, with `ON CONFLICT DO
NOTHING`, in the same transaction as the change it protects (section 05
chapter 3). A concurrent duplicate waits on the unique key, then reads the
stored response. A rollback releases the claim. The same key with a
different request hash is an error.

## Baseline design

One stateless service, one PostgreSQL database, one object store.

<a id="fig-cs-expense-baseline"></a>
**Figure 10.6.1: baseline, with every step handled by one service**

```mermaid
flowchart LR
    U["Employee or approver"] --> S["Expense service"]
    S --> DB[("PostgreSQL")]
    S --> OS[("Object storage<br/>receipts and export files")]
    S -->|"synchronous call"| OCR["OCR provider"]
    S --> N["Email and push"]
```

The upload goes through the service, which calls OCR and returns the fields.
Submitting evaluates the policy and writes the approval steps. A finance
user generates a CSV. For a few small tenants this is enough.

The report's life is a state machine, and every transition is a conditional
update.

<a id="fig-cs-expense-states"></a>
**Figure 10.6.2: report states, where any change after submission creates a new version**

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> SUBMITTED: submit, freeze policy and chain
    SUBMITTED --> DRAFT: withdraw, version + 1
    SUBMITTED --> APPROVED: last step approves
    SUBMITTED --> REJECTED: any step rejects
    REJECTED --> DRAFT: withdraw, version + 1
    APPROVED --> BATCHED: added to a batch
    BATCHED --> PAID: payment confirmed
    BATCHED --> APPROVED: batch refused or payment returned
    PAID --> APPROVED: payment returned later
```

## Stress it

### Round 1: uploads at month end

**What breaks.** At 150 uploads per second of 1 MB, the service relays
150 MB/s (1.2 Gbps). If a mobile upload takes 4 seconds, about 600
connections are held open at once, and approvals share those servers.

**Fix.** The service authorizes, then the client uploads straight to object
storage using a presigned request scoped to one object key, with a size
limit and a short expiry.

Such a grant can be used again until it expires, so the client could swap the
image after it was checked or approved. On `complete`, the service therefore
asks the object store to copy the object to a new key that no grant covers,
and checks that copy. It then sets `object_key` and `UPLOADED` with an update
that requires `PENDING_UPLOAD`, and writes an outbox row in the same
transaction (section 02 chapter 5). Scanning, hashing, extraction and
downloads read only `object_key`. Each call copies to a fresh key, made of
the tenant, the receipt ID and a random attempt suffix, so a concurrent or
repeated `complete` cannot overwrite the winner's copy.

The outbox event starts a malware scan, and `scan_status` begins at
`PENDING`. A `CLEAN` result writes the outbox row that requests extraction,
in the same transaction. A download link is signed, and a report can be
submitted with the receipt, only when it is `CLEAN`. The queue's delivery
limit and dead-letter queue bound retries of a file that breaks the scanner,
and receipts that stay `PENDING` raise an alert.

**Cost.** The service no longer sees the bytes, so type checks, malware
scanning and hashing happen afterwards, and a slow scanner delays submission.
The copy is an extra storage request per receipt.

Cleanup covers both kinds of key. Upload grants only cover an `upload/`
prefix, where a lifecycle rule expires every object some days after it was
written, well beyond the grant expiry plus the sweeper margin below. A job
reads the store's inventory of copies and deletes those whose receipt row is
gone, or has left `PENDING_UPLOAD` with a different `object_key`. Clients
disappear mid-flow, so a sweeper looks for `PENDING_UPLOAD` rows whose
`upload_expires_at` passed more than a safety margin ago, which leaves time
for an upload that started just before expiry. It completes those whose
object exists, in the same way as `complete`. For the rest it deletes the row
only `WHERE status = 'PENDING_UPLOAD'`, and removes the upload object only if
that delete affected the row.

### Round 2: the OCR quota

**What breaks.** Assume 5 seconds per extraction and a quota of 20 requests
per second. A synchronous call at 150 per second needs 750 calls in flight
(150 x 5) and gets at most 100 (20 x 5). Queuing alone is not enough:

```
First month-end day: 52/s x 28,800 s ≈ 1,500,000 arrive
                     20/s x 28,800 s =    576,000 processed
                     backlog         ≈    924,000 ≈ 13 hours of work
```

**Fix.** Make extraction asynchronous, negotiate a quota of at least 60 per
second, and let the user type the fields without waiting. At 60 per second a
peak hour still adds (150 - 60) x 3,600 = 324,000 receipts, which takes 1.5
hours to drain if arrivals stop.

Workers claim a receipt atomically, so the check and the claim cannot
separate:

```sql
UPDATE receipt
   SET status = 'EXTRACTING', attempt = attempt + 1,
       lease_until = now() + interval '2 minutes'
 WHERE tenant_id = $1 AND receipt_id = $2
   AND attempt < $3                      -- maximum attempts
   AND scan_status = 'CLEAN'
   AND (status = 'UPLOADED'
        OR (status = 'EXTRACTING' AND lease_until < now()))
RETURNING attempt;
```

The result is written only while the status is still `EXTRACTING` and
`attempt` equals the number the claim returned, so a stalled worker cannot
overwrite a newer attempt or a final `FAILED`. On an error, the worker
applies the same condition and sets the receipt back to `UPLOADED` for a
retry with backoff and jitter, or to `FAILED` if that was the last attempt
(section 02 chapter 4).

A crashed worker records nothing and leaves an expired lease. A receipt that
crashes every worker must still stop, so the sweeper first gives up on those
with no attempts left, then requeues the other expired ones:

```sql
UPDATE receipt
   SET status = 'FAILED'
 WHERE status = 'EXTRACTING' AND lease_until < now()
   AND attempt >= $1;                    -- the same maximum
```

The limit is stored on the row, so publishing a fresh message does not reset
it. The provider can still be called, and billed, several times for one
receipt, but not without bound.

<a id="fig-cs-expense-extraction"></a>
**Figure 10.6.3: direct upload, then a malware scan, then asynchronous extraction**

```mermaid
sequenceDiagram
    participant C as Client
    participant S as Expense service
    participant O as Object storage
    participant Q as Queue
    participant M as Malware scanner
    participant W as Worker
    participant P as OCR provider
    C->>S: create receipt
    S-->>C: receipt ID and presigned upload
    C->>O: upload image
    C->>S: complete
    S->>O: copy to a server-only key and check it
    S->>Q: scan event via outbox relay
    M->>Q: receive scan event
    M->>S: record scan result
    S->>Q: if clean, extraction event via outbox relay
    W->>Q: receive
    W->>S: claim receipt with lease
    W->>P: extract
    P-->>W: fields and confidence
    W->>S: store result if attempt still current
```

**Cost.** The user now sees "processing". Extracted values are suggestions:
they fill empty fields and never overwrite what the user typed.

### Round 3: one tenant floods the queue

**What breaks.** The largest tenant has 100,000 employees, so about 300,000
receipts in the two-day window. If they arrive all at once, for example as a
bulk import, a single FIFO (first in, first out) queue puts every later
arrival behind 300,000 / 60 = 5,000 seconds, about 83 minutes. Spread over a
4-hour morning they are only about 21 per second (300,000 / 14,400), which
builds no queue alone but takes a third of the shared quota.

**Fix.** Queue per tenant, and let a scheduler take from the non-empty
queues in weighted round-robin, with a cap per tenant. This is the bulkhead
idea (section 05 chapter 7) applied to a shared quota. Rate limit the API
per tenant too (section 05 chapter 6). Interactive uploads outrank bulk
imports.

**Cost.** Thousands of logical queues do not map well onto thousands of
broker topics, so the pending work usually lives in a table or keyed store
that the scheduler reads. The scheduler is a new component to run. Caps must
let an idle system give one tenant the whole quota, or capacity is wasted.

### Round 4: the database

**What breaks, and what does not.** At 150 lines per second with about 10
row writes each (an upper bound, as audit events happen over days), the
primary takes about 1,500 rows per second. A well-provisioned node should
handle that. The problems are finance reports scanning months of data on the
primary, and 1.44 TB of growth per year.

**Fix.** Send reporting to a replica or warehouse fed from the outbox.
Range partition `audit_event` by `report_month` and move old partitions to cheaper
storage. The month belongs to the report and never changes, so a primary
key of `(tenant_id, report_month, report_id, seq)` includes the partition
column and still keeps `seq` unique per report. Keep the approver inbox and every state change
on the primary. Because `tenant_id` leads every key, sharding by tenant
later is a migration, not a redesign.

**Cost.** Reports are stale by the replication lag, so show "as of" times.
Partitions need creating ahead of time. Sharding by tenant leaves the
largest tenant as a hot shard, which may need one of its own.

## Deep dive

### 1. Approvals, edits and money

**The race.** A manager looks at a 90 EUR report. The employee edits it to
900 EUR. The manager presses approve. Without protection, 900 EUR is
approved by someone who never saw it.

At submit, the service pins `policy_version`, computes the approval chain
and stores it as rows tied to the report `version`. Submitted reports are
immutable. An edit means withdraw, which bumps the version and orphans the
old steps. The decision locks the report, then updates conditionally
(section 03 chapter 3):

```sql
BEGIN;
SELECT set_config('app.tenant_id', $1, true);

SELECT version FROM expense_report
 WHERE tenant_id = $1::uuid AND report_id = $2 FOR UPDATE;

UPDATE approval_step s
   SET decision = 'APPROVED', decided_at = now()
  FROM expense_report r
 WHERE s.tenant_id = $1::uuid AND s.step_id = $3
   AND s.approver_id = $4 AND s.decision IS NULL
   AND r.tenant_id = s.tenant_id AND r.report_id = s.report_id
   AND r.report_id = $2
   AND r.status = 'SUBMITTED' AND r.version = $5
   AND s.report_version = r.version AND s.seq = r.current_step;
-- zero rows: return 409 and change nothing
-- one row: advance current_step or set APPROVED,
--          then insert the audit and outbox rows
COMMIT;
```

Withdraw takes the same row lock, so one of the two goes first and the
other sees its result. A retried approval finds the decision already set;
answer success if it is the same actor and the same decision. Withdrawing a
rejected report works the same way, and is how it gets revised.

Rules around the chain: nobody approves their own report, the check for
that runs when the chain is built and again on reassignment, and approvers
who leave or go quiet need delegation and an escalation job driven by
`due_at`. Each is an audited change.

**Currency.** Convert each line once and store the original amount, rate,
rate date, source and result. Use the tenant's rule, for example the
published rate on the transaction date, or the last one before it on a
holiday. If the employee has a card statement, the tenant may accept that
amount instead. Never use floating point, and take the number of decimals
from the currency (ISO 4217): JPY has 0, KWD has 3. Round each line by one
documented rule and sum the rounded lines, so the total matches what the
user sees. A later rate change does not touch a submitted line.

**Export.** Creating a batch is one transaction: move reports from
`APPROVED` to `BATCHED` with a conditional update, and insert items for only
the rows that update returned. Two finance users clicking at once cannot
both take a report, and the partial unique index backs that up. The file is
built afterwards, from the items only, in a fixed order, so a crashed build
can be rerun. The batch stays `BUILDING` until the file and its hash are
stored.

Sending is the step that can pay people twice. Mark the batch `SENDING`
first, a recoverable state, and use `batch_id` as the partner's idempotency
or message reference.

<a id="fig-cs-expense-export"></a>
**Figure 10.6.4: an ambiguous send is resolved by asking, never by blindly resending**

```mermaid
sequenceDiagram
    participant J as Export job
    participant DB as Database
    participant P as Payroll or bank
    J->>DB: batch READY to SENDING
    J->>P: send file with batch ID
    alt acknowledged
        P-->>J: accepted
        J->>DB: batch ACCEPTED
    else refused
        P-->>J: whole batch refused
        J->>DB: batch REJECTED, release reports
    else timeout or crash
        J->>P: query status by batch ID
        alt partner knows the batch
            J->>DB: record partner status
        else partner confirms it never arrived
            J->>P: resend same batch ID
        else partner cannot say
            J->>DB: batch NEEDS_REVIEW
        end
    end
```

"Never arrived" is safe to act on only if the earlier request can no longer
land, or the partner rejects a repeated reference. Otherwise go to review.
`ACCEPTED` is not `PAID`: items become `PAID` or `RETURNED` from later
status reports. `PAID` applies only to an `INCLUDED` item. A return can also
arrive after confirmation. One transaction moves the item from `INCLUDED` or
`PAID` to `RETURNED` and, only if that changed a row, its report from
`BATCHED` or `PAID` back to `APPROVED`, with the audit and outbox rows. The
report is then free for a new batch.

The partner can also refuse a whole batch, at once or in a later status
report: a bad file format, invalid account data, insufficient funds. A
refusal can be delivered twice, so one transaction moves the batch to
`REJECTED` only if it is still `SENDING`, `ACCEPTED` or `NEEDS_REVIEW`. It
then moves the batch's `INCLUDED` items to `CANCELLED` and, only for the items
it changed, their reports from `BATCHED` back to `APPROVED`, with the audit
and outbox rows. A repeat changes nothing, so it cannot release a report that
a newer batch holds. The send job records `ACCEPTED` or `NEEDS_REVIEW` only
while the batch is `SENDING`, so a late reply cannot reopen a `REJECTED`
batch. After the cause is fixed, the reports go into a new batch with a new ID.

A person resolves `NEEDS_REVIEW` with the partner. If the partner has the
batch, it becomes `ACCEPTED`. It is rejected and its reports released, as
above, only once the partner confirms that nothing in it has been or will be
paid. Silence is not a refusal. Both updates require the batch to still be in
the expected status, so two reviewers cannot resolve it twice. A manual
download has no protocol at all, so audit who downloaded which hash and
rely on the finance process not to load it twice.

### 2. Tenant isolation and the audit trail

**Isolation.** Application filters are one forgotten `WHERE` away from a
leak, so add row-level security as a second layer (section 09 chapter 1).

```sql
ALTER TABLE expense_report ENABLE ROW LEVEL SECURITY;
ALTER TABLE expense_report FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON expense_report
  USING (tenant_id = current_setting('app.tenant_id')::uuid);
```

Apply it to every tenant table. The traps: superusers and roles with
`BYPASSRLS` skip it, and table owners do too without `FORCE`, so the
application uses an ordinary role. The tenant setting must be local to the
transaction, or a pooled connection carries it into the next request.
Background jobs that span tenants, such as the outbox relay and the sweeper,
would be stopped by this policy, and table grants do not bypass it. Give each
its own role with `BYPASSRLS`, granted only the tables and commands the job
needs. Such a role sees every tenant, so its code needs closer review. RLS
protects nothing outside the database: object
keys, caches, search indexes, queues and logs need the tenant too, and a
download link is signed only after an authorization check.

**Audit.** Write the audit event in the same transaction as the change, so
there is no change without its record through this code path. Record actor,
action, report version, policy version, rule results and the rate used.
That is what answers "why was this accepted?". Actions with no single report,
such as publishing a policy, setting up a delegation or downloading a batch
file, go to `admin_audit_event`, with its own sequence and hash chain per
tenant. These are rare, so writers can take turns on one head row per tenant.
The application role gets `INSERT` and `SELECT` on both audit tables and
nothing else on them.

To make tampering detectable, each event stores a hash of its content and
the previous event's hash. Chain report events per report: the report row lock already
serializes writers, while a per-tenant chain for them would serialize a whole
company. A hash chain alone proves little, because an administrator can
rewrite it end to end. Periodically write the chain heads to storage that
forbids overwrite and deletion (write once, read many), under a separate
account. Changes made since the last anchor can still go unnoticed.

Retention meets erasure requests (section 09 chapter 7). Keep names and
free text out of audit events, referenced by opaque ID, so personal data can
be deleted or its key destroyed while the chain stays intact. What must be
kept for tax is a legal question, not an engineering default. Encrypt
receipts with per-tenant data keys wrapped by a key management service
(section 09 chapter 5).

## Failure modes

| Failure | Effect | Response |
|---|---|---|
| OCR provider down | No prefill | Manual entry, queue grows, circuit breaker on calls |
| Object storage down | No uploads or receipt views | Drafts still save, submission blocked where policy requires a receipt |
| Database primary fails | Writes stop | Fail over. With asynchronous replication recent commits can be lost, so use synchronous replication for this data |
| Malware scanner down | Receipts stay `PENDING`, reports with them cannot be submitted | Alert on the oldest pending receipt, never skip the scan |
| Outbox relay down | No scans, extraction or notifications | Rows wait, alert on the oldest unpublished row |
| Relay publishes twice | Duplicate events | Consumers claim or deduplicate (section 02 chapter 3). A rare duplicate email is accepted |
| Worker dies mid-extraction | Receipt stuck | Lease expires, sweeper requeues, or marks `FAILED` after the last attempt |
| Bad policy published | Wrong blocks or approvals | Versioned, so publish the previous document as a new version and list affected reports |
| Exchange rate feed stale | Cannot convert | Hold submission of foreign lines, never guess a rate |
| Export send ambiguous | Unknown payment state | Query, then review queue |
| Partner refuses the batch | Nobody in it is paid | Mark `REJECTED`, release the reports, fix and batch again |

## Rejected options

| Option | Why not here | What would make it right |
|---|---|---|
| Workflow engine | Sequential chains fit two tables | Parallel branches, tenant-designed flows |
| Event sourcing (section 02 chapter 6) | Audit table suffices, no replay cost | Rebuilding past state or many projections |
| Database per tenant | 5,000 to migrate and monitor | A few large tenants paying for isolation |
| Tenant rule scripts | Untrusted code, hard to explain | Rules data cannot express, sandboxed |
| Synchronous OCR | Users wait on the quota | Low volume, fast provider |
| Paying employees directly | Licensing, fraud, reconciliation | Payouts are the product |
| Model auto-approval | Hard to justify or contest | Low values, opt-in, sampled human audit |

## Common Interview Questions

- How do you stop a manager from approving an amount they never saw? The
  decision names the report version, and a conditional update rejects a stale
  one.
- How do you avoid paying the same report twice? A conditional status change
  and a partial unique index guard batching, and an ambiguous send is queried
  before any resend.
- Why not call OCR during the upload? The quota is far below the peak rate,
  so users would wait on the provider or be refused.
- How do you explain an approval two years later? From the pinned policy
  version, exchange rate, receipt copy and audit events.
- How do you keep one tenant's data from another? Tenant-led keys, row-level
  security, and the tenant in object paths, caches and queues.

## Staff-level Follow-ups

- **Corporate card feed.** Match transactions to receipts, with uniqueness
  on both sides so one receipt cannot satisfy two transactions.
- **Duplicate claims.** A file hash catches identical files. Flag matching
  merchant, date and amount for the approver, since two equal fares are real.
- **Data residency.** A stack per region and a global tenant-to-region map.
- **A budget that blocks spending.** Reports now contend on one budget row.
  Use a conditional decrement in the approval transaction.

## Common Mistakes

- Letting an approval apply to whatever the report says now.
- Evaluating old reports against today's policy.
- Storing only the converted amount, or using floating point for money.
- Retrying a timed-out payment file without knowing whether it arrived.
- Treating a `tenant_id` column as isolation.
- Calling an audit table tamper-proof because the application only inserts.

## Red Flags

- "The upload URL expires soon, so the receipt cannot change." It can be
  overwritten until then.
- "The queue will absorb month end." A queue hides a quota shortfall as hours
  of delay.
- "If the payment file times out, we send it again." Without asking the
  partner, this can pay everyone twice.
- A state machine with no way out of a refused batch or a receipt that always
  crashes its worker.

## Key Takeaways

- The hard part is correctness across days of human delay, not request rate.
- Pin report version, policy version and exchange rate, so decisions can be
  explained.
- Month end justifies direct uploads, asynchronous extraction and
  per-tenant fairness on the shared quota.
- Duplicate payment is prevented by atomic claims, a recoverable sending
  state and the partner's cooperation. Where the partner gives none, a human
  decides.
- Every waiting state needs a way out: retries have a limit, and a refused
  batch releases its reports.
- What was approved must not change, including the receipt image, and no
  receipt is downloaded or submitted before a clean scan.
- Isolation and audit need layers, and each layer has a stated limit.
